# 开发指南

## 目录职责

| 路径 | 职责 |
| --- | --- |
| `src/palmverify/` | 业务流程、服务接口和模板存储。 |
| `src/palmverify/vision/` | 掌心定位、对齐、特征提取和打分。 |
| `web/` | 电脑控制台、手机刷掌页面与静态资源。 |
| `experiments/` | 准备数据、运行评估及后续模型训练。 |
| `reference/` | 课程提供的 Python 和 MATLAB 参考源码。 |
| `MPDv2/` | 本地数据集。 |
| `artifacts/` | 实验输出、权重和演示数据库。运行相关流程时按需创建。 |

## 实施顺序

1. 按[数据与评估](data-and-evaluation.md)整理样本清单、固定数据划分，先完成官方 ROI 的匹配基线。
2. 按[系统架构](architecture.md)把共享匹配器接到登记、验证和手机页面。
3. 接入自动裁剪，再进行手机整图评估和实拍演示。

## 运行 LBP 基线

从仓库根目录执行以下命令。使用 Python 3.10 或更新版本，整个实验可在 CPU 上运行。

```powershell
python -m pip install -e .
python -m experiments.prepare_mpd
python -m experiments.evaluate
```

第一条脚本命令读取解压后的 ROI 文件名，生成 `artifacts/mpd_roi.csv`。第二条读取清单，为验证和测试用到的每张图提取一次特征，写出 `artifacts/lbp_baseline.json`，其中包括阈值、配对数量、平均相似度和两种错误率。数据放在其他位置时，两个脚本都可以用 `--roi-dir` 指定存放 JPEG 的目录。

## 训练 MobileFaceNet

训练入口是 `python -m experiments.train`。本地冒烟、上传 ROI、云 GPU 正式训练、续训和取回报告的命令集中在[掌纹匹配训练](training.md)。

## 手机验证

`palmverify.vision.roi` 用 MediaPipe 找手掌参照点，`palmverify.verification` 负责登记和验证，`palmverify.api` 提供网页与接口。正式模型和自动裁剪报告准备好后，用 `python -m palmverify.api` 启动。完整运行和手机访问步骤见 [AutoDL 完整运行](deployment.md)。

## 本地预训练 DINOv2 试跑

这个实验把 MediaPipe 自动裁出的掌心交给预训练的 DINOv2 ViT-S/14，取其 384 维图像特征。

1. 下载手掌关键点模型到 `artifacts/hand_landmarker.task`：
   ```powershell
   python -s -m experiments.download_landmarker
   ```
2. 下载 [DINOv2 固定版本文件](https://huggingface.co/facebook/dinov2-small/tree/ed25f3a31f01632728cabb09d1542f84ab7b0056) 的 `config.json`、`preprocessor_config.json` 和 `model.safetensors` 到 `artifacts/dinov2-small/`（国内可把 `huggingface.co` 替换为 `hf-mirror.com`）：
   ```powershell
   New-Item -ItemType Directory -Force artifacts\dinov2-small | Out-Null
   $base = "https://huggingface.co/facebook/dinov2-small/resolve/ed25f3a31f01632728cabb09d1542f84ab7b0056"
   foreach ($f in @("config.json", "preprocessor_config.json", "model.safetensors")) {
     Invoke-WebRequest -Uri "$base/$f" -OutFile "artifacts\dinov2-small\$f"
   }
   ```

评估使用本地 PalmSet 原图和官方 ROI，每只手每个采集批次最多取前三张照片。程序在验证集标定阈值，并在测试集统计错误率（小样本协议见[数据与评估](data-and-evaluation.md#手机整图评估)）。如果本地尚未准备 `MPDv2/` 数据集、只想启动前端演示，可直接复用同版本模型对应的 `artifacts/dinov2-capture-report.json`。

在仓库根目录运行。首次配置时，创建名为 `PalmVerify` 的 Conda 环境并安装依赖。已有该环境时，从激活后运行评估或启动服务即可。

```powershell
conda create --name PalmVerify python=3.12 pip
conda activate PalmVerify
python -s -m pip install "torch==2.5.1" --index-url https://download.pytorch.org/whl/cpu
python -s -m pip install -e ".[capture,server,dinov2]" "numpy==1.26.4" "mediapipe==0.10.35" "transformers==5.5.4"
python -s -m experiments.evaluate_capture --dinov2 artifacts/dinov2-small --photos-per-session 3 --batch-size 8
python -s -m palmverify.api --dinov2 artifacts/dinov2-small
```

也可以在 VS Code 的「Python: Select Interpreter」中选择 `PalmVerify` 环境。

网页地址是 `http://127.0.0.1:8000`，首页为电脑控制台，手机经右侧常驻二维码配对进入 `/scan`。默认读取 `artifacts/dinov2-capture-report.json`，API 直接启动时模板保存在 `artifacts/dinov2-templates.sqlite3`。

## 电脑控制台与手机刷掌器

首次复制 [demo.example.json](../demo.example.json) 为本地 `demo.json`，填写自己的 HTTPS 域名和 Named Tunnel 名称。本地配置已加入 `.gitignore`。之后使用 `palmverify.demo` 一键运行后端、对应隧道并打开电脑控制台：

```powershell
conda run --no-capture-output -n PalmVerify python -s -m palmverify.demo
```

本机需要先安装服务端依赖，包含 `websockets` 和 `qrcode`：`python -s -m pip install -e ".[server]"`。手机入口为配置的 HTTPS 域名下的 `/scan`，二维码自动附加本次配对信息。域名留空时，右侧连接卡显示设置引导。完整启动、手机使用、连接排查和接口说明见[双端使用与配对](phone-console.md)。

电脑填写人物信息、下发采集任务、管理档案并显示识别结果。手机只取景与点拍摄，前端按后端几何规则绘制旋转掌心 ROI。三张照片逐张通过后自动保存；识别时每次点拍摄提交一张照片。MediaPipe JS、WASM 和模型均从本机后端加载，资源来源见[MediaPipe 素材说明](../web/vendor/mediapipe/NOTICE.md)。

主要入口是 `palmverify.studio`、`web/console.*`、`web/scan.*` 和共享的 `web/session.js` / `web/camera.js`。修改配对或状态同步前，先读[系统架构](architecture.md#实时录入和识别)。旧页面、批量录入和旧的一对一网页接口已移除。

电脑和手机通过 WebSocket 同步任务、采集进度与最近结果，推理在工作线程执行。短暂断线重连恢复当前内存任务，切换任务会作废在途旧照片。人物和特征写入 SQLite，调试原图缩略图和 ROI 仅保存在本次内存会话中。

头像使用本地 Twemoji 六款卡通形象，可上传自选照片。素材来源见[头像说明](../web/avatars/README.md)。手机待机画面使用 ImageGen 生成的 `web/palm-guide-cartoon.webp`。主屏幕入口保留 `app.webmanifest`。开发期已关闭 Service Worker 缓存，`cache-reset.js` 和注销用的 `sw.js` 负责清理旧客户端缓存。

`api.BrowserAssets` 显式设置 `.js` / `.mjs` 为 `text/javascript`、`.wasm` 为 `application/wasm`、`.css` 为 `text/css`。Windows 注册表可能将 `.mjs` 映射成 `text/plain`，因此使用固定映射保证浏览器模块加载。修改服务端资源处理后需重启后端。
