# PalmVerify · Contactless palmprint recognition

PalmVerify identifies an enrolled person and hand from a single camera frame. A phone guides the user through capture. A computer aligns the palm, extracts a feature vector, and compares it with the enrolled templates. If the best score falls below the identification threshold, both screens show **No match**.

[Quick start](#quick-start) · [Phone pairing](docs/phone-console.md) · [System design](docs/architecture.md) · [Experiments](docs/experiment-report.md) · [Matching study](docs/matching-study.md) · [Documentation](docs/README.md)

![Desktop console and paired phone before the first enrollment](docs/assets/workbench-and-phone.png)

## Quick start

Run the following commands from the repository root in Windows PowerShell. Choose either **uv** or **Miniconda**. The default setup uses Python 3.12 and CPU PyTorch. The repository includes the trained detector, feature extractor, calibration reports and compiled web console. You only need the MPD 2.0 dataset to train models or repeat the offline experiments.

### Install with uv

```
uv sync --locked
uv run python -m experiments.download_landmarker
uv run palmverify --no-tunnel
```

### Install with Miniconda

Open an Anaconda PowerShell Prompt and run the following commands.

```powershell
conda env create -f environment.yml
conda activate PalmVerify
python -m pip install -r requirements.txt
python -m experiments.download_landmarker
palmverify --no-tunnel
```

Both setups download the MediaPipe preview model to `artifacts/hand_landmarker.task` on first use. For subsequent sessions, run just the last command. With Miniconda, activate `PalmVerify` in each new terminal first.

### Try the system

1. Open the [local console](http://127.0.0.1:8000) if it does not open automatically. Choose **Devices → Use webcam** to use a camera on the same computer. For a phone, configure an [HTTPS endpoint](docs/phone-console.md#phone-pairing), restart with `uv run palmverify` or `palmverify`, then scan the QR code.
2. Select **Add person** on the desktop or **Enroll someone** on the phone. Enter a name, choose a hand and take three photos. Tap the shutter when the frame turns green. You can take the next photo while the previous one uploads.
3. Wait for the server to check all three samples and save them. Choose **Start scan** and present the enrolled hand. Try an unenrolled hand as a second check. The console shows recent scans and the server's actual crop in **Diagnostics**.
4. Press `Ctrl+C` in the server terminal to end the session. Profiles, avatars and templates remain in the local SQLite database. A new session requires a new pairing code.

**Upgrading an older installation.** Compare `demo.json` with [demo.example.json](demo.example.json). Remove any `identify_threshold` override to use the calibrated best-of-three matcher. Older mean templates from the same model still work. Re-enroll to enable three separate scores, or after changing models. See the [upgrade notes](docs/matching-study.md#deployment).

## Recognition pipeline

MediaPipe guides framing on the capture device. The server independently predicts three landmarks with our DFG detector and extracts a 224 × 224 palm region of interest (ROI). MobileNetV2-GDC encodes it as a 512-dimensional unit vector. For each enrolled hand, the matcher keeps the highest cosine similarity across its three samples.

## Results

We split MPD 2.0 by participant into 120 for training, 40 for validation and 40 for testing. Each experiment below uses a gallery of 40 hands. A correct identification requires the right person, the right hand and a score above or at the operating threshold.

| Test protocol | Correctly identified and accepted | Unknown queries accepted |
| --- | ---: | ---: |
| [Official Huawei ROIs, mean template](docs/experiment-report.md) | 392/400 (98.00%) | 0/400 (0.00%) |
| [DFG crops from full photos, best of three](docs/matching-study.md) | 763/800 (95.38%) | 12/800 (1.50%) |

The second experiment enrolled Huawei images and queried both Huawei and Xiaomi images. Of the 800 unknown attempts, 60 failed cropping. Among successful crops the false accept rate was 12/740 (1.62%). The two protocols use different images and devices. The final deployment choice drew on test results and needs independent evaluation on new participants.

## Repository guide

| Directory | Contents |
| --- | --- |
| [src/palmverify/](src/palmverify/) | FastAPI service, model inference, matching and storage |
| [web/](web/) | Desktop console, mobile scanner, Android wrapper and browser assets |
| [experiments/](experiments/) | Data preparation, training, threshold calibration and evaluation |
| [artifacts/](artifacts/README.md) | Released weights, reports and local runtime files |
| [docs/](docs/README.md) | Usage guides, architecture, evaluation protocols and results |
| [reference/](reference/README.md) | Course reference implementations in Python and MATLAB |
| [AGENTS.md](AGENTS.md) | Contribution guidelines and review checklist |

[Course project](https://cslinzhang.github.io/home/CV/Projects/palmprint.htm) · [DeepMPV+ paper](https://arxiv.org/pdf/2003.13266) · [MPD 2.0 dataset](https://cslinzhang.github.io/MobilePalmPrint/)
