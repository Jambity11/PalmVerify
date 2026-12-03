# 掌纹匹配训练

这轮训练的输入是**官方掌心 ROI**。我们训练 MobileFaceNet 提取特征，用 ArcFace 作为训练目标。数据划分和 LBP 对照实验见[数据与评估](data-and-evaluation.md#官方-roi-评估)。

在 AutoDL 上一条命令完成训练、评估和原图标定，见 [AutoDL 完整运行](deployment.md)。本页保留分步训练和续训命令。

## 1. 本地跑通两个训练批次

从仓库根目录执行。当前环境如果已经有 PyTorch 2.5 或更新版本，可以沿用。需要独立环境时，可以用 Conda 创建 Python 3.12 环境，再安装项目。

```powershell
# 可选。需要独立环境时执行这两行。
conda create -n PalmVerify python=3.12 pip
conda activate PalmVerify

python -m pip install -e ".[training]"
python -m experiments.prepare_mpd
python -m experiments.train --device cpu --smoke-test
```

如果已经有 `artifacts/mpd_roi.csv`，可以继续使用这份清单。冒烟检查跑两个训练批次，确认权重更新，保存并重新加载权重，然后给两张图算余弦相似度。输出在 `artifacts/mobilefacenet-smoke/last.pt`。重复冒烟时用 `--run-dir artifacts/mobilefacenet-smoke-2` 指定新目录。

## 2. 上传代码、清单和 ROI

下面以 Windows PowerShell 向一台可用 SSH 登录的 Linux 云服务器上传为例。把 `ubuntu@203.0.113.10` 替换成平台给出的用户名和地址。如果平台使用非默认 SSH 端口，给 `ssh` 加 `-p 端口号`，给 `scp` 加 `-P 端口号`。工作目录应放在云平台的持久数据盘上。示例用 `~/PalmVerify`，如果家目录位于临时盘，请把所有远端路径换成持久盘路径。

```powershell
$TrainingHost = "ubuntu@203.0.113.10"
tar -cf artifacts/palmverify-code.tar --exclude __pycache__ pyproject.toml src experiments artifacts/mpd_roi.csv
ssh $TrainingHost "mkdir -p ~/PalmVerify/data"
scp artifacts/palmverify-code.tar "${TrainingHost}:~/PalmVerify/"
scp -r "MPDv2/generations/2-ROI verification/ROI" "${TrainingHost}:~/PalmVerify/data/"
```

上传的目录里应有 16,000 张 `.jpeg`。这一步只需 ROI、代码和样本清单，现有的原图 RAR、MAT 标注和 MATLAB 源码可以留在本地。若已经通过云平台文件上传工具把 ROI 放到数据盘，后续用 `--roi-dir` 指向那里即可。

## 3. 在 Linux GPU 服务器训练

用平台提供的 PyTorch CUDA 镜像启动实例。登录后，在同一 Python 环境中执行以下命令。

```bash
cd ~/PalmVerify
tar -xf palmverify-code.tar
nvidia-smi
python -c "import torch; print(torch.__version__); assert torch.cuda.is_available(); print(torch.cuda.get_device_name(0))"
python -m pip install -e '.[training]'
find data/ROI -maxdepth 1 -type f -name '*.jpeg' | wc -l
```

如果 PyTorch 的 CUDA 检查失败，先按云平台说明选兼容的 GPU 镜像或安装对应的 PyTorch 构建，然后重新检查。 [PyTorch 官方安装说明](https://pytorch.org/get-started/locally/)

先在云上确认两个训练批次能跑，再启动正式任务。下面以批大小 32、4 个数据读取进程为起点。显存不足时，可以用一个新运行目录从头试批大小 16。

```bash
python -m experiments.train --device cuda --smoke-test --roi-dir data/ROI
mkdir -p artifacts/mobilefacenet
nohup python -u -m experiments.train --device cuda --roi-dir data/ROI \
  --epochs 26 --batch-size 32 --workers 4 \
  > artifacts/mobilefacenet/train.log 2>&1 &
tail -f artifacts/mobilefacenet/train.log
```

训练只用清单的训练集。每轮结束后会在固定的验证配对上选阈值，并按误接受率和误拒绝率的平均值选最佳轮次。首轮配置使用 SGD（动量 0.9）、初始学习率 0.005、权重衰减 0.0005、余弦学习率衰减。训练图做轻微亮度与对比度变化。

- `artifacts/mobilefacenet/last.pt` 保存最近一轮，用来续训。
- `artifacts/mobilefacenet/best.pt` 保存验证集上表现最好的轮次，用来做最终评估。
- `artifacts/mobilefacenet/train.log` 记录批次损失和每轮的验证结果。

如果进程中断，从最近的完整轮次继续。用同一清单和训练参数，加 `--resume`，日志用追加方式写入。

```bash
nohup python -u -m experiments.train --device cuda --roi-dir data/ROI \
  --epochs 26 --batch-size 32 --workers 4 --resume \
  >> artifacts/mobilefacenet/train.log 2>&1 &
```

## 4. 评估并下载结果

训练结束后，在服务器运行以下命令。脚本沿用 [LBP 的验证和测试配对](data-and-evaluation.md#官方-roi-评估)，在验证集计算新阈值，然后输出测试集两种错误率。保留这份报告，方便后续比较。

```bash
python -m experiments.evaluate --roi-dir data/ROI --device cuda \
  --checkpoint artifacts/mobilefacenet/best.pt --batch-size 32 --workers 4
```

回到本地 PowerShell，从仓库根目录下载权重、日志和评估报告。

```powershell
scp -r "${TrainingHost}:~/PalmVerify/artifacts/mobilefacenet" artifacts/
scp "${TrainingHost}:~/PalmVerify/artifacts/mobilefacenet_report.json" artifacts/
```

权重可以回到本地用 CPU 加载。完整实验以评估 JSON 为准，冒烟检查的相似度只用于确认程序链路。
