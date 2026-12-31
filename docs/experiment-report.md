# Palmprint recognition experiments

The project evaluates three decisions separately. Can the detector place the crop consistently? Does the encoder distinguish hands across sessions and devices? Can the matcher reject an unknown hand while identifying an enrolled hand?

See [data and metrics](data-and-evaluation.md) for the participant split and [training](training.md) for the commands. The [matching study](matching-study.md) covers the final scoring rule.

## Palm localization

The DFG detector uses ResNet18-FPN to predict three heatmaps from a padded 256 × 256 image. Training used 2,234 annotated photos. We applied rotation, translation, scale changes, mirroring, lighting changes and blur. Synthetic backgrounds supplied negative examples. The cropper aligns the palm before sampling a 224 × 224 patch.

| Early Huawei subset | Initial MediaPipe | Revised geometry | DFG |
| --- | ---: | ---: | ---: |
| Failed crops out of 440 photos | 78 | 49 | 0 |
| Mean overlap with annotated ROI | 0.7042 | 0.8421 | 0.8657 |

Only 438 photos had matching annotations for geometry. Overlap measures agreement with the course cropping convention. Different landmark definitions can favor different crop geometries. Downstream results also depend on which geometry the encoder saw during training.

[Detector report](../artifacts/dfg_detector_report.json) · [DFG and official crop comparison](assets/dfg_vs_official_comparison.jpg) · [ROI overlays](assets/roi_overlay_comparison.jpg)

## Encoder training

We trained on 9,600 official ROIs from 120 participants. Each hand and its mirror have distinct training labels. ArcFace trains the network to discriminate these classes with an angular margin. The classifier is removed from the inference path. MobileNetV2 retains a 14 × 14 feature map. A global depthwise convolution (GDC) learns spatial weights per channel before the 512-dimensional projection.

### Validation results

Each encoder used its own calibrated threshold. The table reports correct identification and acceptance (DIR) at two validation false accept targets. The official Huawei ROI protocol enrolled 40 hands and used the mean of three normalized features, normalized again. The automatic-crop column measures the corresponding DFG validation protocol.

| Model and training strategy | Official ROI, 1% target | Official ROI, 2% target | DFG, 2% target |
| --- | ---: | ---: | ---: |
| MobileFaceNet, basic augmentation | 63.00% | 71.50% | 69.75% |
| Exp 1, MobileNetV2-GDC from scratch, strong augmentation | 82.75% | 87.50% | — |
| **Exp 2, ImageNet initialization, strong augmentation** | **92.00%** | **93.00%** | **90.00%** |
| Exp 3, Exp 2 with local illumination normalization | 85.75% | 89.25% | — |
| Exp 4, further training on automatic DFG crops | 88.50% | 90.00% | 85.75% |

![Correct identification and acceptance at the 1% validation target](assets/training-comparison.svg)

Pairwise equal error rate (EER) describes the operating point where false accepts and false rejects are closest. Lower values are better. Each column uses the first device for session 1 and the second device for session 2.

| Validation EER | Huawei → Huawei | Xiaomi → Xiaomi | Huawei → Xiaomi | Xiaomi → Huawei | Automatic Huawei crops |
| --- | ---: | ---: | ---: | ---: | ---: |
| MobileFaceNet | 1.10% | 1.69% | 1.75% | 1.39% | 3.30% |
| Exp 1 | 2.20% | 3.19% | 2.42% | 2.29% | — |
| Exp 2 | 1.11% | 1.04% | 1.13% | 0.95% | 2.49% |
| Exp 3 | 1.45% | 1.08% | 1.04% | 1.76% | — |
| Exp 4 | 1.13% | 1.09% | 1.25% | 0.95% | 2.32% |

**Why Exp 2?** With the architecture and augmentation held fixed, ImageNet initialization raised DIR by 5.5 percentage points at the 2% target. The chosen run trained for 40 epochs and selected epoch 38. The model has about 3.13 million parameters. A recorded CPU time of 32.37 ms covers feature extraction alone.

**Illumination and fine-tuning.** Extra normalization reduced DIR on this split. A separate controlled-lighting experiment would help isolate its effect. For Exp 4 the frozen detector extracted 9,446 usable ROIs from 9,600 training photos. Additional training reduced automatic-crop pair EER by 0.17 percentage points while open-set DIR fell by 4.25 points. The application prioritizes identification and rejection. These results alone leave the cause of the decline open.

## Test results for Exp 2

The true accept rate (TAR) measures the share of genuine pairs accepted at a specified FAR. The area under the ROC curve (AUC) summarizes discrimination across thresholds.

| Official ROI pairs | EER | Accuracy at EER | AUC | TAR at 1% FAR | TAR at 0.1% FAR | TAR at 0.01% FAR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Huawei → Huawei | 0.78% | 99.22% | 0.99973 | 99.38% | 97.35% | 91.46% |
| Xiaomi → Xiaomi | 0.70% | 99.30% | 0.99975 | 99.39% | 97.29% | 89.45% |
| Huawei → Xiaomi | 1.01% | 98.99% | 0.99960 | 98.98% | 96.31% | 89.80% |
| Xiaomi → Huawei | 0.75% | 99.25% | 0.99972 | 99.44% | 96.76% | 90.79% |

For open-set identification, 20 participants contributed both hands to the gallery and 20 supplied unknown queries. Each group had 400 Huawei queries. The old model ranked the correct hand first for every enrolled query, but rejected 86 of them at the stricter operating point.

| Official Huawei ROI test | MobileFaceNet, 1% target | Exp 2, 1% target | Exp 2, 2% target |
| --- | ---: | ---: | ---: |
| Correct first-ranked hand | 400/400 | 398/400 | 398/400 |
| Correct and accepted | 314/400 | 389/400 | 392/400 |
| Unknown accepted | 0/400 | 0/400 | 0/400 |

## Full-photo evaluation

With DFG on all Huawei photos, 15 of 1,600 validation photos and 30 of 1,600 test photos failed cropping. Successful test photos supplied 7,723 genuine pairs and the same number of impostor pairs. Accuracy was **97.58%** with DFG and **99.30%** using official crops of the same images. Cropping failures are reported separately. The difference of 1.72 percentage points measures the gap for this encoder and this subset.

The earlier MobileFaceNet result of 97.66% used only 440 test images and 2,200 pairs. The different input sets limit direct comparisons.

[Released encoder report](../artifacts/mobilenetv2_gdc/extended_benchmark.json) · [Full-photo calibration](../artifacts/mobilenetv2_gdc/capture_report.json) · [Baseline report](../artifacts/mobilefacenet/extended_benchmark.json) · [Training log](../artifacts/mobilenetv2_gdc/train.log)
