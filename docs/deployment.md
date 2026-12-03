# AutoDL 完整运行

这份指南从上传开始，依次运行正式训练、官方 ROI 评估、原图阈值标定和手机验证服务。训练方法见[掌纹匹配训练](training.md)，数据划分和两种评估见[数据与评估](data-and-evaluation.md)。

## 1. 上传文件

AutoDL 基础镜像可选 PyTorch 2.5.1、Python 3.12、CUDA 12.4。用一张 RTX 3090 或 4090 即可启动首轮实验。把项目放在实例的数据盘 `/root/autodl-tmp`。[AutoDL 基础镜像](https://www.autodl.com/docs/base_config/) · [AutoDL 数据盘](https://www.autodl.com/docs/local_disk/)

| 本地文件 | 服务器用途 |
| --- | --- |
| `artifacts/palmverify-code.tar` | 代码、网页、样本清单和官方 MediaPipe 定位模型。已有旧代码包时上传新版覆盖。 |
| `MPDv2/generations/2-ROI verification/ROI/` | 16,000 张官方 ROI，训练和官方 ROI 评估使用。已完整上传时直接沿用。 |
| `artifacts/palmverify-capture-data.tar` | 现有 PalmSet 中用于标定和评估的 760 张原图，共约 5.25 GB，包含验证集和测试集的华为照片。 |

在 PalmVerify 仓库根目录打开本地 PowerShell。将示例地址和端口替换成 AutoDL 控制台给出的实际值。

```powershell
ssh -p 35394 root@region-1.autodl.com "mkdir -p /root/autodl-tmp/PalmVerify/data/originals"
scp -P 35394 ./artifacts/palmverify-code.tar root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/
scp -P 35394 ./artifacts/palmverify-capture-data.tar root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/
scp -P 35394 -r "./MPDv2/generations/2-ROI verification/ROI" root@region-1.autodl.com:/root/autodl-tmp/PalmVerify/data/
```

如果 ROI 在服务器的其他目录，把下文的 `data/ROI` 换成该目录。传输方式见 [AutoDL 上传说明](https://www.autodl.com/docs/scp/)。

## 2. 运行训练和标定

在 AutoDL 用有卡模式开机，通过 SSH 或 JupyterLab 的 Terminal 进入服务器。

```bash
cd /root/autodl-tmp/PalmVerify
tar -xf palmverify-code.tar
tar -xf palmverify-capture-data.tar -C data/originals
python -m pip install -e '.[training,capture,server]'
python -c "import torch; print(torch.__version__); assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
find data/ROI -maxdepth 1 -type f -name '*.jpeg' | wc -l
find data/originals -maxdepth 1 -type f -name '*.jpg' | wc -l
```

先确认输出的图片数是 16,000 和 760，再启动正式任务。

```bash
mkdir -p artifacts/mobilefacenet
nohup python -u -m experiments.run_pipeline --device cuda \
  --roi-dir data/ROI --raw-dir data/originals \
  --epochs 26 --batch-size 32 --workers 4 \
  > artifacts/mobilefacenet/pipeline.log 2>&1 &
tail -f artifacts/mobilefacenet/pipeline.log
```

按 `Ctrl+C` 可以退出日志查看。任务中断后，确认旧进程已经退出，再用相同训练参数加 `--resume` 重跑，并用 `>>` 追加日志。如果训练已结束，这条命令会从评估步骤继续生成报告。

运行结束后，`artifacts/mobilefacenet/` 中有 `best.pt`、`last.pt`、`roi_report.json`、`capture_report.json` 和日志。官方 ROI 报告可以与 LBP 比较。原图报告则给出自动裁剪失败率、相同样本对上的验证表现，以及手机页面实际使用的阈值。两份报告来自不同输入条件。

如果旧服务器任务已经完成了正式训练，可以沿用同一份样本清单和已有的 `best.pt`，只补跑原图标定。

```bash
python -m experiments.evaluate_capture --device cuda \
  --checkpoint artifacts/mobilefacenet/best.pt --roi-dir data/ROI --raw-dir data/originals \
  --output artifacts/mobilefacenet/capture_report.json
```

## 3. 打开验证服务

在服务器目录运行以下命令，服务默认监听服务器本机的 8000 端口。

```bash
python -m palmverify.api --device cpu
```

再开一个**本地 PowerShell** 终端做 SSH 转发，连接保持打开。

```powershell
ssh -p 35394 -N -L 8000:127.0.0.1:8000 root@region-1.autodl.com
```

在电脑浏览器打开 `http://127.0.0.1:8000` 可查看新版控制台。手机经 HTTPS 入口配对后，在专用取景页点按钮拍摄，电脑负责下发录入任务与显示结果。双端连接和入口域名配置见[电脑控制台与手机刷掌器](phone-console.md)。

现场演示时，建议把服务器产出的 `best.pt` 和 `capture_report.json` 下载到本地 `artifacts/mobilefacenet/`，在笔记本安装同样的项目依赖。复制 `demo.example.json` 为本地 `demo.json`，填写自己的域名与隧道名，并配置 `checkpoint` 为 `artifacts/mobilefacenet/best.pt`、`calibration` 为 `artifacts/mobilefacenet/capture_report.json`。随后运行 `python -s -m palmverify.demo`，手机扫描控制台右侧二维码。人物和掌纹模板保存在 SQLite，调试预览保留在本次内存会话中。
