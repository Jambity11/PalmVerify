"""Evaluate the CPU LBP baseline on official MPD 2.0 palm ROIs."""

import argparse
from collections import defaultdict
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
from random import Random

import numpy as np

from experiments.prepare_mpd import MANIFEST, ROI_DIR, ROOT, SPLIT_SEED, Sample, load_manifest
from palmverify.vision.matcher import extract_feature_from_file, similarity

REPORT = ROOT / "artifacts" / "lbp_baseline.json"
DEEP_REPORT = ROOT / "artifacts" / "mobilefacenet_report.json"
PAIR_SEEDS = {"validation": 43, "test": 44}


def split_samples(samples: list[Sample], split: str) -> list[Sample]:
    return sorted(
        (sample for sample in samples if sample.split == split and sample.device == "h"),
        key=lambda sample: sample.filename,
    )


def evaluate_split(
    samples: list[Sample], features: np.ndarray, seed: int, score=similarity
) -> tuple[np.ndarray, np.ndarray]:
    """Compare session-2 probes with session-1 reference images."""
    if len(features) != len(samples) or not np.isfinite(features).all():
        raise ValueError("Expected one finite feature vector per sample.")
    references = defaultdict(list)
    probes = []
    for index, sample in enumerate(samples):
        if sample.session == "1":
            references[sample.hand].append(index)
        else:
            probes.append((index, sample.hand))

    if not probes or {hand for _, hand in probes} != references.keys():
        raise ValueError("Evaluation requires both sessions for every hand.")
    hands = sorted(references)
    other_hands = {hand: [other for other in hands if other != hand] for hand in hands}
    if any(len(refs) >= len(hands) for refs in references.values()):
        raise ValueError("The split has too few hands to sample distinct negative trials.")

    rng = Random(seed)
    probe_indices = []
    positive_indices = []
    negative_indices = []
    for probe_index, hand in probes:
        same_hand = references[hand]
        different_hands = rng.sample(other_hands[hand], len(same_hand))
        probe_indices.extend([probe_index] * len(same_hand))
        positive_indices.extend(same_hand)
        negative_indices.extend(rng.choice(references[other]) for other in different_hands)

    probe_features = features[probe_indices]
    return (
        score(probe_features, features[positive_indices]),
        score(probe_features, features[negative_indices]),
    )


def choose_threshold(positive: np.ndarray, negative: np.ndarray) -> float:
    scores = np.unique(np.concatenate((positive, negative)).astype(np.float64))
    if not scores.size or not np.isfinite(scores).all():
        raise ValueError("Validation requires finite match scores.")
    # Include a threshold above the highest score to cover rejecting all pairs.
    thresholds = np.append(scores, np.nextafter(scores[-1], np.inf))
    false_reject = np.searchsorted(np.sort(positive), thresholds) / positive.size
    false_accept = 1 - np.searchsorted(np.sort(negative), thresholds) / negative.size
    error_gap = np.abs(false_accept - false_reject)
    best = np.lexsort((-thresholds, false_accept + false_reject, error_gap))[0]
    return float(thresholds[best])


def metrics(positive: np.ndarray, negative: np.ndarray, threshold: float) -> dict:
    return {
        "positive_pairs": int(positive.size),
        "negative_pairs": int(negative.size),
        "mean_positive_score": float(positive.mean()),
        "mean_negative_score": float(negative.mean()),
        "false_accept_rate": float(np.mean(negative >= threshold)),
        "false_reject_rate": float(np.mean(positive < threshold)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--checkpoint", type=Path, help="Evaluate MobileFaceNet instead of LBP.")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--workers", type=int, default=0)
    args = parser.parse_args()
    samples = load_manifest(args.manifest)
    method = "spatial_uniform_lbp"
    packages = ("numpy", "Pillow", "scikit-image")
    score = similarity
    output = args.output or (DEEP_REPORT if args.checkpoint else REPORT)
    arch, preprocess = "mobilefacenet", "none"
    if args.checkpoint:
        from palmverify.vision.deep_matcher import (
            checkpoint_metadata, cosine_similarity, load_model, roi_embeddings,
        )

        model, device, checkpoint = load_model(args.checkpoint, args.device)
        if checkpoint["manifest_sha256"] != sha256(args.manifest.read_bytes()).hexdigest():
            raise ValueError("The checkpoint and evaluation manifest use different data splits.")
        arch, preprocess = checkpoint_metadata(checkpoint)
        method = f"{arch}_arcface"
        packages = ("numpy", "Pillow", "torch")
        score = cosine_similarity

    results = {}
    for split, seed in PAIR_SEEDS.items():
        subset = split_samples(samples, split)
        paths = [args.roi_dir / sample.filename for sample in subset]
        print(f"{split}: extracting {method} from {len(paths)} images", flush=True)
        if args.checkpoint:
            features = roi_embeddings(
                model, paths, device, args.batch_size, args.workers,
                arch=arch, preprocess=preprocess,
            )
        else:
            features = np.stack([extract_feature_from_file(path) for path in paths])
        results[split] = evaluate_split(subset, features, seed, score)

    threshold = choose_threshold(*results["validation"])
    report = {
        "method": method,
        "device": "h",
        "reference_session": "1",
        "probe_session": "2",
        "split_seed": SPLIT_SEED,
        "pair_seeds": PAIR_SEEDS,
        "versions": {package: version(package) for package in packages},
        "threshold": threshold,
        **{split: metrics(*scores, threshold) for split, scores in results.items()},
    }
    if args.checkpoint:
        report["checkpoint_epoch"] = checkpoint["epoch"]
        report["arch"] = arch
        report["preprocess"] = preprocess
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(output)


if __name__ == "__main__":
    main()
