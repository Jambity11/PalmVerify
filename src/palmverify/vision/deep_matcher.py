"""Palm ROI matchers (MobileFaceNet / ResNet34) with ArcFace and shared preprocessing."""

from __future__ import annotations

from functools import lru_cache
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

IMAGE_SIZE = 224
EMBEDDING_SIZE = 512
SUPPORTED_ARCHS = ("mobilefacenet", "mobilenetv2_gdc", "resnet34")
SUPPORTED_PREPROCESS = ("none", "lcn_rgb", "y_clahe")
RESNET34_URL = "https://download.pytorch.org/models/resnet34-b627a593.pth"
MOBILENETV2_URL = "https://download.pytorch.org/models/mobilenet_v2-b0353104.pth"
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def conv_block(
    inputs: int, outputs: int, kernel: int, *,
    stride: int = 1, padding: int = 0, groups: int = 1, activate: bool = True,
) -> nn.Sequential:
    layers = [
        nn.Conv2d(inputs, outputs, kernel, stride, padding, groups=groups, bias=False),
        nn.BatchNorm2d(outputs),
    ]
    if activate:
        layers.append(nn.PReLU(outputs))
    return nn.Sequential(*layers)


class Bottleneck(nn.Module):
    def __init__(self, inputs: int, outputs: int, expansion: int, stride: int):
        super().__init__()
        expanded = inputs * expansion
        self.layers = nn.Sequential(
            conv_block(inputs, expanded, 1),
            conv_block(expanded, expanded, 3, stride=stride, padding=1, groups=expanded),
            conv_block(expanded, outputs, 1, activate=False),
        )
        self.residual = stride == 1 and inputs == outputs

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        features = self.layers(images)
        return images + features if self.residual else features


