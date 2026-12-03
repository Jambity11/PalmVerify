"""Train the palm ROI matcher from scratch with MobileFaceNet and ArcFace."""

import argparse
from hashlib import sha256
import math
from pathlib import Path
from random import seed, uniform
from tempfile import NamedTemporaryFile

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

from experiments.evaluate import PAIR_SEEDS, choose_threshold, evaluate_split, metrics, split_samples
from experiments.prepare_mpd import MANIFEST, ROI_DIR, ROOT, Sample, load_manifest
from palmverify.vision.deep_matcher import (
    ArcFace, MobileFaceNet, cosine_similarity, load_model, resolve_device, roi_embeddings, roi_tensor,
)

TRAIN_SEED = 42


class TrainingROIs(Dataset):
    def __init__(self, samples: list[Sample], roi_dir: Path):
        self.classes = sorted({sample.hand for sample in samples})
        labels = {hand: index for index, hand in enumerate(self.classes)}
        self.examples = [(roi_dir / sample.filename, labels[sample.hand]) for sample in samples]

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        path, label = self.examples[index]
        return roi_tensor(path, brightness=uniform(0.85, 1.15), contrast=uniform(0.85, 1.15)), label


def save_checkpoint(checkpoint: dict, path: Path) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        torch.save(checkpoint, temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def train_epoch(
    backbone: MobileFaceNet, head: ArcFace, loader: DataLoader,
    optimizer: torch.optim.Optimizer, device: torch.device, max_steps: int | None,
) -> float:
    backbone.train()
    head.train()
    criterion = nn.CrossEntropyLoss()
    running_loss = 0.0
    examples = 0
    for step, (images, labels) in enumerate(loader, start=1):
        images = images.to(device, non_blocking=True)
        labels = labels.to(device, non_blocking=True)
        optimizer.zero_grad(set_to_none=True)
        loss = criterion(head(backbone(images), labels), labels)
        value = loss.item()
        if not math.isfinite(value):
            raise RuntimeError(f"Non-finite training loss at step {step}.")
        loss.backward()
        optimizer.step()
        running_loss += value * len(images)
        examples += len(images)
        if max_steps or step % 20 == 0 or step == len(loader):
            print(f"  step {step}/{len(loader)}: loss={value:.4f}", flush=True)
        if max_steps and step >= max_steps:
            break
    return running_loss / examples


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--epochs", type=int, default=26)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--learning-rate", type=float, default=0.005)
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
    seed(TRAIN_SEED)
    torch.manual_seed(TRAIN_SEED)
    samples = load_manifest(args.manifest)
    train_samples = sorted(
        (sample for sample in samples if sample.split == "train"), key=lambda sample: sample.filename,
    )
    train_set = TrainingROIs(train_samples, args.roi_dir)
    validation = split_samples(samples, "validation")
    validation_paths = [args.roi_dir / sample.filename for sample in validation]
    config = {
        "manifest_sha256": sha256(args.manifest.read_bytes()).hexdigest(),
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "workers": args.workers,
        "learning_rate": args.learning_rate,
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
    head = ArcFace(len(train_set.classes)).to(device)
    optimizer = torch.optim.SGD(
        [*backbone.parameters(), *head.parameters()], lr=args.learning_rate,
        momentum=0.9, weight_decay=0.0005,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    first_epoch = 1
    best_error = float("inf")
    if args.resume:
        saved = torch.load(last_path, map_location="cpu", weights_only=True)
        if saved["config"] != config or saved["classes"] != train_set.classes:
            parser.error("Resume with the original manifest, epochs, batch size, workers and learning rate.")
        backbone.load_state_dict(saved["backbone"])
        head.load_state_dict(saved["head"])
        optimizer.load_state_dict(saved["optimizer"])
        scheduler.load_state_dict(saved["scheduler"])
        first_epoch = saved["epoch"] + 1
        best_error = saved["best_error"]
        if saved["best_epoch"] == saved["epoch"]:
            save_checkpoint(saved, best_path)
        elif not best_path.is_file():
            parser.error("Restore best.pt alongside last.pt before resuming.")
    best_epoch = saved["best_epoch"] if args.resume else 0

    batch_size = min(args.batch_size, 4) if args.smoke_test else args.batch_size
    final_epoch = 1 if args.smoke_test else args.epochs
    print(f"{device}: {len(train_set)} train images, {len(train_set.classes)} hands", flush=True)
    for epoch in range(first_epoch, final_epoch + 1):
        print(f"epoch {epoch}/{final_epoch}, lr={optimizer.param_groups[0]['lr']:.6g}", flush=True)
        seed(TRAIN_SEED + epoch)
        loader = DataLoader(
            train_set, batch_size=batch_size, num_workers=args.workers, shuffle=True,
            generator=torch.Generator().manual_seed(TRAIN_SEED + epoch),
            pin_memory=device.type == "cuda", drop_last=len(train_set) % batch_size == 1,
        )
        first_weight = next(backbone.parameters())
        if args.smoke_test:
            initial_weight = first_weight.detach().clone()
        loss = train_epoch(backbone, head, loader, optimizer, device, 2 if args.smoke_test else None)
        scheduler.step()

        validation_metrics = None
        threshold = None
        if not args.smoke_test:
            features = roi_embeddings(backbone, validation_paths, device, batch_size, args.workers)
            scores = evaluate_split(validation, features, PAIR_SEEDS["validation"], cosine_similarity)
            threshold = choose_threshold(*scores)
            validation_metrics = metrics(*scores, threshold)
            error = (
                validation_metrics["false_accept_rate"] + validation_metrics["false_reject_rate"]
            ) / 2
            if error < best_error:
                best_error, best_epoch = error, epoch
            print(f"  loss={loss:.4f}, validation error={error:.4%}, threshold={threshold:.6f}", flush=True)

        checkpoint = {
            "epoch": epoch, "backbone": backbone.state_dict(), "head": head.state_dict(),
            "optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
            "classes": train_set.classes, "config": config, "manifest_sha256": config["manifest_sha256"],
            "validation": validation_metrics, "threshold": threshold,
            "best_error": best_error, "best_epoch": best_epoch,
        }
        save_checkpoint(checkpoint, last_path)
        if best_epoch == epoch:
            save_checkpoint(checkpoint, best_path)

    if args.smoke_test:
        if torch.equal(initial_weight, first_weight):
            raise RuntimeError("The backbone parameters did not update.")
        paths = [args.roi_dir / sample.filename for sample in train_samples[:2]]
        reloaded, _, _ = load_model(last_path, device.type)
        features = roi_embeddings(reloaded, paths, device, batch_size=2)
        score = float(cosine_similarity(features[0], features[1]))
        if not np.isfinite(features).all() or not math.isfinite(score):
            raise RuntimeError("The reloaded model generated non-finite features.")
        print(f"Smoke test: weights updated, reloaded {features.shape}, cosine={score:.6f}")
    print(f"Checkpoints: {run_dir}")


if __name__ == "__main__":
    main()
