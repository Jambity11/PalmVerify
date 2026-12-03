# PalmVerify · 手机掌纹识别与验证系统

计算机视觉课程项目（[*Payment by Scanning Palmprint*](https://cslinzhang.github.io/home/CV/Projects/palmprint.htm)）。系统支持用手机拍照完成掌纹录入与识别：手机端在取景画面上实时定位手掌并绘制与后端一致的旋转掌心 ROI 框，用户点击拍摄后仅上传单帧；电脑控制台负责人员档案管理、任务下发、大屏识别展示与 ROI / Top-3 开发者调试。

- 详细文档见 [文档导航](docs/README.md) · [系统架构](docs/architecture.md) · [数据与评估](docs/data-and-evaluation.md) · [开发指南](docs/development.md) · [双端使用与配对](docs/phone-console.md)；
- AI / 协作者约定见 [仓库协作指南](AGENTS.md)。

---

## 快速开始（新克隆仓库后怎么启动）

> **注意**：`MPDv2/`、`artifacts/` 和 `demo.json` 已被 [`.gitignore`](.gitignore) 忽略，不会随 Git 下载。新克隆仓库后需要先安装依赖并补齐模型文件。

### 1. 创建环境并安装依赖

使用 Python 3.12（Windows 示例使用 Conda，需在仓库根目录执行）：

```powershell
conda create --name PalmVerify python=3.12 pip
conda activate PalmVerify
python -s -m pip install "torch==2.5.1" --index-url https://download.pytorch.org/whl/cpu
python -s -m pip install -e ".[capture,server,dinov2]" "numpy==1.26.4" "mediapipe==0.10.35" "transformers==5.5.4"
```

### 2. 下载当前预训练流程所需的模型文件（放进 `artifacts/`）

在尚未完成自训模型前，系统默认使用 **MediaPipe Hand Landmarker**（裁剪）+ **预训练 DINOv2-Small**（提特征）。新克隆仓库后按下面三步把文件放进 `artifacts/`：

1. **手掌关键点模型（`artifacts/hand_landmarker.task`，约 7.5 MB）**
   ```powershell
   python -s -m experiments.download_landmarker
   ```
   > 从 Google Storage 自动下载官方模型到 `artifacts/hand_landmarker.task`；若无法直连外网，可挂代理后重试或直接向队友拷贝该文件。

2. **DINOv2-Small 预训练模型（`artifacts/dinov2-small/`，3 个文件共约 88 MB）**
   固定版本为 `ed25f3a31f01632728cabb09d1542f84ab7b0056`。在 PowerShell 执行下面命令直接下载到 `artifacts/dinov2-small/`（若连不上 `huggingface.co`，把域名换成 `hf-mirror.com` 即可）：
   ```powershell
   New-Item -ItemType Directory -Force artifacts\dinov2-small | Out-Null
   $base = "https://huggingface.co/facebook/dinov2-small/resolve/ed25f3a31f01632728cabb09d1542f84ab7b0056"
   foreach ($f in @("config.json", "preprocessor_config.json", "model.safetensors")) {
     Invoke-WebRequest -Uri "$base/$f" -OutFile "artifacts\dinov2-small\$f"
   }
   ```

3. **阈值标定文件（`artifacts/dinov2-capture-report.json`，约 2 KB）**
   服务启动时会校验该文件里的阈值与上述两个模型的 SHA-256 指纹：
   - **只跑软件演示/开发（不想下完整 `MPDv2/` 数据集）**：直接向队友拷贝 `artifacts/dinov2-capture-report.json` 放进 `artifacts/` 即可（同版本模型指纹通用）；
   - **本地已有 `MPDv2/` 数据集**：运行下面两条命令自行生成清单并标定：
     ```powershell
     python -s -m experiments.prepare_mpd
     python -s -m experiments.evaluate_capture --dinov2 artifacts/dinov2-small --photos-per-session 3 --batch-size 8
     ```

> 等后续完成正式训练并把 `best.pt` 和 `capture_report.json` 放到 `artifacts/mobilefacenet/` 后，见 [AutoDL 完整运行](docs/deployment.md) 切换模型。

### 3. 复制配置并启动

```powershell
Copy-Item demo.example.json demo.json
```

- **仅在电脑本地开发/调试页面**（不连手机，无需域名和隧道）：
  ```powershell
  python -s -m palmverify.demo --no-tunnel
  ```
  浏览器会自动打开电脑控制台 `http://127.0.0.1:8000`。

- **手机扫码真机联调**（需 HTTPS 入口以启用手机实时相机）：
  1. 放入 `artifacts/tools/cloudflared.exe`，并准备好自己的 Cloudflare Named Tunnel 凭证（可向域名管理员领取专属子域名凭证，或自行配置隧道）；
  2. 编辑本地 `demo.json`，填写你的 `public_url`（如 `https://你的子域名`）和 `tunnel_name`（使用自训 MobileFaceNet 时把 `dinov2` 替换为 `"checkpoint": "artifacts/mobilefacenet/best.pt"`）；
  3. 运行一键启动：
     ```powershell
     python -s -m palmverify.demo
     ```
     用手机系统相机扫描电脑界面右侧二维码即可打开 `/scan`。完整操作与故障排查见 [双端使用与配对](docs/phone-console.md)。

---

## 仓库目录结构

| 路径 | 职责 |
| --- | --- |
| `src/palmverify/` | FastAPI 服务（`api.py`）、双端会话控制（`studio.py`）、一键启动（`demo.py`）、模板存储（`storage.py`）与核验流程（`verification.py`） |
| `src/palmverify/vision/` | **核心视觉模块**（离线评估与在线服务共享）：MediaPipe 掌心定位裁剪（`roi.py`）、LBP 基线（`matcher.py`）、MobileFaceNet + ArcFace（`deep_matcher.py`）、统一编码器封装（`encoders.py`） |
| `web/` | 电脑控制台（`console.*`）、手机刷掌器（`scan.*`、`camera.js`）、双端同步（`session.js`）及本地化的 MediaPipe Web 与头像资源 |
| `experiments/` | **离线训练与评估脚本**：数据划分清单、LBP 基线、MobileFaceNet 训练、原图自动裁剪与阈值标定 |
| `docs/` | 分专题技术文档 |
| `demo.example.json` | 本地启动配置示例（复制为 `demo.json` 使用，含个人配置不会入库） |
| `reference/` | 课程提供的 DeepMPV+ Python 推理脚本与 MATLAB 标注/裁剪参考源码 |
| `MPDv2/` | 本地数据集（不入库，见 [数据与评估](docs/data-and-evaluation.md#本地资料)） |
| `artifacts/` | 模型权重、训练日志、评估报告与演示 SQLite 数据库（不入库） |

---

## 之后训练与实验放在哪里？

- **训练与评估脚本 → `experiments/`**：
  - 数据清单生成：[prepare_mpd.py](experiments/prepare_mpd.py)
  - 模型训练（MobileFaceNet + ArcFace）：[train.py](experiments/train.py)
  - 官方 ROI 评估：[evaluate.py](experiments/evaluate.py)
  - 手机整图自动裁剪与线上阈值标定：[evaluate_capture.py](experiments/evaluate_capture.py)
  - 云 GPU 一键训练评估流水线：[run_pipeline.py](experiments/run_pipeline.py)
  - 后续新增训练脚本、消融实验或 1:N 识别评估协议，统一放在 `experiments/` 下。
- **网络结构与预处理改动 → `src/palmverify/vision/`**：
  - 新增骨干网络、损失头、增强或掌心对齐策略放进 `src/palmverify/vision/`，确保训练与线上推理始终共用同一份视觉处理代码；修改特征或裁剪后需在验证集重新标定阈值。
- **训练产出（权重、日志、报告） → `artifacts/`**：
  - 正式训练默认输出到 `artifacts/mobilefacenet/`（含 `best.pt`、`last.pt`、`roi_report.json`、`capture_report.json`、`train.log`）；对照实验可通过 `--run-dir artifacts/<实验名>` 独立存放。
  - 分步训练与云端跑通说明见 [掌纹匹配训练](docs/training.md) 和 [AutoDL 完整运行](docs/deployment.md)。

---

## 识别流程与参考资料

**手机拍照 → 定位手掌参照点 → 对齐并裁出 `224×224` 掌心 ROI → 提取特征向量 → 与登记模板计算余弦相似度**

- **课程与论文参考**：[课程项目页](https://cslinzhang.github.io/home/CV/Projects/palmprint.htm) · [DeepMPV+ 论文](https://arxiv.org/pdf/2003.13266) · [MPD 2.0 数据集说明](https://cslinzhang.github.io/MobilePalmPrint/)
- **参考源码（`reference/`）**：[DeepMPV+.py](reference/DeepMPV%2B.py) · [MATLAB 标注工具](reference/MarkingPointAndGenerateDataset%20V2/MarkToolForPalmprintPoint/README.md) · [generateAnnoationsLabels.m](reference/MarkingPointAndGenerateDataset%20V2/generateAnnoationsLabels.m) · [generateROI.m](reference/MarkingPointAndGenerateDataset%20V2/generateROI.m)
