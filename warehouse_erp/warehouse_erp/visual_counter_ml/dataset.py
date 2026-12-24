"""COCO-format single-class instance-segmentation dataset tools with session-level anti-leakage splits."""

from __future__ import annotations

import json
import os
import random
from collections import defaultdict
from typing import Any


GENERIC_CATEGORIES = [{"id": 1, "name": "object", "supercategory": "physical_object"}]


def validate_coco_dataset(coco_json_path: str, images_dir: str | None = None) -> dict[str, Any]:
    """Validate COCO instance-segmentation annotations and normalize to 1 generic class."""
    with open(coco_json_path, encoding="utf-8") as fh:
        data = json.load(fh)

    images = data.get("images") or []
    annotations = data.get("annotations") or []
    img_ids = {img["id"] for img in images}

    missing_files = []
    if images_dir:
        for img in images:
            if not os.path.isfile(os.path.join(images_dir, img["file_name"])):
                missing_files.append(img["file_name"])

    orphans = [a["id"] for a in annotations if a.get("image_id") not in img_ids]
    missing_seg = [a["id"] for a in annotations if not a.get("segmentation") and not a.get("bbox")]

    counts_by_image: dict[int, int] = defaultdict(int)
    for ann in annotations:
        counts_by_image[ann["image_id"]] += 1

    return {
        "valid": not missing_files and not orphans and not missing_seg,
        "num_images": len(images),
        "num_annotations": len(annotations),
        "missing_files": missing_files,
        "orphan_annotations": orphans,
        "missing_geometry": missing_seg,
        "counts_by_image": dict(counts_by_image),
    }


def split_coco_by_session(
    coco_json_path: str,
    out_train_path: str,
    out_val_path: str,
    val_ratio: float = 0.2,
    seed: int = 42,
) -> dict[str, Any]:
    """Split COCO dataset by capture session (folder or image.session) to prevent data leakage."""
    with open(coco_json_path, encoding="utf-8") as fh:
        data = json.load(fh)

    images = data.get("images") or []
    annotations = data.get("annotations") or []

    sessions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for img in images:
        sess = img.get("session") or os.path.dirname(img.get("file_name", "")) or f"img_{img['id']}"
        sessions[str(sess)].append(img)

    sess_keys = sorted(sessions.keys())
    rng = random.Random(seed)
    rng.shuffle(sess_keys)

    val_target = max(1, int(round(len(sess_keys) * val_ratio))) if len(sess_keys) > 1 else 0
    val_sessions = set(sess_keys[:val_target])

    train_imgs, val_imgs = [], []
    for sk in sess_keys:
        if sk in val_sessions:
            val_imgs.extend(sessions[sk])
        else:
            train_imgs.extend(sessions[sk])

    train_ids = {i["id"] for i in train_imgs}
    val_ids = {i["id"] for i in val_imgs}

    def _remap(anns: list[dict[str, Any]], valid_ids: set[int]) -> list[dict[str, Any]]:
        out = []
        for ann in anns:
            if ann["image_id"] in valid_ids:
                copy_ann = dict(ann)
                copy_ann["category_id"] = 1  # Collapse all classes into generic 'object'
                out.append(copy_ann)
        return out

    train_doc = {
        "info": data.get("info", {"description": "Warehouse Visual Counter Generic Dataset (Train)"}),
        "categories": GENERIC_CATEGORIES,
        "images": train_imgs,
        "annotations": _remap(annotations, train_ids),
    }
    val_doc = {
        "info": data.get("info", {"description": "Warehouse Visual Counter Generic Dataset (Val)"}),
        "categories": GENERIC_CATEGORIES,
        "images": val_imgs,
        "annotations": _remap(annotations, val_ids),
    }

    os.makedirs(os.path.dirname(os.path.abspath(out_train_path)), exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(out_val_path)), exist_ok=True)
    with open(out_train_path, "w", encoding="utf-8") as fh:
        json.dump(train_doc, fh, indent=2)
    with open(out_val_path, "w", encoding="utf-8") as fh:
        json.dump(val_doc, fh, indent=2)

    return {
        "train_images": len(train_imgs),
        "val_images": len(val_imgs),
        "train_sessions": len(sess_keys) - len(val_sessions),
        "val_sessions": len(val_sessions),
    }