class MobileFaceNet(nn.Module):
    def __init__(self):
        super().__init__()
        layers = [
            conv_block(3, 64, 3, stride=2, padding=1),
            conv_block(64, 64, 3, padding=1, groups=64),
        ]
        # Expansion, output channels, block count and stride of the first block.
        inputs = 64
        for expansion, outputs, count, stride in (
            (2, 64, 5, 2), (4, 128, 1, 2), (2, 128, 6, 1),
            (4, 128, 1, 2), (2, 128, 2, 1),
        ):
            layers.append(Bottleneck(inputs, outputs, expansion, stride))
            layers.extend(Bottleneck(outputs, outputs, expansion, 1) for _ in range(count - 1))
            inputs = outputs
        self.features = nn.Sequential(
            *layers,
            conv_block(inputs, 512, 1),
            conv_block(512, 512, IMAGE_SIZE // 16, groups=512, activate=False),
            conv_block(512, EMBEDDING_SIZE, 1, activate=False),
            nn.Flatten(),
        )

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        return self.features(images)


class _ResNetBasicBlock(nn.Module):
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


def _make_resnet_layer(in_ch: int, out_ch: int, blocks: int, stride: int = 1) -> nn.Sequential:
    layers = [_ResNetBasicBlock(in_ch, out_ch, stride)]
    for _ in range(1, blocks):
        layers.append(_ResNetBasicBlock(out_ch, out_ch, 1))
    return nn.Sequential(*layers)


class ResNet34Embedder(nn.Module):
    """Pure-PyTorch ResNet34 encoder with ArcFace BNNeck outputting 512-D embeddings."""

    def __init__(self, dropout: float = 0.2):
        super().__init__()
        # Exact torchvision ResNet34 layer names so official ImageNet weights load directly.
        self.conv1 = nn.Conv2d(3, 64, 7, stride=2, padding=3, bias=False)
        self.bn1 = nn.BatchNorm2d(64)
        self.relu = nn.ReLU(inplace=True)
        self.maxpool = nn.MaxPool2d(3, stride=2, padding=1)
        self.layer1 = _make_resnet_layer(64, 64, 3, stride=1)
        self.layer2 = _make_resnet_layer(64, 128, 4, stride=2)
        self.layer3 = _make_resnet_layer(128, 256, 6, stride=2)
        self.layer4 = _make_resnet_layer(256, 512, 3, stride=2)
        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))
        self.embed_drop = nn.Dropout(p=dropout)
        self.embed_fc = nn.Linear(512, EMBEDDING_SIZE, bias=False)
        # Fixed-zero-bias BNNeck (InsightFace ArcFace standard) prevents constant-vector collapse.
        self.embed_bn = nn.BatchNorm1d(EMBEDDING_SIZE, affine=False)
        self._init_weights()

    def _init_weights(self) -> None:
        for m in self.modules():
            if isinstance(m, nn.Conv2d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")
            elif isinstance(m, nn.BatchNorm2d):
                nn.init.constant_(m.weight, 1.0)
                nn.init.constant_(m.bias, 0.0)
        nn.init.xavier_uniform_(self.embed_fc.weight)

    def load_imagenet_backbone(self) -> None:
        state = torch.hub.load_state_dict_from_url(RESNET34_URL, progress=False)
        filtered = {k: v for k, v in state.items() if not k.startswith("fc.")}
        missing, unexpected = self.load_state_dict(filtered, strict=False)
        expected_missing = {"embed_fc.weight", "embed_bn.running_mean",
                            "embed_bn.running_var", "embed_bn.num_batches_tracked"}
        if unexpected or not set(missing).issubset(expected_missing):
            raise RuntimeError(
                f"Failed to load ResNet34 ImageNet weights cleanly: missing={missing}, unexpected={unexpected}"
            )

    def backbone_modules(self) -> tuple[nn.Module, ...]:
        return (self.conv1, self.bn1, self.layer1, self.layer2, self.layer3, self.layer4)

    def neck_modules(self) -> tuple[nn.Module, ...]:
        return (self.embed_fc, self.embed_bn)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        x = self.maxpool(self.relu(self.bn1(self.conv1(images))))
        x = self.layer1(x)
        x = self.layer2(x)
        x = self.layer3(x)
        x = self.layer4(x)
        x = torch.flatten(self.avgpool(x), 1)
        x = self.embed_drop(x)
        return self.embed_bn(self.embed_fc(x))


class _ConvBNReLU6(nn.Sequential):
    def __init__(self, in_ch: int, out_ch: int, kernel: int = 3, stride: int = 1, groups: int = 1):
        padding = (kernel - 1) // 2
        super().__init__(
            nn.Conv2d(in_ch, out_ch, kernel, stride=stride, padding=padding, groups=groups, bias=False),
            nn.BatchNorm2d(out_ch),
            nn.ReLU6(inplace=True),
        )


class _MV2InvertedResidual(nn.Module):
    """Matches torchvision MobileNetV2 InvertedResidual key layout verbatim."""

    def __init__(self, in_ch: int, out_ch: int, stride: int, expand_ratio: int):
        super().__init__()
        hidden = int(round(in_ch * expand_ratio))
        self.use_res_connect = stride == 1 and in_ch == out_ch
        layers: list[nn.Module] = []
        if expand_ratio != 1:
            layers.append(_ConvBNReLU6(in_ch, hidden, kernel=1))
        layers.extend([
            _ConvBNReLU6(hidden, hidden, stride=stride, groups=hidden),
            nn.Conv2d(hidden, out_ch, 1, stride=1, padding=0, bias=False),
            nn.BatchNorm2d(out_ch),
        ])
        self.conv = nn.Sequential(*layers)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.conv(x) if self.use_res_connect else self.conv(x)


class MobileNetV2GDC(nn.Module):
    """Pure-PyTorch MobileNetV2 (stride-16 14x14 output) + Global Depthwise Conv ArcFace head."""

    def __init__(self, dropout: float = 0.15):
        super().__init__()
        # Standard MobileNetV2 channel config; stage 6 stride changed 2->1 to preserve 14x14 palm grid
        # while keeping 100% parameter-shape compatibility with official ImageNet weights.
        settings = (
            (1, 16, 1, 1),
            (6, 24, 2, 2),
            (6, 32, 3, 2),
            (6, 64, 4, 2),
            (6, 96, 3, 1),
            (6, 160, 3, 1),
            (6, 320, 1, 1),
        )
        in_ch = 32
        blocks: list[nn.Module] = [_ConvBNReLU6(3, in_ch, stride=2)]
        for t, c, n, s in settings:
            for i in range(n):
                stride = s if i == 0 else 1
                blocks.append(_MV2InvertedResidual(in_ch, c, stride=stride, expand_ratio=t))
                in_ch = c
        blocks.append(_ConvBNReLU6(in_ch, 1280, kernel=1))
        self.features = nn.Sequential(*blocks)

        self.gdc_drop = nn.Dropout2d(p=dropout)
        self.gdc_conv = nn.Conv2d(1280, 1280, kernel_size=IMAGE_SIZE // 16, groups=1280, bias=False)
        self.gdc_bn = nn.BatchNorm2d(1280)
        self.embed_fc = nn.Conv2d(1280, EMBEDDING_SIZE, kernel_size=1, bias=False)
        self.embed_bn = nn.BatchNorm1d(EMBEDDING_SIZE, affine=False)
        self._init_weights()

    def _init_weights(self) -> None:
        for m in self.modules():
            if isinstance(m, nn.Conv2d):
                nn.init.kaiming_normal_(m.weight, mode="fan_out", nonlinearity="relu")
            elif isinstance(m, nn.BatchNorm2d):
                nn.init.constant_(m.weight, 1.0)
                nn.init.constant_(m.bias, 0.0)

    def load_imagenet_backbone(self) -> None:
        state = torch.hub.load_state_dict_from_url(MOBILENETV2_URL, progress=False)
        filtered = {k: v for k, v in state.items() if k.startswith("features.")}
        missing, unexpected = self.load_state_dict(filtered, strict=False)
        expected_prefixes = ("gdc_", "embed_")
        bad_missing = [k for k in missing if not k.startswith(expected_prefixes)]
        if unexpected or bad_missing:
            raise RuntimeError(
                f"Failed to load MobileNetV2 ImageNet weights cleanly: missing={bad_missing}, unexpected={unexpected}"
            )

    def backbone_modules(self) -> tuple[nn.Module, ...]:
        return (self.features,)

    def neck_modules(self) -> tuple[nn.Module, ...]:
        return (self.gdc_conv, self.gdc_bn, self.embed_fc, self.embed_bn)

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        x = self.features(images)
        x = self.gdc_drop(x)
        x = self.gdc_bn(self.gdc_conv(x))
        x = torch.flatten(self.embed_fc(x), 1)
        return self.embed_bn(x)


def build_backbone(arch: str = "mobilefacenet", pretrained: bool = False) -> nn.Module:
    if arch == "mobilefacenet":
        if pretrained:
            raise ValueError("Pretrained ImageNet weights are not available for mobilefacenet.")
        return MobileFaceNet()
    if arch == "mobilenetv2_gdc":
        model = MobileNetV2GDC()
        if pretrained:
            model.load_imagenet_backbone()
        return model
    if arch == "resnet34":
        model = ResNet34Embedder()
        if pretrained:
            model.load_imagenet_backbone()
        return model
    raise ValueError(f"Unsupported architecture: {arch}. Choose from {SUPPORTED_ARCHS}.")


def encoder_name(arch: str = "mobilefacenet", preprocess: str = "none") -> str:
    if arch == "mobilefacenet" and preprocess == "none":
        return "mobilefacenet"
    return arch if preprocess == "none" else f"{arch}:{preprocess}"


class ArcFace(nn.Module):
    def __init__(self, classes: int, margin: float = 0.5, scale: float = 64.0):
        super().__init__()
        self.weight = nn.Parameter(torch.empty(classes, EMBEDDING_SIZE))
        nn.init.xavier_uniform_(self.weight)
        self.margin = margin
        self.scale = scale

    def forward(self, features: torch.Tensor, labels: torch.Tensor) -> torch.Tensor:
        scores = F.linear(F.normalize(features), F.normalize(self.weight))
        target = scores.gather(1, labels[:, None]).clamp(-1 + 1e-7, 1 - 1e-7)
        angle = target.acos()
        # Continue monotonically where adding the margin would exceed pi.
        adjusted = torch.where(
            angle <= math.pi - self.margin,
            (angle + self.margin).cos(),
            target - math.sin(self.margin) * self.margin,
        )
        return self.scale * scores.scatter(1, labels[:, None], adjusted)


@lru_cache(maxsize=8)
def _gaussian_1d_kernel(sigma: float, radius: int) -> tuple[float, ...]:
    xs = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (xs / sigma) ** 2)
    kernel /= kernel.sum()
    return tuple(float(v) for v in kernel)


def _blur_luminance(y: torch.Tensor, sigma: float = 15.0, radius: int = 22) -> torch.Tensor:
    k = torch.tensor(_gaussian_1d_kernel(sigma, radius), dtype=y.dtype, device=y.device)
    kx = k.view(1, 1, 1, -1)
    ky = k.view(1, 1, -1, 1)
    padded = F.pad(y, (radius, radius, 0, 0), mode="reflect")
    blurred = F.conv2d(padded, kx)
    padded = F.pad(blurred, (0, 0, radius, radius), mode="reflect")
    return F.conv2d(padded, ky)


def _apply_y_clahe_batch(x_01: torch.Tensor) -> torch.Tensor:
    from skimage.exposure import equalize_adapthist

    device, dtype = x_01.device, x_01.dtype
    arr = (x_01.detach().cpu().clamp(0.0, 1.0).permute(0, 2, 3, 1).numpy() * 255.0).round().astype(np.uint8)
    out = np.empty_like(arr, dtype=np.float32)
    for i in range(arr.shape[0]):
        ycbcr = np.asarray(Image.fromarray(arr[i], mode="RGB").convert("YCbCr"), dtype=np.float32)
        y_eq = equalize_adapthist(ycbcr[:, :, 0] / 255.0, kernel_size=28, clip_limit=0.02)
        # Mild blend avoids amplifying flat-skin noise while normalizing uneven lighting.
        y_mix = np.clip((0.75 * y_eq + 0.25 * (ycbcr[:, :, 0] / 255.0)) * 255.0, 0.0, 255.0)
        ycbcr[:, :, 0] = y_mix
        rgb = Image.fromarray(ycbcr.round().astype(np.uint8), mode="YCbCr").convert("RGB")
        out[i] = np.asarray(rgb, dtype=np.float32) / 255.0
    return torch.from_numpy(out).permute(0, 3, 1, 2).to(device=device, dtype=dtype)


def apply_preprocess_batch(x_01: torch.Tensor, preprocess: str = "none") -> torch.Tensor:
    """Apply illumination/texture normalization to a (B, 3, H, W) float tensor in [0, 1]."""
    if preprocess == "none":
        return x_01
    if preprocess == "lcn_rgb":
        # 1. Mild gray-world white balance to suppress warm/cool camera color casts.
        ch_mean = x_01.mean(dim=(-2, -1), keepdim=True).clamp_min(0.05)
        gray_mean = ch_mean.mean(dim=-3, keepdim=True)
        gain = (gray_mean / ch_mean).clamp(0.65, 1.50)
        x_wb = (x_01 * gain).clamp(0.0, 1.0)
        # 2. Local contrast & shadow normalization on luminance (pure PyTorch, differentiable).
        y = 0.299 * x_wb[:, 0:1] + 0.587 * x_wb[:, 1:2] + 0.114 * x_wb[:, 2:3]
        bg = _blur_luminance(y, sigma=15.0, radius=22)
        diff = y - bg
        local_std = torch.sqrt(_blur_luminance(diff * diff, sigma=15.0, radius=22).clamp_min(0.0) + 1e-6)
        y_norm = (0.5 + 0.18 * diff / (local_std + 0.08)).clamp(0.0, 1.0)
        ratio = (y_norm + 0.05) / (y + 0.05)
        recolored = (x_wb * ratio).clamp(0.0, 1.0)
        return (0.30 * x_wb + 0.70 * recolored).clamp(0.0, 1.0)
    if preprocess == "y_clahe":
        return _apply_y_clahe_batch(x_01)
    raise ValueError(f"Unsupported preprocess mode: {preprocess}. Choose from {SUPPORTED_PREPROCESS}.")


def normalize_batch(x_01: torch.Tensor, arch: str = "mobilefacenet") -> torch.Tensor:
    """Normalize a (B, 3, H, W) float tensor in [0, 1] for the target architecture."""
    if arch == "mobilefacenet":
        return x_01 * 2.0 - 1.0
    if arch in ("resnet34", "mobilenetv2_gdc"):
        mean = torch.tensor(IMAGENET_MEAN, dtype=x_01.dtype, device=x_01.device).view(1, 3, 1, 1)
        std = torch.tensor(IMAGENET_STD, dtype=x_01.dtype, device=x_01.device).view(1, 3, 1, 1)
        return (x_01 - mean) / std
    raise ValueError(f"Unsupported architecture: {arch}.")


def roi_tensor(
    path: Path, brightness: float = 1.0, contrast: float = 1.0,
    *, arch: str = "mobilefacenet", preprocess: str = "none",
) -> torch.Tensor:
    with Image.open(path) as image:
        image.draft("RGB", (IMAGE_SIZE, IMAGE_SIZE))
        return image_tensor(image, brightness, contrast, arch=arch, preprocess=preprocess)


def image_tensor(
    image: Image.Image, brightness: float = 1.0, contrast: float = 1.0,
    *, arch: str = "mobilefacenet", preprocess: str = "none",
) -> torch.Tensor:
    roi = image.convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
    if brightness != 1.0:
        roi = ImageEnhance.Brightness(roi).enhance(brightness)
    if contrast != 1.0:
        roi = ImageEnhance.Contrast(roi).enhance(contrast)
    if arch == "mobilefacenet" and preprocess == "none":
        pixels = np.array(roi, dtype=np.float32) / 127.5 - 1.0
        return torch.from_numpy(pixels).permute(2, 0, 1)
    pixels = np.array(roi, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(pixels).permute(2, 0, 1).unsqueeze(0)
    tensor = apply_preprocess_batch(tensor, preprocess)
    return normalize_batch(tensor, arch)[0]


@torch.inference_mode()
def embed_batch(model: nn.Module, batch: torch.Tensor, device: torch.device) -> np.ndarray:
    return F.normalize(model(batch.to(device, non_blocking=True))).cpu().numpy()


class ROIFiles(Dataset):
    def __init__(self, paths: list[Path], arch: str = "mobilefacenet", preprocess: str = "none"):
        self.paths = paths
        self.arch = arch
        self.preprocess = preprocess

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, index: int) -> torch.Tensor:
        return roi_tensor(self.paths[index], arch=self.arch, preprocess=self.preprocess)


def resolve_device(name: str) -> torch.device:
    if name == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable. Check the GPU instance and its PyTorch installation.")
    return torch.device(name)


@torch.inference_mode()
def roi_embeddings(
    model: nn.Module, paths: list[Path], device: torch.device,
    batch_size: int = 64, workers: int = 0,
    *, arch: str = "mobilefacenet", preprocess: str = "none",
) -> np.ndarray:
    model.eval()
    loader = DataLoader(
        ROIFiles(paths, arch=arch, preprocess=preprocess),
        batch_size=batch_size, num_workers=workers, pin_memory=device.type == "cuda",
    )
    return np.concatenate([
        embed_batch(model, batch, device)
        for batch in loader
    ])


def cosine_similarity(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    return np.clip(np.sum(first * second, axis=-1), -1.0, 1.0)


def checkpoint_metadata(checkpoint: dict) -> tuple[str, str]:
    config = checkpoint.get("config") or {}
    arch = str(config.get("arch", checkpoint.get("arch", "mobilefacenet")))
    preprocess = str(config.get("preprocess", checkpoint.get("preprocess", "none")))
    return arch, preprocess


def load_model(path: Path, device_name: str) -> tuple[nn.Module, torch.device, dict]:
    device = resolve_device(device_name)
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    arch, _ = checkpoint_metadata(checkpoint)
    model = build_backbone(arch, pretrained=False)
    model.load_state_dict(checkpoint["backbone"])
    return model.to(device).eval(), device, checkpoint
