# Training and calibration

Run all commands from the repository root in an environment with PyTorch and the training dependencies. The examples use CUDA. Follow the [cloud setup](deployment.md) for a GPU host or use `--device cpu` for a small check. Keep released models separate from new runs.

## Prepare the data

Follow [the dataset layout](data-and-evaluation.md). Keep original JPG/MAT pairs for the detector and official ROIs for the encoder. The two models train independently.

```powershell
New-Item -ItemType Directory -Force artifacts/runs/reproduce | Out-Null
python -s -m experiments.prepare_mpd
```

The manifest fixes participant membership. A full set of annotated photos gives a different training population of images from the initial 2,234-pair experiment. Preserve the exact input list for comparisons.

## Train the DFG detector

```powershell
python -s -m experiments.train_detector --device cuda --epochs 45 --batch-size 32 --output artifacts/runs/reproduce/dfg_detector.pt --report artifacts/runs/reproduce/dfg_detector_report.json
```

Inspect the detector report, crop failure counts and aligned examples. To reproduce the released recognition protocol without retraining the detector, point evaluation commands to `artifacts/dfg_detector.pt`.

## Train MobileNetV2-GDC

The following run uses the ImageNet-initialized backbone, strong augmentation and an ArcFace head. The backbone downloads once when absent from the PyTorch cache. Record the best validation epoch and keep the last checkpoint for resuming.

```powershell
python -s -m experiments.train --device cuda --arch mobilenetv2_gdc --pretrained --preprocess none --aug-profile strong --optimizer sgd --learning-rate 0.04 --backbone-lr-scale 0.3 --weight-decay 5e-4 --epochs 40 --warmup-epochs 3 --margin-delay-epochs 1 --margin-warmup-epochs 5 --batch-size 64 --run-dir artifacts/runs/reproduce/mobilenetv2_gdc
```

Resume an interrupted run with the same manifest, architecture and output folder.

```powershell
python -s -m experiments.train --device cuda --arch mobilenetv2_gdc --pretrained --preprocess none --aug-profile strong --optimizer sgd --learning-rate 0.04 --backbone-lr-scale 0.3 --weight-decay 5e-4 --epochs 40 --warmup-epochs 3 --margin-delay-epochs 1 --margin-warmup-epochs 5 --batch-size 64 --run-dir artifacts/runs/reproduce/mobilenetv2_gdc --resume
```

## Evaluate and calibrate

Choose the model and operating points on validation before evaluating held-out participants. Run the official ROI, open-set, automatic crop and enrollment checks in order.

```powershell
python -s -m experiments.evaluate --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --output artifacts/runs/reproduce/mobilenetv2_gdc/roi_report.json
python -s -m experiments.evaluate_benchmark --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --include-test --output artifacts/runs/reproduce/mobilenetv2_gdc/extended_benchmark.json
python -s -m experiments.evaluate_capture --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --detector artifacts/runs/reproduce/dfg_detector.pt --benchmark artifacts/runs/reproduce/mobilenetv2_gdc/extended_benchmark.json --output artifacts/runs/reproduce/mobilenetv2_gdc/capture_report.json
python -s -m experiments.evaluate_enrollment --model-dir artifacts/runs/reproduce/mobilenetv2_gdc --detector artifacts/runs/reproduce/dfg_detector.pt --output artifacts/runs/reproduce/mobilenetv2_gdc/capture_report.enrollment.json
```

The pair report, enrollment report and matching report serve different decisions. For a new encoder or cropper, generate features using that model combination and follow the [matching study](matching-study.md#reproduction) to write `capture_report.matching.json`. Check that the feature cache, fingerprints and crop version agree before switching local settings.

## Historical baseline

This command runs the earlier MobileFaceNet pipeline. Use its own output directory.

```powershell
python -s -m experiments.run_pipeline --device cuda --roi-dir "MPDv2/generations/2-ROI verification/ROI" --raw-dir "MPDv2/original palms/PalmSet/PalmSet" --detector artifacts/runs/reproduce/dfg_detector.pt --run-dir artifacts/runs/reproduce/mobilefacenet --epochs 70 --batch-size 64 --learning-rate 0.05
```

## Connect a new model

Update `checkpoint`, `detector` and `calibration` in local `demo.json` together. Keep the related calibration files beside the capture report. Remove stale threshold overrides. Use a separate evaluation database or enroll again under the new model version. See the [artifact guide](../artifacts/README.md).
