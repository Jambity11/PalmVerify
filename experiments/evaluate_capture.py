"""Calibrate and evaluate a matcher on automatically cropped photos."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
import torch

from experiments.evaluate import PAIR_SEEDS, choose_threshold, evaluate_split, metrics, split_samples
from experiments.prepare_mpd import MANIFEST, ROI_DIR, ROOT, load_manifest
from palmverify.vision.deep_matcher import cosine_similarity
from palmverify.vision.encoders import PalmEncoder, load_encoder
from palmverify.vision.roi import LANDMARK_MODEL, CaptureError, PalmCropper, default_cropper_model

RAW_DIR = ROOT / "MPDv2" / "original palms" / "PalmSet" / "PalmSet"


def score_split(samples, raw_paths, roi_dir, cropper, encoder: PalmEncoder, seed: int, batch_size: int):
    taken = []
    crops = []
    attempted = 0
    unreadable = 0
    rejected = 0
    for sample in samples:
        stem = sample.filename.rsplit(".", 1)[0][:-4]
        path = raw_paths.get(stem)
        if path is None:
            continue
        attempted += 1
        try:
            with Image.open(path) as raw:
                image = ImageOps.exif_transpose(raw).convert("RGB")
        except (OSError, Image.DecompressionBombError):
            unreadable += 1
            continue
        try:
            crops.append(encoder.from_image(cropper.crop(image)))
        except CaptureError:
            rejected += 1
            continue
        taken.append(sample)

    # Verification trials need at least one enrollment and one probe per hand.
    common = {s.hand for s in taken if s.session == "1"} & {s.hand for s in taken if s.session == "2"}
    selected = [index for index, sample in enumerate(taken) if sample.hand in common]
    if not selected:
        raise ValueError("The split contains no successfully cropped hands in both sessions.")
    paired = [taken[index] for index in selected]
    features = np.concatenate([
        encoder.embed(torch.stack([crops[i] for i in selected[start:start + batch_size]]))
        for start in range(0, len(selected), batch_size)
    ])
    official_batches = []
    for start in range(0, len(paired), batch_size):
        group = paired[start:start + batch_size]
        batch = torch.stack([encoder.from_file(roi_dir / sample.filename) for sample in group])
        official_batches.append(encoder.embed(batch))
    official = np.concatenate(official_batches)
    yield_counts = {
        "available_originals": attempted, "unreadable": unreadable, "crop_failures": rejected,
        "crop_failure_rate": (unreadable + rejected) / attempted,
        "cropped": len(taken), "paired_images": len(paired), "paired_hands": len(common),
    }
    return (
        evaluate_split(paired, features, seed, cosine_similarity),
        evaluate_split(paired, official, seed, cosine_similarity),
        yield_counts,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    models = parser.add_mutually_exclusive_group(required=True)
    models.add_argument("--checkpoint", type=Path)
    models.add_argument("--dinov2", type=Path, help="Local DINOv2 Small Safetensors directory.")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--landmarker", type=Path, default=ROOT / "artifacts" / LANDMARK_MODEL)
    parser.add_argument("--detector", type=Path, help="Backend palm ROI detector (.pt or .task).")
    parser.add_argument("--benchmark", type=Path, help="Import the 2% FAR identification threshold from a matching ROI benchmark.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--photos-per-session", type=int, help="Limit each hand and session for a pilot.")
    args = parser.parse_args()
    if args.batch_size < 1 or not args.raw_dir.is_dir():
        parser.error("Use a positive batch size and an existing --raw-dir.")
    if args.photos_per_session is not None and not 1 <= args.photos_per_session <= 10:
        parser.error("--photos-per-session must be between 1 and 10.")
    samples = load_manifest(args.manifest)
    if args.device == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    encoder = load_encoder(args.checkpoint, args.dinov2, args.device)
    manifest_hash = sha256(args.manifest.read_bytes()).hexdigest()
    if args.checkpoint and encoder.manifest_sha256 != manifest_hash:
        parser.error("The checkpoint and evaluation manifest use different data splits.")
    identification = {}
    if args.benchmark:
        benchmark = json.loads(args.benchmark.read_text(encoding="utf-8"))
        if (benchmark.get("checkpoint_sha256") != encoder.fingerprint or
                benchmark.get("manifest_sha256") != manifest_hash):
            parser.error("Run evaluate_benchmark with the same checkpoint and manifest first.")
        points = benchmark["open_set_1n_validation"]["operating_points"]
        identification = {
            "identify_threshold": points["imp_far_2pct"]["threshold"],
            "identify_threshold_source": (
                f"{args.benchmark.name}#open_set_1n_validation.operating_points.imp_far_2pct.threshold"
            ),
        }
    raw_paths = {p.stem: p for p in args.raw_dir.iterdir() if p.suffix.lower() == ".jpg"}
    cropper_model = args.detector or default_cropper_model(args.landmarker.parent, args.landmarker)
    cropper = PalmCropper(cropper_model, device=args.device)
    try:
        results = {}
        for split, seed in PAIR_SEEDS.items():
            print(f"{split}: cropping original photos ({cropper.crop_version})", flush=True)
            subset = split_samples(samples, split)
            if args.photos_per_session is not None:
                subset = [sample for sample in subset if int(sample.photo) <= args.photos_per_session]
            results[split] = score_split(
                subset, raw_paths, args.roi_dir, cropper, encoder, seed, args.batch_size,
            )
    finally:
        cropper.close()
    capture_threshold = choose_threshold(*results["validation"][0])
    official_threshold = choose_threshold(*results["validation"][1])
    report = {
        "crop_version": cropper.crop_version,
        "encoder": encoder.name,
        "checkpoint_sha256": encoder.fingerprint,
        "landmarker_sha256": cropper.model_sha256,
        "checkpoint_epoch": encoder.epoch,
        "manifest_sha256": manifest_hash,
        "photos_per_session_limit": args.photos_per_session,
        "device_filter": "h",
        "threshold": capture_threshold,
        **identification,
        "official_threshold": official_threshold,
        **{
            split: {
                **counts, "automatic": metrics(*auto, capture_threshold),
                "official_on_same_pairs": metrics(*official, official_threshold),
            }
            for split, (auto, official, counts) in results.items()
        },
    }
    output = args.output or ROOT / "artifacts" / (
        "dinov2-capture-report.json" if args.dinov2 else "capture_report.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
