"""Generic, class-agnostic AI instance-segmentation object counter for warehouse_erp.

Licensing:
- OpenCV (cv2): Apache 2.0 License
- NumPy: BSD-3-Clause License
- ONNX Runtime (onnxruntime): MIT License
- TorchVision Mask R-CNN (training/export only): BSD-3-Clause License
"""

from __future__ import annotations

import base64
import json
import os
import threading
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

import cv2
import frappe
import numpy as np
from frappe import _
from frappe.utils import cint, flt

try:
    import onnxruntime as ort
except ImportError:
    ort = None

MAX_BASE64_BYTES = 10 * 1024 * 1024  # 10 MB limit for incoming frame payloads
MAX_IMAGE_DIM = 1920

_SESSION_LOCK = threading.Lock()
_SESSION_CACHE: dict[str, tuple[float, Any, dict[str, Any]]] = {}


@dataclass
class DetectedInstance:
    id: int
    bbox: list[int]  # [x, y, w, h]
    centroid: list[float]  # [cx, cy]
    area: float
    confidence: float
    mask_quality: float = 1.0
    contour: list[list[int]] = field(default_factory=list)
    manual: bool = False
    uncertain: bool = False
    source: str = "opencv"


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
    model_version: str
    backend: str
    image_width: int
    image_height: int
    fallback_used: bool = False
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
                    "mask_quality": round(inst.mask_quality, 3),
                    "contour": inst.contour,
                    "manual": inst.manual,
                    "uncertain": inst.uncertain,
                    "source": inst.source,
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
            "model_version": self.model_version,
            "backend": self.backend,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "fallback_used": self.fallback_used,
            "warnings": self.warnings,
        }


