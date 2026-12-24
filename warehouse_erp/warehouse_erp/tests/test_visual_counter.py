"""Tests and evaluation harness for warehouse_erp.visual_counter and visual_counter_ml."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import frappe
import numpy as np

from warehouse_erp.visual_counter import (
    DetectedInstance,
    ONNXInstanceSegCounter,
    OpenCVWatershedCounter,
    _suppress_duplicate_boxes,
    count_frame,
    get_counter_model,
    get_model_info,
)
from warehouse_erp.visual_counter_ml.dataset import split_coco_by_session, validate_coco_dataset
from warehouse_erp.visual_counter_ml.evaluate import evaluate_model_on_coco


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
    def test_model_registry_and_explicit_fallback(self):
        info = get_model_info()
        self.assertIn(info["default_model"], ("onnx_instance_seg", "opencv_watershed"))
        self.assertTrue(any(m["id"] == "opencv_watershed" and m["ready"] for m in info["models"]))

        onnx_m = get_counter_model("onnx_instance_seg")
        self.assertIsInstance(onnx_m, ONNXInstanceSegCounter)
        if not onnx_m.is_ready():
            img = _make_synthetic_scene(10)
            res = onnx_m.count(img)
            self.assertEqual(res.count, 10)
            self.assertTrue(res.fallback_used)
            self.assertTrue(any("fell back" in w for w in res.warnings))

    def test_onnx_instance_segmentation_postprocessing(self):
        img = np.full((320, 320, 3), 230, dtype=np.uint8)
        m1 = np.zeros((1, 320, 320), dtype=np.float32)
        m1[0, 30:90, 30:90] = 0.92
        m2 = np.zeros((1, 320, 320), dtype=np.float32)
        m2[0, 160:220, 160:220] = 0.78
        # Duplicate of m1 with lower score (should be suppressed by IoU NMS)
        m3 = np.zeros((1, 320, 320), dtype=np.float32)
        m3[0, 32:92, 32:92] = 0.85

        fake_session = SimpleNamespace(
            get_inputs=lambda: [SimpleNamespace(name="image")],
            get_outputs=lambda: [
                SimpleNamespace(name="boxes"),
                SimpleNamespace(name="labels"),
                SimpleNamespace(name="scores"),
                SimpleNamespace(name="masks"),
            ],
            run=lambda _outs, _feed: [
                np.array([[30, 30, 90, 90], [160, 160, 220, 220], [32, 32, 92, 92]], dtype=np.float32),
                np.array([1, 1, 1], dtype=np.int64),
                np.array([0.94, 0.52, 0.70], dtype=np.float32),
                np.stack([m1, m2, m3], axis=0),
            ],
        )

        model = ONNXInstanceSegCounter(model_path="/tmp/fake_model.onnx")
        with (
            patch.object(model, "is_ready", return_value=True),
            patch.object(model, "_get_session_and_manifest", return_value=(fake_session, {"version": "1.2.3", "input_size": 320})),
        ):
            res = model.count(img)

        self.assertEqual(res.count, 2)
        self.assertFalse(res.fallback_used)
        self.assertEqual(res.model_version, "1.2.3")
        self.assertEqual(res.instances[0].source, "ai")
        self.assertTrue(len(res.instances[0].contour) >= 4)
        self.assertEqual(len(res.uncertain_regions), 1)  # score 0.52 < 0.65 flagged uncertain

    def test_roi_crop_offsets_coordinates(self):
        img = np.full((400, 400, 3), 240, dtype=np.uint8)
        cv2.circle(img, (200, 200), 30, (25, 25, 25), -1)
        res = OpenCVWatershedCounter().count(img, config={"roi": [0.25, 0.25, 0.5, 0.5]})
        self.assertEqual(res.count, 1)
        cx, cy = res.instances[0].centroid
        self.assertAlmostEqual(cx, 200.0, delta=4.0)
        self.assertAlmostEqual(cy, 200.0, delta=4.0)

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
        cv2.circle(img, (150, 150), 40, (30, 30, 30), -1)
        cv2.circle(img, (224, 150), 40, (30, 30, 30), -1)
        res = OpenCVWatershedCounter().count(img)
        self.assertEqual(res.count, 2)

    def test_dataset_split_and_evaluator(self):
        with tempfile.TemporaryDirectory() as tmp:
            img_dir = os.path.join(tmp, "images")
            os.makedirs(img_dir, exist_ok=True)
            img1 = _make_synthetic_scene(10)
            img2 = _make_synthetic_scene(15, dark_bg=True)
            cv2.imwrite(os.path.join(img_dir, "s1.png"), img1)
            cv2.imwrite(os.path.join(img_dir, "s2.png"), img2)

            coco = {
                "categories": [{"id": 99, "name": "button"}],
                "images": [
                    {"id": 1, "file_name": "s1.png", "width": 800, "height": 600, "session": "sess_a", "difficulty_category": "separated"},
                    {"id": 2, "file_name": "s2.png", "width": 800, "height": 600, "session": "sess_b", "difficulty_category": "low_contrast"},
                ],
                "annotations": [
                    {"id": i + 1, "image_id": 1, "category_id": 99, "bbox": [10, 10, 20, 20], "segmentation": [[10, 10, 30, 10, 30, 30, 10, 30]]}
                    for i in range(10)
                ] + [
                    {"id": 100 + i, "image_id": 2, "category_id": 99, "bbox": [10, 10, 20, 20], "segmentation": [[10, 10, 30, 10, 30, 30, 10, 30]]}
                    for i in range(15)
                ],
            }
            coco_path = os.path.join(tmp, "coco.json")
            with open(coco_path, "w", encoding="utf-8") as fh:
                json.dump(coco, fh)

            val_info = validate_coco_dataset(coco_path, img_dir)
            self.assertTrue(val_info["valid"])

            train_p = os.path.join(tmp, "train.json")
            val_p = os.path.join(tmp, "val.json")
            split_info = split_coco_by_session(coco_path, train_p, val_p, val_ratio=0.5)
            self.assertEqual(split_info["train_sessions"], 1)
            self.assertEqual(split_info["val_sessions"], 1)

            eval_res = evaluate_model_on_coco(OpenCVWatershedCounter(), coco_path, img_dir)
            self.assertEqual(eval_res["overall"]["mae"], 0.0)

    def test_count_frame_api_and_synthetic_benchmark(self):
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
            f"\n[VisualCounter Synthetic Benchmark] quantities={quantities} "
            f"MAE={mae:.2f} MeanPctErr={mean_pct:.2f}% AvgLatency={avg_ms:.2f}ms"
        )
