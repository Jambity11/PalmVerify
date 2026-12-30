# 两阶段模型训练

当前正式模型和报告已随仓库提供，运行应用从[项目导读](../README.md)开始。本页用于复现与后续改进实验；数据用途和评估规则见[数据与评估](data-and-evaluation.md)，AutoDL 上传见[云端运行](deployment.md)。

## 数据与输出准备

从仓库根目录执行，安装 `.[training,capture]`。GPU 服务器使用所在环境的 CUDA 版 PyTorch。DFG 训练直接读取 JPG 和 MAT，SciPy 用于解析 MAT。

本地默认路径：

- 官方 ROI：`MPDv2/generations/2-ROI verification/ROI/`
- 原图和 MAT：`MPDv2/original palms/PalmSet/PalmSet/`
- 固定划分：`artifacts/mpd_roi.csv`

首次准备数据清单：

```powershell
python -s -m experiments.prepare_mpd
```

已有清单时沿用，确认模型与报告中的清单指纹一致。下面使用 `artifacts/runs/reproduce/` 保存新产物，现有正式模型继续保留。

## 1. 训练定位模型 DFG

```powershell
python -s -m experiments.train_detector --device cuda --epochs 45 --batch-size 32 --output artifacts/runs/reproduce/dfg_detector.pt --report artifacts/runs/reproduce/dfg_detector_report.json
```

输入原图，MAT 提供参照点；网络输出三个关键点热图。脚本使用训练集增强、验证集选最佳轮次，结束后输出原始分辨率的验证及测试结果。首次尝试加载 ImageNet ResNet18 骨干；日志会记录是否成功，供复现实验核对。

缓存默认写入 `artifacts/dfg_cache/`，可用 `--cache-dir` 指定。原图在其他位置时追加 `--raw-dir 路径`。

## 2. 训练正式特征模型 MobileNetV2-GDC

```powershell
python -s -m experiments.train --device cuda --arch mobilenetv2_gdc --pretrained --preprocess none --aug-profile strong --optimizer sgd --learning-rate 0.04 --backbone-lr-scale 0.3 --weight-decay 5e-4 --epochs 40 --warmup-epochs 3 --margin-delay-epochs 1 --margin-warmup-epochs 5 --batch-size 64 --run-dir artifacts/runs/reproduce/mobilenetv2_gdc
```

输入官方 ROI，按人物和手别区分身份。训练配置为镜像身份扩充、几何与光照增强、SGD、3 轮学习率预热和余弦学习率衰减。每轮验证，按 FAR 与 FRR 的平均值选择最佳轮次。Exp 2 使用 ImageNet 预训练骨干，骨干学习率为新层的 30%，最佳模型为第 38 轮，当前复现以自己的验证记录为准。

- `best.pt`：验证表现最佳，评估和推理使用。
- `last.pt`：最近一轮的完整训练状态，续训使用。
- `roi_cache_224/`：默认放在 `artifacts/` 下的缩放图缓存，训练时预载到内存。

续训使用相同数据与参数，追加 `--resume`：

```powershell
python -s -m experiments.train --device cuda --arch mobilenetv2_gdc --pretrained --preprocess none --aug-profile strong --optimizer sgd --learning-rate 0.04 --backbone-lr-scale 0.3 --weight-decay 5e-4 --epochs 40 --warmup-epochs 3 --margin-delay-epochs 1 --margin-warmup-epochs 5 --batch-size 64 --run-dir artifacts/runs/reproduce/mobilenetv2_gdc --resume
```

按需要将终端输出保存为该运行目录的 `train.log`。内存或显存不足时调整批大小，并在新实验记录中注明。

## 3. 评估官方 ROI 和原图流程

```powershell
python -s -m experiments.evaluate --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --output artifacts/runs/reproduce/mobilenetv2_gdc/roi_report.json
python -s -m experiments.evaluate_benchmark --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --include-test --output artifacts/runs/reproduce/mobilenetv2_gdc/extended_benchmark.json
python -s -m experiments.evaluate_capture --device cuda --checkpoint artifacts/runs/reproduce/mobilenetv2_gdc/best.pt --detector artifacts/runs/reproduce/dfg_detector.pt --benchmark artifacts/runs/reproduce/mobilenetv2_gdc/extended_benchmark.json --output artifacts/runs/reproduce/mobilenetv2_gdc/capture_report.json
python -s -m experiments.evaluate_enrollment --model-dir artifacts/runs/reproduce/mobilenetv2_gdc --detector artifacts/runs/reproduce/dfg_detector.pt --output artifacts/runs/reproduce/mobilenetv2_gdc/capture_report.enrollment.json
```

验证集用于选阈值。候选方案筛选时先去掉 `--include-test`，确定模型后再运行完整测试。原图报告借助 `--benchmark` 核对模型和数据清单，写入官方 ROI 验证集的一对多阈值。三张录入检查单独标定。原图流程还报告裁剪失败率，以及相同照片对上自动 ROI 和官方 ROI 的差异。使用独立输出目录可保留实验之间的可比性。

## 4. 一代 MobileFaceNet 对照流水线

定位模型准备好后，可以串联特征训练、官方 ROI 评估和原图标定：

```powershell
python -s -m experiments.run_pipeline --device cuda --roi-dir "MPDv2/generations/2-ROI verification/ROI" --raw-dir "MPDv2/original palms/PalmSet/PalmSet" --detector artifacts/runs/reproduce/dfg_detector.pt --run-dir artifacts/runs/reproduce/mobilefacenet --epochs 70 --batch-size 64 --learning-rate 0.05
```

该入口负责特征模型相关步骤，DFG 由第 1 步独立训练。复现 Exp 2 使用第 2、3 步的独立命令；断点恢复追加 `--resume`。

## 5. 接回应用

将本地 `demo.json` 的 `checkpoint`、`detector`、`calibration` 指向本次实验的对应文件。识别阈值按独立验证结果设置。重新启动后，为新模型版本重新录入人员；操作见[双端使用与配对](phone-console.md)。

应用的 M1 识别阈值来自[三模板实验](matching-study.md)。复训后需单独生成对应权重的匹配报告。新特征或裁剪配置在自己的验证集重新选择阈值，记录本人通过与陌生人误认表现。
