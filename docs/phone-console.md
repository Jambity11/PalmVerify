# 电脑控制台与手机刷掌器

电脑负责人员资料、采集任务、识别大屏和调试。手机扫码进入 `/scan`，本地预览掌心位置，点按钮时上传一张照片。系统的视觉模型与阈值说明见[系统架构](architecture.md)和[数据与评估](data-and-evaluation.md#实时识别)。

## 一键启动

在仓库根目录打开终端。

- **刚克隆仓库的新环境**：先按[项目导读](../README.md#快速开始新克隆仓库后怎么启动)创建 `PalmVerify` 环境并安装完整依赖（`[capture,server,dinov2]`），确保 `artifacts/hand_landmarker.task` 和 `artifacts/dinov2-small/`（或自训的 `artifacts/mobilefacenet/best.pt` 与 `capture_report.json`）已放好。
- **已有 `PalmVerify` 环境**：如需补装 WebSocket 与二维码依赖，运行：

```powershell
conda run -n PalmVerify python -s -m pip install -e ".[server]"
```

首次使用时，如果只用电脑摄像头采集，可跳过 `demo.json` 直接加 `--no-tunnel` 启动，并在右侧连接卡点击 **「电脑摄像头采集」** 打开本机 `/scan` 页；如果用手机扫码，将公共示例复制为本地配置并填写已接入 Cloudflare 的 HTTPS 域名和隧道名：

```powershell
Copy-Item demo.example.json demo.json
```

已有 `demo.json` 时直接编辑现有文件。该文件已加入 `.gitignore`，仓库共享 [demo.example.json](../demo.example.json)。`public_url` 可以填写 `https://palm.example.com` 这样的入口，`tunnel_name` 填自己创建的 Named Tunnel 名称（或管理员分配的隧道 UUID）。

之后每次用这一条命令启动：

```powershell
conda run --no-capture-output -n PalmVerify python -s -m palmverify.demo
```

启动器读取根目录的本地 `demo.json`，加载后端，自动运行配置中的 Named Tunnel，并打开 `http://127.0.0.1:8000`。主界面右侧常驻采集连接卡，提供 **「电脑摄像头采集」** 按钮和手机配对二维码、连接状态、通道状态、复制链接、断开重配及域名设置。手机扫码或电脑打开本机采集页后，连接卡显示「采集端已连接」。

本地配置缺失或 `public_url` 留空时，电脑控制台会显示填写入口的引导，二维码区等待配置。可在右侧填写正在使用的 HTTPS 通道域名，仅对本次会话生效。长期使用时将域名和隧道名写入本地 `demo.json` 后重启，启动器会自动运行对应隧道。

保持该终端运行。按 Ctrl+C 关闭本次启动的后端与隧道。若 8000 端口已被旧服务占用，先到旧终端按 Ctrl+C 再启动。已有独立运行的 cloudflared 也建议先关闭，方便从一个终端查看本次连接状态。

`demo.json` 的 `public_url` 是已经配置 DNS 的 HTTPS 域名。`tunnel_name` 是已创建的隧道名，`database` 指定人物数据库。更换模型时可以配置 `checkpoint` 和 `calibration`，使用训练出的 MobileFaceNet。示例中的 DINOv2 配置用于跑通应用流程。直接运行 API 时可通过 `--public-url https://palm.example.com` 指定入口。

Cloudflare 的登录证书和隧道凭据沿用当前用户的 `.cloudflared` 目录。`demo.json` 只记录运行配置。隧道重启后域名和配对链接保持有效；后端重新启动后，电脑页面会生成新的配对二维码，手机需重新扫码。

## 录入与识别

1. 电脑填写姓名、头像和手别，点「下发采集任务到手机」。已有档案可以补录另一只手。
2. 手机点「开启相机」。掌心正对镜头、自然伸开手指，调整到绿框后，点「拍摄第 1 张」。稍微变换位置和角度，再拍下一张。
3. 后端逐张定位、裁剪并检查同手一致性。合格样本的实际 ROI 同步显示在两端；前两张可点「重拍」删除后补采。第 3 张通过后自动融合特征并保存模板，然后回到识别模式。
4. 识别时，手机点「拍摄并识别」。姓名、头像、手别和相似度同步到电脑大屏。每次点拍摄只发起一次识别请求。
5. 电脑人员库直接显示左右手的录入状态与各自的录入、重录、删除按钮，并提供删除人物按钮。重录成功后原子更新已有模板，采集中保留原模板。

手机视频和逐帧追踪关键点留在手机上。只有点拍摄得到的 JPEG 进入后端。前端绿框表示本地位置、大小、掌心角度、亮度和清晰度检查通过，后端独立复核上传照片。

拍摄按当前连接、相机、任务与 ROI 状态检查；条件变化时显示具体提示。视频分辨率变化或手机旋转后，ROI 叠加画布会重新同步尺寸。

手机本地追踪使用最长边 640 像素的画布帧，上传照片继续保留原来的最长边 1280 像素规则。追踪异常时会停止当前追踪并释放实例，再次开启相机会创建新实例。手机下方的「追踪错误详情」会显示出错阶段与原始异常文本，便于定位浏览器兼容问题。安卓建议使用独立 Chrome 打开扫码链接。

电脑的「演示模式」聚焦识别结果，「工作台模式」提供人员管理和可折叠的开发者透视。调试区展示同一次后端检测的关键点原图、真正输入匹配器的 224×224 ROI、Top-3 候选人和当前阈值。每位候选人按其左右手最高分排序。服务端处理耗时与手机端实测往返耗时分别显示。

手机可以通过浏览器菜单「添加到主屏幕」，使用独立窗口打开，入口由 `app.webmanifest` 提供。开发期从网络加载页面与脚本，登记和识别需要连接正在运行的电脑后端。`cache-reset.js` 会注销旧版 Service Worker 并清理 PalmVerify 缓存，迁移时页面可能自动刷新一次。`sw.js` 仅保留旧客户端迁移注销用途。若主屏幕入口提示配对过期，从电脑重新扫码。

## 域名与隧道配置教程

手机浏览器仅在 HTTPS 下允许实时摄像头（本机 `http://127.0.0.1:8000` 可免 HTTPS 直接使用电脑摄像头）。如需手机扫码，按以下两种方式之一准备隧道：

### 方式一：使用管理员分配的子域名凭证（组员推荐）

1. 向域名管理员获取你的专属子域名（如 `member1.example.com`）以及对应的单个隧道凭证文件 `<UUID>.json`（不要索要或共享全局 `cert.pem`）。
2. 将 `<UUID>.json` 放到当前用户的 `.cloudflared` 目录：`C:\Users\<你的用户名>\.cloudflared\<UUID>.json`。
3. 放入 `artifacts/tools/cloudflared.exe`，复制 `demo.example.json` 为 `demo.json`，填入：
   - `"public_url": "https://member1.example.com"`
   - `"tunnel_name": "<UUID>"`（直接填写凭证文件名中的 UUID，无需 `cert.pem` 即可启动）。
4. 运行 `python -s -m palmverify.demo`，右侧即会生成二维码。

### 方式二：自己名下接入 Cloudflare 的域名（管理员 / 独立配置）

1. 在 Cloudflare 控制台用「连接域名（Free）」托管域名 DNS，将原域名商处的 NS 服务器改为 Cloudflare 分配的两条 `.ns.cloudflare.com`，等待状态变为 **Active**（SSL/TLS 模式建议为 `Full` 或 `Full (strict)`）。
2. 在项目根目录执行（将 `palm.example.com` 换为你的子域名）：
   ```powershell
   .\artifacts\tools\cloudflared.exe tunnel login
   .\artifacts\tools\cloudflared.exe tunnel create palmverify
   .\artifacts\tools\cloudflared.exe tunnel route dns palmverify palm.example.com
   ```
3. 在 `demo.json` 中填写 `"public_url": "https://palm.example.com"` 和 `"tunnel_name": "palmverify"`，随后运行 `python -s -m palmverify.demo`。

> 若需要为其他组员分配子域名，管理员只需为每人单独执行一次 `tunnel create <name>` 和 `tunnel route dns <name> <sub.domain>`，再把生成在 `.cloudflared\` 下对应的 `<UUID>.json` 与子域名发给该组员即可；切勿多人共用同一子域名或隧道凭证。

## 连接问题与手动方式

- cloudflared 文件缺失，或使用 `--no-tunnel` 时，后端和控制台照常启动，可在右侧连接卡的「设置入口域名」中填写已有 HTTPS 入口。
- Named Tunnel 启动后持续报 TLS 握手错误，并且节点地址是 `198.18.x.x` 时，检查代理软件的 TUN、Fake-IP 与 DNS 接管。在关闭相关接管后，可在管理员 PowerShell 运行 `ipconfig /flushdns`，再启动隧道。
- 缺网或隧道异常会显示在连接面板，并保留本地控制台。查看终端日志确认 `Registered tunnel connection`。本机可以用 `/api/health` 检查后端。
- `--no-browser` 可关闭自动打开浏览器。`--quick` 明确选择旧的临时隧道方式，启动器会从日志提取生成的域名并更新二维码。
- 直接启动 API 的命令继续可用：`python -s -m palmverify.api --dinov2 artifacts/dinov2-small`。此时自行维护隧道，手机仍通过电脑二维码配对。

旧的自动抓拍页面、手动上传页面、独立扫码页面及其 API 已下线。当前网页入口统一为电脑 `/` 和手机 `/scan`。录入统一通过任务下发与逐张拍摄接口完成；旧 `/manual`、`/connect`、`/api/enroll`、`/api/verify`、`/api/connection-qr` 和批量 `POST /api/people` 已移除。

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
| `WS /ws?client_id=...` | WebSocket 子协议传递配对凭据，服务端广播 `{type:"state", state:...}`，客户端定期发 `ping` |
| `POST /api/studio/qr` | 控制台提交入口 URL，本机生成配对二维码 |
| `POST /api/studio/connection` | 设置 HTTPS 入口域名 |
| `POST /api/studio/enrollment` | 电脑下发姓名、头像、手别及可选重录标记 |
| `POST /api/studio/capture` | 手机提交 `photo`、`task_id`、`client_id`，处理单张照片并同步结果 |
| `DELETE /api/studio/samples/{sample_id}` | 删除当前采集中尚未保存的样本 |
| `POST /api/studio/identify-mode` | 取消当前采集并回到识别 |
| `POST /api/studio/unpair` | 断开手机并轮换配对凭据 |
| `DELETE /api/people/{id}` | 删除人物档案和全部手模板 |
| `DELETE /api/people/{id}/hands/{side}` | 删除单手模板，保留人物档案 |

HTTP 会话接口使用 Bearer 凭据，WebSocket 使用子协议传递凭据。二维码通过 URL 片段传入手机凭据，页面读取后移除片段并保存在当前站点存储中。控制凭据只由本机控制台取得。配对与采集进度保存在内存，人物资料和特征模板保存在 SQLite。

调试原图缩略图与 ROI 预览保留在本次内存会话中，用于双端查看；原始照片和调试图不写入人物数据库。切换采集任务会清空未保存样本，后端退出后会话预览随之释放。
