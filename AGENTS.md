# PalmVerify 仓库协作指南

先读 [项目导读](README.md) 确认课程目标和当前进度，再按任务查阅下面的文档。

| 任务 | 从哪里开始 |
| --- | --- |
| 处理数据、训练或评估 | [数据与评估](docs/data-and-evaluation.md)，再看[开发指南](docs/development.md)。 |
| 修改定位、裁剪或匹配 | [系统架构](docs/architecture.md)的视觉流程，再看[数据与评估](docs/data-and-evaluation.md)的对应评估入口。 |
| 修改手机端、服务端或模板存储 | [系统架构](docs/architecture.md)的登记和验证流程，再看[双端使用与配对](docs/phone-console.md)的会话与接口入口。 |
| 整理文档 | [文档导航](docs/README.md)，找到负责该主题的页面。 |
| 管理权重、报告、缓存或数据库 | [模型与产物说明](artifacts/README.md)，核对文件用途和配置引用。 |
| 设计或审查网页界面 | [双端使用与配对](docs/phone-console.md)了解交互流程，再看[开发指南](docs/development.md)中的前端入口。 |

## 当前基准

- 后端正式组合为 `artifacts/dfg_detector.pt` + `artifacts/mobilenetv2_gdc/best.pt`，配套标定报告为 `artifacts/mobilenetv2_gdc/capture_report.json`、`capture_report.enrollment.json` 和 `capture_report.matching.json`。
- 手机实时引导使用本地 MediaPipe Web，后端独立执行 DFG 裁剪；调试展示以后端实际 ROI 为准。
- 模型和配套报告已入库。应用默认保留每只手的三份特征，逐张比较取最高分。评估改动前先看[匹配与拒识实验](docs/matching-study.md)，区分历史平均模板与当前方案。

## 工作约定

- 新增项目代码放进 `src/palmverify/`、`experiments/` 或 `web/`。`reference/` 存放课程参考源码，`MPDv2/` 存放本地数据。
- 离线实验和服务端共享预处理与匹配逻辑。修改裁剪、特征或打分方式后，在验证集重新标定阈值，再报告测试集结果。
- 修改数据划分、配对规则或阈值选择规则时，同步更新数据文档，并记录对已有实验可比性的影响。
- 根据实际改动做必要验证。接口、数据格式或运行命令变化时，更新对应文档。数学公式首次出现前先解释每个符号。
- 后续模型实验使用 `artifacts/runs/<实验名>/` 独立保存，保留当前正式模型和报告；新模型组合在验证集重新标定后再接入应用。
- `demo.example.json` 提供共享配置，`demo.json` 保存本机域名、隧道和数据库路径。清理产物前核对引用并保留已录入人员数据。
- 应用开发在主题分支推进，完成必要验证后通过 PR 合入 `main`。用 `git branch --show-current` 查看当前分支。
