"""Lightweight ResNet18-FPN double-finger-gap & palm-center keypoint detector."""

from __future__ import annotations

from hashlib import sha256
import math
from pathlib import Path
from threading import Lock

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.nn import functional as F

INPUT_SIZE = 256
HEATMAP_SIZE = 64
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
DFG_MODEL = "dfg_detector.pt"
DFG_CROP_VERSION = "dfg-detector-v1"
DEFAULT_CONF_THRESHOLD = 0.35
RESNET18_URL = "https://download.pytorch.org/models/resnet18-f37072fd.pth"


class BasicBlock(nn.Module):
    def __init__(self, in_ch: int, out_ch: int, stride: int = 1):
        super().__init__()
        self.conv1 = nn.Conv2d(in_ch, out_ch, 3, stride=stride, padding=1, bias=False)
        self.bn1 = nn.BatchNorm2d(out_ch)
        self.relu = nn.ReLU(inplace=True)
        self.conv2 = nn.Conv2d(out_ch, out_ch, 3, stride=1, padding=1, bias=False)
        self.bn2 = nn.BatchNorm2d(out_ch)
        self.downsample = (
            nn.Sequential(
                nn.Conv2d(in_ch, out_ch, 1, stride=stride, bias=False),
                nn.BatchNorm2d(out_ch),
            )
            if stride != 1 or in_ch != out_ch
            else None
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        identity = x if self.downsample is None else self.downsample(x)
        out = self.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        return self.relu(out + identity)


def _make_layer(in_ch: int, out_ch: int, blocks: int, stride: int = 1) -> nn.Sequential:
    layers = [BasicBlock(in_ch, out_ch, stride)]
    for _ in range(1, blocks):
        layers.append(BasicBlock(out_ch, out_ch, 1))
    return nn.Sequential(*layers)


class DoubleFingerGapNet(nn.Module):
    """ResNet18 encoder + FPN decoder outputting 3 heatmaps [p5, p6, pc] at 64x64."""

    def __init__(self, fpn_channels: int = 128):
        super().__init__()
        # Standard ResNet18 backbone names so official ImageNet weights load directly.
        self.conv1 = nn.Conv2d(3, 64, 7, stride=2, padding=3, bias=False)
        self.bn1 = nn.BatchNorm2d(64)
        self.relu = nn.ReLU(inplace=True)
        self.maxpool = nn.MaxPool2d(3, stride=2, padding=1)
        self.layer1 = _make_layer(64, 64, 2, stride=1)
        self.layer2 = _make_layer(64, 128, 2, stride=2)
        self.layer3 = _make_layer(128, 256, 2, stride=2)
        self.layer4 = _make_layer(256, 512, 2, stride=2)

        self.lat4 = nn.Conv2d(512, fpn_channels, 1)
        self.lat3 = nn.Conv2d(256, fpn_channels, 1)
        self.lat2 = nn.Conv2d(128, fpn_channels, 1)
        self.lat1 = nn.Conv2d(64, fpn_channels, 1)

        self.smooth3 = nn.Sequential(
            nn.Conv2d(fpn_channels, fpn_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels),
            nn.ReLU(inplace=True),
        )
        self.smooth2 = nn.Sequential(
            nn.Conv2d(fpn_channels, fpn_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels),
            nn.ReLU(inplace=True),
        )
        self.smooth1 = nn.Sequential(
            nn.Conv2d(fpn_channels, fpn_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(fpn_channels),
            nn.ReLU(inplace=True),
        )
        self.head = nn.Sequential(
            nn.Conv2d(fpn_channels, 64, 3, padding=1, bias=False),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.Conv2d(64, 3, 1),
        )
        # Initialize bias to -2.19 (sigmoid ~ 0.1) for clean background suppression.
        nn.init.constant_(self.head[-1].bias, -2.19)

    def load_imagenet_backbone(self) -> bool:
        try:
            state = torch.hub.load_state_dict_from_url(RESNET18_URL, progress=False)
            filtered = {k: v for k, v in state.items() if not k.startswith("fc.")}
            missing, unexpected = self.load_state_dict(filtered, strict=False)
            return len(unexpected) == 0 and any(k.startswith("layer4") for k in filtered)
        except Exception:
            return False

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.maxpool(self.relu(self.bn1(self.conv1(x))))
        c1 = self.layer1(x)  #64x64
        c2 = self.layer2(c1)  #32x32
        c3 = self.layer3(c2)  #16x16
        c4 = self.layer4(c3)  #8x8

        p4 = self.lat4(c4)
        p3 = self.smooth3(self.lat3(c3) + F.interpolate(p4, size=c3.shape[-2:], mode="bilinear", align_corners=False))
        p2 = self.smooth2(self.lat2(c2) + F.interpolate(p3, size=c2.shape[-2:], mode="bilinear", align_corners=False))
        p1 = self.smooth1(self.lat1(c1) + F.interpolate(p2, size=c1.shape[-2:], mode="bilinear", align_corners=False))
        return self.head(p1)


def letterbox_image(image: Image.Image, target_size: int = INPUT_SIZE) -> tuple[Image.Image, float, float, float]:
    """Resize preserving aspect ratio and center-pad onto a neutral gray square."""
    w, h = image.size
    scale = target_size / float(max(w, h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = image.resize((nw, nh), Image.Resampling.BILINEAR)
    canvas = Image.new("RGB", (target_size, target_size), (128, 128, 128))
    pad_x = (target_size - nw) // 2
    pad_y = (target_size - nh) // 2
    canvas.paste(resized, (pad_x, pad_y))
    return canvas, scale, float(pad_x), float(pad_y)


def canvas_to_tensor(canvas: Image.Image) -> torch.Tensor:
    arr = np.asarray(canvas, dtype=np.float32) / 255.0
    arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
    return torch.from_numpy(arr).permute(2, 0, 1)


def decode_heatmaps_local(logits: torch.Tensor, radius: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Decode (B, 3, H, W) logits to subpixel normalized coords (B, 3, 2) and peak confs (B, 3)."""
    probs = torch.sigmoid(logits).detach().cpu().numpy()
    b, k, h, w = probs.shape
    coords = np.zeros((b, k, 2), dtype=np.float64)
    confs = np.zeros((b, k), dtype=np.float64)
    for bi in range(b):
        for ki in range(k):
            hm = probs[bi, ki]
            flat_idx = int(np.argmax(hm))
            py, px = divmod(flat_idx, w)
            confs[bi, ki] = float(hm[py, px])
            y0, y1 = max(0, py - radius), min(h, py + radius + 1)
            x0, x1 = max(0, px - radius), min(w, px + radius + 1)
            patch = hm[y0:y1, x0:x1] ** 2
            total = float(patch.sum())
            if total > 1e-12:
                ys = (np.arange(y0, y1, dtype=np.float64) + 0.5) / h
                xs = (np.arange(x0, x1, dtype=np.float64) + 0.5) / w
                cx = float((patch * xs[None, :]).sum() / total)
                cy = float((patch * ys[:, None]).sum() / total)
            else:
                cx = (px + 0.5) / w
                cy = (py + 0.5) / h
            coords[bi, ki] = (cx, cy)
    return coords, confs


def dfg_corners_from_points(
    p5: np.ndarray, p6: np.ndarray, pc: np.ndarray,
    confs: np.ndarray, image_size: tuple[int, int],
    conf_threshold: float = DEFAULT_CONF_THRESHOLD,
    error_cls: type[Exception] = ValueError,
) -> np.ndarray:
    """Validate predicted [p5, p6, pc] keypoints and compute exact official double-finger-gap ROI quad."""
    if float(np.min(confs)) < conf_threshold:
        raise error_cls("Show one complete, clearly visible palm.")
    # The gap centers set rotation and scale. The palm point checks the crop direction.
    vec = p6 - p5
    unit_len = float(np.linalg.norm(vec))
    side = 2.5 * unit_len
    if not math.isfinite(side) or side < 48.0:
        raise error_cls("Move closer.")
    x_axis = vec / unit_len
    y_axis = np.array([-x_axis[1], x_axis[0]], dtype=np.float64)
    mid = 0.5 * (p5 + p6)

    # Triangle consistency check against predicted palm center pc (ground truth: x=0, y=1.75*L).
    rel = pc - mid
    pc_y = float(np.dot(rel, y_axis)) / unit_len
    pc_x = float(np.dot(rel, x_axis)) / unit_len
    if not (0.95 <= pc_y <= 2.65 and abs(pc_x) <= 0.65):
        raise error_cls("Face the camera with fingers spread.")

    center = mid + 1.75 * unit_len * y_axis
    half = 1.25 * unit_len
    corners = np.stack([
        center - half * x_axis - half * y_axis,  # top_left
        center - half * x_axis + half * y_axis,  # bottom_left
        center + half * x_axis + half * y_axis,  # bottom_right
        center + half * x_axis - half * y_axis,  # top_right
    ])
    w, h = image_size
    tol = 0.08 * side
    if (
        np.any(corners[:, 0] < -tol)
        or np.any(corners[:, 0] > w + tol)
        or np.any(corners[:, 1] < -tol)
        or np.any(corners[:, 1] > h + tol)
    ):
        raise error_cls("Center the entire palm.")
    return corners


def crop_quad_with_safe_pad(image: Image.Image, corners: np.ndarray, roi_size: int = 224) -> Image.Image:
    """Crop oriented square quad; pad with white like generateROI.m if corners slightly exceed border."""
    w, h = image.size
    pad_l = max(0, int(math.ceil(-float(corners[:, 0].min()))))
    pad_t = max(0, int(math.ceil(-float(corners[:, 1].min()))))
    pad_r = max(0, int(math.ceil(float(corners[:, 0].max()) - w)))
    pad_b = max(0, int(math.ceil(float(corners[:, 1].max()) - h)))
    if pad_l or pad_t or pad_r or pad_b:
        padded = Image.new("RGB", (w + pad_l + pad_r, h + pad_t + pad_b), (255, 255, 255))
        padded.paste(image, (pad_l, pad_t))
        shifted = corners + np.array([pad_l, pad_t], dtype=np.float64)
        return padded.transform(
            (roi_size, roi_size), Image.Transform.QUAD, shifted.ravel().tolist(),
            resample=Image.Resampling.BILINEAR,
        )
    return image.transform(
        (roi_size, roi_size), Image.Transform.QUAD, corners.ravel().tolist(),
        resample=Image.Resampling.BILINEAR,
    )


class DoubleFingerGapCropper:
    """Drop-in palm ROI cropper powered by DoubleFingerGapNet."""

    def __init__(
        self, model_path: Path, device: str = "cpu",
        conf_threshold: float | None = None,
    ):
        if not model_path.is_file():
            raise FileNotFoundError(f"DFG detector checkpoint not found: {model_path}")
        checkpoint = torch.load(model_path, map_location="cpu", weights_only=True)
        self.device = torch.device("cuda" if device == "cuda" and torch.cuda.is_available() else "cpu")
        self.model = DoubleFingerGapNet(fpn_channels=checkpoint.get("fpn_channels", 128))
        self.model.load_state_dict(checkpoint["model"])
        self.model.to(self.device).eval()
        self.conf_threshold = (
            float(conf_threshold)
            if conf_threshold is not None
            else float(checkpoint.get("conf_threshold", DEFAULT_CONF_THRESHOLD))
        )
        self.fingerprint = sha256(model_path.read_bytes()).hexdigest()
        self.lock = Lock()

    def close(self) -> None:
        pass

    @torch.inference_mode()
    def _predict_canvas(self, canvas: Image.Image) -> tuple[np.ndarray, np.ndarray]:
        tensor = canvas_to_tensor(canvas).unsqueeze(0).to(self.device)
        with self.lock:
            logits = self.model(tensor)
        coords, confs = decode_heatmaps_local(logits)
        return coords[0], confs[0]

    def crop_details(
        self, image: Image.Image, error_cls: type[Exception] = ValueError, roi_size: int = 224,
    ) -> tuple[Image.Image, np.ndarray, np.ndarray]:
        canvas, scale, pad_x, pad_y = letterbox_image(image, INPUT_SIZE)
        # Single forward pass handles full 360°; rotate retries trigger only on failure.
        attempts = (
            (canvas, 0),
            (canvas.transpose(Image.Transpose.ROTATE_180), 180),
            (canvas.transpose(Image.Transpose.ROTATE_90), 90),
            (canvas.transpose(Image.Transpose.ROTATE_270), 270),
        )
        last_error: Exception | None = None
        for frame, angle in attempts:
            pts_norm, confs = self._predict_canvas(frame)
            if angle == 180:
                pts_norm = 1.0 - pts_norm
            elif angle == 90:
                pts_norm = np.stack([1.0 - pts_norm[:, 1], pts_norm[:, 0]], axis=-1)
            elif angle == 270:
                pts_norm = np.stack([pts_norm[:, 1], 1.0 - pts_norm[:, 0]], axis=-1)
            pts_orig = (pts_norm * float(INPUT_SIZE) - np.array([pad_x, pad_y])) / scale
            try:
                corners = dfg_corners_from_points(
                    pts_orig[0], pts_orig[1], pts_orig[2], confs, image.size,
                    conf_threshold=self.conf_threshold, error_cls=error_cls,
                )
                roi = crop_quad_with_safe_pad(image, corners, roi_size=roi_size)
                return roi, pts_orig, corners
            except error_cls as exc:
                last_error = exc
        assert last_error is not None
        raise last_error
