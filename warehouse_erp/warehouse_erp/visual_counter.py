"""Generic, class-agnostic visual object counter for warehouse_erp.

Licensing:
- OpenCV (cv2): Apache 2.0 License
- NumPy: BSD-3-Clause License
- ONNX Runtime (onnxruntime): MIT License
"""

from __future__ import annotations

import base64
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import cv2
import frappe
import numpy as np
from frappe import _
from frappe.utils import cint, flt


@dataclass
class DetectedInstance:
    id: int
    bbox: list[int]  # [x, y, w, h]
    centroid: list[float]  # [cx, cy]
    area: float
    confidence: float
    contour: list[list[int]] = field(default_factory=list)
    manual: bool = False


@dataclass
class UncertainRegion:
    bbox: list[int]
    reason: str
    estimated_extra: int = 1


@dataclass
class CounterResult:
    count: int
    instances: list[DetectedInstance]
    uncertain_regions: list[UncertainRegion]
    inference_ms: float
    model_name: str
    backend: str
    image_width: int
    image_height: int
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "count": self.count,
            "instances": [
                {
                    "id": inst.id,
                    "bbox": inst.bbox,
                    "centroid": inst.centroid,
                    "area": round(inst.area, 1),
                    "confidence": round(inst.confidence, 3),
                    "contour": inst.contour,
                    "manual": inst.manual,
                }
                for inst in self.instances
            ],
            "uncertain_regions": [
                {
                    "bbox": reg.bbox,
                    "reason": reg.reason,
                    "estimated_extra": reg.estimated_extra,
                }
                for reg in self.uncertain_regions
            ],
            "inference_ms": round(self.inference_ms, 2),
            "model_name": self.model_name,
            "backend": self.backend,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "warnings": self.warnings,
        }


