"""Tests and synthetic accuracy evaluation for warehouse_erp.visual_counter."""

from __future__ import annotations

import base64
import unittest

import cv2
import frappe
import numpy as np

from warehouse_erp.visual_counter import (
    DetectedInstance,
    ONNXCounterModel,
    OpenCVWatershedCounter,
    _suppress_duplicate_boxes,
    count_frame,
    get_counter_model,
    get_model_info,
)


def _make_synthetic_scene(
    target_count: int,
    width: int = 800,
    height: int = 600,
    touching_ratio: float = 0.0,
    dark_bg: bool = False,
    seed: int = 42,
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    bg_val = 28 if dark_bg else 235
    img = np.full((height, width, 3), bg_val, dtype=np.uint8)

    cols = int(np.ceil(np.sqrt(target_count * (width / height))))
    rows = int(np.ceil(target_count / max(1, cols)))
    cell_w = width / max(1, cols + 1)
    cell_h = height / max(1, rows + 1)
    radius = max(5, int(min(cell_w, cell_h) * (0.48 if touching_ratio > 0 else 0.32)))

    placed = 0
    for r in range(rows):
        for c in range(cols):
            if placed >= target_count:
                break
            cx = int((c + 1) * cell_w + (rng.integers(-2, 3) if touching_ratio == 0 else 0))
            cy = int((r + 1) * cell_h + (rng.integers(-2, 3) if touching_ratio == 0 else 0))
            if dark_bg:
                color = (int(rng.integers(150, 250)), int(rng.integers(150, 250)), int(rng.integers(150, 250)))
            else:
                color = (int(rng.integers(15, 95)), int(rng.integers(15, 95)), int(rng.integers(15, 95)))
            cv2.circle(img, (cx, cy), radius, color, -1)
            placed += 1
    return img


def _encode_png_data_url(img: np.ndarray) -> str:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


class TestVisualCounter(unittest.TestCase):
    def test_model_registry_and_fallback(self):
        info = get_model_info()
        self.assertEqual(info["default_model"], "opencv_watershed")
        self.assertTrue(any(m["id"] == "opencv_watershed" and m["ready"] for m in info["models"]))

        ws = get_counter_model("opencv_watershed")
        self.assertIsInstance(ws, OpenCVWatershedCounter)
        self.assertTrue(ws.is_ready())

        onnx_m = get_counter_model("onnx_generic")
        self.assertIsInstance(onnx_m, ONNXCounterModel)
        img = _make_synthetic_scene(10)
        res = onnx_m.count(img)
        self.assertEqual(res.count, 10)
        self.assertTrue(any("fell back" in w for w in res.warnings))

    def test_inference_error_handling(self):
        with self.assertRaises(frappe.ValidationError):
            count_frame("")
        with self.assertRaises(frappe.ValidationError):
            count_frame("not-valid-base64!!!")
        bad_b64 = base64.b64encode(b"not an image").decode("ascii")
        with self.assertRaises(frappe.ValidationError):
            count_frame(bad_b64)

    def test_duplicate_suppression(self):
        d1 = DetectedInstance(id=1, bbox=[10, 10, 40, 40], centroid=[30.0, 30.0], area=1600.0, confidence=0.95)
        d2 = DetectedInstance(id=2, bbox=[12, 12, 40, 40], centroid=[32.0, 32.0], area=1600.0, confidence=0.80)
        d3 = DetectedInstance(id=3, bbox=[100, 100, 40, 40], centroid=[120.0, 120.0], area=1600.0, confidence=0.90)
        kept = _suppress_duplicate_boxes([d1, d2, d3], iou_threshold=0.5)
        self.assertEqual(len(kept), 2)
        self.assertEqual([k.id for k in kept], [1, 2])

    def test_touching_objects_separation(self):
        img = np.full((300, 400, 3), 240, dtype=np.uint8)
        # Two touching dark circles
        cv2.circle(img, (150, 150), 40, (30, 30, 30), -1)
        cv2.circle(img, (224, 150), 40, (30, 30, 30), -1)
        res = OpenCVWatershedCounter().count(img)
        self.assertEqual(res.count, 2)

    def test_count_frame_api_and_benchmark(self):
        quantities = [10, 25, 50, 100, 200, 500]
        abs_errors = []
        pct_errors = []
        latencies = []

        for qty in quantities:
            img = _make_synthetic_scene(qty, dark_bg=(qty % 20 == 0))
            data_url = _encode_png_data_url(img)
            res = count_frame(data_url, model_id="opencv_watershed")
            err = abs(res["count"] - qty)
            pct = (err / qty) * 100.0
            abs_errors.append(err)
            pct_errors.append(pct)
            latencies.append(res["inference_ms"])
            self.assertLessEqual(pct, 10.0, f"Error too high for {qty}: got {res['count']}")

        mae = sum(abs_errors) / len(abs_errors)
        mean_pct = sum(pct_errors) / len(pct_errors)
        avg_ms = sum(latencies) / len(latencies)
        print(
            f"\n[VisualCounter Benchmark] quantities={quantities} "
            f"MAE={mae:.2f} MeanPctErr={mean_pct:.2f}% AvgLatency={avg_ms:.2f}ms"
        )
