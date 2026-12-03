"""MobileFaceNet adapted to 224-pixel palm ROIs and 512-dimensional embeddings."""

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


def roi_tensor(path: Path, brightness: float = 1.0, contrast: float = 1.0) -> torch.Tensor:
    with Image.open(path) as image:
        image.draft("RGB", (IMAGE_SIZE, IMAGE_SIZE))
        return image_tensor(image, brightness, contrast)


def image_tensor(image: Image.Image, brightness: float = 1.0, contrast: float = 1.0) -> torch.Tensor:
    roi = image.convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
    if brightness != 1.0:
        roi = ImageEnhance.Brightness(roi).enhance(brightness)
    if contrast != 1.0:
        roi = ImageEnhance.Contrast(roi).enhance(contrast)
    pixels = np.array(roi, dtype=np.float32) / 127.5 - 1.0
    return torch.from_numpy(pixels).permute(2, 0, 1)


@torch.inference_mode()
def embed_batch(model: MobileFaceNet, batch: torch.Tensor, device: torch.device) -> np.ndarray:
    return F.normalize(model(batch.to(device, non_blocking=True))).cpu().numpy()


class ROIFiles(Dataset):
    def __init__(self, paths: list[Path]):
        self.paths = paths

    def __len__(self) -> int:
        return len(self.paths)

    def __getitem__(self, index: int) -> torch.Tensor:
        return roi_tensor(self.paths[index])


def resolve_device(name: str) -> torch.device:
    if name == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA is unavailable. Check the GPU instance and its PyTorch installation.")
    return torch.device(name)


@torch.inference_mode()
def roi_embeddings(
    model: MobileFaceNet, paths: list[Path], device: torch.device,
    batch_size: int = 64, workers: int = 0,
) -> np.ndarray:
    model.eval()
    loader = DataLoader(
        ROIFiles(paths), batch_size=batch_size, num_workers=workers, pin_memory=device.type == "cuda",
    )
    return np.concatenate([
        embed_batch(model, batch, device)
        for batch in loader
    ])


def cosine_similarity(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    return np.clip(np.sum(first * second, axis=-1), -1.0, 1.0)


def load_model(path: Path, device_name: str) -> tuple[MobileFaceNet, torch.device, dict]:
    device = resolve_device(device_name)
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    model = MobileFaceNet()
    model.load_state_dict(checkpoint["backbone"])
    return model.to(device).eval(), device, checkpoint
