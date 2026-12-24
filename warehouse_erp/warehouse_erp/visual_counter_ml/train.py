"""Class-agnostic TorchVision Mask R-CNN training pipeline (BSD-3-Clause).

Run on a training workstation with PyTorch + TorchVision + pycocotools installed:
    python -m warehouse_erp.visual_counter_ml.train \
        --train-json dataset/train.json --val-json dataset/val.json \
        --images-dir dataset/images --output-dir checkpoints/v1 --epochs 25
"""

from __future__ import annotations

import argparse
import json
import os
import random
from typing import Any

import cv2
import numpy as np


def _require_training_deps():
    try:
        import torch
        import torchvision
        from torchvision.models.detection import (
            maskrcnn_mobilenet_v3_large_fpn,
            maskrcnn_resnet50_fpn_v2,
        )
        from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
        from torchvision.models.detection.mask_rcnn import MaskRCNNPredictor
        return (
            torch,
            torchvision,
            maskrcnn_resnet50_fpn_v2,
            maskrcnn_mobilenet_v3_large_fpn,
            FastRCNNPredictor,
            MaskRCNNPredictor,
        )
    except ImportError as exc:
        raise RuntimeError(
            "Training requires torch, torchvision, and pycocotools on the training machine. "
            f"Missing dependency: {exc}"
        ) from exc


def build_class_agnostic_maskrcnn(backbone: str = "resnet50_fpn_v2", pretrained_backbone: bool = True):
    """Build 2-class (background + generic 'object') Mask R-CNN."""
    (
        _torch,
        _tv,
        resnet50_fn,
        mobilenet_fn,
        FastRCNNPredictor,
        MaskRCNNPredictor,
    ) = _require_training_deps()

    if backbone == "mobilenet_v3_large_fpn":
        model = mobilenet_fn(weights="DEFAULT" if pretrained_backbone else None, box_detections_per_img=600)
    else:
        model = resnet50_fn(weights="DEFAULT" if pretrained_backbone else None, box_detections_per_img=600)

    in_features = model.roi_heads.box_predictor.cls_score.in_features
    model.roi_heads.box_predictor = FastRCNNPredictor(in_features, 2)

    in_features_mask = model.roi_heads.mask_predictor.conv5_mask.in_channels
    model.roi_heads.mask_predictor = MaskRCNNPredictor(in_features_mask, 256, 2)
    return model


class CocoGenericObjectDataset:
    """Loads COCO polygon/RLE instance masks as a single generic class (id=1)."""

    def __init__(self, coco_json: str, images_dir: str, augment: bool = False):
        self.images_dir = images_dir
        self.augment = augment
        with open(coco_json, encoding="utf-8") as fh:
            doc = json.load(fh)
        self.images = doc["images"]
        self.anns_by_img: dict[int, list[dict[str, Any]]] = {}
        for ann in doc["annotations"]:
            self.anns_by_img.setdefault(ann["image_id"], []).append(ann)

    def __len__(self) -> int:
        return len(self.images)

    def __getitem__(self, idx: int):
        import torch

        meta = self.images[idx]
        path = os.path.join(self.images_dir, meta["file_name"])
        bgr = cv2.imread(path)
        if bgr is None:
            raise FileNotFoundError(path)
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        h, w = rgb.shape[:2]

        anns = self.anns_by_img.get(meta["id"], [])
        boxes, masks, labels, areas = [], [], [], []
        for ann in anns:
            x, y, bw, bh = ann["bbox"]
            if bw <= 1 or bh <= 1:
                continue
            mask = np.zeros((h, w), dtype=np.uint8)
            segs = ann.get("segmentation") or []
            if isinstance(segs, list):
                for poly in segs:
                    pts = np.array(poly, dtype=np.int32).reshape(-1, 2)
                    cv2.fillPoly(mask, [pts], 1)
            if mask.sum() == 0:
                cv2.rectangle(mask, (int(x), int(y)), (int(x + bw), int(y + bh)), 1, -1)
            boxes.append([x, y, x + bw, y + bh])
            masks.append(mask)
            labels.append(1)
            areas.append(float(ann.get("area") or (bw * bh)))

        # Warehouse-realistic augmentations (no unrealistic geometric distortion)
        if self.augment:
            if random.random() < 0.5:
                rgb = np.fliplr(rgb).copy()
                masks = [np.fliplr(m).copy() for m in masks]
                boxes = [[w - bx2, by1, w - bx1, by2] for bx1, by1, bx2, by2 in boxes]
            if random.random() < 0.5:
                alpha = random.uniform(0.85, 1.15)
                beta = random.uniform(-14, 14)
                rgb = np.clip(rgb.astype(np.float32) * alpha + beta, 0, 255).astype(np.uint8)

        img_t = torch.from_numpy(np.transpose(rgb, (2, 0, 1))).float() / 255.0
        target = {
            "boxes": torch.as_tensor(boxes, dtype=torch.float32) if boxes else torch.zeros((0, 4), dtype=torch.float32),
            "labels": torch.as_tensor(labels, dtype=torch.int64),
            "masks": torch.as_tensor(np.stack(masks) if masks else np.zeros((0, h, w)), dtype=torch.uint8),
            "image_id": torch.tensor([meta["id"]]),
            "area": torch.as_tensor(areas, dtype=torch.float32),
            "iscrowd": torch.zeros((len(boxes),), dtype=torch.int64),
        }
        return img_t, target