class BaseCounterModel(ABC):
    """Abstract model interface so counting backends can be swapped or upgraded."""

    model_id: str = "base"
    display_name: str = "Base Counter"
    model_version: str = "1.0.0"
    license_name: str = "Apache-2.0"

    @abstractmethod
    def is_ready(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        raise NotImplementedError


def _apply_roi_crop(
    image_bgr: np.ndarray, roi: list[float] | tuple[float, ...] | None
) -> tuple[np.ndarray, int, int]:
    """Crop image to normalized ROI [x, y, w, h] in 0..1, returning (cropped, offset_x, offset_y)."""
    h, w = image_bgr.shape[:2]
    if not roi or len(roi) != 4:
        return image_bgr, 0, 0
    rx, ry, rw, rh = [flt(v) for v in roi]
    if rw <= 0.05 or rh <= 0.05:
        return image_bgr, 0, 0
    x1 = max(0, min(w - 2, int(round(rx * w))))
    y1 = max(0, min(h - 2, int(round(ry * h))))
    x2 = max(x1 + 2, min(w, int(round((rx + rw) * w))))
    y2 = max(y1 + 2, min(h, int(round((ry + rh) * h))))
    return image_bgr[y1:y2, x1:x2], x1, y1


def _offset_result(result: CounterResult, ox: int, oy: int, orig_w: int, orig_h: int) -> CounterResult:
    if ox == 0 and oy == 0:
        return result
    for inst in result.instances:
        inst.bbox[0] += ox
        inst.bbox[1] += oy
        inst.centroid[0] = round(inst.centroid[0] + ox, 1)
        inst.centroid[1] = round(inst.centroid[1] + oy, 1)
        if inst.contour:
            inst.contour = [[pt[0] + ox, pt[1] + oy] for pt in inst.contour]
    for reg in result.uncertain_regions:
        reg.bbox[0] += ox
        reg.bbox[1] += oy
    result.image_width = orig_w
    result.image_height = orig_h
    return result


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
    """Class-agnostic foreground segmentation + distance-transform watershed fallback counter."""

    model_id = "opencv_watershed"
    display_name = "OpenCV Distance-Watershed (Fallback)"
    model_version = "1.1.0"
    license_name = "Apache-2.0 (OpenCV) / BSD-3-Clause (NumPy)"

    def is_ready(self) -> bool:
        return cv2 is not None and np is not None

    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        t0 = time.perf_counter()
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Empty image provided to visual counter.")

        cfg = config or {}
        orig_h, orig_w = image_bgr.shape[:2]
        proc_src, ox, oy = _apply_roi_crop(image_bgr, cfg.get("roi"))

        max_dim = max(160, min(1280, cint(cfg.get("max_dim") or 640)))
        min_area_ratio = flt(cfg.get("min_area_ratio") or 0.00012)
        max_area_ratio = flt(cfg.get("max_area_ratio") or 0.25)
        peak_ratio = flt(cfg.get("peak_ratio") or 0.42)

        ch, cw = proc_src.shape[:2]
        scale = min(1.0, max_dim / float(max(ch, cw)))
        if scale < 1.0:
            proc = cv2.resize(
                proc_src,
                (max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            proc = proc_src

        ph, pw = proc.shape[:2]
        gray = cv2.cvtColor(proc, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)

        border_pixels = np.concatenate(
            [blurred[0, :], blurred[-1, :], blurred[:, 0], blurred[:, -1]]
        )
        border_med = float(np.median(border_pixels))
        otsu_thresh, fg_light = cv2.threshold(
            blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )
        fg_mask = cv2.bitwise_not(fg_light) if border_med > otsu_thresh else fg_light

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel, iterations=1)
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel, iterations=1)

        dist = cv2.distanceTransform(fg_mask, cv2.DIST_L2, 5)
        dist_max = float(dist.max()) if dist.size else 0.0

        instances: list[DetectedInstance] = []
        uncertain: list[UncertainRegion] = []
        min_area = max(12.0, ph * pw * min_area_ratio)
        max_area = ph * pw * max_area_ratio

        if dist_max > 0:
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
                        mask_quality=round(solidity, 3),
                        contour=poly,
                        source="opencv",
                    )
                )

        instances = _suppress_duplicate_boxes(instances)

        if len(instances) >= 3:
            areas = sorted(i.area for i in instances)
            med_area = areas[len(areas) // 2]
            for inst in instances:
                if inst.area > med_area * 2.35 or inst.confidence < 0.62:
                    inst.uncertain = True
                    est_extra = max(1, int(round(inst.area / max(1.0, med_area))) - 1)
                    uncertain.append(
                        UncertainRegion(
                            bbox=inst.bbox,
                            reason="Possible overlapping or merged objects",
                            estimated_extra=est_extra,
                        )
                    )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        res = CounterResult(
            count=len(instances),
            instances=instances,
            uncertain_regions=uncertain,
            inference_ms=elapsed_ms,
            model_name=self.display_name,
            model_version=self.model_version,
            backend="CPU (OpenCV)",
            image_width=cw,
            image_height=ch,
            fallback_used=False,
        )
        return _offset_result(res, ox, oy, orig_w, orig_h)


def _default_onnx_model_path() -> str:
    configured = (frappe.conf.get("visual_counter_onnx_model") or "").strip() if hasattr(frappe, "conf") else ""
    if configured:
        return configured
    try:
        return frappe.get_site_path("private", "visual_counter", "model.onnx")
    except Exception:
        return ""


class ONNXInstanceSegCounter(BaseCounterModel):
    """AI class-agnostic instance-segmentation counter using ONNX Runtime (Mask R-CNN export)."""

    model_id = "onnx_instance_seg"
    display_name = "AI Instance Segmentation (Mask R-CNN ONNX)"
    model_version = "unloaded"
    license_name = "BSD-3-Clause (TorchVision Mask R-CNN) + MIT (ONNX Runtime)"

    def __init__(self, model_path: str | None = None):
        self.model_path = (model_path or _default_onnx_model_path() or "").strip()
        self._fallback = OpenCVWatershedCounter()

    def is_ready(self) -> bool:
        return bool(ort is not None and self.model_path and os.path.isfile(self.model_path))

    def _get_session_and_manifest(self) -> tuple[Any, dict[str, Any]]:
        mtime = os.path.getmtime(self.model_path)
        with _SESSION_LOCK:
            cached = _SESSION_CACHE.get(self.model_path)
            if cached and cached[0] == mtime:
                return cached[1], cached[2]

            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            session = ort.InferenceSession(
                self.model_path,
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )

            manifest: dict[str, Any] = {}
            manifest_path = os.path.join(os.path.dirname(self.model_path), "model_manifest.json")
            if os.path.isfile(manifest_path):
                try:
                    with open(manifest_path, encoding="utf-8") as fh:
                        manifest = json.load(fh)
                except Exception:
                    manifest = {}

            _SESSION_CACHE[self.model_path] = (mtime, session, manifest)
            return session, manifest

    def count(self, image_bgr: np.ndarray, config: dict[str, Any] | None = None) -> CounterResult:
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Empty image provided to visual counter.")

        if not self.is_ready():
            res = self._fallback.count(image_bgr, config=config)
            res.fallback_used = True
            res.warnings.append(
                "Trained AI ONNX model not found at configured path; explicitly fell back to OpenCV Distance-Watershed."
            )
            return res

        t0 = time.perf_counter()
        cfg = config or {}
        orig_h, orig_w = image_bgr.shape[:2]
        proc_src, ox, oy = _apply_roi_crop(image_bgr, cfg.get("roi"))
        ch, cw = proc_src.shape[:2]

        session, manifest = self._get_session_and_manifest()
        input_size = cint(cfg.get("input_size") or manifest.get("input_size") or 640)
        score_thresh = flt(cfg.get("score_threshold") or manifest.get("score_threshold") or 0.45)
        mask_thresh = flt(cfg.get("mask_threshold") or manifest.get("mask_threshold") or 0.5)
        min_area_ratio = flt(cfg.get("min_area_ratio") or 0.0001)
        max_area_ratio = flt(cfg.get("max_area_ratio") or 0.35)

        scale = min(1.0, input_size / float(max(ch, cw)))
        in_w = max(1, int(round(cw * scale)))
        in_h = max(1, int(round(ch * scale)))
        resized = cv2.resize(proc_src, (in_w, in_h), interpolation=cv2.INTER_LINEAR) if scale < 1.0 else proc_src

        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        tensor = np.transpose(rgb, (2, 0, 1))[None, ...]  # (1, 3, H, W)

        input_name = session.get_inputs()[0].name
        outputs = session.run(None, {input_name: tensor})
        out_map = {meta.name: val for meta, val in zip(session.get_outputs(), outputs)}

        boxes = np.asarray(out_map.get("boxes", outputs[0]))
        scores = np.asarray(out_map.get("scores", outputs[2] if len(outputs) > 2 else np.ones(len(boxes))))
        masks = out_map.get("masks", outputs[3] if len(outputs) > 3 else None)
        if masks is not None:
            masks = np.asarray(masks)

        inv_scale = 1.0 / scale
        min_area = max(12.0, ch * cw * min_area_ratio)
        max_area = ch * cw * max_area_ratio
        instances: list[DetectedInstance] = []
        uncertain: list[UncertainRegion] = []

        for idx in range(len(boxes)):
            conf = float(scores[idx])
            if conf < score_thresh:
                continue

            x1, y1, x2, y2 = [float(v) * inv_scale for v in boxes[idx]]
            bx = max(0, int(round(x1)))
            by = max(0, int(round(y1)))
            bw = max(1, min(cw - bx, int(round(x2 - x1))))
            bh = max(1, min(ch - by, int(round(y2 - y1))))

            poly: list[list[int]] = []
            area = float(bw * bh)
            mask_quality = conf

            if masks is not None and idx < len(masks):
                raw_mask = masks[idx]
                if raw_mask.ndim == 3:
                    raw_mask = raw_mask[0]
                if raw_mask.shape[0] != ch or raw_mask.shape[1] != cw:
                    full_prob = cv2.resize(raw_mask.astype(np.float32), (cw, ch), interpolation=cv2.INTER_LINEAR)
                else:
                    full_prob = raw_mask.astype(np.float32)

                bin_mask = (full_prob >= mask_thresh).astype(np.uint8) * 255
                area = float(cv2.countNonZero(bin_mask))
                if area < min_area or area > max_area:
                    continue

                fg_probs = full_prob[bin_mask > 0]
                mean_prob = float(np.mean(fg_probs)) if fg_probs.size else conf
                contours, _ = cv2.findContours(bin_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                if contours:
                    cnt = max(contours, key=cv2.contourArea)
                    bx, by, bw, bh = cv2.boundingRect(cnt)
                    hull_area = max(1.0, float(cv2.contourArea(cv2.convexHull(cnt))))
                    solidity = min(1.0, area / hull_area)
                    mask_quality = round(min(1.0, 0.6 * mean_prob + 0.4 * solidity), 3)
                    eps = 0.035 * cv2.arcLength(cnt, True)
                    approx = cv2.approxPolyDP(cnt, eps, True)
                    poly = [[int(pt[0][0]), int(pt[0][1])] for pt in approx]
            elif area < min_area or area > max_area:
                continue

            is_uncertain = conf < 0.65 or mask_quality < 0.55
            inst = DetectedInstance(
                id=len(instances) + 1,
                bbox=[bx, by, bw, bh],
                centroid=[round(bx + bw / 2.0, 1), round(by + bh / 2.0, 1)],
                area=area,
                confidence=round(conf, 3),
                mask_quality=round(mask_quality, 3),
                contour=poly,
                uncertain=is_uncertain,
                source="ai",
            )
            instances.append(inst)
            if is_uncertain:
                uncertain.append(
                    UncertainRegion(
                        bbox=inst.bbox,
                        reason=f"Low AI confidence ({conf:.2f}) or mask quality ({mask_quality:.2f})",
                        estimated_extra=0,
                    )
                )

        instances = _suppress_duplicate_boxes(instances, iou_threshold=flt(cfg.get("nms_iou") or 0.55))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        version = str(manifest.get("version") or "1.0.0")

        res = CounterResult(
            count=len(instances),
            instances=instances,
            uncertain_regions=uncertain,
            inference_ms=elapsed_ms,
            model_name=str(manifest.get("display_name") or self.display_name),
            model_version=version,
            backend="CPU (ONNX Runtime)",
            image_width=cw,
            image_height=ch,
            fallback_used=False,
        )
        return _offset_result(res, ox, oy, orig_w, orig_h)


def get_counter_model(model_id: str | None = None) -> BaseCounterModel:
    if model_id in ("onnx_instance_seg", "onnx_generic"):
        return ONNXInstanceSegCounter()
    if model_id == "opencv_watershed":
        return OpenCVWatershedCounter()
    ai = ONNXInstanceSegCounter()
    return ai if ai.is_ready() else OpenCVWatershedCounter()


def _decode_base64_image(image_data: str) -> np.ndarray:
    if not image_data or not isinstance(image_data, str):
        frappe.throw(_("No image frame provided."))
    if len(image_data) > MAX_BASE64_BYTES:
        frappe.throw(_("Image payload exceeds maximum allowed size (10 MB)."))
    payload = image_data.split(",", 1)[1] if "," in image_data else image_data
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception:
        frappe.throw(_("Invalid base64 image payload."))
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        frappe.throw(_("Could not decode image frame."))
    h, w = img.shape[:2]
    if max(h, w) > MAX_IMAGE_DIM:
        scale = MAX_IMAGE_DIM / float(max(h, w))
        img = cv2.resize(
            img,
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    return img


@frappe.whitelist()
def get_model_info() -> dict[str, Any]:
    """Return available counter models, readiness, and licensing metadata."""
    frappe.has_permission("Item", "read", throw=True)
    ai_model = ONNXInstanceSegCounter()
    ws_model = OpenCVWatershedCounter()
    models = [
        {
            "id": "onnx_instance_seg",
            "name": ai_model.display_name,
            "license": ai_model.license_name,
            "ready": ai_model.is_ready(),
        },
        {
            "id": "opencv_watershed",
            "name": ws_model.display_name,
            "license": ws_model.license_name,
            "ready": ws_model.is_ready(),
        },
    ]
    default_id = "onnx_instance_seg" if ai_model.is_ready() else "opencv_watershed"
    return {"models": models, "default_model": default_id}


@frappe.whitelist()
def count_frame(
    image_data: str,
    model_id: str | None = None,
    config: str | dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run generic class-agnostic object counting on a single captured frame (no image retention)."""
    frappe.has_permission("Item", "read", throw=True)
    parsed_cfg = frappe.parse_json(config) if isinstance(config, str) else (config or {})
    if not isinstance(parsed_cfg, dict):
        frappe.throw(_("Invalid counter configuration."))
    img = _decode_base64_image(image_data)
    model = get_counter_model(model_id)
    result = model.count(img, config=parsed_cfg)
    return result.to_dict()


@frappe.whitelist()
def save_training_sample(
    image_data: str,
    session_name: str = "default",
    notes: str = "",
) -> dict[str, Any]:
    """Explicitly save a captured frame into the private training dataset (restricted to managers)."""
    roles = set(frappe.get_roles(frappe.session.user))
    if frappe.session.user != "Administrator" and not roles.intersection(
        {"System Manager", "Clothing Warehouse Manager", "Clothing Business Administrator"}
    ):
        frappe.throw(_("Insufficient permissions to save training dataset samples."), frappe.PermissionError)

    img = _decode_base64_image(image_data)
    safe_session = "".join(ch for ch in (session_name or "default") if ch.isalnum() or ch in ("-", "_")) or "default"
    ds_dir = frappe.get_site_path("private", "visual_counter", "dataset", "raw", safe_session)
    os.makedirs(ds_dir, exist_ok=True)
    fname = f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.png"
    out_path = os.path.join(ds_dir, fname)
    cv2.imwrite(out_path, img)
    if notes:
        with open(os.path.join(ds_dir, f"{fname}.txt"), "w", encoding="utf-8") as fh:
            fh.write(str(notes)[:500])
    return {"saved": True, "session": safe_session, "filename": fname}


@frappe.whitelist()
def clear_training_dataset(session_name: str | None = None) -> dict[str, Any]:
    """Remove saved raw training dataset samples (a specific session or all sessions)."""
    import shutil

    roles = set(frappe.get_roles(frappe.session.user))
    if frappe.session.user != "Administrator" and not roles.intersection(
        {"System Manager", "Clothing Warehouse Manager", "Clothing Business Administrator"}
    ):
        frappe.throw(_("Insufficient permissions to clear training dataset."), frappe.PermissionError)

    raw_root = frappe.get_site_path("private", "visual_counter", "dataset", "raw")
    if not os.path.isdir(raw_root):
        return {"cleared": True, "removed_sessions": 0}

    if session_name:
        safe_session = "".join(ch for ch in session_name if ch.isalnum() or ch in ("-", "_"))
        target = os.path.join(raw_root, safe_session)
        if safe_session and os.path.isdir(target):
            shutil.rmtree(target)
            return {"cleared": True, "removed_sessions": 1, "session": safe_session}
        return {"cleared": True, "removed_sessions": 0, "session": safe_session}

    count = 0
    for entry in os.listdir(raw_root):
        p = os.path.join(raw_root, entry)
        if os.path.isdir(p):
            shutil.rmtree(p)
            count += 1
    return {"cleared": True, "removed_sessions": count}
