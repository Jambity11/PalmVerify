# PalmVerify 文档导航

先读[项目导读](../README.md)，确认当前主流程、模型和启动方式，再按任务继续。

## 阅读路线

| 目标 | 建议顺序 |
| --- | --- |
| 第一次加入项目 | [项目导读](../README.md) → [系统架构](architecture.md) → [开发指南](development.md) |
| 运行电脑和手机应用 | [双端使用与配对](phone-console.md) → [模型与产物说明](../artifacts/README.md) |
| 分配或接收团队固定域名 | [团队固定域名教程](team-named-tunnel.md) |
| 准备课程汇报和现场演示 | [汇报提纲与实验分析](presentation-guide.md) → [实验报告](experiment-report.md) |
| 了解最终匹配算法与阈值 | [匹配与拒识实验](matching-study.md) → [数据与评估](data-and-evaluation.md#实时识别) |
| 看模型训练效果 | [实验报告](experiment-report.md) → [数据与评估](data-and-evaluation.md) |
| 训练或改进模型 | [数据与评估](data-and-evaluation.md) → [两阶段模型训练](training.md) → [云端运行](deployment.md) |
| 修改手机、API 或存储 | [系统架构](architecture.md) → [开发指南](development.md) → [双端使用与配对](phone-console.md#模块与接口) |
| 改进工作台或手机界面 | [双端使用与配对](phone-console.md) → [开发指南](development.md) |
| Agent 接手任务 | [仓库协作指南](../AGENTS.md) → 对应主题文档 |

## 文档各管什么

- [系统架构](architecture.md)：双端分工、在线数据流、视觉模块与状态存储。
- [数据与评估](data-and-evaluation.md)：照片和标注用途、固定划分、配对规则、阈值和成绩口径。
- [两阶段模型训练](training.md)：DFG 和 MobileNetV2-GDC 的训练、评估与续训命令。
- [云端运行](deployment.md)：AutoDL 文件准备、SSH 上传、任务运行和结果取回。
- [双端使用与配对](phone-console.md)：本地配置、二维码、录入识别、网络排查和会话接口。
- [开发指南](development.md)：代码位置、实验入口、分支和必要验证。
- [实验报告](experiment-report.md)记录定位模型和特征模型的训练对照。
- [匹配与拒识实验](matching-study.md)说明三模板方案、阈值标定、结果表与复现命令。
- [课程汇报提纲](presentation-guide.md)按展示顺序串联算法、实验与现场演示。
- [模型与产物说明](../artifacts/README.md)：正式权重、历史对照、缓存、数据库和清理建议。
- [课程参考源码](../reference/README.md)：Python 推理脚本与 MATLAB 数据生成工具的用途。

修改时优先更新负责该主题的文档，并从相关页面链接过去。当前进度和默认启动入口统一写在项目导读，详细成绩以对应实验报告为准。
