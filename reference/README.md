# 课程参考源码

本目录保存老师提供的源码，供理解论文、数据标注和官方 ROI 几何。项目实现集中在 [`src/palmverify/`](../src/palmverify/) 与 [`experiments/`](../experiments/)。

| 文件 | 用途 |
| --- | --- |
| [DeepMPV+.py](DeepMPV%2B.py) | 原方案定位、ROI 处理及特征推理的参考脚本 |
| [MarkToolForPalmprintPoint/](MarkingPointAndGenerateDataset%20V2/MarkToolForPalmprintPoint/README.md) | MATLAB 手工参照点标注工具，标注结果写入 MAT |
| [generateROI.m](MarkingPointAndGenerateDataset%20V2/generateROI.m) | 根据原图和 MAT 参照点生成掌心 ROI，是当前 DFG 裁剪几何的参考 |
| [generateAnnoationsLabels.m](MarkingPointAndGenerateDataset%20V2/generateAnnoationsLabels.m) | 从原图标注生成带增强的检测数据和 XML 标签 |

当前两阶段模型训练和在线应用均通过 Python 运行。阅读照片、MAT、ROI 与检测集的关系，从[数据与评估](../docs/data-and-evaluation.md)开始；修改当前实现，从[开发指南](../docs/development.md)进入。
