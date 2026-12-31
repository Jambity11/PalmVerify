# GPU training on AutoDL

Use a Linux image with Python 3.12, a CUDA-enabled PyTorch installation and enough storage for the images and outputs. The desktop demo uses CPU PyTorch. Keep the cloud environment separate. Prepare the [manifest](data-and-evaluation.md), download the preview model and check the local image paths before uploading.

## Upload from Windows

In the following examples replace `region-1.autodl.com` and port `35394` with the endpoint in your instance dashboard. Run local commands from the project root. The archive includes the application, manifest, released weights and reports. Exclude private databases and machine-specific configuration.

```powershell
tar -cf artifacts/palmverify-upload.tar --exclude __pycache__ .gitignore pyproject.toml README.md AGENTS.md demo.example.json src experiments web docs reference artifacts/mpd_roi.csv artifacts/dfg_detector.pt artifacts/dfg_detector_report.json artifacts/mobilenetv2_gdc artifacts/mobilefacenet artifacts/hand_landmarker.task
ssh -p 35394 root@region-1.autodl.com "mkdir -p /root/autodl-tmp/PalmVerify/data"
scp -P 35394 artifacts/palmverify-upload.tar root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/
```

Send only the data needed for the task. The encoder needs the official ROIs. The detector needs full photographs with MAT annotations. The full-photo replay needs the original photographs.

```powershell
scp -P 35394 -r "MPDv2/generations/2-ROI verification/ROI" root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/data/
scp -P 35394 -r "MPDv2/original palms/PalmSet/PalmSet" root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/data/
```

These commands create `data/ROI/` and `data/PalmSet/` on the server. Check incomplete transfers before starting a paid training run. See [AutoDL transfer instructions](https://www.autodl.com/docs/scp/).

## Prepare the instance

Run these commands on the remote Linux host.

```bash
cd /root/autodl-tmp/PalmVerify
tar -xf palmverify-upload.tar
python -s -m pip install -e '.[training,capture,server]'
python -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0))"
```

Check the GPU name, CUDA availability, image counts and manifest. The desktop CPU requirements file targets the local application. Keep the cloud image's CUDA build of PyTorch.

## Train and retrieve outputs

Launch the detector under `nohup` and inspect its log.

```bash
mkdir -p artifacts/runs/cloud/mobilefacenet
nohup python -s -u -m experiments.train_detector --device cuda \
  --raw-dir data/PalmSet --epochs 45 --batch-size 32 \
  --output artifacts/runs/cloud/dfg_detector.pt \
  --report artifacts/runs/cloud/dfg_detector_report.json \
  > artifacts/runs/cloud/detector.log 2>&1 &
tail -f artifacts/runs/cloud/detector.log
```

For the released MobileNetV2-GDC setup, follow [training and calibration](training.md). Supply `--roi-dir data/ROI` and `--raw-dir data/PalmSet` to the commands that use the respective directories. Select the intended detector checkpoint. For the earlier MobileFaceNet baseline, use this separate pipeline.

```bash
nohup python -s -u -m experiments.run_pipeline --device cuda \
  --roi-dir data/ROI --raw-dir data/PalmSet \
  --detector artifacts/runs/cloud/dfg_detector.pt \
  --run-dir artifacts/runs/cloud/mobilefacenet \
  --epochs 70 --batch-size 64 --learning-rate 0.05 \
  > artifacts/runs/cloud/mobilefacenet/pipeline.log 2>&1 &
tail -f artifacts/runs/cloud/mobilefacenet/pipeline.log
```

Copy the run folder back from PowerShell. Use a fresh local destination for each experiment.

```powershell
New-Item -ItemType Directory -Force artifacts/runs | Out-Null
scp -P 35394 -r root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/artifacts/runs/cloud artifacts/runs/
```

Check the downloaded weights, reports and logs before shutting down the instance. Record command lines, model fingerprints and data split with the results.