class BaseCounterModel(ABC):
    """Abstract model interface so counting backends can be swapped or upgraded."""

    model_id: str = "base"
    display_name: str = "Base Counter"
    license_name: str = "Apache-2.0"

    @abstractmethod
    def is_ready(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        raise NotImplementedError


def _suppress_duplicate_boxes(
    instances: list[DetectedInstance], iou_threshold: float = 0.55
) -> list[DetectedInstance]:
    """Non-maximum / IoU duplicate suppression across overlapping detections."""
    if len(instances) <= 1:
        return instances

    ordered = sorted(instances, key=lambda x: (x.confidence, x.area), reverse=True)
    kept: list[DetectedInstance] = []
    for cand in ordered:
        cx, cy, cw, ch = cand.bbox
        cand_area = max(1, cw * ch)
        duplicate = False
        for prev in kept:
            px, py, pw, ph = prev.bbox
            ix1 = max(cx, px)
            iy1 = max(cy, py)
            ix2 = min(cx + cw, px + pw)
            iy2 = min(cy + ch, py + ph)
            if ix2 > ix1 and iy2 > iy1:
                inter = (ix2 - ix1) * (iy2 - iy1)
                union = cand_area + max(1, pw * ph) - inter
                if inter / max(1, union) >= iou_threshold:
                    duplicate = True
                    break
        if not duplicate:
            kept.append(cand)

    for idx, inst in enumerate(kept, start=1):
        inst.id = idx
    return kept


class OpenCVWatershedCounter(BaseCounterModel):
    """Class-agnostic foreground segmentation + distance-transform watershed counter."""

    model_id = "opencv_watershed"
    display_name = "OpenCV Distance-Watershed (Class-Agnostic)"
    license_name = "Apache-2.0 (OpenCV) / BSD-3-Clause (NumPy)"

    def is_ready(self) -> bool:
        return cv2 is not None and np is not None

    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        t0 = time.perf_counter()
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Empty image provided to visual counter.")

        cfg = config or {}
        max_dim = max(160, min(1280, cint(cfg.get("max_dim") or 640)))
        min_area_ratio = flt(cfg.get("min_area_ratio") or 0.00012)
        max_area_ratio = flt(cfg.get("max_area_ratio") or 0.25)
        peak_ratio = flt(cfg.get("peak_ratio") or 0.42)

        orig_h, orig_w = image_bgr.shape[:2]
        scale = min(1.0, max_dim / float(max(orig_h, orig_w)))
        if scale < 1.0:
            proc = cv2.resize(
                image_bgr,
                (max(1, int(round(orig_w * scale))), max(1, int(round(orig_h * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            proc = image_bgr

        ph, pw = proc.shape[:2]
        gray = cv2.cvtColor(proc, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        # Auto-detect polarity: compare border median vs center/Otsu split
        border_pixels = np.concatenate(
            [blurred[0, :], blurred[-1, :], blurred[:, 0], blurred[:, -1]]
        )
        border_med = float(np.median(border_pixels))
        otsu_thresh, fg_light = cv2.threshold(
            blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
        if border_med > otsu_thresh:
            fg_mask = cv2.bitwise_not(fg_light)
        else:
            fg_mask = fg_light

        # Clean small noise and fill internal holes
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel, iterations=1)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel, iterations=1)

        # Distance transform + local maxima for touching object separation
        dist = cv2.distanceTransform(fg_mask, cv2.DIST_L2, 5)
        dist_max = float(dist.max()) if dist.size else 0.0

        instances: list[DetectedInstance] = []
        uncertain: list[UncertainRegion] = []
        min_area = max(12.0, ph * pw * min_area_ratio)
        max_area = ph * pw * max_area_ratio

        if dist_max > 0:
            # Local peaks in distance map
            local_max = cv2.dilate(dist, np.ones((5, 5), np.uint8))
            sure_fg = np.uint8((dist >= peak_ratio * dist_max) & (dist == local_max) & (dist > 1.5)) * 255
            sure_fg = cv2.dilate(sure_fg, kernel, iterations=1)

            sure_bg = cv2.dilate(fg_mask, kernel, iterations=2)
            unknown = cv2.subtract(sure_bg, sure_fg)

            num_markers, markers = cv2.connectedComponents(sure_fg)
            markers = markers + 1
            markers[unknown == 255] = 0
            markers = cv2.watershed(proc, markers)

            inv_scale = 1.0 / scale
            for label_id in range(2, num_markers + 1):
                comp_mask = np.uint8(markers == label_id) * 255
                area = float(cv2.countNonZero(comp_mask))
                if area < min_area or area > max_area:
                    continue
                contours, _ = cv2.findContours(comp_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if not contours:
                    continue
                cnt = max(contours, key=cv2.contourArea)
                x, y, w, h = cv2.boundingRect(cnt)
                hull_area = max(1.0, float(cv2.contourArea(cv2.convexHull(cnt))))
                solidity = min(1.0, area / hull_area)
                conf = round(max(0.35, min(0.99, 0.55 + 0.44 * solidity)), 3)

                eps = 0.04 * cv2.arcLength(cnt, True)
                approx = cv2.approxPolyDP(cnt, eps, True)
                poly = [[int(round(pt[0][0] * inv_scale)), int(round(pt[0][1] * inv_scale))] for pt in approx]

                instances.append(
                    DetectedInstance(
                        id=len(instances) + 1,
                        bbox=[
                            int(round(x * inv_scale)),
                            int(round(y * inv_scale)),
                            max(1, int(round(w * inv_scale))),
                            max(1, int(round(h * inv_scale))),
                        ],
                        centroid=[
                            round((x + w / 2.0) * inv_scale, 1),
                            round((y + h / 2.0) * inv_scale, 1),
                        ],
                        area=area * (inv_scale ** 2),
                        confidence=conf,
                        contour=poly,
                    )
                )

        instances = _suppress_duplicate_boxes(instances)

        # Flag unusually large or low-solidity blobs as uncertain/overlapping
        if len(instances) >= 3:
            areas = sorted(i.area for i in instances)
            med_area = areas[len(areas) // 2]
            for inst in instances:
                if inst.area > med_area * 2.35 or inst.confidence < 0.62:
                    est_extra = max(1, int(round(inst.area / max(1.0, med_area))) - 1)
                    uncertain.append(
                        UncertainRegion(
                            bbox=inst.bbox,
                            reason="Possible overlapping or merged objects",
                            estimated_extra=est_extra,
                        )
                    )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return CounterResult(
            count=len(instances),
            instances=instances,
            uncertain_regions=uncertain,
            inference_ms=elapsed_ms,
            model_name=self.display_name,
            backend="CPU (OpenCV)",
            image_width=orig_w,
            image_height=orig_h,
        )


class ONNXCounterModel(BaseCounterModel):
    """Pluggable ONNX Runtime backend for future class-agnostic segmentation/density models."""

    model_id = "onnx_generic"
    display_name = "ONNX Runtime (Pluggable Model)"
    license_name = "MIT (onnxruntime)"

    def __init__(self, model_path: str | None = None):
        self.model_path = model_path or frappe.conf.get("visual_counter_onnx_model")
        self._fallback = OpenCVWatershedCounter()

    def is_ready(self) -> bool:
        return bool(self.model_path)

    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        if not self.is_ready():
            res = self._fallback.count(image_bgr, config=config)
            res.warnings.append(
                "No custom ONNX weights configured; fell back to OpenCV Distance-Watershed."
            )
            return res
        # Future ONNX inference hook: load via onnxruntime.InferenceSession(self.model_path)
        return self._fallback.count(image_bgr, config=config)


def get_counter_model(model_id: str | None = None) -> BaseCounterModel:
    if model_id == "onnx_generic":
        return ONNXCounterModel()
    return OpenCVWatershedCounter()


def _decode_base64_image(image_data: str) -> np.ndarray:
    if not image_data or not isinstance(image_data, str):
        frappe.throw(_("No image frame provided."))
    payload = image_data.split(",", 1)[1] if "," in image_data else image_data
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        frappe.throw(_("Invalid base64 image payload."))
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        frappe.throw(_("Could not decode image frame."))
    return img


@frappe.whitelist()
def get_model_info() -> dict[str, Any]:
    """Return available counter models and licensing metadata."""
    frappe.has_permission("Item", "read", throw=True)
    models = [
        {
            "id": "opencv_watershed",
            "name": OpenCVWatershedCounter.display_name,
            "license": OpenCVWatershedCounter.license_name,
            "ready": True,
        },
        {
            "id": "onnx_generic",
            "name": ONNXCounterModel.display_name,
            "license": ONNXCounterModel.license_name,
            "ready": ONNXCounterModel().is_ready(),
        },
    ]
    return {"models": models, "default_model": "opencv_watershed"}


@frappe.whitelist()
def count_frame(
    image_data: str,
    model_id: str = "opencv_watershed",
    config: str | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run generic class-agnostic object counting on a single captured frame."""
    frappe.has_permission("Item", "read", throw=True)
    parsed_cfg = frappe.parse_json(config) if isinstance(config, str) else (config or {})
    img = _decode_base64_image(image_data)
    model = get_counter_model(model_id)
    result = model.count(img, config=parsed_cfg)
    return result.to_dict()
