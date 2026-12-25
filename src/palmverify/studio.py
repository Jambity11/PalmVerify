"""Single-process desktop/phone pairing and capture sessions."""

import asyncio
from datetime import datetime, timezone
from io import BytesIO
from secrets import compare_digest, token_urlsafe
from time import perf_counter
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from palmverify.projection import PalmProjection
from palmverify.verification import SampleRejected, TemplateExists
from palmverify.vision.deep_matcher import cosine_similarity
from palmverify.vision.roi import CaptureError

def public_origin(value: str) -> str:
    parsed = urlsplit(value.strip())
    if (parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("手机入口请填写 HTTPS 域名，例如 https://palm.example.com")
    return f"https://{parsed.netloc}"


def local_console(request: Request) -> bool:
    return (
        request.client is not None and request.client.host in {"127.0.0.1", "::1"}
        and request.url.hostname in {"127.0.0.1", "localhost", "::1"}
        and not any(name in request.headers for name in ("cf-ray", "cf-connecting-ip", "forwarded", "x-forwarded-for"))
    )


class Studio:
    def __init__(self, public_url: str | None = None):
        self.public_url = public_origin(public_url) if public_url else None
        self.controller_token = token_urlsafe(32)
        self.phone_token = token_urlsafe(32)
        self.peers: dict[WebSocket, tuple[str, str, asyncio.Lock]] = {}
        self.lock = asyncio.Lock()
        self.sequence = 0
        self.task = {"id": uuid4().hex, "mode": "identify"}
        self.samples: list[dict] = []
        self.avatar = None
        self.busy = None
        self.latest = None
        self.projection: PalmProjection | None = None
        self.projected_capture: tuple[str, list[float]] | None = None
        self.notice = "等待手机扫码连接。"
        self.tunnel = {"status": "external", "message": "可使用一键启动器，或保持已有隧道运行。"}
        self.verifier = None

    def role(self, token: str) -> str | None:
        if token and compare_digest(token, self.controller_token):
            return "controller"
        if token and compare_digest(token, self.phone_token):
            return "phone"
        return None

    def require(self, request: Request, role: str | None = None) -> str:
        authorization = request.headers.get("authorization", "")
        actual = self.role(authorization.removeprefix("Bearer "))
        if actual is None or (role is not None and actual != role):
            raise HTTPException(401, "配对已过期，请在电脑控制台重新扫码。")
        return actual

    def phone_id(self) -> str | None:
        return next((client for role, client, _ in self.peers.values() if role == "phone"), None)

    def state(self) -> dict:
        return {
            "sequence": self.sequence, "task": self.task, "busy": self.busy is not None,
            "phone_connected": self.phone_id() is not None,
            "phone_url": f"{self.public_url}/scan#pair={self.phone_token}" if self.public_url else None,
            "local_scanner_url": f"/scan#pair={self.phone_token}",
            "public_url": self.public_url, "tunnel": self.tunnel, "notice": self.notice,
            "samples": [{"id": sample["id"], "debug": sample["debug"]} for sample in self.samples],
            "latest": self.latest, "people": self.verifier.store.people(self.verifier.version),
            "threshold": self.verifier.identify_threshold, "model": self.verifier.encoder.name,
        }

    async def send(self, socket: WebSocket, data: dict):
        peer = self.peers.get(socket)
        if peer is None:
            return
        try:
            async with peer[2]:
                await asyncio.wait_for(socket.send_json(data), timeout=3)
        except (RuntimeError, OSError, asyncio.TimeoutError, WebSocketDisconnect):
            self.peers.pop(socket, None)

    async def publish(self):
        self.sequence += 1
        packet = {"type": "state", "state": self.state()}
        await asyncio.gather(*(self.send(socket, packet) for socket in list(self.peers)))

    def identify_mode(self):
        self.task = {"id": uuid4().hex, "mode": "identify"}
        self.samples = []
        self.avatar = None
        self.latest = None
        self.projected_capture = None


def install_studio(app: FastAPI, public_url: str | None, read_photo, read_avatar) -> Studio:
    studio = Studio(public_url)
    app.state.studio = studio

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        path = request.url.path
        if path == "/api/people" or path.startswith("/api/people/") or path == "/api/identify":
            try:
                if not local_console(request):
                    role = studio.require(request)
                    if request.method != "GET" and path != "/api/identify" and role != "controller":
                        raise HTTPException(403, "请在电脑控制台管理人员档案。")
            except HTTPException as exc:
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        response = await call_next(request)
        if path.startswith("/api/studio/") or path in {"/", "/scan", "/app.webmanifest"}:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        elif path.startswith("/assets/") and path.endswith((".js", ".mjs", ".css")):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/studio/bootstrap")
    async def bootstrap(request: Request):
        if not local_console(request):
            raise HTTPException(403, "请在电脑本机打开 http://127.0.0.1:8000 控制台，再用手机扫码。")
        return {"controller_token": studio.controller_token, "state": studio.state()}

    @app.get("/api/studio/state")
    async def state(request: Request):
        studio.require(request)
        return studio.state()

    @app.get("/api/studio/feature-map")
    def feature_map(request: Request):
        studio.require(request, "controller")
        projection = studio.projection
        if projection is None:
            return {"available": False}
        result, projected = studio.latest, studio.projected_capture
        query = None
        if result and projected and result["capture_id"] == projected[0]:
            query = {key: result[key] for key in (
                "capture_id", "status", "id", "name", "side", "score", "threshold",
            ) if key in result}
            query["xy"] = projected[1]
        return {
            "available": True, "variance": projection.variance, "radius": projection.plot_radius,
            "groups": projection.gallery(studio.verifier.store), "query": query,
        }

    @app.post("/api/studio/qr")
    async def paired_qr(request: Request):
        studio.require(request, "controller")
        body = await request.json()
        url = str(body.get("url", ""))
        parsed = urlsplit(url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or len(url) > 2048:
            raise HTTPException(422, "请填写有效的 HTTPS 地址。")
        import qrcode

        output = BytesIO()
        qrcode.make(url).save(output, format="PNG")
        return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control":"no-store"})

    @app.websocket("/ws")
    async def channel(socket: WebSocket, client_id: str = ""):
        token = next((s.removeprefix("token.") for s in socket.scope.get("subprotocols", []) if s.startswith("token.")), "")
        role = studio.role(token)
        origin = socket.headers.get("origin")
        if origin and urlsplit(origin).netloc != socket.headers.get("host"):
            await socket.close(code=4401)
            return
        if role is None or not client_id or len(client_id) > 80:
            await socket.accept(subprotocol="palmverify" if "palmverify" in socket.scope.get("subprotocols", []) else None)
            await socket.close(code=4401)
            return
        if role == "phone" and studio.phone_id() is not None:
            if studio.phone_id() != client_id:
                await socket.accept(subprotocol="palmverify")
                await socket.close(code=4409, reason="已有手机连接，请在电脑端断开后重新扫码。")
                return
            for previous, (previous_role, _, _) in list(studio.peers.items()):
                if previous_role == "phone":
                    studio.peers.pop(previous, None)
                    try:
                        await previous.close(code=4409)
                    except RuntimeError:
                        pass
        await socket.accept(subprotocol="palmverify")
        studio.peers[socket] = (role, client_id, asyncio.Lock())
        try:
            await studio.publish()
            while True:
                message = await socket.receive_text()
                if len(message) > 256:
                    await socket.close(code=1009)
                    break
                if message == "ping":
                    await studio.send(socket, {"type": "pong"})
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            studio.peers.pop(socket, None)
            await studio.publish()

    @app.post("/api/studio/connection")
    async def connection(request: Request):
        studio.require(request, "controller")
        body = await request.json()
        try:
            studio.public_url = public_origin(str(body.get("public_url", "")))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await studio.publish()
        return studio.state()

    @app.post("/api/studio/tunnel")
    async def tunnel_status(request: Request):
        studio.require(request, "controller")
        body = await request.json()
        if body.get("status") not in {"starting", "connected", "error", "manual", "stopped"}:
            raise HTTPException(422, "通道状态无效。")
        if body.get("public_url"):
            try:
                studio.public_url = public_origin(body["public_url"])
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        studio.tunnel = {"status": body["status"], "message": str(body.get("message", ""))[:300]}
        await studio.publish()
        return {"ok": True}

    @app.post("/api/studio/unpair")
    async def unpair(request: Request):
        studio.require(request, "controller")
        async with studio.lock:
            studio.phone_token = token_urlsafe(32)
            disconnected = []
            for socket, (role, _, _) in list(studio.peers.items()):
                if role == "phone":
                    studio.peers.pop(socket, None)
                    disconnected.append(socket)
            studio.identify_mode()
            studio.notice = "已断开手机，请扫描新二维码。"
            await studio.publish()
        for socket in disconnected:
            try:
                await asyncio.wait_for(socket.close(code=4401, reason="请重新扫码配对。"), timeout=2)
            except (RuntimeError, OSError, asyncio.TimeoutError):
                pass
        return {"ok": True}

    @app.post("/api/studio/enrollment")
    async def enrollment(
        request: Request,
        side: Annotated[Literal["left", "right"], Form()],
        name: Annotated[str, Form(max_length=40)] = "",
        person_id: Annotated[str | None, Form(pattern=r"^[0-9a-f]{32}$")] = None,
        replace: Annotated[bool, Form()] = False,
        avatar: Annotated[UploadFile | None, File()] = None,
    ):
        studio.require(request, "controller")
        async with studio.lock:
            name = name.strip()
            if person_id:
                person = next((p for p in studio.verifier.store.people(studio.verifier.version) if p["id"] == person_id), None)
                if person is None:
                    raise HTTPException(404, "人物档案已删除，请刷新列表。")
                name = person["name"]
                if studio.verifier.store.get(person_id, side, studio.verifier.version) is not None and not replace:
                    raise HTTPException(409, "这只手已有模板，请选择重录或另一只手。")
            elif not name:
                raise HTTPException(422, "请填写人物姓名。")
            try:
                studio.avatar = read_avatar(avatar) if avatar is not None and not person_id else None
            except CaptureError as exc:
                raise HTTPException(422, str(exc)) from exc
            studio.task = {"id": uuid4().hex, "mode": "enroll", "name": name,
                           "person_id": person_id, "side": side, "replace": replace}
            studio.samples = []
            studio.latest = None
            studio.projected_capture = None
            studio.notice = "采集任务已下发，请在手机上逐张拍摄。"
            await studio.publish()
        return studio.state()

    @app.post("/api/studio/identify-mode")
    async def identify_mode(request: Request):
        studio.require(request, "controller")
        async with studio.lock:
            studio.identify_mode()
            studio.samples = []
            studio.notice = "已切换到刷掌识别。"
            await studio.publish()
        return studio.state()

    @app.delete("/api/studio/samples/{sample_id}")
    async def delete_sample(sample_id: str, request: Request):
        studio.require(request)
        async with studio.lock:
            if studio.task["mode"] != "enroll" or studio.busy:
                raise HTTPException(409, "请在采集任务空闲时重拍照片。")
            studio.samples = [sample for sample in studio.samples if sample["id"] != sample_id]
            await studio.publish()
        return {"ok": True}

    @app.post("/api/studio/capture")
    async def capture(
        request: Request, photo: Annotated[UploadFile, File()],
        task_id: Annotated[str, Form()], client_id: Annotated[str, Form()],
    ):
        studio.require(request, "phone")
        image = read_photo(photo, 4 * 1024 * 1024)
        capture_id = uuid4().hex
        async with studio.lock:
            if studio.phone_id() != client_id:
                raise HTTPException(409, "手机连接已变化，请重新连接后拍摄。")
            if task_id != studio.task["id"]:
                raise HTTPException(409, "采集任务已更新，请按手机上的新提示拍摄。")
            if studio.busy:
                raise HTTPException(409, "正在处理上一张照片，请稍候。")
            studio.busy = capture_id
            task = studio.task.copy()
            studio.notice = "正在处理手机拍摄的照片…"
            await studio.publish()
        start = perf_counter()
        try:
            feature, debug = await run_in_threadpool(studio.verifier.inspect, image)
            async with studio.lock:
                if task_id != studio.task["id"]:
                    raise HTTPException(409, "任务已切换，这张照片已结束处理，请重新拍摄。")
                if task["mode"] == "enroll":
                    if any(float(cosine_similarity(s["feature"], feature)) < studio.verifier.threshold
                           for s in studio.samples):
                        raise CaptureError("这张与前面的掌纹差异较大，请用同一只手重拍。")
                    sample = {"id": capture_id, "feature": feature, "debug": debug}
                    studio.samples.append(sample)
                    result = {"status": "sample", "name": task["name"], "side": task["side"],
                              "count": len(studio.samples)}
                    if len(studio.samples) == 3:
                        try:
                            features = [sample["feature"] for sample in studio.samples]
                            projection = studio.projection.project_enrollment(features) if studio.projection else None
                            person_id = studio.verifier.save_person_features(
                                task["person_id"], task["name"], studio.avatar, task["side"], features,
                                task["replace"], projection=projection,
                            )
                        except Exception:
                            studio.samples.pop()
                            raise
                        result.update(status="enrolled", id=person_id,
                                      has_avatar=studio.verifier.store.avatar(person_id) is not None)
                        studio.identify_mode()
                        studio.notice = f"{task['name']}录入完成，已回到刷掌识别。"
                    else:
                        studio.notice = f"已采集 {len(studio.samples)} / 3 张，换一个小角度继续拍摄。"
                else:
                    result = await run_in_threadpool(studio.verifier.identify_feature, feature)
                    if studio.projection is not None:
                        point = studio.projection.project(feature)
                        studio.projected_capture = (capture_id, point) if point is not None else None
                    studio.notice = "识别完成，可以继续拍摄。"
                result.update(
                    capture_id=capture_id, debug=debug,
                    server_ms=round((perf_counter() - start) * 1000, 1),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
                studio.latest = result
                return result
        except (CaptureError, SampleRejected, TemplateExists) as exc:
            async with studio.lock:
                if task_id == studio.task["id"]:
                    studio.notice = str(exc)
                    studio.latest = {
                        "status": "retry", "message": str(exc), "capture_id": capture_id,
                        "server_ms": round((perf_counter() - start) * 1000, 1),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
            raise HTTPException(422, str(exc)) from exc
        finally:
            async with studio.lock:
                if studio.busy == capture_id:
                    studio.busy = None
                await studio.publish()

    @app.delete("/api/people/{person_id}")
    async def delete_person(person_id: str, request: Request):
        studio.require(request, "controller")
        async with studio.lock:
            if not studio.verifier.store.delete_person(person_id):
                raise HTTPException(404, "人物档案已删除。")
            if studio.task.get("person_id") == person_id:
                studio.identify_mode()
                studio.samples = []
            if studio.latest and studio.latest.get("id") == person_id:
                studio.latest = None
            await studio.publish()
        return {"ok": True}

    @app.delete("/api/people/{person_id}/hands/{side}")
    async def delete_hand(person_id: str, side: Literal["left", "right"], request: Request):
        studio.require(request, "controller")
        async with studio.lock:
            if not studio.verifier.store.delete_hand(person_id, side):
                raise HTTPException(404, "该手的模板已删除。")
            if studio.task.get("person_id") == person_id and studio.task.get("side") == side:
                studio.identify_mode()
                studio.samples = []
            if studio.latest and studio.latest.get("id") == person_id and studio.latest.get("side") == side:
                studio.latest = None
            await studio.publish()
        return {"ok": True}

    return studio
