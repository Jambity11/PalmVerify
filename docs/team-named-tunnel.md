# 组员如何使用团队域名连接 PalmVerify

如果每位组员都在自己的电脑上运行 PalmVerify，就在团队域名下**给每人分配一个子域名和一条独立的 Cloudflare Named Tunnel**。手机扫哪台电脑的二维码，就连接哪台电脑。每个组员保留自己的人员库，可以同时调试。多台电脑使用同一条隧道时，Cloudflare 会将它们当作同一服务的副本，无法用这条隧道区分不同组员的电脑。 [Cloudflare 隧道路由与副本](https://developers.cloudflare.com/tunnel/concepts/routing/#replicas-versus-load-balancers)

本教程以 Windows PowerShell 为例。`pv-member1.example.com` 是示例，把它替换为管理员分配的完整子域名。

## 管理员先配置

1. 确认已有域名在 Cloudflare 的状态为 **Active**，并用有权限的账号管理它。已有的演示子域名继续使用原来的隧道。
2. 从 PalmVerify 仓库根目录运行下面的命令。第一次在这台电脑管理隧道时，运行 `tunnel login` 并在浏览器选择团队使用的域名。已登录且有该域名权限时可以跳过登录。 [创建本地管理的 Cloudflare Tunnel](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/create-local-tunnel/)

   ```powershell
   .\artifacts\tools\cloudflared.exe tunnel login
   ```

3. 给第一位组员创建隧道并绑定子域名。先确认创建成功，再运行 DNS 命令。第二位组员换一套名字，例如 `palmverify-member2` 和 `pv-member2.example.com`。如果提示子域名已有 DNS 记录，先到 Cloudflare 的 DNS 页面核对，或换一个未使用的子域名。 [DNS 与隧道绑定](https://developers.cloudflare.com/tunnel/concepts/routing/#dns-records)

   ```powershell
   .\artifacts\tools\cloudflared.exe tunnel create palmverify-member1
   .\artifacts\tools\cloudflared.exe tunnel route dns palmverify-member1 pv-member1.example.com
   ```

4. 在创建命令的输出中找到新隧道的 UUID 和 `<UUID>.json` 文件路径。**私下把组员的 HTTPS 地址和这条隧道的 JSON 文件发给本人**。UUID 就是文件名去掉 `.json` 后缀。这个文件只授予运行对应隧道的权限。`cert.pem` 含有账号级隧道管理权限，留在管理员电脑。凭证文件也不要放进仓库、群聊或公开网盘。 [Cloudflare 隧道权限](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/tunnel-permissions/)

可以复制这段文字发给组员，并单独私发 JSON 文件。

> 我给你分配的 PalmVerify 入口是 `https://pv-member1.example.com`。把私发的隧道 JSON 放进你电脑的 `.cloudflared` 目录，文件名去掉 `.json` 就是需要填进 `tunnel_name` 的 UUID。按下方「组员首次设置」配置后，用电脑工作台的新二维码连接手机。

## 组员首次设置

组员只需运行自己的隧道，使用管理员发来的 JSON 即可。Cloudflare 登录和 DNS 配置由管理员做。 [Cloudflare 隧道权限](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/tunnel-permissions/)

1. 打开 PowerShell，执行下面的命令。把管理员发来的隧道 JSON 文件原样放进打开的目录，保留 `<UUID>.json` 文件名。这个目录是 Windows 用户目录下的 `.cloudflared`。

   ```powershell
   $tunnelDir = Join-Path $env:USERPROFILE '.cloudflared'
   New-Item -ItemType Directory -Path $tunnelDir -Force | Out-Null
   Invoke-Item -LiteralPath $tunnelDir
   ```

2. 在 PalmVerify 项目里确认有 `artifacts/tools/cloudflared.exe`。已经在用临时隧道的组员通常可以沿用已有的可执行文件。若文件没在该位置，可以将现有文件复制过去，或从官方下载适合自己电脑的 Windows 版本，改名为 `cloudflared.exe` 后放进去。 [Cloudflare 下载页](https://developers.cloudflare.com/tunnel/downloads/#windows)

3. 在仓库根目录准备本机的 `demo.json`。下方命令只在文件缺失时复制示例。已有配置直接编辑，保留自己的数据库和模型设置。 [项目启动说明](../README.md#快速启动)

   ```powershell
   if (-not (Test-Path -LiteralPath 'demo.json')) {
       Copy-Item -LiteralPath 'demo.example.json' -Destination 'demo.json'
   }
   ```

   在已有的 JSON 里修改下面两项。把 `public_url` 填成管理员发来的 HTTPS 地址，只填到域名。把 `tunnel_name` 填成 JSON 文件名中的 UUID。

   ```json
   {
     "public_url": "https://pv-member1.example.com",
     "tunnel_name": "改成收到的隧道 UUID"
   }
   ```

4. 在旧终端按 **Ctrl+C**，停止原来的 PalmVerify 和临时隧道。如果之前在另一个窗口单独启动过临时隧道，也关掉它。随后回到项目根目录运行以下命令，使用默认的固定隧道模式。Miniconda 用户在激活项目环境后运行 `palmverify` 即可。

   ```powershell
   uv run palmverify
   ```

5. 保持启动终端运行。电脑打开 `http://127.0.0.1:8000`，在右侧确认通道已连接。用手机系统相机扫描这台电脑工作台的新二维码，进入自己的子域名完成配对。若配置了非默认端口，电脑访问启动日志显示的本机地址。下次启动可继续使用同一子域名，电脑服务重启后用新二维码重新配对。 [双端使用与配对](phone-console.md#一键启动)

## 如果连不上

| 现象 | 先检查什么 |
| --- | --- |
| 工作台没有显示固定域名 | 确认在仓库根目录启动，已保存本机 `demo.json`，且启动命令未加 `--quick` 或 `--no-tunnel`。 |
| 日志提示找不到隧道凭证 | 核对 `tunnel_name` 填的是 UUID。确认本人 Windows 用户目录的 `.cloudflared` 下有同名 JSON，文件名未被加上 `(1)` 或 `.txt`。 |
| 手机域名无法访问 | 先在电脑浏览器打开 `http://127.0.0.1:8000/api/health`，用实际端口。再打开自己的 HTTPS 地址加 `/api/health`。本机正常但 HTTPS 失败时，请管理员核对子域名对应的隧道，并查看启动日志是否出现 `Registered tunnel connection`。 |
| 手机显示配对过期 | 重新扫当前电脑工作台的二维码。单独打开域名只能检查入口是否可达，配对还需要该次会话的二维码。 |

如果组员只是用手机体验**管理员电脑上的那套** PalmVerify，管理员保持原服务开启，直接发本机工作台生成的配对二维码即可。可轮流配对，每次连接一个采集端。将配对二维码仅发给本次参与演示的人。 [项目会话与接口](phone-console.md#模块与接口)
