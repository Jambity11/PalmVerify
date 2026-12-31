# Model and runtime files

Run the [application](../README.md#quick-start) with the released model pair below. The matching, enrollment and pair thresholds serve different tasks. Keep each report with the weights it describes.

| Path relative to this directory | Purpose |
| --- | --- |
| `dfg_detector.pt`, `dfg_detector_report.json` | Trained palm landmark detector and geometric evaluation |
| `mobilenetv2_gdc/best.pt` | Selected 14 × 14 MobileNetV2-GDC feature extractor |
| `mobilenetv2_gdc/capture_report.json` | Full-photo pair calibration, model fingerprints and mean-template fallback |
| `mobilenetv2_gdc/capture_report.enrollment.json` | Three-image enrollment consistency |
| `mobilenetv2_gdc/capture_report.matching.json` | Active best-of-three identification rule and calibrated threshold |
| `mobilenetv2_gdc/roi_report.json`, `extended_benchmark.json`, `train.log` | ROI verification, cross-device and open-set evaluation, training record |
| `mobilefacenet/` | Earlier baseline weights, calibration and experiment logs |
| `dinov2-capture-report.json` | Historical DINOv2 and MediaPipe comparison. The optional encoder is downloaded separately. |

## Local files

- `hand_landmarker.task` is the MediaPipe preview model. Run `python -m experiments.download_landmarker` from the repository root.
- `tools/cloudflared.exe` runs the optional phone tunnel. Local `demo.json` controls the origin, database and model paths.
- `demo.sqlite3` is the example launcher database. Direct API startup can use `templates.sqlite3` or an explicit database. Preserve each user's profiles, avatars, templates and matching `.pca.json`. Stop the service before making a consistent backup.
- `mpd_roi.csv` stores the dataset split. Local demo manifests and embeddings can contain participant data. Keep them outside Git along with raw photos, database files, upload archives and tunnel credentials.

## New experiments

Use `artifacts/runs/<name>/` for checkpoints, command logs, calibration files and caches. Save the manifest hash, detector and encoder fingerprints, crop version and selected epoch. Follow the [calibration guide](../docs/training.md#evaluate-and-calibrate). Point a local config to the new files and re-enroll with the new model version before promoting an experiment.

The root ignore rules allow only explicitly selected reports and weights. Inspect active configuration and database paths before cleaning temporary runs. Keep the established baseline available for comparison.
