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
            raise ValueError("port must be between 1 and 65535 inclusive")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", port)) == 0:
            parser.error(f"{port} is busy. Press Ctrl+C in the old terminal and restart.")

    command = [sys.executable, "-s", "-u", "-m", "palmverify.api", "--port", str(port),
               "--database", config.get("database", "artifacts/demo.sqlite3"),
               "--device", config.get("device", "cpu")]
    if origin and not args.quick:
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
                    update("starting", "Temporary URL ready. Connecting to the edge.", match[0])
            if "Registered tunnel connection" in line:
                match = re.search(r"connIndex=(\d+)", line)
                active_connections.add(match[1] if match else "default")
                update("connected", "Cloudflare tunnel online. Scan to pair.")
            elif "ERR" in line and any(word in line for word in ("connection", "handshake", "provisioning")):
                match = re.search(r"connIndex=(\d+)", line)
                if match:
                    active_connections.discard(match[1])
                if active_connections:
                    update("connected", "Tunnel online. Retrying some connections.")
                else:
                    update("error", "Check the logs, network and proxy TUN / DNS settings.")
        if not stopping.is_set():
            update("stopped", "Tunnel stopped. Restart it or enter another HTTPS URL.")

    try:
        print("Loading PalmVerify model…", flush=True)
        backend = subprocess.Popen(command)
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if backend.poll() is not None:
                raise RuntimeError("Server failed to start. See the log above.")
            try:
                with opener.open(base + "/api/studio/bootstrap", timeout=2) as response:
                    token = json.load(response)["controller_token"]
                break
            except (OSError, URLError):
                time.sleep(.25)
        if not token:
            raise RuntimeError("Server startup exceeded 120 seconds. Check the models and environment.")
        cloudflared = Path(config.get("cloudflared", "artifacts/tools/cloudflared.exe"))
        if not origin and not args.quick:
            update("manual", "Open Devices and enter the HTTPS URL, or use demo.json to configure the domain and tunnel.")
            print("No mobile URL. Use demo.example.json to create demo.json, or set a URL in Devices.", flush=True)
        elif args.no_tunnel or not cloudflared.is_file():
            update("manual", "Start the tunnel and check the HTTPS URL.")
            print("Manual URL retained.", flush=True)
        else:
            tunnel_command = [str(cloudflared.resolve()), "tunnel"]
            if args.quick:
                tunnel_command += ["--url", base]
            else:
                tunnel_command += ["run", "--url", base, config.get("tunnel_name", "palmverify")]
            update("starting", "Starting Cloudflare tunnel…")
            tunnel = subprocess.Popen(tunnel_command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, encoding="utf-8", errors="replace")
            threading.Thread(target=read_tunnel, args=(tunnel,), daemon=True).start()
        entry = origin + "/scan" if origin and not args.quick else "See Devices"
        print(f"Console: {base}\nMobile: {entry}\nPress Ctrl+C to stop the server and its tunnel.", flush=True)
        if not args.no_browser:
            webbrowser.open(base)
        while backend.poll() is None:
            time.sleep(.5)
        exit_code = backend.returncode or 0
    except KeyboardInterrupt:
        print("\nStopping demo…", flush=True)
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
