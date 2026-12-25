# AutoDL 云端运行

当前两个正式模型已经训练完成，日常电脑推理和手机采集按[项目导读](../README.md)运行。需要重训或进行模型改进时，再准备云端任务。训练参数和评估命令统一见[两阶段模型训练](training.md)。

## 1. 选择运行环境与数据

选择带 CUDA 版 PyTorch 的镜像，在该环境安装项目训练依赖；先用平台的文件工具或 SSH 在数据盘准备代码和照片，再启动需要 GPU 的任务。数据盘路径示例为 `/root/autodl-tmp/PalmVerify`。平台操作见 [AutoDL 文档](https://www.autodl.com/docs/)。

| 任务 | 需要上传的数据 |
| --- | --- |
| 训练 MobileNetV2-GDC 或 MobileFaceNet | 16,000 张官方 ROI + 固定 `mpd_roi.csv` |
| 训练 DFG | 原始 JPG + 同名 MAT + 固定 `mpd_roi.csv` |
| 原图标定与评估 | 验证 / 测试原图 + 官方 ROI + 两个模型权重 + 固定清单 |
| 运行已训练应用 | 代码、网页、模型和标定报告；人员通过界面录入 |

原图 RAR 按需解压；训练脚本读取解压后的文件。分卷和数据说明见[本地资料](data-and-evaluation.md#本地资料)。

## 2. 从本地上传

示例 SSH 地址为 `root@region-1.autodl.com`、端口 `35394`，使用前替换为自己实例的登录信息。

在本地仓库根目录准备一个新上传包，包含代码、页面、固定清单与正式模型：

```powershell
tar -cf artifacts/palmverify-upload.tar --exclude __pycache__ .gitignore pyproject.toml README.md AGENTS.md demo.example.json src experiments web docs reference artifacts/mpd_roi.csv artifacts/dfg_detector.pt artifacts/dfg_detector_report.json artifacts/mobilenetv2_gdc artifacts/mobilefacenet artifacts/hand_landmarker.task
ssh -p 35394 root@region-1.autodl.com "mkdir -p /root/autodl-tmp/PalmVerify/data"
scp -P 35394 artifacts/palmverify-upload.tar root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/
```

根据任务上传照片：

```powershell
scp -P 35394 -r "MPDv2/generations/2-ROI verification/ROI" root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/data/
scp -P 35394 -r "MPDv2/original palms/PalmSet/PalmSet" root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/data/
```

上传后对应 `data/ROI/` 和 `data/PalmSet/`。只做特征训练时上传 ROI 即可；已在服务器保存的照片可继续沿用。大文件传输与可续传工具见 [AutoDL 上传说明](https://www.autodl.com/docs/scp/)。

此前本机使用的旧代码包和 760 张照片包已清理，上述命令会从当前文件重新打包。

## 3. 安装与检查

登录服务器后：

```bash
cd /root/autodl-tmp/PalmVerify
tar -xf palmverify-upload.tar
python -s -m pip install -e '.[training,capture,server]'
python -c "import torch; print(torch.__version__); print(torch.cuda.is_available()); print(torch.cuda.get_device_name(0))"
```

确认 CUDA 可用并识别到租用的显卡。查看官方 ROI 文件数量和原图 / MAT 是否齐全，沿用随包上传的划分清单。

## 4. 运行任务

下面保存新实验到独立目录，保留上传的正式模型：

```bash
mkdir -p artifacts/runs/cloud/mobilefacenet
nohup python -s -u -m experiments.train_detector --device cuda \
  --raw-dir data/PalmSet --epochs 45 --batch-size 32 \
  --output artifacts/runs/cloud/dfg_detector.pt \
  --report artifacts/runs/cloud/dfg_detector_report.json \
  > artifacts/runs/cloud/detector.log 2>&1 &
tail -f artifacts/runs/cloud/detector.log
```

复现正式 Exp 2 时，按[训练指南第 2、3 节](training.md)执行。使用本页上传目录时，为读取 ROI 的命令指定 `--roi-dir data/ROI`，为读取原图的命令指定 `--raw-dir data/PalmSet`。将定位器路径改为本次训练产物或使用正式 DFG。

以下为一代 MobileFaceNet 训练及评估对照命令。

```bash
nohup python -s -u -m experiments.run_pipeline --device cuda \
  --roi-dir data/ROI --raw-dir data/PalmSet \
  --detector artifacts/runs/cloud/dfg_detector.pt \
  --run-dir artifacts/runs/cloud/mobilefacenet \
  --epochs 70 --batch-size 64 --learning-rate 0.05 \
  > artifacts/runs/cloud/mobilefacenet/pipeline.log 2>&1 &
tail -f artifacts/runs/cloud/mobilefacenet/pipeline.log
```

若沿用正式定位器，将 `--detector` 改为 `artifacts/dfg_detector.pt`。特征任务续训使用相同参数并追加 `--resume`，日志用 `>>` 追加；先确认旧任务已经退出。按 Ctrl+C 退出日志查看。

## 5. 取回结果与本地演示

回到本地 PowerShell：

```powershell
New-Item -ItemType Directory -Force artifacts/runs | Out-Null
scp -P 35394 -r root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/artifacts/runs/cloud artifacts/runs/
```

核对权重、定位报告、ROI 报告、原图标定报告和训练日志。将本地 `demo.json` 指向取回的模型与报告，再按[双端使用与配对](phone-console.md)运行 CPU 后端和手机采集。AutoDL 实例用于训练，日常演示可在笔记本完成。

如需临时查看服务器控制台，可在远端运行 `python -s -m palmverify.api --device cpu`，本地另开终端执行 `ssh -p 35394 -N -L 8000:127.0.0.1:8000 root@region-1.autodl.com`，浏览器访问本机 8000 端口。手机相机入口按[HTTPS 配对教程](phone-console.md#域名与隧道配置教程)配置。
