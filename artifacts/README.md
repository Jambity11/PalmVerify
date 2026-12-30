# 模型与实验产物

从[项目导读](../README.md)启动应用；模型结构见[系统架构](../docs/architecture.md)，训练方法见[两阶段模型训练](../docs/training.md)。

## 当前正式模型

| 路径 | 用途 | Git 管理 |
| --- | --- | --- |
| `dfg_detector.pt` | DFG / ResNet18-FPN 掌心关键点定位权重 | 是 |
| `dfg_detector_report.json` | 定位、裁剪重叠度与失败率报告 | 是 |
| `mobilenetv2_gdc/best.pt` | **当前正式特征权重**（第 38 轮 ImageNet 预训练 `MobileNetV2-GDC 14×14` + 强增强） | 是 |
| `mobilenetv2_gdc/capture_report.json` | 当前正式模型在全量 1,600 验证 / 1,600 测试原图上的标定报告，启动时校验指纹 | 是 |
| `mobilenetv2_gdc/capture_report.enrollment.json` | 三张录入同手检查的验证阈值、测试结果与模型指纹 | 是 |
| `mobilenetv2_gdc/capture_report.matching.json` | M1 三模板匹配阈值、模型指纹和验证计数 | 是 |
| `mobilenetv2_gdc/roi_report.json` | 当前正式模型官方 ROI 标准配对评估 | 是 |
| `mobilenetv2_gdc/extended_benchmark.json` | 当前正式模型跨机型（63.2 万负对）与 40 手开集 1:N 完整基准 | 是 |
| `mobilenetv2_gdc/train.log` | 当前正式模型 40 轮训练日志 | 是 |
| `mobilefacenet/` | 一代自训 `MobileFaceNet` 权重、报告与日志（保留作历史对照基线） | 是 |
| `hand_landmarker.task` | 手机实时取景的 MediaPipe 模型，可由下载脚本生成 | 本地 |
| `tools/cloudflared.exe` | 手机 HTTPS 入口所需的隧道客户端 | 本地 |

正式应用默认配置三项：`checkpoint=artifacts/mobilenetv2_gdc/best.pt`、`detector=artifacts/dfg_detector.pt`、`calibration=artifacts/mobilenetv2_gdc/capture_report.json`。后端自动选择定位器时也优先使用已有的 `dfg_detector.pt`；显式配置方便确认当前组合。

部署时将同目录的 `capture_report.matching.json` 和 `capture_report.enrollment.json` 一起复制。前者启用[逐张匹配](../docs/matching-study.md)，缺失时按原有融合模板和 0.431 识别阈值运行。后者负责录入。服务使用其验证集阈值检查三张录入照，并核对模型指纹、裁剪版本和数据清单。缺少配套文件时沿用原报告的配对阈值检查录入。复现流程见[三张照片的录入检查](../docs/data-and-evaluation.md#三张照片的录入检查)。

## 按需保留的本地产物

| 路径 | 内容与处理方式 |
| --- | --- |
| `mpd_roi.csv` | 固定的受试者划分清单；训练、复现和成绩对照时保留 |
| `*.sqlite3` | 已录入人物与特征模板；由 `demo.json` 的 `database` 指定，清理前单独备份 |
| `mpd-demo-10.json`、`*.pca.json` | 本机演示录入清单及可选的二维投影文件。重建方法见[掌纹特征分布](../docs/phone-console.md#掌纹特征分布)。 |
| `dinov2-small/`、`dinov2-capture*.json` | 早期 DINOv2 对照模型和报告；需要运行对照时显式选择相应 MediaPipe 定位器 |
| `ccnet/` | 历史 CCNet 权重、报告与实现核对材料，供后续对照研究；重新运行前准备适配代码及依赖 |
| `ccnet/eval-deps/` | 此前安装在项目内的实验依赖；结束该实验后可清理，需要时按环境记录重新安装 |
| `lbp_baseline.json` | LBP 基线结果，课程报告对照材料 |
| `raw-crop-check.jpg`、`roi-crop-comparison.png` | 本地裁剪检查图 |
| `roi_cache_224/`、`dfg_cache/` | 训练脚本从原数据生成的缩放缓存，可重建 |
| `runs/<实验名>/` | 后续模型实验各自的权重、日志和报告 |
| `*.tar` | 按需生成的上传包；源数据与代码保存好后可清理 |

部分历史文件仅在已有开发机上存在。早期 `mobilefacenet-check/`、`mobilefacenet-smoke/` 及上传快照已在本机清理；脚本运行时可能再次创建。

## 新实验的保存方式

现有正式模型路径由启动配置引用，保留原位。新实验使用独立运行目录，例如：

```text
artifacts/runs/roi-augmentation/
├── dfg_detector.pt
├── dfg_detector_report.json
└── mobilenetv2_gdc/
    ├── best.pt
    ├── last.pt
    ├── train.log
    ├── roi_report.json
    └── capture_report.json
```

记录数据清单指纹、模型指纹、裁剪版本及命令。确认新组合后，在本地 `demo.json` 指向对应文件。模型切换后重新采集人员模板。

`.gitignore` 仅放行本页和当前正式模型、报告，以及共享的 DINOv2 报告。新增正式产物时有选择地调整忽略规则；数据集、缓存、上传包和人员数据库在本地管理。
