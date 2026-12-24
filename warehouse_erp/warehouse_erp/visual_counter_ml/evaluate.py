"""Real-world & category-level evaluation harness comparing OpenCV vs AI Instance Segmentation."""

from __future__ import annotations

import json
import os
import tracemalloc
from typing import Any

import cv2
import numpy as np

from warehouse_erp.visual_counter import BaseCounterModel, ONNXInstanceSegCounter, OpenCVWatershedCounter


def _bbox_iou(a: list[int], b: list[int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax1 + aw, bx1 + bw), min(ay1 + ah, by1 + bh)
    if ix2 <= ix1 or iy2 <= iy1:
        return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    union = max(1, aw * ah + bw * bh - inter)
    return inter / union


def evaluate_model_on_coco(
    model: BaseCounterModel,
    coco_json: str,
    images_dir: str,
    iou_threshold: float = 0.5,
) -> dict[str, Any]:
    """Compute MAE, MAPE, Exact Accuracy, Under/Over-count, Precision, Recall, Mask IoU, Latency & Memory."""
    with open(coco_json, encoding="utf-8") as fh:
        doc = json.load(fh)

    anns_by_img: dict[int, list[dict[str, Any]]] = {}
    for ann in doc.get("annotations", []):
        anns_by_img.setdefault(ann["image_id"], []).append(ann)

    by_category: dict[str, list[dict[str, float]]] = {}

    for meta in doc.get("images", []):
        path = os.path.join(images_dir, meta["file_name"])
        img = cv2.imread(path)
        if img is None:
            continue

        gt_anns = anns_by_img.get(meta["id"], [])
        gt_boxes = [[int(v) for v in a["bbox"]] for a in gt_anns]
        gt_count = len(gt_boxes)

        tracemalloc.start()
        res = model.count(img)
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        pred_boxes = [inst.bbox for inst in res.instances]
        pred_count = res.count

        matched_gt = set()
        tp = 0
        ious = []
        for pb in pred_boxes:
            best_iou, best_j = 0.0, -1
            for j, gb in enumerate(gt_boxes):
                if j in matched_gt:
                    continue
                iou = _bbox_iou(pb, gb)
                if iou > best_iou:
                    best_iou, best_j = iou, j
            if best_iou >= iou_threshold and best_j >= 0:
                matched_gt.add(best_j)
                tp += 1
                ious.append(best_iou)

        prec = tp / max(1, len(pred_boxes))
        rec = tp / max(1, gt_count)
        abs_err = abs(pred_count - gt_count)
        pct_err = (abs_err / gt_count * 100.0) if gt_count > 0 else 0.0

        cat = str(meta.get("difficulty_category") or "all")
        by_category.setdefault(cat, []).append(
            {
                "abs_err": float(abs_err),
                "pct_err": float(pct_err),
                "exact": 1.0 if pred_count == gt_count else 0.0,
                "under": 1.0 if pred_count < gt_count else 0.0,
                "over": 1.0 if pred_count > gt_count else 0.0,
                "precision": prec,
                "recall": rec,
                "iou": float(np.mean(ious)) if ious else 0.0,
                "latency_ms": float(res.inference_ms),
                "peak_mb": peak_bytes / (1024.0 * 1024.0),
            }
        )

    def _agg(rows: list[dict[str, float]]) -> dict[str, float]:
        if not rows:
            return {}
        n = float(len(rows))
        return {
            "samples": int(n),
            "mae": round(sum(r["abs_err"] for r in rows) / n, 3),
            "mape_pct": round(sum(r["pct_err"] for r in rows) / n, 2),
            "exact_accuracy_pct": round(sum(r["exact"] for r in rows) / n * 100.0, 2),
            "under_count_rate_pct": round(sum(r["under"] for r in rows) / n * 100.0, 2),
            "over_count_rate_pct": round(sum(r["over"] for r in rows) / n * 100.0, 2),
            "precision": round(sum(r["precision"] for r in rows) / n, 3),
            "recall": round(sum(r["recall"] for r in rows) / n, 3),
            "mean_iou": round(sum(r["iou"] for r in rows) / n, 3),
            "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 2),
            "avg_peak_mem_mb": round(sum(r["peak_mb"] for r in rows) / n, 2),
        }

    all_rows = [r for grp in by_category.values() for r in grp]
    return {
        "model": model.display_name,
        "overall": _agg(all_rows),
        "by_category": {k: _agg(v) for k, v in by_category.items()},
    }


def compare_models(coco_json: str, images_dir: str, onnx_model_path: str | None = None) -> dict[str, Any]:
    return {
        "opencv_fallback": evaluate_model_on_coco(OpenCVWatershedCounter(), coco_json, images_dir),
        "ai_instance_seg": evaluate_model_on_coco(ONNXInstanceSegCounter(onnx_model_path), coco_json, images_dir),
    }
