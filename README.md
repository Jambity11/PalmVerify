# PalmVerify · 手机掌纹识别系统

用手机拍摄掌心，电脑完成掌纹识别。已录入的手掌通过匹配后，手机和电脑会同时显示姓名与手别。相似度低于阈值时，系统提示未匹配。

[快速启动](#快速启动) · [手机配对](docs/phone-console.md) · [算法流程](docs/architecture.md#视觉流程) · [训练与评估](docs/experiment-report.md) · [匹配实验](docs/matching-study.md) · [全部文档](docs/README.md)

![PalmVerify 电脑工作台与手机首页](docs/assets/workbench-and-phone.png)

**录入**　电脑或手机新建档案，选定左手或右手。手机分三次点快门，每拍完一张就能返回清单拍下一张。后台并行处理上传和特征提取，三张通过同手检查后保存。

**识别**　手机点「开始识别」，对准掌心。手机上的 MediaPipe 负责取景提示，电脑用自训 DFG 模型独立定位并裁出 224×224 的掌心区域。MobileNetV2-GDC 提取 512 维特征，系统逐张比对已录入的三份模板，按最高分和识别阈值判断身份。

## 快速启动

在 Windows 电脑上，**uv 和 Miniconda 任选一种**。两种方式共用 [`pyproject.toml`](pyproject.toml) 中的应用依赖，使用 Python 3.12 和 CPU 版 PyTorch。所有命令都在仓库根目录执行。

首次安装时，最后一条命令会准备手机取景模型 `artifacts/hand_landmarker.task`，已有该文件时会跳过下载。日常录入和识别无需准备训练数据 `MPDv2/`。

### 方式一 · uv

在 PowerShell 中运行。uv 根据 [`.python-version`](.python-version) 选择 Python，按 [`uv.lock`](uv.lock) 在项目内创建 `.venv` 并安装依赖。

```powershell
uv sync --locked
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

启动后电脑自动打开[本机控制台](http://127.0.0.1:8000)。在顶部「设备连接」中可打开电脑摄像头采集页。工作台同页显示识别、最近记录、特征分布和人员库。

**手机扫码前的准备**

1. 首次使用，复制 `demo.example.json` 为 `demo.json`。已有本地配置时编辑现有文件。
2. 按[双端使用与配对](docs/phone-console.md#域名与隧道配置教程)准备 Cloudflare Named Tunnel，将 `cloudflared.exe` 放到 `artifacts/tools/`，填写自己的 `public_url` 和 `tunnel_name`。
3. 核对本地配置的 `checkpoint`、`detector`、`calibration` 与示例一致，按表中「手机扫码」一行启动。手机用独立 Chrome 或 Safari 扫描当前识别区的二维码，也可在顶部「设备连接」中打开二维码。后端重启后重新扫码。

首次启动时人员库为空，图中为演示数据。人员信息和掌纹模板保存在电脑本地的 SQLite 数据库中。详细操作见[录入与识别](docs/phone-console.md#录入与识别)。

启动器和 API 默认读取 `capture_report.matching.json`，从验证集标定报告读取三模板识别阈值。同版模型的既有融合模板仍可用，重录后启用逐张匹配。旧版 `demo.json` 请按[升级说明](docs/phone-console.md#一键启动)更新权重和报告路径，移除旧的 `identify_threshold`。旧档案保留，切换模型后需要重新录入掌纹。详见[阈值依据](docs/data-and-evaluation.md#实时识别)。

## 实验结果

在 MPD 2.0 上按人员划分训练集、验证集和测试集，分别为 120、40 和 40 人。下表的两组实验各登记 40 只手。本人通过要求姓名、手别均正确且分数达到阈值。

| 测试条件 | 本人正确通过 | 未登记者被误认 |
| --- | ---: | ---: |
| [华为官方 ROI，平均模板](docs/experiment-report.md) | 392 / 400（98.00%） | 0 / 400（0.00%） |
| [原图经 DFG 裁剪，三模板逐张匹配](docs/matching-study.md) | 763 / 800（95.38%） | 12 / 800（1.50%） |

第二组用华为照片录入，用华为和小米照片查询。未登记的 800 次尝试包含 60 次裁剪失败，按成功裁剪的 740 次统计，误认率为 1.62%。两组的输入和查询范围不同。应用选型参考了测试结果，还需用新参与者做独立验证。

## 仓库怎么读

| 路径 | 职责与入口 |
| --- | --- |
| [docs/](docs/README.md) | 文档导航：架构、数据、训练、云端操作和手机使用 |
| `src/palmverify/` | 应用服务、配对会话、模板存储和启动器 |
| `src/palmverify/vision/` | DFG、MediaPipe、MobileNetV2-GDC、MobileFaceNet、DINOv2、LBP 及共享预处理 |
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
