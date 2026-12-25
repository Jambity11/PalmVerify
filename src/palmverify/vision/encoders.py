"""Prepare palm ROIs and load one of the supported embedding networks."""

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
import torch
from torch import nn

from palmverify.vision.deep_matcher import (
    checkpoint_metadata, embed_batch, encoder_name, image_tensor, load_model, resolve_device, roi_tensor,
)


@dataclass(frozen=True)
class PalmEncoder:
    name: str
    fingerprint: str
    model: nn.Module
    device: torch.device
    from_image: Callable[[Image.Image], torch.Tensor]
    from_file: Callable[[Path], torch.Tensor]
    epoch: int | None = None
    manifest_sha256: str | None = None

    def embed(self, batch: torch.Tensor) -> np.ndarray:
        return embed_batch(self.model, batch, self.device)


class DinoFeatures(nn.Module):
    def __init__(self, backbone: nn.Module):
        super().__init__()
        self.backbone = backbone

    def forward(self, images: torch.Tensor) -> torch.Tensor:
        return self.backbone(pixel_values=images).last_hidden_state[:, 0]


def load_encoder(
    checkpoint: Path | None, dinov2: Path | None, device_name: str,
) -> PalmEncoder:
    if (checkpoint is None) == (dinov2 is None):
        raise ValueError("Choose one MobileFaceNet checkpoint or one DINOv2 directory.")
    if dinov2 is None:
        model, device, data = load_model(checkpoint, device_name)
        arch, preprocess = checkpoint_metadata(data)
        return PalmEncoder(
            encoder_name(arch, preprocess),
            sha256(checkpoint.read_bytes()).hexdigest(),
            model,
            device,
            lambda image: image_tensor(image, arch=arch, preprocess=preprocess),
            lambda path: roi_tensor(path, arch=arch, preprocess=preprocess),
            data.get("epoch"),
            data.get("manifest_sha256"),
        )

    from transformers import Dinov2Model

    device = resolve_device(device_name)
    config_path = dinov2 / "config.json"
    processor_path = dinov2 / "preprocessor_config.json"
    model_path = dinov2 / "model.safetensors"
    digest = sha256(b"dinov2-cls-v1")
    for path in (config_path, processor_path, model_path):
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    config = json.loads(processor_path.read_text(encoding="utf-8"))
    mean = np.asarray(config["image_mean"], dtype=np.float32)
    std = np.asarray(config["image_std"], dtype=np.float32)
    shortest_edge = config["size"]["shortest_edge"]
    crop_height = config["crop_size"]["height"]
    crop_width = config["crop_size"]["width"]
    resample = Image.Resampling(config["resample"])

    def preprocess(image: Image.Image) -> torch.Tensor:
        resized = ImageOps.cover(image.convert("RGB"), (shortest_edge, shortest_edge), resample)
        left = (resized.width - crop_width) // 2
        top = (resized.height - crop_height) // 2
        center = resized.crop((left, top, left + crop_width, top + crop_height))
        pixels = np.asarray(center, dtype=np.float32) * config["rescale_factor"]
        return torch.from_numpy((pixels - mean) / std).permute(2, 0, 1)

    def from_file(path: Path) -> torch.Tensor:
        with Image.open(path) as image:
            image.draft("RGB", (shortest_edge, shortest_edge))
            return preprocess(image)

    backbone = Dinov2Model.from_pretrained(
        str(dinov2.resolve()), local_files_only=True, use_safetensors=True,
    )
    model = DinoFeatures(backbone).to(device).eval()
    return PalmEncoder("dinov2-small", digest.hexdigest(), model, device, preprocess, from_file)
