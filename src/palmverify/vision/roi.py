"""Locate a hand with MediaPipe and sample an oriented square at its palm."""

from io import BytesIO
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

LANDMARK_MODEL = "hand_landmarker.task"
LANDMARK_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
CROP_VERSION = "mediapipe-palm-v2"
ROI_SIZE = 224


class CaptureError(ValueError):
    """The image needs to be replaced by a clearer capture."""


def decode_image(data: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise CaptureError("请选择 JPG、PNG 或 WebP 照片。")
            return ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise CaptureError("照片读取失败，请换一张清晰的照片。") from exc


def palm_corners(points: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    # Wrist and the knuckles at the bases of the four long fingers.
    wrist = points[0]
    knuckles = points[[5, 9, 13, 17]]
    across = knuckles[-1] - knuckles[0]
    palm_width = np.linalg.norm(across)
    if palm_width < 48:
        raise CaptureError("手掌在照片里太小，请靠近一些重拍。")
    across = across / palm_width
    palmward = np.array([-across[1], across[0]])
    knuckle_center = knuckles.mean(axis=0)
    wrist_distance = np.dot(wrist - knuckle_center, palmward)
    if abs(wrist_distance) < 0.35 * palm_width:
        raise CaptureError("请将手掌正对镜头并伸开手指。")
    if wrist_distance < 0:
        palmward = -palmward
    rightward = np.array([palmward[1], -palmward[0]])
    center = knuckle_center + 0.42 * abs(wrist_distance) * palmward
    half_side = 0.42 * palm_width
    top_left = center - half_side * (rightward + palmward)
    bottom_left = center + half_side * (-rightward + palmward)
    bottom_right = center + half_side * (rightward + palmward)
    top_right = center + half_side * (rightward - palmward)
    corners = np.stack([top_left, bottom_left, bottom_right, top_right])
    if np.any(corners < 0) or np.any(corners >= np.array(size)):
        raise CaptureError("掌心太靠近画面边缘，请把整只手放进画面。")
    return corners


def crop_landmarks(image: Image.Image, points: np.ndarray) -> Image.Image:
    corners = palm_corners(points, image.size)
    return image.transform(
        (ROI_SIZE, ROI_SIZE), Image.Transform.QUAD, corners.ravel().tolist(),
        resample=Image.Resampling.BILINEAR,
    )


class PalmCropper:
    def __init__(self, model_path: Path):
        if not model_path.is_file():
            raise FileNotFoundError(f"Download the Hand Landmarker model first: {model_path}")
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
        self.detector.close()

    def crop(self, image: Image.Image) -> Image.Image:
        return self.crop_details(image)[0]

    def crop_details(self, image: Image.Image) -> tuple[Image.Image, np.ndarray, np.ndarray]:
        preview = image.copy()
        preview.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
        width, height = preview.size
        size = float(max(width, height))
        margin = int(size * 0.16)
        square = Image.new("RGB", (int(size) + 2 * margin,) * 2, (128, 128, 128))
        left = (square.width - width) // 2
        top = (square.height - height) // 2
        square.paste(preview, (left, top))
        attempts = (
            (preview, 0, 0, False),
            (square, left, top, False),
            (square.transpose(Image.Transpose.ROTATE_180), left, top, True),
        )
        correction = np.array(image.size) / np.array(preview.size)
        crop_error = None
        for frame, x_offset, y_offset, rotated in attempts:
            points = self.landmarks(frame)
            if points is None:
                continue
            if rotated:
                points = 1 - points
            coordinates = (points * np.array(frame.size) - (x_offset, y_offset)) * correction
            try:
                corners = palm_corners(coordinates, image.size)
                return crop_landmarks(image, coordinates), coordinates, corners
            except CaptureError as exc:
                crop_error = exc
        if crop_error:
            raise crop_error
        raise CaptureError("请在画面中只放一只完整、清晰的手掌，然后重拍。")

    def landmarks(self, image: Image.Image) -> np.ndarray | None:
        frame = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.array(image))
        with self.lock:
            result = self.detector.detect(frame)
        if len(result.hand_landmarks) > 1:
            raise CaptureError("请在画面中只放一只完整、清晰的手掌，然后重拍。")
        if not result.hand_landmarks:
            return None
        points = np.array([(point.x, point.y) for point in result.hand_landmarks[0]])
        if not np.isfinite(points).all():
            return None
        return points
