"""Single-process desktop/phone pairing and capture sessions."""

import asyncio
from collections import deque
from datetime import datetime, timezone
from io import BytesIO
from itertools import combinations
from secrets import compare_digest, token_urlsafe
from time import perf_counter
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from palmverify.projection import PalmProjection
from palmverify.verification import SampleRejected, TemplateExists
from palmverify.vision.roi import CaptureError


def public_origin(value: str) -> str:
    parsed = urlsplit(value.strip())
    if (parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Enter an HTTPS domain such as https://palm.example.com")
    return f"https://{parsed.netloc}"


def local_console(request: Request) -> bool:
    return (
        request.client is not None and request.client.host in {"127.0.0.1", "::1"}
        and request.url.hostname in {"127.0.0.1", "localhost", "::1"}
        and not any(name in request.headers for name in ("cf-ray", "cf-connecting-ip", "forwarded", "x-forwarded-for"))
    )


def phone_result(result: dict | None) -> dict | None:
    if result is None:
        return None
    return {key: result[key] for key in (
        "capture_id", "timestamp", "status", "message", "count", "id", "name",
        "has_avatar", "side", "score", "slot",
    ) if key in result}


class Studio:
    def __init__(self, public_url: str | None = None):
        self.public_url = public_origin(public_url) if public_url else None
        self.managed_url = self.public_url
        self.controller_token = token_urlsafe(32)
        self.phone_token = token_urlsafe(32)
        self.manager_key = ""
        self.people_revision = 0
        self.peers: dict[WebSocket, tuple[str, str, asyncio.Lock]] = {}
        self.lock = asyncio.Lock()
        self.sequence = 0
        self.task = {"id": uuid4().hex, "mode": "identify"}
        self.samples: list[dict] = []
        self.processing: dict[int, str] = {}
        self.retakes: dict[int, str] = {}
        self.avatar = None
        self.busy = None
        self.latest = None
        self.recognition_history: deque[dict] = deque(maxlen=7)
        self.projection: PalmProjection | None = None
        self.projected_capture: tuple[str, list[float]] | None = None
        self.notice = "Waiting for a scan."
        self.tunnel = {"status": "external", "message": "Use the launcher or keep your existing tunnel running."}
        self.verifier = None

    def role(self, token: str) -> str | None:
        if not token.isascii():
            return None
        if token and compare_digest(token, self.controller_token):
            return "controller"
        if token and compare_digest(token, self.phone_token):
            return "phone"
        return None

    def require(self, request: Request, role: str | None = None) -> str:
        authorization = request.headers.get("authorization", "")
        actual = self.role(authorization.removeprefix("Bearer "))
        if actual is None or (role is not None and actual != role):
            raise HTTPException(401, "Pairing expired. Scan the new QR code.")
        return actual

    def phone_id(self) -> str | None:
        return next((client for role, client, _ in self.peers.values() if role == "phone"), None)

    def require_manager(self, request: Request, *, change: bool = False) -> str:
        role = self.require(request)
        if role == "controller":
            return role
        # Only the live scanner receives this extra key, never a QR link or HTTP snapshot.
        key = request.headers.get("x-scanner-key", "")
        if not key or not key.isascii() or not compare_digest(key, self.manager_key) or self.phone_id() is None:
            raise HTTPException(403, "Manage people on the paired device.")
        if change:
            if self.busy or request.headers.get("x-task-id") != self.task["id"]:
                raise HTTPException(409, "Capture progress changed. Check the task and retry.")
            if self.task["mode"] == "enroll" and request.url.path != "/api/studio/identify-mode":
                raise HTTPException(409, "Finish or cancel enrollment first.")
        return role

    def state(self, *, controller: bool = False) -> dict:
        snapshot = {
            "sequence": self.sequence, "busy": self.busy is not None,
            "phone_connected": self.phone_id() is not None,
            "processing": sorted(self.processing),
            "retakes": self.retakes.copy(),
            "samples": [{"id": s["id"], "slot": s["slot"], "debug": {"roi": s["debug"]["roi"]}}
                        for s in self.samples],
        }
        if not controller:
            return {
                **snapshot,
                "people_revision": self.people_revision,
                "task": {k: self.task[k] for k in ("id", "mode", "name", "side") if k in self.task},
                "latest": phone_result(self.latest),
            }
        return {
            **snapshot, "task": self.task,
            "phone_url": f"{self.public_url}/scan#pair={self.phone_token}" if self.public_url else None,
            "local_scanner_url": f"/scan#pair={self.phone_token}",
            "public_url": self.public_url, "notice": self.notice,
            "tunnel": self.tunnel if self.public_url == self.managed_url else {
                "status": "manual", "message": "Using a manual URL. Check that the tunnel is running.",
            },
            "latest": self.latest, "people": self.verifier.people(),
            "threshold": self.verifier.identify_threshold, "matching": self.verifier.matching,
            "model": self.verifier.encoder.name,
            "history": list(self.recognition_history),
        }

    async def send(self, socket: WebSocket, data: dict):
        peer = self.peers.get(socket)
        if peer is None:
            return
        try:
            async with peer[2]:
                if socket not in self.peers:
                    return
                await asyncio.wait_for(socket.send_json(data), timeout=3)
        except (RuntimeError, OSError, asyncio.TimeoutError, WebSocketDisconnect):
            self.peers.pop(socket, None)

    async def publish(self):
        self.sequence += 1
        packet = {"type": "state", "state": self.state(), "scanner_key": self.manager_key}
        controller_packet = {"type": "state", "state": self.state(controller=True)}
        await asyncio.gather(*(self.send(socket, controller_packet if role == "controller" else packet)
                               for socket, (role, _, _) in list(self.peers.items())))

    def reset_samples(self):
        self.samples = []
        self.processing.clear()
        self.retakes.clear()

    def retain_consistent_pair(self):
        # Check in capture order, even when a slower request finished last.
        keep = self.samples[:1]
        for first, second in combinations(self.samples, 2):
            try:
                self.verifier.check_sample(second["feature"], [first["feature"]])
            except SampleRejected:
                continue
            keep = [first, second]
            break
        kept_slots = {s["slot"] for s in keep}
        for sample in self.samples:
            if sample["slot"] not in kept_slots:
                self.retakes[sample["slot"]] = "Retake this photo using the same hand."
        self.samples = keep

    def identify_mode(self):
        self.task = {"id": uuid4().hex, "mode": "identify"}
        self.reset_samples()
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
                if request.headers.get("authorization") or not local_console(request):
                    role = studio.require(request)
                    if role == "phone":
                        person_id = (studio.latest or {}).get("id")
                        result_avatar = person_id and request.method == "GET" and path == f"/api/people/{person_id}/avatar"
                        if path == "/api/identify":
                            raise HTTPException(403, "Upload from the paired capture page.")
                        if not result_avatar:
                            studio.require_manager(request)
            except HTTPException as exc:
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        response = await call_next(request)
        if path.startswith("/api/") or path in {"/", "/scan", "/app.webmanifest"}:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        elif path.startswith("/assets/") and path.endswith((".js", ".mjs", ".css")):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/api/studio/bootstrap")
    async def bootstrap(request: Request):
        if not local_console(request):
            raise HTTPException(403, "Open http://127.0.0.1:8000 on the host and scan the QR code.")
        return {"controller_token": studio.controller_token, "state": studio.state(controller=True)}

    @app.get("/api/studio/state")
    async def state(request: Request):
        role = studio.require(request)
        return studio.state(controller=role == "controller")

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
                "capture_id", "status", "id", "name", "side", "score", "threshold", "best_sample",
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
            raise HTTPException(422, "Enter a valid HTTPS URL.")
        import qrcode

        output = BytesIO()
        qrcode.make(url).save(output, format="PNG")
        return Response(output.getvalue(), media_type="image/png", headers={"Cache-Control":"no-store"})

    @app.websocket("/ws")
    async def channel(socket: WebSocket, client_id: str = ""):
        token = next((s.removeprefix("token.") for s in socket.scope.get("subprotocols", []) if s.startswith("token.")), "")
        origin = socket.headers.get("origin")
        if origin and urlsplit(origin).netloc != socket.headers.get("host"):
            await socket.close(code=4401)
            return
        await socket.accept(subprotocol="palmverify" if "palmverify" in socket.scope.get("subprotocols", []) else None)
        # Check and claim the single scanner slot without yielding between them.
        role = studio.role(token)
        if role is None or not client_id or len(client_id) > 80:
            await socket.close(code=4401)
            return
        replaced = []
        if role == "phone" and studio.phone_id() is not None:
            if studio.phone_id() != client_id:
                await socket.close(code=4409, reason="A phone is already paired. Disconnect it and scan again.")
                return
            for previous, (previous_role, _, _) in list(studio.peers.items()):
                if previous_role == "phone":
                    studio.peers.pop(previous, None)
                    replaced.append(previous)
        if role == "phone":
            studio.manager_key = token_urlsafe(32)
        studio.peers[socket] = (role, client_id, asyncio.Lock())
        try:
            for previous in replaced:
                try:
                    await previous.close(code=4409)
                except (RuntimeError, OSError, WebSocketDisconnect):
                    pass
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
        return studio.state(controller=True)

    @app.post("/api/studio/tunnel")
    async def tunnel_status(request: Request):
        studio.require(request, "controller")
        body = await request.json()
        if body.get("status") not in {"starting", "connected", "error", "manual", "stopped"}:
            raise HTTPException(422, "Invalid tunnel status.")
        if body.get("public_url"):
            try:
                managed_url = public_origin(body["public_url"])
                if studio.public_url == studio.managed_url:
                    studio.public_url = managed_url
                studio.managed_url = managed_url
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
            studio.manager_key = ""
            old_phones = [socket for socket, (role, _, _) in studio.peers.items() if role == "phone"]
            for socket in old_phones:
                studio.peers.pop(socket, None)
            studio.identify_mode()
            studio.notice = "Phone disconnected. Scan the new QR code."
        for socket in old_phones:
            try:
                await asyncio.wait_for(socket.close(code=4401, reason="Scan again to pair."), timeout=2)
            except (RuntimeError, OSError, WebSocketDisconnect, asyncio.TimeoutError):
                pass
        await studio.publish()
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
        async with studio.lock:
            role = studio.require_manager(request, change=True)
            name = name.strip()
            if person_id:
                person = next((p for p in studio.verifier.people() if p["id"] == person_id), None)
                if person is None:
                    raise HTTPException(404, "Profile deleted. Refresh the list.")
                name = person["name"]
                if studio.verifier.store.get(person_id, side, studio.verifier.version) is not None and not replace:
                    raise HTTPException(409, "This hand is enrolled. Replace it or select the other hand.")
            elif not name:
                raise HTTPException(422, "Enter a name.")
            try:
                studio.avatar = read_avatar(avatar) if avatar is not None and not person_id else None
            except CaptureError as exc:
                raise HTTPException(422, str(exc)) from exc
            studio.task = {"id": uuid4().hex, "mode": "enroll", "name": name,
                           "person_id": person_id, "side": side, "replace": replace}
            studio.reset_samples()
            studio.latest = None
            studio.projected_capture = None
            studio.notice = "Take three photos of the same palm on your phone."
            await studio.publish()
        return studio.state(controller=role == "controller")

    @app.post("/api/studio/identify-mode")
    async def identify_mode(request: Request):
        async with studio.lock:
            role = studio.require_manager(request, change=True)
            studio.identify_mode()
            studio.notice = "Ready to identify."
            await studio.publish()
        return studio.state(controller=role == "controller")

    @app.delete("/api/studio/samples/{sample_id}")
    async def delete_sample(sample_id: str, request: Request, client_id: str = ""):
        async with studio.lock:
            role = studio.require(request)
            if role == "phone" and studio.phone_id() != client_id:
                raise HTTPException(409, "Connection changed. Reconnect and retake.")
            if studio.task["mode"] != "enroll" or studio.busy:
                raise HTTPException(409, "Wait until processing finishes to retake.")
            if not any(s["id"] == sample_id for s in studio.samples):
                raise HTTPException(409, "Samples changed. Check progress.")
            studio.samples = [sample for sample in studio.samples if sample["id"] != sample_id]
            studio.latest = None
            studio.notice = f"Kept {len(studio.samples)} / 3 photos. Retake the rest."
            await studio.publish()
        studio.require(request)
        return {"ok": True, "state": studio.state(controller=role == "controller")}

    @app.post("/api/studio/capture")
    async def capture(
        request: Request, photo: Annotated[UploadFile, File()],
        task_id: Annotated[str, Form()], client_id: Annotated[str, Form()],
        slot: Annotated[int | None, Form(ge=0, le=2)] = None,
    ):
        studio.require(request, "phone")
        image = read_photo(photo, 4 * 1024 * 1024)
        capture_id = uuid4().hex
        async with studio.lock:
            studio.require(request, "phone")
            if studio.phone_id() != client_id:
                raise HTTPException(409, "Connection changed. Reconnect before capturing.")
            if task_id != studio.task["id"]:
                raise HTTPException(409, "Task updated. Follow the new instructions.")
            if studio.busy:
                raise HTTPException(409, "Processing the last photo. Please wait.")
            task = studio.task.copy()
            if task["mode"] == "enroll":
                taken = set(studio.processing) | {s["slot"] for s in studio.samples}
                if slot is None:  # Older clients submit one photo at a time.
                    slot = next((i for i in range(3) if i not in taken), None)
                if slot is None or slot in taken:
                    raise HTTPException(409, "Already submitted. Check progress.")
                studio.processing[slot] = capture_id
                studio.retakes.pop(slot, None)
            else:
                if slot is not None:
                    raise HTTPException(409, "Enrollment ended.")
                studio.busy = capture_id
            studio.notice = "Processing photo…"
        failure = None
        try:
            await studio.publish()
            start = perf_counter()
            feature, debug = await run_in_threadpool(studio.verifier.inspect, image)
            async with studio.lock:
                if task_id != studio.task["id"]:
                    raise HTTPException(409, "Task changed. Take a new photo.")
                if task["mode"] == "enroll":
                    studio.processing.pop(slot)
                    sample = {"id": capture_id, "slot": slot, "feature": feature, "debug": debug}
                    studio.samples.append(sample)
                    studio.samples.sort(key=lambda item: item["slot"])
                    result = {"status": "sample", "slot": slot, "name": task["name"], "side": task["side"],
                              "count": len(studio.samples)}
                    if len(studio.samples) == 3:
                        try:
                            features = [item["feature"] for item in studio.samples]
                            projection = studio.projection.project_enrollment(features) if studio.projection else None
                            person_id = studio.verifier.save_person_features(
                                task["person_id"], task["name"], studio.avatar, task["side"], features,
                                task["replace"], projection=projection,
                            )
                        except SampleRejected:
                            # A delayed first photo may be the outlier. Keep a mutually
                            # consistent pair, regardless of network completion order.
                            studio.retain_consistent_pair()
                            raise
                        except Exception:
                            studio.samples = [s for s in studio.samples if s["id"] != capture_id]
                            raise
                        result.update(status="enrolled", id=person_id,
                                      has_avatar=studio.verifier.store.avatar(person_id) is not None)
                        studio.people_revision += 1
                        studio.identify_mode()
                        studio.notice = f"{task['name']} enrolled. Ready to scan."
                    else:
                        studio.notice = f"Extracted {len(studio.samples)} / 3 samples."
                else:
                    result = await run_in_threadpool(studio.verifier.identify_feature, feature)
                    if studio.projection is not None:
                        point = studio.projection.project(feature)
                        studio.projected_capture = (capture_id, point) if point is not None else None
                    studio.notice = "Done. Move your hand away to scan again."
                result.update(
                    capture_id=capture_id, debug=debug,
                    server_ms=round((perf_counter() - start) * 1000, 1),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                )
                studio.latest = result
                if task["mode"] == "identify" and result["status"] in {"matched", "unknown"}:
                    studio.recognition_history.appendleft({key: result[key] for key in (
                        "capture_id", "timestamp", "status", "name", "side", "score",
                    ) if key in result})
        except (CaptureError, SampleRejected, TemplateExists) as exc:
            async with studio.lock:
                if task_id == studio.task["id"]:
                    if slot is not None and not isinstance(exc, SampleRejected):
                        studio.retakes[slot] = str(exc)
                    studio.notice = str(exc)
                    studio.latest = {
                        "status": "retry", "message": str(exc), "capture_id": capture_id,
                        "server_ms": round((perf_counter() - start) * 1000, 1),
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
            failure = str(exc)
        finally:
            async with studio.lock:
                if studio.busy == capture_id:
                    studio.busy = None
                if slot is not None and studio.processing.get(slot) == capture_id:
                    del studio.processing[slot]
            await studio.publish()
        # HTTP and WebSocket can arrive in either order. Both carry a revision.
        studio.require(request, "phone")
        if failure is not None:
            return JSONResponse({"detail": failure, "state": studio.state()}, status_code=422)
        return {**phone_result(result), "state": studio.state()}

    @app.delete("/api/people/{person_id}")
    async def delete_person(person_id: str, request: Request):
        async with studio.lock:
            studio.require_manager(request, change=True)
            if not studio.verifier.store.delete_person(person_id):
                raise HTTPException(404, "Profile deleted.")
            studio.people_revision += 1
            if studio.task.get("person_id") == person_id:
                studio.identify_mode()
            if studio.latest and (studio.latest.get("id") == person_id or
                                  any(item["id"] == person_id for item in studio.latest.get("top_k", []))):
                studio.latest = None
            await studio.publish()
        return {"ok": True}

    @app.delete("/api/people/{person_id}/hands/{side}")
    async def delete_hand(person_id: str, side: Literal["left", "right"], request: Request):
        async with studio.lock:
            studio.require_manager(request, change=True)
            if not studio.verifier.store.delete_hand(person_id, side):
                raise HTTPException(404, "Template deleted.")
            studio.people_revision += 1
            if studio.task.get("person_id") == person_id and studio.task.get("side") == side:
                studio.identify_mode()
            if studio.latest and any(item.get("id") == person_id and item.get("side") == side
                                     for item in [studio.latest, *studio.latest.get("top_k", [])]):
                studio.latest = None
            await studio.publish()
        return {"ok": True}

    return studio
