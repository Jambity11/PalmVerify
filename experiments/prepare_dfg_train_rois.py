"""Batch-crop MPDv2 train-split original photos using dfg_detector.pt for matcher fine-tuning."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time

from PIL import Image, ImageOps

from experiments.prepare_mpd import MANIFEST, ROOT, load_manifest
from palmverify.vision.dfg_detector import DFG_MODEL, DoubleFingerGapCropper

RAW_DIR = ROOT / "MPDv2" / "original palms" / "PalmSet" / "PalmSet"
DEFAULT_DETECTOR = ROOT / "artifacts" / DFG_MODEL
DEFAULT_OUT_DIR = ROOT / "artifacts" / "dfg_train_rois_224"


def _decode_rgb(path: Path) -> Image.Image:
    with Image.open(path) as raw:
        return ImageOps.exif_transpose(raw).convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--detector", type=Path, default=DEFAULT_DETECTOR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    args = parser.parse_args()

    if not args.raw_dir.is_dir():
        parser.error(f"Raw PalmSet directory not found: {args.raw_dir}")
    if not args.detector.is_file():
        parser.error(f"DFG detector not found: {args.detector}")

    samples = [s for s in load_manifest(args.manifest) if s.split == "train"]
    raw_paths = {p.stem: p for p in args.raw_dir.iterdir() if p.suffix.lower() == ".jpg"}
    args.output_dir.mkdir(parents=True, exist_ok=True)

    todo = []
    already = 0
    available = 0
    subjects_available = set()
    for sample in sorted(samples, key=lambda s: s.filename):
        stem = sample.filename.rsplit(".", 1)[0][:-4]
        src = raw_paths.get(stem)
        if src is None:
            continue
        available += 1
        subjects_available.add(sample.subject)
        dst = args.output_dir / sample.filename
        if dst.is_file():
            already += 1
        else:
            todo.append((sample, src, dst))

    print(
        f"Train originals available: {available}/{len(samples)} "
        f"({len(subjects_available)}/120 subjects), cached={already}, to_crop={len(todo)}",
        flush=True,
    )

    cropper = DoubleFingerGapCropper(args.detector, device=args.device)
    cropped_now = 0
    failed = []
    t0 = time.perf_counter()
    # Prefetch image decoding with a small thread pool while GPU crops sequentially.
    chunk = 64
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(todo), chunk):
            batch = todo[start:start + chunk]
            images = list(pool.map(lambda item: _decode_rgb(item[1]), batch))
            for (sample, _, dst), img in zip(batch, images):
                try:
                    roi, _, _ = cropper.crop_details(img)
                    roi.save(dst, "JPEG", quality=95)
                    cropped_now += 1
                except ValueError:
                    failed.append(sample.filename)
            done = start + len(batch)
            if done % 512 == 0 or done == len(todo):
                dt = time.perf_counter() - t0
                rate = done / max(dt, 1e-6)
                print(
                    f"  progress {done}/{len(todo)} ({rate:.1f} img/s) "
                    f"cropped={cropped_now} failed={len(failed)}",
                    flush=True,
                )

    report = {
        "split": "train_only",
        "manifest_sha256": sha256(args.manifest.read_bytes()).hexdigest(),
        "detector": str(args.detector),
        "detector_sha256": cropper.fingerprint,
        "train_manifest_total": len(samples),
        "train_originals_available": available,
        "subjects_available": len(subjects_available),
        "already_cached": already,
        "cropped_now": cropped_now,
        "total_ready": already + cropped_now,
        "failures": len(failed),
        "failed_files": failed[:50],
    }
    report_path = args.output_dir / "crop_summary.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
