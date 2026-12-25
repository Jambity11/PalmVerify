"""Check the three-photo enrollment gate on independent MPD subject splits."""

import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

import numpy as np
import torch

from experiments.evaluate import choose_threshold
from experiments.evaluate_capture import RAW_DIR
from experiments.prepare_demo_pca import demo_capture
from experiments.prepare_mpd import MANIFEST, load_manifest
from palmverify.vision.deep_matcher import cosine_similarity
from palmverify.vision.encoders import load_encoder
from palmverify.vision.roi import CaptureError, PalmCropper, decode_image


def triplet_scores(groups):
    """A triplet passes exactly when all three pairwise comparisons pass."""
    same, mixed = [], []
    for hand, vectors in groups.items():
        others = np.stack([v for key, entries in groups.items() if key != hand for v in entries])
        own = np.stack(vectors)
        internal = cosine_similarity(own[:, None], own[None, :])
        external = cosine_similarity(own[:, None], others[None, :])
        for i, j, k in combinations(range(len(own)), 3):
            same.append(min(internal[i, j], internal[i, k], internal[j, k]))
        for i, j in combinations(range(len(own)), 2):
            mixed.append(np.minimum(internal[i, j], np.minimum(external[i], external[j])))
    return np.asarray(same), np.concatenate(mixed)


def measure(same, mixed, threshold):
    return {
        "threshold": threshold,
        "same_rejected": int(np.count_nonzero(same < threshold)),
        "mixed_accepted": int(np.count_nonzero(mixed >= threshold)),
        "same_reject_rate": float(np.mean(same < threshold)),
        "mixed_accept_rate": float(np.mean(mixed >= threshold)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--detector", type=Path, default=Path("artifacts/dfg_detector.pt"))
    parser.add_argument("--model-dir", type=Path, default=Path("artifacts/mobilenetv2_gdc"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/runs/mv2gdc-integration/enrollment.json"))
    args = parser.parse_args()
    torch.set_num_threads(min(4, torch.get_num_threads()))
    base = args.model_dir
    encoder = load_encoder(base / "best.pt", None, "cpu")
    cropper = PalmCropper(args.detector)
    baseline = json.loads((base / "capture_report.json").read_text(encoding="utf-8"))
    manifest_hash = sha256(MANIFEST.read_bytes()).hexdigest()
    if (baseline["checkpoint_sha256"] != encoder.fingerprint or
            baseline["crop_version"] != cropper.crop_version or
            baseline["landmarker_sha256"] != cropper.model_sha256 or
            baseline["manifest_sha256"] != manifest_hash or encoder.manifest_sha256 != manifest_hash):
        raise ValueError("The models and the reference evaluation must use the same data and cropper.")
    samples = load_manifest(MANIFEST)
    raw = {p.stem: p for p in args.raw_dir.glob("*") if p.suffix.lower() == ".jpg"}
    report = {key: baseline[key] for key in ("checkpoint_sha256", "landmarker_sha256", "crop_version", "manifest_sha256")}
    report["encoder"] = encoder.name
    report["protocol"] = "Huawei session 1. All same-hand triples vs two from one hand plus one from a different hand. Minimum pair score, validation EER."
    for split in ("validation", "test"):
        groups = defaultdict(list)
        count = failed = 0
        for sample in samples:
            if sample.split != split or sample.device != "h" or sample.session != "1":
                continue
            photo = raw.get(sample.filename.removesuffix("_ROI.jpeg"))
            if photo is None:
                continue
            count += 1
            try:
                roi = cropper.crop(decode_image(demo_capture(photo)))
            except (CaptureError, OSError):
                failed += 1
                continue
            groups[sample.hand].append(encoder.embed(encoder.from_image(roi).unsqueeze(0))[0])
        if len(groups) < 2 or not any(len(g) >= 3 for g in groups.values()):
            raise ValueError(f"Not enough hands in {split} to form enrollment trials.")
        same, mixed = triplet_scores(groups)
        if split == "validation":
            threshold = choose_threshold(same, mixed)
        report[split] = {
            "photos": count, "failed": failed, "hands": len(groups),
            "same": len(same), "mixed": len(mixed),
            "pair_baseline": measure(same, mixed, baseline["threshold"]),
            "triplet_gate": measure(same, mixed, threshold),
        }
        print(split, report[split], flush=True)
    cropper.close()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
