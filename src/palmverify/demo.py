"""Launch the desktop console, API and an existing Cloudflare Named Tunnel."""

import argparse
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener
import webbrowser

from palmverify.studio import public_origin

DEFAULT_IDENTIFY_THRESHOLD = 0.43


def main():
    for output in (sys.stdout, sys.stderr):
        if hasattr(output, "reconfigure"):
            output.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("demo.json"))
    parser.add_argument("--port", type=int)
    parser.add_argument("--no-tunnel", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--quick", action="store_true", help="Explicitly use an ephemeral Quick Tunnel instead.")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig")) if args.config.is_file() else {}
        port = args.port or int(config.get("port", 8000))
        configured_url = config.get("public_url", "").strip()
        origin = public_origin(configured_url) if configured_url else None
        if not 1 <= port <= 65535:
            raise ValueError("port 应在 1 到 65535 之间")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            parser.error(f"{port} 端口已被占用。请先在旧后端终端按 Ctrl+C，再运行一键启动。")

    command = [sys.executable, "-s", "-u", "-m", "palmverify.api", "--port", str(port),
               "--database", config.get("database", "artifacts/demo.sqlite3"),
               "--device", config.get("device", "cpu")]
    if origin:
        command += ["--public-url", origin]
    if config.get("checkpoint"):
        command += ["--checkpoint", config["checkpoint"]]
    elif config.get("dinov2"):
        command += ["--dinov2", config["dinov2"]]
    else:
        command += ["--checkpoint", "artifacts/mobilenetv2_gdc/best.pt"]
    for key in ("calibration", "landmarker", "detector", "identify_threshold"):
        if config.get(key) is not None:
            command += ["--" + key.replace("_", "-"), str(config[key])]
    if not config.get("dinov2") and config.get("identify_threshold") is None:
        command += ["--identify-threshold", str(DEFAULT_IDENTIFY_THRESHOLD)]
    opener = build_opener(ProxyHandler({}))
    base = f"http://127.0.0.1:{port}"
    backend = tunnel = None
    exit_code = 0
    stopping = threading.Event()
    token = ""

    def update(status, message, public_url=None):
        payload = {"status": status, "message": message}
        if public_url:
            payload["public_url"] = public_url
        try:
            request = Request(base + "/api/studio/tunnel", data=json.dumps(payload).encode(),
                              headers={"Content-Type":"application/json", "Authorization":f"Bearer {token}"})
            opener.open(request, timeout=3).close()
        except (OSError, URLError):
            pass

    def read_tunnel(process):
        active_connections = set()
        for line in process.stdout:
            print(line, end="", flush=True)
            if stopping.is_set():
                break
            if args.quick:
                match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match:
                    update("starting", "临时入口已生成，正在连接边缘节点。", match[0])
            if "Registered tunnel connection" in line:
                match = re.search(r"connIndex=(\d+)", line)
                active_connections.add(match[1] if match else "default")
                update("connected", "Cloudflare 通道已连接，手机可以扫码。")
            elif "ERR" in line and any(word in line for word in ("connection", "handshake", "provisioning")):
                match = re.search(r"connIndex=(\d+)", line)
                if match:
                    active_connections.discard(match[1])
                if active_connections:
                    update("connected", "通道可用，部分边缘连接正在重试。")
                else:
                    update("error", "通道连接异常，请查看终端日志，检查网络和代理的 TUN / DNS 设置。")
        if not stopping.is_set():
            update("stopped", "通道已停止。可手动启动已有隧道，或在连接面板填写其他 HTTPS 入口。")

    try:
        print("正在加载 PalmVerify 模型…", flush=True)
        backend = subprocess.Popen(command)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if backend.poll() is not None:
                raise RuntimeError("后端启动失败，请查看上方日志。")
            try:
                with opener.open(base + "/api/studio/bootstrap", timeout=2) as response:
                    token = json.load(response)["controller_token"]
                break
            except (OSError, URLError):
                time.sleep(.25)
        if not token:
            raise RuntimeError("后端加载超过 120 秒，请检查模型文件和运行环境。")
        cloudflared = Path(config.get("cloudflared", "artifacts/tools/cloudflared.exe"))
        if not origin and not args.quick:
            update("manual", "请在右侧连接卡填写 HTTPS 入口；长期使用可复制 demo.example.json 为 demo.json 并配置域名与隧道名。")
            print("尚未配置手机入口。请参考 demo.example.json 创建本地 demo.json，或在控制台右侧设置本次入口。", flush=True)
        elif args.no_tunnel or not cloudflared.is_file():
            update("manual", "使用手动通道。请启动已有隧道，并在右侧连接卡填写 HTTPS 入口。")
            print("已保留手动连接入口。", flush=True)
        else:
            tunnel_command = [str(cloudflared.resolve()), "tunnel"]
            if args.quick:
                tunnel_command += ["--url", base]
            else:
                tunnel_command += ["run", "--url", base, config.get("tunnel_name", "palmverify")]
            update("starting", "正在启动 Cloudflare 通道…")
            tunnel = subprocess.Popen(tunnel_command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding="utf-8", errors="replace")
            threading.Thread(target=read_tunnel, args=(tunnel,), daemon=True).start()
        print(f"电脑控制台：{base}\n手机入口：{origin + '/scan' if origin else '请在右侧连接卡配置'}\n按 Ctrl+C 一起关闭服务和本次启动的通道。", flush=True)
        if not args.no_browser:
            webbrowser.open(base)
        while backend.poll() is None:
            time.sleep(.5)
        exit_code = backend.returncode or 0
    except KeyboardInterrupt:
        print("\n正在关闭本次演示…", flush=True)
    except (OSError, RuntimeError) as exc:
        exit_code = 1
        print(str(exc), file=sys.stderr)
    finally:
        stopping.set()
        for process in (tunnel, backend):
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
