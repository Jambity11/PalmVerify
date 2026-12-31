"""Locate a hand with MediaPipe and sample an oriented square at its palm."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from palmverify.vision.dfg_detector import (
    DFG_CROP_VERSION,
    DFG_MODEL,
    DoubleFingerGapCropper,
)

LANDMARK_MODEL = "hand_landmarker.task"
LANDMARK_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
CROP_VERSION = "mediapipe-palm-v3"
ROI_SIZE = 224


def default_cropper_model(artifacts_dir: Path, fallback: Path) -> Path:
    candidate = artifacts_dir / DFG_MODEL
    return candidate if candidate.is_file() else fallback


class CaptureError(ValueError):
    """The image needs to be replaced by a clearer capture."""


def decode_image(data: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise CaptureError("Choose a JPG, PNG or WebP image.")
            return ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CaptureError("Image unreadable. Try a clearer photo.") from exc


def palm_corners(points: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    # Wrist and the knuckles at the bases of the four long fingers.
    wrist = points[0]
    knuckles = points[[5, 9, 13, 17]]
    across = knuckles[-1] - knuckles[0]
    palm_width = np.linalg.norm(across)
    if palm_width < 48:
        raise CaptureError("Move closer.")
    across = across / palm_width
    palmward = np.array([-across[1], across[0]])
    knuckle_center = knuckles.mean(axis=0)
    wrist_distance = np.dot(wrist - knuckle_center, palmward)
    if abs(wrist_distance) < 0.35 * palm_width:
        raise CaptureError("Face the camera with fingers spread.")
    if wrist_distance < 0:
        palmward = -palmward
    rightward = np.array([palmward[1], -palmward[0]])
    # Calibrated on MPDv2 train split to align with official double-finger-gap ROIs
    # while staying invariant to wrist pitch/foreshortening.
    center = knuckle_center + 0.424 * palm_width * palmward
    half_side = 0.452 * palm_width
    top_left = center - half_side * (rightward + palmward)
    bottom_left = center + half_side * (-rightward + palmward)
    bottom_right = center + half_side * (rightward + palmward)
    top_right = center + half_side * (rightward - palmward)
    corners = np.stack([top_left, bottom_left, bottom_right, top_right])
    if np.any(corners < 0) or np.any(corners >= np.array(size)):
        raise CaptureError("Center the entire palm.")
    return corners


def crop_landmarks(image: Image.Image, points: np.ndarray) -> Image.Image:
    corners = palm_corners(points, image.size)
    return image.transform(
        (ROI_SIZE, ROI_SIZE), Image.Transform.QUAD, corners.ravel().tolist(),
        resample=Image.Resampling.BILINEAR,
    )


class PalmCropper:
    def __init__(self, model_path: Path, device: str = "cpu"):
        if not model_path.is_file():
            raise FileNotFoundError(f"Palm cropper model not found: {model_path}")
        self.model_path = model_path
        self.model_sha256 = sha256(model_path.read_bytes()).hexdigest()
        if model_path.suffix.lower() == ".pt":
            self.crop_version = DFG_CROP_VERSION
            self._dfg = DoubleFingerGapCropper(model_path, device=device)
            self.detector = None
            self.mp = None
            self.lock = Lock()
            return

        self._dfg = None
        self.crop_version = CROP_VERSION
        import mediapipe as mp

        self.mp = mp
        vision = mp.tasks.vision
        options = vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=model_path.read_bytes()),
            running_mode=vision.RunningMode.IMAGE,
            num_hands=2,
            min_hand_detection_confidence=0.30,
            min_hand_presence_confidence=0.35,
        )
        self.detector = vision.HandLandmarker.create_from_options(options)
        self.lock = Lock()

    def close(self) -> None:
        if self._dfg is not None:
            self._dfg.close()
        if self.detector is not None:
            self.detector.close()

    def crop(self, image: Image.Image) -> Image.Image:
        return self.crop_details(image)[0]

    def crop_details(self, image: Image.Image) -> tuple[Image.Image, np.ndarray, np.ndarray]:
        if self._dfg is not None:
            return self._dfg.crop_details(image, error_cls=CaptureError, roi_size=ROI_SIZE)
        preview = image.copy()
        preview.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
        width, height = preview.size
        size = float(max(width, height))

        def padded_attempts(margin_ratio: float):
            margin = int(size * margin_ratio)
            square = Image.new("RGB", (int(size) + 2 * margin,) * 2, (128, 128, 128))
            left = (square.width - width) // 2
            top = (square.height - height) // 2
            square.paste(preview, (left, top))
            return (
                (square, left, top, 0),
                (square.transpose(Image.Transpose.ROTATE_180), left, top, 180),
                (square.transpose(Image.Transpose.ROTATE_90), left, top, 90),
                (square.transpose(Image.Transpose.ROTATE_270), left, top, 270),
            )

        correction = np.array(image.size, dtype=np.float64) / np.array(preview.size, dtype=np.float64)
        crop_error = None
        # Try original frame and standard padding first; build wider padding lazily only if earlier attempts fail.
        for margin_ratio in (None, 0.16, 0.55):
            group = ((preview, 0, 0, 0),) if margin_ratio is None else padded_attempts(margin_ratio)
            for frame, x_offset, y_offset, angle in group:
                try:
                    points = self.landmarks(frame)
                except CaptureError as exc:
                    crop_error = exc
                    continue
                if points is None:
                    continue
                if angle == 180:
                    points = 1 - points
                elif angle == 90:
                    points = np.stack([1 - points[:, 1], points[:, 0]], axis=-1)
                elif angle == 270:
                    points = np.stack([points[:, 1], 1 - points[:, 0]], axis=-1)
                coordinates = (points * np.array(frame.size) - (x_offset, y_offset)) * correction
                try:
                    corners = palm_corners(coordinates, image.size)
                    return crop_landmarks(image, coordinates), coordinates, corners
                except CaptureError as exc:
                    crop_error = exc
        if crop_error:
            raise crop_error
        raise CaptureError("Show one complete, clearly visible palm.")

    def landmarks(self, image: Image.Image) -> np.ndarray | None:
        frame = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.array(image))
        with self.lock:
            result = self.detector.detect(frame)
        if len(result.hand_landmarks) > 1:
            raise CaptureError("Show one complete, clearly visible palm.")
        if not result.hand_landmarks:
            return None
        points = np.array([(point.x, point.y) for point in result.hand_landmarks[0]])
        if not np.isfinite(points).all():
            return None
        return points
