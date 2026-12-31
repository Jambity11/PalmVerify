# Development guide

Use a topic branch from the latest `main`. Keep application code under `src/palmverify/`, experiments under `experiments/` and browser code under `web/`. See [contribution rules](../AGENTS.md).

## Web development

The desktop console uses React, TypeScript, Tailwind CSS and Radix Dialog. FastAPI serves the production files in `web/workbench-build/`. End users only need the [application setup](../README.md#quick-start).

```powershell
npm ci --prefix web/workbench
npm run build --prefix web/workbench
```

For local development, run the API on `127.0.0.1:8000`, then `npm run dev --prefix web/workbench`. Open the Vite URL. Its proxy forwards the API, WebSocket and scanner paths. Commit the production build alongside source changes.

## Code map

| Location | Responsibility |
| --- | --- |
| `src/palmverify/demo.py` | Settings, application startup, browser and tunnel lifecycle |
| `src/palmverify/api.py` | Service setup, assets, upload validation and identification |
| `src/palmverify/studio.py` | Pairing, authorization, tasks, slots and state broadcasts |
| `src/palmverify/storage.py` | SQLite schema, transactions, templates and avatars |
| `src/palmverify/verification.py` | Image inspection, consistency checks, ranking and diagnostics |
| `src/palmverify/matching.py` | Shared similarity and calibration calculations |
| `src/palmverify/projection.py` | Optional display coordinates and basis compatibility |
| `src/palmverify/vision/` | DFG, ROI alignment, encoder preprocessing and feature extraction |
| `web/workbench/src/` | Desktop application and PCA view |
| `web/console.*`, `web/studio.css` | Fallback if the built console is missing |
| `web/scan.*`, `web/scan-people.*`, `web/camera.js` | Camera controls, quality feedback, enrollment and profiles |
| `web/session.js`, `web/feature-map.js` | Shared requests, connection recovery, result cards and plot interactions |
| `web/vendor/`, `web/avatars/` | Pinned runtime assets and licenses |

## Experiment entry points

Run `python -m experiments.<module> --help` from the repository root. See [training](training.md) and [the matcher study](matching-study.md#reproduction) for complete examples.

| Module | Task |
| --- | --- |
| `prepare_mpd` | Index ROIs and generate the fixed participant split |
| `train_detector`, `train` | Train DFG or the embedding model |
| `evaluate`, `evaluate_benchmark` | Evaluate verification pairs and open-set identification |
| `evaluate_capture`, `evaluate_enrollment` | Evaluate automatic crops and calibrate enrollment consistency |
| `matching_features`, `evaluate_matching`, `plot_matching` | Cache features, compare matchers and generate figures |
| `compare_demo_matching`, `prepare_demo_pca` | Replay a demo gallery and prepare display coordinates |
| `run_pipeline` | Run the MobileFaceNet baseline |
| `download_landmarker` | Download the browser preview model |

## Environment maintenance

For uv, run `uv sync --locked` after pulling dependency updates. For Conda, run `conda env update -f environment.yml`, then activate `PalmVerify` and install `requirements.txt`. Install optional experiment dependencies in the same active interpreter. Store run outputs under `artifacts/runs/<name>/`. See [the artifact inventory](../artifacts/README.md).

### Optional baselines

```powershell
python -s -m experiments.prepare_mpd
python -s -m experiments.evaluate --output artifacts/lbp_baseline.json
```

For DINOv2-Small, install `.[dinov2]` and place `config.json`, `preprocessor_config.json` and `model.safetensors` from the [pinned model revision](https://huggingface.co/facebook/dinov2-small/tree/ed25f3a31f01632728cabb09d1542f84ab7b0056) in `artifacts/dinov2-small/`. The ViT-S/14 encoder produces 384 features. Use MediaPipe for the corresponding crop baseline.

```powershell
python -s -m experiments.evaluate_capture --dinov2 artifacts/dinov2-small --detector artifacts/hand_landmarker.task --photos-per-session 3 --output artifacts/runs/dinov2/capture_report.json
python -s -m palmverify.api --dinov2 artifacts/dinov2-small --detector artifacts/hand_landmarker.task --calibration artifacts/runs/dinov2/capture_report.json
```

## Checks before review

Check the paths you changed. For web work, rebuild and verify the paired screens. For enrollment changes, use a temporary database and check retries, cancellation and replacement. For model changes, compare the same protocol and recalibrate on validation data. Keep all documentation, comments and interface labels in English.
