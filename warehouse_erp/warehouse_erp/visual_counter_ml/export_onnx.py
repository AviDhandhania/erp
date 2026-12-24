"""Export trained class-agnostic Mask R-CNN checkpoint to ONNX + model_manifest.json."""

from __future__ import annotations

import argparse
import json
import os
import time

from warehouse_erp.visual_counter_ml.train import build_class_agnostic_maskrcnn


def export_checkpoint_to_onnx(
    checkpoint_path: str,
    output_dir: str,
    version: str = "1.0.0",
    input_size: int = 640,
    score_threshold: float = 0.45,
    mask_threshold: float = 0.50,
) -> tuple[str, str]:
    import torch

    ckpt = torch.load(checkpoint_path, map_location="cpu")
    backbone = ckpt.get("backbone", "resnet50_fpn_v2")
    model = build_class_agnostic_maskrcnn(backbone=backbone, pretrained_backbone=False)
    model.load_state_dict(ckpt["state_dict"])
    model.eval()

    os.makedirs(output_dir, exist_ok=True)
    onnx_path = os.path.join(output_dir, "model.onnx")
    dummy = torch.rand(1, 3, input_size, input_size)

    class _ExportWrapper(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, x):
            out = self.inner([x[0]])[0]
            return out["boxes"], out["labels"], out["scores"], out["masks"]

    torch.onnx.export(
        _ExportWrapper(model),
        dummy,
        onnx_path,
        opset_version=17,
        input_names=["image"],
        output_names=["boxes", "labels", "scores", "masks"],
        dynamic_axes={
            "image": {2: "height", 3: "width"},
            "boxes": {0: "num_dets"},
            "labels": {0: "num_dets"},
            "scores": {0: "num_dets"},
            "masks": {0: "num_dets", 2: "height", 3: "width"},
        },
    )

    manifest_path = os.path.join(output_dir, "model_manifest.json")
    manifest = {
        "display_name": f"AI Instance Segmentation ({backbone})",
        "architecture": f"Mask R-CNN ({backbone})",
        "version": version,
        "license": "BSD-3-Clause (TorchVision) + MIT (ONNX Runtime)",
        "input_size": input_size,
        "score_threshold": score_threshold,
        "mask_threshold": mask_threshold,
        "val_mae": ckpt.get("val_mae"),
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    with open(manifest_path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return onnx_path, manifest_path


def main():
    parser = argparse.ArgumentParser(description="Export Mask R-CNN checkpoint to ONNX")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--version", default="1.0.0")
    parser.add_argument("--input-size", type=int, default=640)
    args = parser.parse_args()
    onnx_path, manifest_path = export_checkpoint_to_onnx(
        args.checkpoint, args.output_dir, version=args.version, input_size=args.input_size
    )
    print(f"Exported ONNX: {onnx_path}\nManifest: {manifest_path}")


if __name__ == "__main__":
    main()
