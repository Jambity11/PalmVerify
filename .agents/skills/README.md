# 项目级界面设计技能

这组技能用于 PalmVerify 电脑工作台和手机采集页的设计、实现与审查。从[项目导读](../../README.md)和[系统架构](../../docs/architecture.md)了解当前应用，再按下面的任务选择技能。

## 技能索引

| 技能 | 适用任务 |
| --- | --- |
| [better-layout](better-layout/SKILL.md) | 页面拆分、信息层级、分组、留白、对齐和响应式布局 |
| [better-writing](better-writing/SKILL.md) | 按钮文案、拍摄提示、录入流程、错误和空状态 |
| [better-typography](better-typography/SKILL.md) | 中文界面的字号层级、行距、文字换行和动态数值 |
| [better-colors](better-colors/SKILL.md) | 蓝色主题、语义颜色、状态区分和对比度 |
| [better-ui](better-ui/SKILL.md) | 圆角、图标、阴影、按钮反馈和动画细节 |
| [better-accessibility](better-accessibility/SKILL.md) | 触控区域、键盘操作、弹窗焦点、表单和动态状态提示 |
| [better-interface](better-interface/SKILL.md) | 显式发起的综合界面审查，统一组织上述六个领域的检查 |

技能同时适用于现有 HTML / CSS / JavaScript 和后续组件化前端。采用项目已有技术栈、用户明确的视觉偏好和实际操作流程。综合审查通过 `$better-interface` 显式调用，其余技能按任务需要选择。安装后可在下一轮任务中发现和使用。

## 来源与许可

- 来源仓库：[WALKERKILLER/mobilegs-studio](https://github.com/WALKERKILLER/mobilegs-studio)。
- 固定来源提交：`4b8ee59ef9b0ddf03813dd26a811f1ce8097039f`，对应来源的 `dev` 分支快照。
- 原路径：[.agents/skills/](https://github.com/WALKERKILLER/mobilegs-studio/tree/4b8ee59ef9b0ddf03813dd26a811f1ce8097039f/.agents/skills)。
- 七个技能目录连同参考文档和 `agents/openai.yaml` 原样复制，许可声明见 [LICENSE.mobilegs-studio.txt](LICENSE.mobilegs-studio.txt)。

来源还包含 `material-3`、`repo-decisions`、`repo-governance`、`repo-review`。Material 3 偏向 Android / Compose 设计体系；三个仓库流程技能引用来源的决策目录、审查约定和脚本，当前选择导入通用界面技能。

## 来源项目的前端参考

来源 `admin/` 使用 React 19.2、TypeScript 5.9、Vite 7.2、Tailwind CSS 4.1、shadcn/ui（Radix UI）及 Lucide 图标。版本号为其 `package.json` 声明范围；依赖安装结果由来源锁文件决定。

`App.tsx` 提供可折叠侧栏和概览、节点、场景、向导四个视图，以 React 状态切换页面，并按需打开表单弹窗和详情侧栏。颜色通过 CSS 语义变量管理，支持系统、浅色和深色主题。其 FastAPI 后端与 Flutter 手机端分别放在 `server/` 和 `mobile/`。

后续可参考其“应用外壳 + 按任务拆分页面 + 共享组件 + 按需展开详情”的组织方式。PalmVerify 的视觉模型、模板存储和手机配对流程继续由本项目的架构文档管理。
