# Visual Counter — AI Instance Segmentation Architecture, Training & Deployment Guide

## 1. Architecture Selection & Justification
- **Primary AI Model:** **TorchVision Mask R-CNN (`maskrcnn_resnet50_fpn_v2` or `maskrcnn_mobilenet_v3_large_fpn`)**, trained as a **class-agnostic (2-class: `background` + `object`)** instance segmenter.
  - Produces per-object segmentation masks, bounding boxes, and confidence scores for touching/overlapping small accessories (buttons, rivets, eyelets, hooks).
  - Exports cleanly to **ONNX** (`opset 17`) so production inference on **Proxmox LXC 119** runs via lightweight **ONNX Runtime (`CPUExecutionProvider`)** without needing PyTorch or an NVIDIA GPU on the ERP server.
- **Fallback Engine:** `OpenCVWatershedCounter` (Apache 2.0) remains available explicitly when no trained `.onnx` weights are deployed.
- **Live Preview Engine:** Browser **Web Worker** (`visual_counter_worker.js`) keeps the ERPNext UI responsive during live webcam framing.

## 2. Licensing Assessment
| Component | License | Commercial ERP Compatible? |
|---|---|---|
| OpenCV (`cv2` 5.1.0) | Apache-2.0 | Yes |
| NumPy (2.5.x) | BSD-3-Clause | Yes |
| ONNX Runtime (1.32.0) | MIT | Yes |
| PyTorch / TorchVision Mask R-CNN (training only) | BSD-3-Clause | Yes |
| Recommended Annotation Tool: Label Studio / CVAT | Apache-2.0 / MIT | Yes |
| Ultralytics YOLO | AGPL-3.0 | **Excluded** (incompatible with proprietary internal ERP) |

## 3. Dataset Collection & Annotation Workflow
1. Capture real warehouse photos across all 10 difficulty categories (separated, touching, partial overlap, dense piles, reflective metal, low-contrast, varied backgrounds, varied lighting, varied sizes, varied resolutions).
   - You can use the permission-gated **Save Training Sample** action or place photos directly in a session folder (`session_01/`, `session_02/`).
2. Annotate individual object masks in **COCO Instance Segmentation JSON** format using **Label Studio** (Apache-2.0) or **CVAT** (MIT).
3. Validate & split by capture session (preventing data leakage between near-identical frames):
   ```python
   from warehouse_erp.visual_counter_ml.dataset import validate_coco_dataset, split_coco_by_session
   validate_coco_dataset("dataset/annotations.json", "dataset/images")
   split_coco_by_session("dataset/annotations.json", "dataset/train.json", "dataset/val.json")
   ```

## 4. Training & ONNX Export (Run on Dev/GPU Workstation)
```bash
pip install torch torchvision pycocotools onnx onnxruntime opencv-python numpy
python -m warehouse_erp.visual_counter_ml.train \
  --train-json dataset/train.json \
  --val-json dataset/val.json \
  --images-dir dataset/images \
  --output-dir checkpoints/v1 \
  --backbone resnet50_fpn_v2 \
  --epochs 25

python -m warehouse_erp.visual_counter_ml.export_onnx \
  --checkpoint checkpoints/v1/best_maskrcnn.pt \
  --output-dir exported_model/v1 \
  --version 1.0.0
```

## 5. Deployment & Rollback on Proxmox LXC 119
- **Environment verified on LXC 119:** 4 CPU cores, 8 GB RAM (7.3 GB available), 26 GB free disk, Python 3.14.9, `cv2 5.1.0`, `numpy 2.5.5`, `onnxruntime 1.32.0` (`CPUExecutionProvider`).
- **Deploy model weights outside Git:**
  ```bash
  mkdir -p /home/frappe/frappe-bench/sites/clothing.local/private/visual_counter
  cp exported_model/v1/model.onnx exported_model/v1/model_manifest.json \
     /home/frappe/frappe-bench/sites/clothing.local/private/visual_counter/
  ```
- **Health check:** Open `/app/visual-counter` → verify `AI Instance Segmentation` is listed as Ready in Model Status, or call `warehouse_erp.visual_counter.get_model_info`.
- **Rollback:** Remove or rename `model.onnx` in `private/visual_counter/` (or replace with previous versioned `model.onnx`); the system cleanly falls back to `OpenCV Distance-Watershed (Fallback)` without restarting Frappe.
