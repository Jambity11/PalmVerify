# Working on PalmVerify

Start with the [project overview](README.md). Follow the [documentation index](docs/README.md) for task-specific guidance.

| Task | Read first |
| --- | --- |
| Data, training or evaluation | [Protocols](docs/data-and-evaluation.md), [development](docs/development.md) |
| Detection, cropping or matching | [Architecture](docs/architecture.md), [matching study](docs/matching-study.md) |
| Mobile, server or persistence | [Enrollment and identification](docs/architecture.md#enrollment-and-identification), [session API](docs/phone-console.md#session-api) |
| Web design or review | [Capture flow](docs/phone-console.md), [frontend](docs/development.md#web-development) |
| Weights, reports, caches and databases | [Artifact inventory](artifacts/README.md) |
| Documentation | [Documentation index](docs/README.md) |

## Current baseline

- Use `artifacts/dfg_detector.pt` and `artifacts/mobilenetv2_gdc/best.pt` with `capture_report.json`, `capture_report.enrollment.json` and `capture_report.matching.json` from the encoder directory.
- The phone uses local MediaPipe Web for guidance. The server crops independently with DFG. Show its actual ROI in diagnostics.
- Keep three features per hand and use the highest similarity. Distinguish this deployment protocol from historical mean-template experiments.

## Contribution rules

- Keep application code in `src/palmverify/`, `experiments/` or `web/`. Keep course references in `reference/` and local data in `MPDv2/`.
- Share preprocessing and scoring between serving and evaluation. After changing the cropper, embedding or score, recalibrate on validation data before evaluating the test split. Document how any changes in splitting, pairing and calibration affect comparisons.
- Use a separate `artifacts/runs/<experiment>/` directory for each new run. Preserve the released checkpoints, reports and enrolled users. Check references before cleaning artifacts.
- Keep shared settings in `demo.example.json` and local domains, tunnel settings and database paths in `demo.json`.
- Work on topic branches. Check the branch with `git branch --show-current`, run checks relevant to the change and integrate through a pull request into `main`.
- Write documentation, UI copy and code comments in English. Explain symbols before introducing equations. Document changes to commands, formats and interfaces.
