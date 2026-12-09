"""Train the palm ROI matcher with MobileFaceNet and ArcFace on MPD 2.0 ROIs."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from hashlib import sha256
import math
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

from experiments.evaluate import PAIR_SEEDS, choose_threshold, evaluate_split, metrics, split_samples
from experiments.prepare_mpd import MANIFEST, ROI_DIR, ROOT, Sample, load_manifest
from palmverify.vision.deep_matcher import (
    IMAGE_SIZE,
    ArcFace,
    MobileFaceNet,
    cosine_similarity,
    embed_batch,
    load_model,
    resolve_device,
    roi_embeddings,
)

TRAIN_SEED = 42
CACHE_SIZE = IMAGE_SIZE
DEFAULT_CACHE_DIR = ROOT / "artifacts" / "roi_cache_224"


def _cache_roi_one(job: tuple[str, str]) -> str:
    src_s, dst_s = job
    dst = Path(dst_s)
    if not dst.is_file():
        with Image.open(src_s) as im:
            im.draft("RGB", (CACHE_SIZE, CACHE_SIZE))
            resized = im.convert("RGB").resize((CACHE_SIZE, CACHE_SIZE), Image.Resampling.BILINEAR)
            resized.save(dst, "JPEG", quality=95)
    return dst_s


def ensure_roi_cache(samples: list[Sample], roi_dir: Path, cache_dir: Path) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    jobs = [
        (str(roi_dir / s.filename), str(cache_dir / s.filename))
        for s in samples
        if not (cache_dir / s.filename).is_file()
    ]
    if jobs:
        t0 = time.perf_counter()
        with ProcessPoolExecutor(max_workers=6) as pool:
            list(pool.map(_cache_roi_one, jobs, chunksize=64))
        print(f"Cached {len(jobs)} resized {CACHE_SIZE}x{CACHE_SIZE} ROIs in {time.perf_counter() - t0:.1f}s", flush=True)
    return cache_dir


def _load_uint8_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        if im.size != (IMAGE_SIZE, IMAGE_SIZE):
            im = im.convert("RGB").resize((IMAGE_SIZE, IMAGE_SIZE), Image.Resampling.BILINEAR)
        else:
            im = im.convert("RGB")
        return np.asarray(im, dtype=np.uint8)


def preload_images(paths: list[Path]) -> torch.Tensor:
    """Load all resized ROIs into a single uint8 (N, 3, H, W) tensor in RAM."""
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        arrays = list(pool.map(_load_uint8_rgb, paths))
    stacked = np.stack(arrays, axis=0)  # (N, H, W, 3) uint8
    tensor = torch.from_numpy(stacked).permute(0, 3, 1, 2).contiguous()
    print(
        f"Preloaded {len(paths)} images into RAM ({tensor.numel() / (1024**2):.0f} MB) in {time.perf_counter() - t0:.1f}s",
        flush=True,
    )
    return tensor


class PreloadedTrainSet(Dataset):
    """Fast in-RAM dataset with optional mirror-identity doubling (returns uint8 CHW + mirror flag + label)."""

    def __init__(self, images: torch.Tensor, samples: list[Sample], mirror_as_new_class: bool = True):
        self.images = images
        base_hands = sorted({sample.hand for sample in samples})
        if mirror_as_new_class:
            self.classes = [(*hand, mirrored) for hand in base_hands for mirrored in (False, True)]
            labels = {key: idx for idx, key in enumerate(self.classes)}
            self.index_map = [
                (img_idx, labels[(*sample.hand, mirrored)], 1 if mirrored else 0)
                for img_idx, sample in enumerate(samples)
                for mirrored in (False, True)
            ]
        else:
            self.classes = list(base_hands)
            labels = {hand: idx for idx, hand in enumerate(self.classes)}
            self.index_map = [
                (img_idx, labels[sample.hand], 0)
                for img_idx, sample in enumerate(samples)
            ]

    def __len__(self) -> int:
        return len(self.index_map)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int, int]:
        img_idx, label, mirrored = self.index_map[index]
        return self.images[img_idx], label, mirrored


def augment_batch_gpu(
    images_u8: torch.Tensor,
    mirrored: torch.Tensor,
    augment: bool = True,
) -> torch.Tensor:
    """Apply mirror-class flip and fast pure-PyTorch affine + photometric augmentations on GPU."""
    # Convert uint8 [0, 255] -> float32 [0, 1]
    x = images_u8.float().div_(255.0)
    flip_mask = mirrored.bool()
    if flip_mask.any():
        x[flip_mask] = torch.flip(x[flip_mask], dims=[-1])

    if augment:
        b = x.shape[0]
        device = x.device
        # 1. Random affine: rotation ±8 deg, scale [0.90, 1.10], translation ±6%
        angles = (torch.rand(b, device=device) * 16.0 - 8.0) * (math.pi / 180.0)
        scales = torch.rand(b, device=device) * 0.20 + 0.90
        tx = (torch.rand(b, device=device) * 0.12 - 0.06) * 2.0  # grid_sample coords in [-1, 1]
        ty = (torch.rand(b, device=device) * 0.12 - 0.06) * 2.0
        cos_a = torch.cos(angles) / scales
        sin_a = torch.sin(angles) / scales
        theta = torch.zeros((b, 2, 3), device=device, dtype=torch.float32)
        theta[:, 0, 0] = cos_a
        theta[:, 0, 1] = sin_a
        theta[:, 0, 2] = -tx
        theta[:, 1, 0] = -sin_a
        theta[:, 1, 1] = cos_a
        theta[:, 1, 2] = -ty
        grid = F.affine_grid(theta, x.size(), align_corners=False)
        x = F.grid_sample(x, grid, mode="bilinear", padding_mode="border", align_corners=False)

        # 2. Brightness, contrast, and saturation jitter
        bright = torch.rand((b, 1, 1, 1), device=device) * 0.50 + 0.75
        x = x * bright
        contrast = torch.rand((b, 1, 1, 1), device=device) * 0.50 + 0.75
        mean_rgb = x.mean(dim=(2, 3), keepdim=True)
        x = (x - mean_rgb) * contrast + mean_rgb
        sat = torch.rand((b, 1, 1, 1), device=device) * 0.40 + 0.80
        gray = (0.299 * x[:, 0:1] + 0.587 * x[:, 1:2] + 0.114 * x[:, 2:3])
        x = (x - gray) * sat + gray

        # 3. Slight random defocus blur (3x3 box/avg blur on ~15% of batch)
        blur_mask = torch.rand(b, device=device) < 0.15
        if blur_mask.any():
            x[blur_mask] = F.avg_pool2d(x[blur_mask], kernel_size=3, stride=1, padding=1)

        x = x.clamp_(0.0, 1.0)

    # Normalize to [-1, 1] matching palmverify.vision.deep_matcher.image_tensor
    return x.mul_(2.0).sub_(1.0)


@torch.inference_mode()
def embed_preloaded(model: MobileFaceNet, images_u8: torch.Tensor, device: torch.device, batch_size: int) -> np.ndarray:
    model.eval()
    chunks = []
    for start in range(0, len(images_u8), batch_size):
        batch = images_u8[start:start + batch_size].to(device, non_blocking=True).float().div_(127.5).sub_(1.0)
        chunks.append(F.normalize(model(batch)).cpu().numpy())
    return np.concatenate(chunks, axis=0)


def save_checkpoint(checkpoint: dict, path: Path) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        torch.save(checkpoint, temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def parameter_groups(backbone: nn.Module, head: nn.Module, weight_decay: float) -> list[dict]:
    decay, no_decay = [], []
    for module in (backbone, head):
        for name, param in module.named_parameters():
            if not param.requires_grad:
                continue
            if param.ndim <= 1 or name.endswith(".bias") or "bn" in name or "prelu" in name:
                no_decay.append(param)
            else:
                decay.append(param)
    return [
        {"params": decay, "weight_decay": weight_decay},
        {"params": no_decay, "weight_decay": 0.0},
    ]


def compute_lr(epoch: int, total_epochs: int, base_lr: float, warmup_epochs: int) -> float:
    min_lr = base_lr * 0.002
    if warmup_epochs > 0 and epoch <= warmup_epochs:
        return base_lr * (0.1 + 0.9 * (epoch / warmup_epochs))
    progress = (epoch - warmup_epochs) / max(1, total_epochs - warmup_epochs)
    return min_lr + 0.5 * (base_lr - min_lr) * (1.0 + math.cos(math.pi * progress))


def train_epoch(
    backbone: MobileFaceNet,
    head: ArcFace,
    loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    device: torch.device,
    max_steps: int | None,
) -> float:
    backbone.train()
    head.train()
    criterion = nn.CrossEntropyLoss()
    use_bf16 = device.type == "cuda" and torch.cuda.is_bf16_supported()
    running_loss = 0.0
    examples = 0
    for step, (images_u8, labels, mirrored) in enumerate(loader, start=1):
        images_u8 = images_u8.to(device, non_blocking=True)
        labels = labels.to(device, non_blocking=True)
        mirrored = mirrored.to(device, non_blocking=True)
        images = augment_batch_gpu(images_u8, mirrored, augment=True)
        optimizer.zero_grad(set_to_none=True)
        with torch.amp.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=use_bf16):
            feats = backbone(images)
        logits = head(feats.float(), labels)
        loss = criterion(logits, labels)
        value = float(loss.item())
        if not math.isfinite(value):
            raise RuntimeError(f"Non-finite training loss at step {step}.")
        loss.backward()
        torch.nn.utils.clip_grad_norm_([*backbone.parameters(), *head.parameters()], 5.0)
        optimizer.step()
        running_loss += value * len(images)
        examples += len(images)
        if max_steps:
            print(f"  step {step}/{len(loader)}: loss={value:.4f}", flush=True)
        if max_steps and step >= max_steps:
            break
    return running_loss / examples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE_DIR)
    parser.add_argument("--no-cache", action="store_true", help="Read full-resolution ROIs directly.")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--epochs", type=int, default=70)
    parser.add_argument("--warmup-epochs", type=int, default=5)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    parser.add_argument("--weight-decay", type=float, default=5e-4)
    parser.add_argument("--margin", type=float, default=0.5)
    parser.add_argument("--scale", type=float, default=64.0)
    parser.add_argument("--no-mirror-classes", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Resume from last.pt in the run directory.")
    parser.add_argument("--smoke-test", action="store_true", help="Train two batches and check reload.")
    args = parser.parse_args()
    if args.batch_size < 2 or args.workers < 0 or args.epochs < 1 or not (
        0 < args.learning_rate < math.inf
    ):
        parser.error("Use batch size >= 2, workers >= 0, epochs >= 1 and a finite positive learning rate.")
    if args.resume and args.smoke_test:
        parser.error("--resume is for a full training run.")

    device = resolve_device(args.device)
    if args.smoke_test and device.type == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    torch.manual_seed(TRAIN_SEED)
    np.random.seed(TRAIN_SEED)

    samples = load_manifest(args.manifest)
    train_samples = sorted(
        (sample for sample in samples if sample.split == "train"), key=lambda sample: sample.filename,
    )
    validation = split_samples(samples, "validation")
    active_roi_dir = args.roi_dir
    if not args.no_cache and not args.smoke_test:
        active_roi_dir = ensure_roi_cache([*train_samples, *validation], args.roi_dir, args.cache_dir)

    if args.smoke_test:
        train_samples = train_samples[:16]
    train_images = preload_images([active_roi_dir / sample.filename for sample in train_samples])
    val_images = None if args.smoke_test else preload_images([active_roi_dir / sample.filename for sample in validation])

    train_set = PreloadedTrainSet(
        train_images, train_samples, mirror_as_new_class=not args.no_mirror_classes,
    )
    config = {
        "manifest_sha256": sha256(args.manifest.read_bytes()).hexdigest(),
        "epochs": args.epochs,
        "warmup_epochs": args.warmup_epochs,
        "batch_size": args.batch_size,
        "workers": args.workers,
        "learning_rate": args.learning_rate,
        "weight_decay": args.weight_decay,
        "margin": args.margin,
        "scale": args.scale,
        "mirror_classes": not args.no_mirror_classes,
        "seed": TRAIN_SEED,
        "smoke_test": args.smoke_test,
    }
    run_dir = args.run_dir or ROOT / "artifacts" / (
        "mobilefacenet-smoke" if args.smoke_test else "mobilefacenet"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    last_path = run_dir / "last.pt"
    best_path = run_dir / "best.pt"
    if not args.resume and (last_path.exists() or best_path.exists()):
        parser.error("The run directory already has checkpoints. Choose a new --run-dir or use --resume.")

    backbone = MobileFaceNet().to(device)
    head = ArcFace(len(train_set.classes), margin=args.margin, scale=args.scale).to(device)
    optimizer = torch.optim.SGD(
        parameter_groups(backbone, head, args.weight_decay),
        lr=args.learning_rate, momentum=0.9,
    )
    first_epoch = 1
    best_error = float("inf")
    best_epoch = 0
    if args.resume:
        saved = torch.load(last_path, map_location="cpu", weights_only=True)
        if saved["config"] != config or saved["classes"] != train_set.classes:
            parser.error("Resume with the original manifest and training hyperparameters.")
        backbone.load_state_dict(saved["backbone"])
        head.load_state_dict(saved["head"])
        optimizer.load_state_dict(saved["optimizer"])
        first_epoch = saved["epoch"] + 1
        best_error = saved["best_error"]
        best_epoch = saved["best_epoch"]
        if best_epoch == saved["epoch"]:
            save_checkpoint(saved, best_path)
        elif not best_path.is_file():
            parser.error("Restore best.pt alongside last.pt before resuming.")

    batch_size = min(args.batch_size, 4) if args.smoke_test else args.batch_size
    final_epoch = 1 if args.smoke_test else args.epochs
    print(
        f"{device}: {len(train_set)} train images, {len(train_set.classes)} classes "
        f"(mirror_classes={not args.no_mirror_classes}), lr={args.learning_rate}, epochs={final_epoch}",
        flush=True,
    )

    for epoch in range(first_epoch, final_epoch + 1):
        t0 = time.perf_counter()
        lr = compute_lr(epoch, final_epoch, args.learning_rate, args.warmup_epochs)
        for group in optimizer.param_groups:
            group["lr"] = lr
        if args.warmup_epochs > 0 and epoch <= args.warmup_epochs:
            head.margin = args.margin * (epoch / args.warmup_epochs)
        else:
            head.margin = args.margin

        loader = DataLoader(
            train_set, batch_size=batch_size, num_workers=0, shuffle=True,
            generator=torch.Generator().manual_seed(TRAIN_SEED + epoch),
            pin_memory=device.type == "cuda", drop_last=len(train_set) % batch_size == 1,
        )
        first_weight = next(backbone.parameters())
        if args.smoke_test:
            initial_weight = first_weight.detach().clone()
        loss = train_epoch(backbone, head, loader, optimizer, device, 2 if args.smoke_test else None)

        validation_metrics = None
        threshold = None
        if not args.smoke_test:
            assert val_images is not None
            features = embed_preloaded(backbone, val_images, device, batch_size * 2)
            scores = evaluate_split(validation, features, PAIR_SEEDS["validation"], cosine_similarity)
            threshold = choose_threshold(*scores)
            validation_metrics = metrics(*scores, threshold)
            error = (
                validation_metrics["false_accept_rate"] + validation_metrics["false_reject_rate"]
            ) / 2
            improved = error < best_error
            if improved:
                best_error, best_epoch = error, epoch
            dt = time.perf_counter() - t0
            mark = " *" if improved else ""
            print(
                f"epoch {epoch:02d}/{final_epoch} ({dt:.1f}s) lr={lr:.5f} m={head.margin:.2f} "
                f"loss={loss:.4f} | val EER={error:.2%} "
                f"(FAR={validation_metrics['false_accept_rate']:.2%}, FRR={validation_metrics['false_reject_rate']:.2%}, "
                f"pos={validation_metrics['mean_positive_score']:.3f}, neg={validation_metrics['mean_negative_score']:.3f}, "
                f"thr={threshold:.4f}){mark}",
                flush=True,
            )

        checkpoint = {
            "epoch": epoch,
            "backbone": {k: v.cpu() for k, v in backbone.state_dict().items()},
            "head": {k: v.cpu() for k, v in head.state_dict().items()},
            "optimizer": optimizer.state_dict(),
            "classes": train_set.classes,
            "config": config,
            "manifest_sha256": config["manifest_sha256"],
            "validation": validation_metrics,
            "threshold": threshold,
            "best_error": best_error,
            "best_epoch": best_epoch,
        }
        save_checkpoint(checkpoint, last_path)
        if best_epoch == epoch:
            save_checkpoint(checkpoint, best_path)

    if args.smoke_test:
        if torch.equal(initial_weight, first_weight):
            raise RuntimeError("The backbone parameters did not update.")
        paths = [active_roi_dir / sample.filename for sample in train_samples[:2]]
        reloaded, _, _ = load_model(last_path, device.type)
        features = roi_embeddings(reloaded, paths, device, batch_size=2)
        score = float(cosine_similarity(features[0], features[1]))
        if not np.isfinite(features).all() or not math.isfinite(score):
            raise RuntimeError("The reloaded model generated non-finite features.")
        print(f"Smoke test: weights updated, reloaded {features.shape}, cosine={score:.6f}")
    print(f"Done. Best epoch={best_epoch}, best val EER={best_error:.4%}, checkpoints={run_dir}", flush=True)


if __name__ == "__main__":
    main()
