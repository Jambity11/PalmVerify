"""Serve the desktop console, paired phone scanner and palm recognition API."""

import argparse
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
import torch
import uvicorn
from PIL import Image, ImageOps

from palmverify.verification import PalmVerifier
from palmverify.projection import PalmProjection
from palmverify.vision.roi import LANDMARK_MODEL, CaptureError, decode_image
from palmverify.studio import install_studio, public_origin

MAX_UPLOAD = 20 * 1024 * 1024
Photo = Annotated[UploadFile, File()]


class BrowserAssets(StaticFiles):
    """Keep browser runtime MIME types independent of the Windows registry."""

    async def get_response(self, path: str, scope):
        if Path(path.casefold()).parts[:1] == ("workbench",):
            raise HTTPException(404)
        response = await super().get_response(path, scope)
        content_type = {
            ".js": "text/javascript; charset=utf-8",
            ".mjs": "text/javascript; charset=utf-8",
            ".wasm": "application/wasm",
            ".css": "text/css; charset=utf-8",
        }.get(Path(path).suffix.lower())
        if content_type and response.status_code in {200, 206}:
            response.headers["Content-Type"] = content_type
        return response


def photo_bytes(photo: UploadFile, limit: int = MAX_UPLOAD) -> bytes:
    data = photo.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Image exceeds {limit // (1024 * 1024)} MB. Reduce its size.")
    if not data:
        raise HTTPException(422, "Select a palm photo.")
    return data


def avatar_bytes(avatar: UploadFile) -> bytes:
    data = photo_bytes(avatar, 3 * 1024 * 1024)
    image = decode_image(data)
    with Image.open(BytesIO(data)) as source:
        if "A" in source.getbands() or "transparency" in source.info:
            foreground = ImageOps.fit(
                ImageOps.exif_transpose(source).convert("RGBA"),
                (192, 192), Image.Resampling.LANCZOS,
            )
            image = Image.new("RGB", foreground.size, "#eaf2ff")
            image.paste(foreground, mask=foreground.getchannel("A"))
    output = BytesIO()
    ImageOps.fit(image, (192, 192), Image.Resampling.LANCZOS).save(output, "JPEG", quality=86)
    return output.getvalue()


def create_app(
    checkpoint: Path | None, calibration: Path, landmarker: Path, database: Path,
    web_dir: Path, device: str, dinov2: Path | None = None, identify_threshold: float | None = None,
    public_url: str | None = None, detector: Path | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.verifier = PalmVerifier(
            checkpoint, calibration, landmarker, database, device, dinov2, identify_threshold, detector,
        )
        app.state.studio.verifier = app.state.verifier
        app.state.studio.projection = PalmProjection.load(database, app.state.verifier.version)
        try:
            yield
        finally:
            app.state.verifier.close()

    app = FastAPI(title="PalmVerify", lifespan=lifespan)
    app.mount("/assets", BrowserAssets(directory=web_dir), name="assets")

    @app.get("/", include_in_schema=False)
    def index():
        workbench = web_dir / "workbench-build" / "index.html"
        if workbench.is_file():
            return FileResponse(workbench)
        return FileResponse(web_dir / "console.html")

    @app.get("/scan", include_in_schema=False)
    def scan_phone():
        return FileResponse(web_dir / "scan.html")

    @app.get("/app.webmanifest", include_in_schema=False)
    def manifest():
        return FileResponse(web_dir / "app.webmanifest", media_type="application/manifest+json")

    @app.get("/sw.js", include_in_schema=False)
    def retire_service_worker():
        return FileResponse(web_dir / "sw.js", headers={"Cache-Control": "no-cache"})

    @app.get("/models/hand-landmarker.task", include_in_schema=False)
    def browser_landmarker():
        return FileResponse(landmarker, media_type="application/octet-stream")

    @app.get("/api/health")
    def health():
        return {"ready": True}

    @app.get("/api/people")
    def list_people():
        verifier = app.state.verifier
        return verifier.people()

    @app.get("/api/people/{person_id}/avatar")
    def person_avatar(person_id: str):
        image = app.state.verifier.store.avatar(person_id)
        if image is None:
            raise HTTPException(404, "Avatar not found.")
        return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})

    @app.post("/api/identify")
    def identify(photo: Photo):
        if app.state.studio.task["mode"] == "enroll":
            raise HTTPException(409, "Finish or cancel enrollment before scanning.")
        try:
            return app.state.verifier.identify(photo_bytes(photo, 4 * 1024 * 1024))
        except CaptureError as exc:
            raise HTTPException(422, str(exc)) from exc

    install_studio(app, public_url, photo_bytes, avatar_bytes)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    models = parser.add_mutually_exclusive_group()
    models.add_argument("--checkpoint", type=Path)
    models.add_argument("--dinov2", type=Path, help="Local DINOv2 Small Safetensors directory.")
    parser.add_argument("--calibration", type=Path)
    parser.add_argument("--identify-threshold", type=float)
    parser.add_argument("--landmarker", type=Path, default=Path("artifacts") / LANDMARK_MODEL)
    parser.add_argument("--detector", type=Path, help="Backend palm ROI detector (.pt or .task).")
    parser.add_argument("--database", type=Path)
    parser.add_argument("--web-dir", type=Path, default=Path("web"))
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--public-url", type=public_origin, help="HTTPS origin used for phone pairing.")
    args = parser.parse_args()
    artifacts = Path("artifacts")
    if args.dinov2:
        calibration = args.calibration or artifacts / "dinov2-capture-report.json"
        database = args.database or artifacts / "dinov2-templates.sqlite3"
        model_files = [args.dinov2 / name for name in (
            "config.json", "preprocessor_config.json", "model.safetensors",
        )]
    else:
        args.checkpoint = args.checkpoint or artifacts / "mobilenetv2_gdc" / "best.pt"
        calibration = args.calibration or artifacts / "mobilenetv2_gdc" / "capture_report.json"
        database = args.database or artifacts / "templates.sqlite3"
        model_files = [args.checkpoint]
    for path in (*model_files, calibration, args.landmarker,
                 *((args.detector,) if args.detector else ()),
                 args.web_dir / "console.html", args.web_dir / "scan.html"):
        if not path.is_file():
            parser.error(f"Required runtime file not found: {path}")
    if args.device == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    app = create_app(
        args.checkpoint, calibration, args.landmarker, database, args.web_dir, args.device, args.dinov2,
        args.identify_threshold, args.public_url, args.detector,
    )
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
