# 电脑控制台与手机刷掌器

电脑负责人员资料、采集任务、识别大屏和调试。手机扫码进入 `/scan`，本地预览掌心位置，点按钮时上传一张照片。系统的视觉模型与阈值说明见[系统架构](architecture.md)和[数据与评估](data-and-evaluation.md#实时识别)。

## 一键启动

首次使用先按[快速启动](../README.md#快速启动)选择 uv 或 Miniconda，准备应用环境和手机追踪模型 `artifacts/hand_landmarker.task`。正式 DFG、MobileFaceNet 权重与报告已入库，文件职责见[模型与产物说明](../artifacts/README.md)。

首次使用时，如果只用电脑摄像头采集，可跳过 `demo.json` 直接加 `--no-tunnel` 启动，并在右侧连接卡点击 **「电脑摄像头采集」** 打开本机 `/scan` 页；如果用手机扫码，将公共示例复制为本地配置并填写已接入 Cloudflare 的 HTTPS 域名和隧道名：

```powershell
if (-not (Test-Path demo.json)) { Copy-Item demo.example.json demo.json }
```

已有 `demo.json` 时直接编辑现有文件。该文件已加入 `.gitignore`，仓库共享 [demo.example.json](../demo.example.json)。`public_url` 可以填写 `https://palm.example.com` 这样的入口，`tunnel_name` 填自己创建的 Named Tunnel 名称（或管理员分配的隧道 UUID）。

正式模型字段与示例保持一致：

```json
{
  "checkpoint": "artifacts/mobilefacenet/best.pt",
  "detector": "artifacts/dfg_detector.pt",
  "calibration": "artifacts/mobilefacenet/capture_report.json",
  "identify_threshold": 0.43,
  "device": "cpu"
}
```

将这些字段合并到本地配置，保留自己的域名、隧道和数据库路径。旧配置中的 `dinov2` 字段在切换后移除。示例阈值用于演示，严格陌生人识别实验的阈值与成绩见[实时识别](data-and-evaluation.md#实时识别)。

之后每次在仓库根目录启动。使用 uv 时运行 `uv run palmverify`。使用 Miniconda 时先运行 `conda activate PalmVerify`，再运行 `palmverify`。

启动器读取根目录的本地 `demo.json`，加载后端，自动运行配置中的 Named Tunnel，并打开 `http://127.0.0.1:8000`。主界面右侧常驻采集连接卡，提供 **「电脑摄像头采集」** 按钮和手机配对二维码、连接状态、通道状态、复制链接、断开重配及域名设置。手机扫码或电脑打开本机采集页后，连接卡显示「采集端已连接」。

本地配置缺失或 `public_url` 留空时，电脑控制台会显示填写入口的引导，二维码区等待配置。可在右侧填写正在使用的 HTTPS 通道域名，仅对本次会话生效。长期使用时将域名和隧道名写入本地 `demo.json` 后重启，启动器会自动运行对应隧道。

保持该终端运行。按 Ctrl+C 关闭本次启动的后端与隧道。若 8000 端口已被旧服务占用，先到旧终端按 Ctrl+C 再启动。已有独立运行的 cloudflared 也建议先关闭，方便从一个终端查看本次连接状态。

`demo.json` 的 `public_url` 是已经配置 DNS 的 HTTPS 域名。`tunnel_name` 是已创建的隧道名，`database` 指定人物数据库。更换模型时一起更新 `checkpoint`、`detector` 和 `calibration`，并为新模型版本重新采集人员模板。直接运行 API 时可通过 `--public-url https://palm.example.com` 指定入口。

Cloudflare 的登录证书和隧道凭据沿用当前用户的 `.cloudflared` 目录。`demo.json` 只记录运行配置。隧道重启后域名和配对链接保持有效；后端重新启动后，电脑页面会生成新的配对二维码，手机需重新扫码。

## 录入与识别

1. 在电脑人员库点「录入人物」，填姓名、选头像，点「左手」或「右手」后开始录入。给已有人员补录或重录时，直接点左侧人物，再选相应手别。重录成功后更新原模板。
2. 手机点「开启相机」，掌心朝向镜头，自然张开手指。掌心位置、大小和角度稳定约 0.8 秒后，手机自动拍一张。每张拍完按提示稍微换个角度，或把手移开再伸回，手机会等待下一次稳定。点「暂停相机」可随时暂停采集。
3. 后端逐张定位、裁剪并检查同手一致性。合格样本的实际 ROI 同步显示在两端；前两张可点「重拍」删除后补采。第 3 张通过后自动融合特征并保存模板，然后回到识别模式。
4. 日常识别时，在手机上对准掌心并点「拍摄并识别」。电脑先显示正在处理，随后更新本次结果、相似度和阈值。未匹配时显示最高分供参考。
5. 人员库分页显示每人的左右手状态。点人物行可在图中定位该人，点旁边的「管理」可补录、重录、删除单手模板或删除人物。重录成功后更新已有模板，采集中保留原模板。

手机视频和逐帧追踪关键点留在采集端。每次录入抓拍或手动识别只上传一张 JPEG。前端绿框表示本地位置、大小、掌心角度、亮度和清晰度检查通过，后端独立复核上传照片。

拍摄按当前连接、相机、任务与 ROI 状态检查；条件变化时显示具体提示。视频分辨率变化或手机旋转后，ROI 叠加画布会重新同步尺寸。

手机本地追踪使用最长边 640 像素的画布帧，上传照片继续保留原来的最长边 1280 像素规则。追踪异常时会停止当前追踪并释放实例，再次开启相机会创建新实例。手机下方的「追踪错误详情」会显示出错阶段与原始异常文本，便于定位浏览器兼容问题。安卓建议使用独立 Chrome 打开扫码链接。

电脑的「演示模式」用大卡片展示识别结果。「工作台模式」将人员库、识别与录入、手机二维码并排显示。「查看诊断」打开独立窗口，展示同一次后端检测的关键点原图、真正输入匹配器的 224×224 ROI、Top-3 候选人和当前阈值。每位候选人按其左右手最高分排序。处理耗时可在电脑端查看。

### 掌纹特征分布

准备好 PCA 文件的电脑会在工作台中间显示散点图。每只已录入的手有一颗模板星标，同一人的双手使用相同颜色。新的录入在保存模板时会同时保存三张照片各自的二维坐标，对应图中的三个圆点。旧记录若只保存了融合模板，可以重录补上圆点。菱形是最近一次提取特征成功的识别照片。在图上滚轮缩放、拖动平移，点「复位」恢复全图。点击照片、模板星标或图例中的姓名，左侧人员库会翻到该人的页面并高亮。

查询照片沿用录入样本拟合好的两个主方向。图更新时保留当前缩放和位置。点击左侧人物或图例姓名时，视图会移到该人的星标，并标明左右手。图例优先显示普通录入的人员。图上同时显示实际匹配结果，相似度和阈值仍来自完整特征。

本地有 `artifacts/mpd-demo-10.json` 及其记录的原图时，在仓库根目录运行 `uv run python -m experiments.prepare_demo_pca` 可重新准备这张图。命令读取现有人员库，生成与数据库同名的 `.pca.json` 文件。重启服务后加载新文件。三张照片的坐标绑定录入时的 PCA 坐标轴，模型或坐标轴变更后只显示适用的数据。重录会替换星标和圆点，删除模板会同时移除对应坐标。暂未准备 PCA 文件时，录入照常保存模板，待准备好后可重录保存坐标。

手机可以通过浏览器菜单「添加到主屏幕」，使用独立窗口打开，入口由 `app.webmanifest` 提供。开发期从网络加载页面与脚本，登记和识别需要连接正在运行的电脑后端。`cache-reset.js` 会注销旧版 Service Worker 并清理 PalmVerify 缓存，迁移时页面可能自动刷新一次。`sw.js` 仅保留旧客户端迁移注销用途。若主屏幕入口提示配对过期，从电脑重新扫码。

## 域名与隧道配置教程

手机浏览器仅在 HTTPS 下允许实时摄像头（本机 `http://127.0.0.1:8000` 可免 HTTPS 直接使用电脑摄像头）。如需手机扫码，按以下两种方式之一准备隧道：

### 方式一：使用管理员分配的子域名凭证（组员推荐）

1. 向域名管理员获取你的专属子域名（如 `member1.example.com`）以及对应的单个隧道凭证文件 `<UUID>.json`（不要索要或共享全局 `cert.pem`）。
2. 将 `<UUID>.json` 放到当前用户的 `.cloudflared` 目录：`C:\Users\<你的用户名>\.cloudflared\<UUID>.json`。
3. 放入 `artifacts/tools/cloudflared.exe`，复制 `demo.example.json` 为 `demo.json`，填入：
   - `"public_url": "https://member1.example.com"`
   - `"tunnel_name": "<UUID>"`（直接填写凭证文件名中的 UUID，无需 `cert.pem` 即可启动）。
4. 按[一键启动](#一键启动)运行应用，在控制台右侧查看二维码。

### 方式二：自己名下接入 Cloudflare 的域名（管理员 / 独立配置）

1. 在 Cloudflare 控制台用「连接域名（Free）」托管域名 DNS，将原域名商处的 NS 服务器改为 Cloudflare 分配的两条 `.ns.cloudflare.com`，等待状态变为 **Active**（SSL/TLS 模式建议为 `Full` 或 `Full (strict)`）。
2. 在项目根目录执行（将 `palm.example.com` 换为你的子域名）：
   ```powershell
   .\artifacts\tools\cloudflared.exe tunnel login
   .\artifacts\tools\cloudflared.exe tunnel create palmverify
   .\artifacts\tools\cloudflared.exe tunnel route dns palmverify palm.example.com
   ```
3. 在 `demo.json` 中填写 `"public_url": "https://palm.example.com"` 和 `"tunnel_name": "palmverify"`，随后按[一键启动](#一键启动)运行应用。

> 若需要为其他组员分配子域名，管理员只需为每人单独执行一次 `tunnel create <name>` 和 `tunnel route dns <name> <sub.domain>`，再把生成在 `.cloudflared\` 下对应的 `<UUID>.json` 与子域名发给该组员即可；切勿多人共用同一子域名或隧道凭证。

## 连接问题与手动方式

- cloudflared 文件缺失，或使用 `--no-tunnel` 时，后端和控制台照常启动，可在右侧连接卡的「设置入口域名」中填写已有 HTTPS 入口。
- Named Tunnel 启动后持续报 TLS 握手错误，并且节点地址是 `198.18.x.x` 时，检查代理软件的 TUN、Fake-IP 与 DNS 接管。在关闭相关接管后，可在管理员 PowerShell 运行 `ipconfig /flushdns`，再启动隧道。
- 缺网或隧道异常会显示在连接面板，并保留本地控制台。查看终端日志确认 `Registered tunnel connection`。本机可以用 `/api/health` 检查后端。
- `--no-browser` 可关闭自动打开浏览器。`--quick` 明确选择旧的临时隧道方式，启动器会从日志提取生成的域名并更新二维码。
- 直接启动 API 的命令为 `python -s -m palmverify.api --identify-threshold 0.43`，默认选择正式 MobileFaceNet 和已有 DFG。此时自行维护隧道，手机仍通过电脑二维码配对。DINOv2 对照的显式模型组合见[开发指南](development.md#本地预训练-dinov2-试跑)。

当前网页入口为电脑 `/` 和手机 `/scan`。录入通过任务下发与逐张拍摄接口完成。旧手动上传和单独扫码页面及其接口已移除。

## 模块与接口

修改前先读[仓库协作指南](../AGENTS.md)。本套演示使用一个 FastAPI 进程和一个手机连接。手机断线后会重连并恢复当前任务和已通过样本；电脑切换或取消任务会更新任务 ID，正在处理的旧照片随后作废。电脑可断开手机、轮换配对凭据并重新扫码。

| 入口 | 职责 |
| --- | --- |
| `palmverify.demo` | 启动 API、运行已有隧道、打开浏览器、同步隧道日志状态、退出清理子进程 |
| `palmverify.studio` | 配对凭据、单手机会话、任务与样本状态、WebSocket 同步、手动采集与档案管理 |
| `palmverify.verification` | 同一次裁剪的特征与调试预览、三样本融合、候选人排序 |
| `web/console.*`、`web/studio.css` | 电脑工作台 |
| `web/scan.*`、`web/camera.js` | 手机取景、旋转 ROI、质量检查、手动拍摄 |
| `web/session.js` | 双端请求、连接重试、头像与结果卡片 |
| `web/vendor/mediapipe/` | 固定 0.10.21 版本的 JS 与 SIMD / 非 SIMD WASM，上游许可随文件保存 |

| API | 用途 |
| --- | --- |
| `GET /api/studio/bootstrap` | 本机控制台获取控制凭据和初始状态 |
| `GET /api/studio/state` | 配对后获取完整会话快照 |
| `GET /api/studio/feature-map` | 电脑控制台读取录入照片、当前模板和最近一次识别的二维坐标 |
| `WS /ws?client_id=...` | WebSocket 子协议传递配对凭据，服务端广播 `{type:"state", state:...}`，客户端定期发 `ping` |
| `POST /api/studio/qr` | 控制台提交入口 URL，本机生成配对二维码 |
| `POST /api/studio/connection` | 设置 HTTPS 入口域名 |
| `POST /api/studio/enrollment` | 电脑下发姓名、头像、手别及可选重录标记 |
| `POST /api/studio/capture` | 手机提交 `photo`、`task_id`、`client_id`，处理单张照片并同步结果。需要重拍时返回 HTTP 422，并向双端同步 `latest.status = "retry"` 与原因。 |
| `DELETE /api/studio/samples/{sample_id}` | 删除当前采集中尚未保存的样本 |
| `POST /api/studio/identify-mode` | 取消当前采集并回到识别 |
| `POST /api/studio/unpair` | 断开手机并轮换配对凭据 |
| `DELETE /api/people/{id}` | 删除人物档案和全部手模板 |
| `DELETE /api/people/{id}/hands/{side}` | 删除单手模板，保留人物档案 |

HTTP 会话接口使用 Bearer 凭据，WebSocket 使用子协议传递凭据。二维码通过 URL 片段传入手机凭据，页面读取后移除片段并保存在当前站点存储中。控制凭据只由本机控制台取得。配对与采集进度保存在内存，人物资料和特征模板保存在 SQLite。

调试原图缩略图与 ROI 预览保留在本次内存会话中，用于双端查看；原始照片和调试图不写入人物数据库。切换采集任务会清空未保存样本，后端退出后会话预览随之释放。
