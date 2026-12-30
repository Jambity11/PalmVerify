# 开发指南

## 电脑工作台前端

`web/workbench/` 使用 React、TypeScript、Tailwind CSS 和 Radix Dialog。FastAPI 从 `web/workbench-build/` 提供已构建的工作台，日常运行使用项目导读中的启动命令。修改前端需要 Node.js，以下命令在仓库根目录执行。

```powershell
npm ci --prefix web/workbench
npm run build --prefix web/workbench
```

开发时，可在 API 已监听 `127.0.0.1:8000` 的情况下运行 `npm run dev --prefix web/workbench`，打开 Vite 打印的本机地址。Vite 代理复用现有 API、WebSocket 和手机采集页。同步提交变更后的构建目录，以便组员拉取后直接运行。

先读[项目导读](../README.md)和[系统架构](architecture.md)。运行应用看[双端使用与配对](phone-console.md)，训练与成绩口径看[数据与评估](data-and-evaluation.md)。

[匹配与拒识实验](matching-study.md)记录特征缓存、验证集选型、测试回放、图表生成及额外依赖。

## 环境维护

首次安装见[快速启动](../README.md#快速启动)。每个组员选一种工具即可。两个环境都以可编辑方式安装项目，修改 `src/palmverify/` 后重启应用即可生效。

| 文件 | 维护方式 |
| --- | --- |
| [pyproject.toml](../pyproject.toml) | 在这里维护 Python 依赖和 `palmverify` 命令。uv 默认安装 `demo` 组，包含 `training`、`capture`、`server` 三组依赖。 |
| [.python-version](../.python-version) 和 [uv.lock](../uv.lock) | uv 使用 Python 3.12。修改依赖后运行 `uv lock` 并一起提交锁文件，运行 `uv sync --locked` 检查锁文件与项目配置是否一致。 |
| [environment.yml](../environment.yml) | Miniconda 管理 Python 和 pip。激活 `PalmVerify` 时 `PYTHONNOUSERSITE=1` 生效，让安装和启动都使用环境内的包。 |
| [requirements.txt](../requirements.txt) | 供激活后的 pip 使用，指定 CPU 版 PyTorch 并引用项目依赖组。pip 独立解析版本，`uv.lock` 只用于 uv。 |

拉取依赖变更后，uv 用户执行 `uv sync`。Miniconda 用户激活环境后执行 `python -m pip install -r requirements.txt`。若 `environment.yml` 也有变化，先在新终端执行 `conda env update -f environment.yml`，再激活和安装。将 pip 安装放在激活之后，可以避免创建阶段读取 Windows 用户目录中同版本 Python 的包。

调整默认 Python、CPU 版 PyTorch 或应用依赖组时，同步核对两条安装路线。AutoDL 的 CUDA 环境按[云端运行](deployment.md)准备。

## 目录与代码入口

| 路径 | 职责 |
| --- | --- |
| `src/palmverify/demo.py` | 读取本地配置，一键启动 API、隧道和浏览器 |
| `src/palmverify/api.py` | FastAPI 路由、静态资源 MIME 类型、模型启动参数 |
| `src/palmverify/studio.py` | 配对凭据、WebSocket、采集任务与状态同步 |
| `src/palmverify/matching.py` | 应用与离线实验共用的相似度计算 |
| `src/palmverify/verification.py` | 单次图像处理、三模板搜索和调试预览 |
| `src/palmverify/storage.py` | SQLite 人物、头像及带版本的掌纹模板 |
| `src/palmverify/vision/dfg_detector.py` | ResNet18-FPN 定位网络、热图解码和双指缝裁剪 |
| `src/palmverify/vision/roi.py` | 统一定位裁剪入口、MediaPipe 几何及图像解码 |
| `src/palmverify/vision/deep_matcher.py` | MobileNetV2-GDC、MobileFaceNet、ArcFace 和特征预处理 |
| `src/palmverify/vision/encoders.py` | MobileNetV2-GDC / MobileFaceNet / DINOv2 的统一特征接口 |
| `src/palmverify/vision/matcher.py` | LBP 对照匹配器 |
| `web/workbench/src/`、`web/workbench-build/` | 电脑端 React 源码与随仓库发布的构建结果 |
| `web/console.*`、`web/studio.css` | 工作台构建文件缺失时的备用页面 |
| `web/scan.*`、`web/scan-people.js`、`web/camera.js` | 手机采集及本地追踪 |
| `web/session.js` | 双端请求、重连和结果展示 |
| `web/vendor/`、`web/avatars/` | 本地第三方资源与许可说明 |
| `reference/` | [课程参考源码](../reference/README.md) |
| `artifacts/` | [正式模型、实验输出和运行资料](../artifacts/README.md) |

## 实验入口

所有命令从仓库根目录运行。下文中的 `python -s -m ...` 可在已激活的 Conda 环境直接执行，uv 用户在命令前加 `uv run`。

| 模块 | 用途 |
| --- | --- |
| `experiments.prepare_mpd` | 扫描官方 ROI，生成固定受试者划分清单 |
| `experiments.train_detector` | 从原图和 MAT 训练、评估 DFG |
| `experiments.train` | 从官方 ROI 训练 MobileNetV2-GDC 等模型，使用 ArcFace |
| `experiments.evaluate` | 官方 ROI 的配对评估；省略深度权重时使用 LBP |
| `experiments.evaluate_capture` | 原图自动裁剪、同批官方 ROI 对照及阈值标定 |
| `experiments.evaluate_enrollment` | [三张录入一致性标定](data-and-evaluation.md#三张照片的录入检查)，比较同手和混手照片组合 |
| `experiments.evaluate_benchmark` | 官方 ROI 的开集识别与配对评估 |
| `experiments.matching_features` | 准备原图回放所需的特征缓存 |
| `experiments.evaluate_matching` | 验证集标定、测试集回放和 M1 报告导出 |
| `experiments.plot_matching` | 绘制[匹配实验](matching-study.md#数据和复现)对照图 |
| `experiments.compare_demo_matching` | 固定演示图库，对比三样本平均融合和逐张最高分 |
| `experiments.run_pipeline` | 串联特征训练、ROI 评估及可选原图标定；定位器需预先准备 |
| `experiments.download_landmarker` | 下载手机追踪 / MediaPipe 定位模型 |

具体训练命令见[两阶段模型训练](training.md)，AutoDL 上传和运行见[云端运行](deployment.md)。

## 分支与产物约定

- `main` 保留组员已共享的基准版本。应用开发按主题开分支，例如 `codex/workbench-and-mobile`。开发中可用 Draft PR 共享进度，完成必要检查后合并。
- 新模型实验写入 `artifacts/runs/<实验名>/`，通过 `--run-dir`、`--output` 和 `--report` 指定，保留当前正式模型与报告。
- 本机域名、隧道和数据库路径写在被忽略的 `demo.json`；共享字段及默认模型配置写在 `demo.example.json`。
- `MPDv2/`、本地数据库、缓存和上传包按本机文件管理。Git 分支共享工作目录中的这些本地资料。

## 必要验证

根据改动选择检查：文档核对链接和命令；配置核对文件路径和模型指纹；接口改动检查对应请求；视觉改动使用既定验证集重新标定。保留验证记录，按实际需要运行检查。

应用联调顺序：启动服务 → 手机扫码 → 同一只手录入三张 → 本人查询 → 未登记人员查询 → 查看两端结果与后端 ROI。新模型版本下重新采集登记模板。

## 运行 LBP 基线

```powershell
python -s -m experiments.prepare_mpd
python -s -m experiments.evaluate --output artifacts/lbp_baseline.json
```

数据划分和配对沿用[官方 ROI 评估](data-and-evaluation.md#官方-roi-评估)。

## 本地预训练 DINOv2 试跑

DINOv2-Small 使用 ViT-S/14 的 384 维预训练特征。需要该对照时安装 `.[dinov2]`，将固定版本 `ed25f3a31f01632728cabb09d1542f84ab7b0056` 的 `config.json`、`preprocessor_config.json`、`model.safetensors` 放到 `artifacts/dinov2-small/`。下载来源为 [Hugging Face 模型文件](https://huggingface.co/facebook/dinov2-small/tree/ed25f3a31f01632728cabb09d1542f84ab7b0056)。

显式指定 MediaPipe 定位器，保持对照组合一致；重新生成报告时使用独立输出：

```powershell
python -s -m experiments.evaluate_capture --dinov2 artifacts/dinov2-small --detector artifacts/hand_landmarker.task --photos-per-session 3 --output artifacts/runs/dinov2/capture_report.json
python -s -m palmverify.api --dinov2 artifacts/dinov2-small --detector artifacts/hand_landmarker.task --calibration artifacts/runs/dinov2/capture_report.json
```

旧报告来自各自记录的裁剪版本；启动一致性检查提示不匹配时，按所选组合重新标定，保留历史报告。
