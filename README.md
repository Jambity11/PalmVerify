# PalmVerify · 手机掌纹识别系统

计算机视觉课程项目（[课程要求](https://cslinzhang.github.io/home/CV/Projects/palmprint.htm)）。电脑显示配对二维码并管理人员，手机负责实时取景和拍摄，Python 后端完成掌心裁剪与掌纹识别。

**当前主流程：手机照片 → DFG 关键点定位 → 224×224 掌心 ROI → `MobileNetV2-GDC (14×14)` 特征 → 已录入模板匹配。** 手机取景提示使用本地 MediaPipe Web，后端使用自训 DFG 独立裁剪。

## 当前进度

- 电脑控制台、手机采集页、二维码配对、双端同步、三张照片录入、PCA 特征分布可视化和人员管理已实现。
- DFG 定位模型、当前正式特征模型 **`MobileNetV2-GDC (14×14)`（ImageNet 预训练 + 跨光照强增强）**、历史基线 `MobileFaceNet` 及配套报告均已入库，普通 Git 克隆会一并取得。
- 留出 40 人测试集终评：官方 ROI 标准配对准确率 **`99.13%`**（全量 63.2 万负对华为 EER **`0.78%`**、小米 **`0.70%`**）；40 手开集 1:N 在阈值 `0.431` 下达到 **本人通过率 `98.00%`、陌生人误认 `0.00%`**；全量 1,600 张测试原图端到端自动裁剪配对准确率 **`97.58%`**；CPU 单帧提特征 `32.4 ms`。完整消融与测试条件见[实验报告](docs/experiment-report.md)。
- 当前待办：用新正式模型完成真机录入、本人识别与陌生人识别实测联调，并视需要以 120 人全量原图升级定位器。

## 快速启动

在 Windows 电脑上，**uv 和 Miniconda 任选一种**。两种方式共用 [`pyproject.toml`](pyproject.toml) 中的应用依赖，使用 Python 3.12 和 CPU 版 PyTorch。所有命令都在仓库根目录执行。

首次安装时，最后一条命令会准备手机取景模型 `artifacts/hand_landmarker.task`，已有该文件时会跳过下载。日常录入和识别无需准备训练数据 `MPDv2/`。

### 方式一 · uv

在 PowerShell 中运行。uv 根据 [`.python-version`](.python-version) 选择 Python，按 [`uv.lock`](uv.lock) 在项目内创建 `.venv` 并安装依赖。

```powershell
uv sync
uv run python -m experiments.download_landmarker
```

### 方式二 · Miniconda

在开始菜单打开 **Anaconda PowerShell Prompt**，进入仓库根目录。首次运行以下命令。已有 `PalmVerify` 环境时，在新终端将第一行改为 `conda env update -f environment.yml`。

```powershell
conda env create -f environment.yml
conda activate PalmVerify
python -m pip install -r requirements.txt
python -m experiments.download_landmarker
```

先激活再安装依赖。[`environment.yml`](environment.yml) 会在激活时隔离用户目录中的 Python 包，[`requirements.txt`](requirements.txt) 选择 CPU 版 PyTorch 并引用项目依赖。

### 日常启动

uv 直接执行下表命令。Miniconda 每次新开终端先执行 `conda activate PalmVerify`。拉取代码后需要更新依赖时，见[环境维护](docs/development.md#环境维护)。

| 使用场景 | uv | Miniconda 已激活 `PalmVerify` |
| --- | --- | --- |
| 本机查看控制台或用电脑摄像头 | `uv run palmverify --no-tunnel` | `palmverify --no-tunnel` |
| 手机扫码，启动已配置的隧道 | `uv run palmverify` | `palmverify` |

启动后电脑自动打开 [本机控制台](http://127.0.0.1:8000)。使用电脑摄像头时，点击右侧「电脑摄像头采集」即可在新标签页拍摄。

**手机扫码前的准备**

1. 首次使用，复制 `demo.example.json` 为 `demo.json`。已有本地配置时编辑现有文件。
2. 按[双端使用与配对](docs/phone-console.md#域名与隧道配置教程)准备 Cloudflare Named Tunnel，将 `cloudflared.exe` 放到 `artifacts/tools/`，填写自己的 `public_url` 和 `tunnel_name`。
3. 核对本地配置的 `checkpoint`、`detector`、`calibration` 与示例一致，按表中「手机扫码」一行启动。手机用独立 Chrome 或 Safari 打开右侧二维码，后端重启后重新扫码。

已录入人员及掌纹模板保存在本地 SQLite 中。详细操作见[录入与识别](docs/phone-console.md#录入与识别)。

一键启动器与示例配置默认使用阈值 `0.43`（对应新模型验证集 `2%` 陌生人误认档，在 40 手留出测试集实测 **98.0% 本人通过、0.0% 陌生人误认**；验证集 `1%` 严格档为 `0.447`，测试集 `97.25%` 通过、零误认）。阈值依据见[实验报告](docs/experiment-report.md#64-最终胜出模型exp-2留出测试集终评)与[数据与评估](docs/data-and-evaluation.md#实时识别)。切换模型后，重新采集该模型版本下的人员模板。

## 仓库怎么读

| 路径 | 职责与入口 |
| --- | --- |
| [docs/](docs/README.md) | 文档导航：架构、数据、训练、云端操作和手机使用 |
| `src/palmverify/` | 应用服务、配对会话、模板存储和启动器 |
| `src/palmverify/vision/` | DFG、MediaPipe、MobileFaceNet、DINOv2、LBP 及共享预处理 |
| `web/` | 电脑控制台、手机采集页、本地 MediaPipe Web 与头像资源 |
| `experiments/` | 数据清单、两阶段训练及离线评估；脚本索引见[开发指南](docs/development.md#实验入口) |
| [artifacts/](artifacts/README.md) | 模型、标定报告、实验产物、运行工具和本地数据库 |
| `MPDv2/` | 本地 MPD 2.0 数据，目录及照片用途见[数据与评估](docs/data-and-evaluation.md#本地资料) |
| [reference/](reference/README.md) | 课程 Python 与 MATLAB 参考源码 |
| `demo.example.json` / `demo.json` | 共享启动示例 / 本机私有配置 |
| [AGENTS.md](AGENTS.md) | Agent 与组员的任务入口、修改和验证约定 |

组员从[文档导航](docs/README.md)选择阅读路线。

## 参考资料

[课程项目](https://cslinzhang.github.io/home/CV/Projects/palmprint.htm) · [DeepMPV+ 论文](https://arxiv.org/pdf/2003.13266) · [MPD 2.0 数据集](https://cslinzhang.github.io/MobilePalmPrint/)