def train_model(
    train_json: str,
    val_json: str,
    images_dir: str,
    output_dir: str,
    backbone: str = "resnet50_fpn_v2",
    epochs: int = 25,
    batch_size: int = 2,
    lr: float = 0.0025,
) -> str:
    torch, *_ = _require_training_deps()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    train_ds = CocoGenericObjectDataset(train_json, images_dir, augment=True)
    val_ds = CocoGenericObjectDataset(val_json, images_dir, augment=False)

    collate = lambda batch: tuple(zip(*batch))
    train_loader = torch.utils.data.DataLoader(train_ds, batch_size=batch_size, shuffle=True, collate_fn=collate)
    val_loader = torch.utils.data.DataLoader(val_ds, batch_size=1, shuffle=False, collate_fn=collate)

    model = build_class_agnostic_maskrcnn(backbone=backbone, pretrained_backbone=True).to(device)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.SGD(params, lr=lr, momentum=0.9, weight_decay=0.0005)
    lr_scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))

    os.makedirs(output_dir, exist_ok=True)
    best_mae = float("inf")
    best_ckpt = os.path.join(output_dir, "best_maskrcnn.pt")

    for epoch in range(1, epochs + 1):
        model.train()
        total_loss = 0.0
        for imgs, targets in train_loader:
            imgs = [i.to(device) for i in imgs]
            targets = [{k: v.to(device) for k, v in t.items()} for t in targets]
            loss_dict = model(imgs, targets)
            losses = sum(loss_dict.values())
            optimizer.zero_grad()
            losses.backward()
            optimizer.step()
            total_loss += float(losses.item())
        lr_scheduler.step()

        model.eval()
        abs_errs = []
        with torch.no_grad():
            for imgs, targets in val_loader:
                preds = model([i.to(device) for i in imgs])
                pred_cnt = int((preds[0]["scores"] >= 0.45).sum().item())
                gt_cnt = int(len(targets[0]["boxes"]))
                abs_errs.append(abs(pred_cnt - gt_cnt))
        val_mae = sum(abs_errs) / max(1, len(abs_errs))
        print(f"Epoch {epoch}/{epochs} loss={total_loss / max(1, len(train_loader)):.4f} val_MAE={val_mae:.2f}")

        if val_mae <= best_mae:
            best_mae = val_mae
            torch.save(
                {
                    "epoch": epoch,
                    "backbone": backbone,
                    "val_mae": val_mae,
                    "state_dict": model.state_dict(),
                },
                best_ckpt,
            )
    return best_ckpt


def main():
    parser = argparse.ArgumentParser(description="Train class-agnostic Mask R-CNN for Visual Counter")
    parser.add_argument("--train-json", required=True)
    parser.add_argument("--val-json", required=True)
    parser.add_argument("--images-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--backbone", default="resnet50_fpn_v2", choices=["resnet50_fpn_v2", "mobilenet_v3_large_fpn"])
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--lr", type=float, default=0.0025)
    args = parser.parse_args()
    ckpt = train_model(
        args.train_json,
        args.val_json,
        args.images_dir,
        args.output_dir,
        backbone=args.backbone,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
    )
    print(f"Saved best checkpoint to {ckpt}")


if __name__ == "__main__":
    main()
