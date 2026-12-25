"""Unified validation/test benchmark: all-pairs cross-device 1:1, 40-hand open-set 1:N, and CPU latency."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import torch

from experiments.prepare_mpd import MANIFEST, ROI_DIR, load_manifest
from palmverify.vision.deep_matcher import (
    checkpoint_metadata,
    cosine_similarity,
    load_model,
    roi_embeddings,
)
from palmverify.vision.encoders import load_encoder


def all_pairs_metrics(pos: np.ndarray, neg: np.ndarray) -> dict:
    pos_sorted = np.sort(pos.astype(np.float64))
    neg_sorted = np.sort(neg.astype(np.float64))
    thresholds = np.unique(np.concatenate([pos_sorted, neg_sorted]))
    frr = np.searchsorted(pos_sorted, thresholds) / pos_sorted.size
    far = 1.0 - np.searchsorted(neg_sorted, thresholds) / neg_sorted.size
    idx = int(np.argmin(np.abs(far - frr)))
    eer = float(0.5 * (far[idx] + frr[idx]))
    eer_thr = float(thresholds[idx])

    # Exact ROC AUC via trapezoidal integration over (FAR, TAR) sorted by ascending FAR.
    tar = 1.0 - frr
    order = np.argsort(far)
    auc = float(np.trapezoid(tar[order], far[order]))

    def tar_at_far(target_far: float) -> tuple[float, float]:
        # Highest threshold (smallest FAR <= target_far)
        valid = np.where(far <= target_far)[0]
        if valid.size == 0:
            return 0.0, float(thresholds[-1])
        best_i = int(valid[0])  # lowest threshold whose FAR <= target_far -> highest TAR
        return float(tar[best_i]), float(thresholds[best_i])

    tar_1, _ = tar_at_far(0.01)
    tar_01, thr_01 = tar_at_far(0.001)
    tar_001, _ = tar_at_far(0.0001)
    return {
        "pos_pairs": int(pos.size),
        "neg_pairs": int(neg.size),
        "eer": eer,
        "eer_acc": 1.0 - eer,
        "eer_threshold": eer_thr,
        "auc": auc,
        "tar_at_far_1pct": tar_1,
        "tar_at_far_01pct": tar_01,
        "tar_at_far_001pct": tar_001,
        "thr_at_far_01pct": thr_01,
        "mean_pos": float(pos.mean()),
        "mean_neg": float(neg.mean()),
    }


def eval_device_pair(samples, feat_map: dict[str, np.ndarray], ref_dev: str, probe_dev: str) -> dict:
    refs = [s for s in samples if s.session == "1" and s.device == ref_dev]
    probes = [s for s in samples if s.session == "2" and s.device == probe_dev]
    ref_mat = np.stack([feat_map[s.filename] for s in refs])
    probe_mat = np.stack([feat_map[s.filename] for s in probes])
    sim = np.clip(probe_mat @ ref_mat.T, -1.0, 1.0)
    ref_hands = np.array([f"{s.subject}_{s.side}" for s in refs])
    probe_hands = np.array([f"{s.subject}_{s.side}" for s in probes])
    same = probe_hands[:, None] == ref_hands[None, :]
    return all_pairs_metrics(sim[same], sim[~same])


def eval_open_set_1n(
    samples, feat_map: dict[str, np.ndarray], device_code: str = "h",
    *, fixed_thresholds: dict[str, float] | None = None,
) -> dict:
    subset = sorted(
        (s for s in samples if s.device == device_code),
        key=lambda s: s.filename,
    )
    subjects = sorted({s.subject for s in subset})
    half = len(subjects) // 2
    gal_sub = set(subjects[:half])
    imp_sub = set(subjects[half:])
    by_hand_s1: dict[tuple[str, str], list] = {}
    reg_probes, imp_probes = [], []
    for s in subset:
        if s.session == "1" and s.subject in gal_sub:
            by_hand_s1.setdefault(s.hand, []).append(s)
        elif s.session == "2":
            if s.subject in gal_sub:
                reg_probes.append(s)
            elif s.subject in imp_sub:
                imp_probes.append(s)

    hands = sorted(by_hand_s1)
    templates = []
    for h in hands:
        arr = np.stack([feat_map[s.filename] for s in by_hand_s1[h][:3]])
        t = arr.mean(axis=0)
        t /= max(float(np.linalg.norm(t)), 1e-8)
        templates.append(t)
    templates_mat = np.stack(templates)
    hand_idx = {h: i for i, h in enumerate(hands)}

    reg_scores, reg_correct = [], []
    for s in reg_probes:
        sc = cosine_similarity(templates_mat, feat_map[s.filename])
        best = int(np.argmax(sc))
        reg_scores.append(float(sc[best]))
        reg_correct.append(best == hand_idx[s.hand])
    imp_scores = [float(np.max(cosine_similarity(templates_mat, feat_map[s.filename]))) for s in imp_probes]

    reg_scores_arr = np.asarray(reg_scores, dtype=np.float64)
    reg_ok_arr = np.asarray(reg_correct, dtype=bool)
    imp_scores_arr = np.asarray(imp_scores, dtype=np.float64)

    result = {
        "gallery_subjects": len(gal_sub),
        "gallery_hands": len(hands),
        "reg_probes": len(reg_probes),
        "imp_probes": len(imp_probes),
        "closed_set_rank1_acc": float(reg_ok_arr.mean()),
        "reg_p05": float(np.percentile(reg_scores_arr, 5)),
        "reg_median": float(np.median(reg_scores_arr)),
        "imp_p95": float(np.percentile(imp_scores_arr, 95)),
        "imp_p99": float(np.percentile(imp_scores_arr, 99)),
        "imp_max": float(imp_scores_arr.max()),
        "operating_points": {},
    }

    if fixed_thresholds is None:
        # Calibrate thresholds on validation for target impostor FAR levels
        for name, target_far in (("imp_far_1pct", 0.01), ("imp_far_2pct", 0.02), ("imp_far_5pct", 0.05)):
            thr = float(np.quantile(imp_scores_arr, 1.0 - target_far, method="higher"))
            result["operating_points"][name] = {
                "threshold": thr,
                "open_set_dir": float(np.mean(reg_ok_arr & (reg_scores_arr >= thr))),
                "impostor_far": float(np.mean(imp_scores_arr >= thr)),
            }
    else:
        for name, thr in fixed_thresholds.items():
            result["operating_points"][name] = {
                "threshold": float(thr),
                "open_set_dir": float(np.mean(reg_ok_arr & (reg_scores_arr >= thr))),
                "impostor_far": float(np.mean(imp_scores_arr >= thr)),
            }
    return result


def measure_cpu_latency(checkpoint: Path, sample_path: Path, repeats: int = 20) -> float:
    torch.set_num_threads(min(4, torch.get_num_threads()))
    enc = load_encoder(checkpoint, None, "cpu")
    with Image.open(sample_path) as im:
        roi = im.convert("RGB").copy()
    # Warmup
    for _ in range(3):
        enc.embed(enc.from_image(roi).unsqueeze(0))
    t0 = time.perf_counter()
    for _ in range(repeats):
        enc.embed(enc.from_image(roi).unsqueeze(0))
    return round((time.perf_counter() - t0) * 1000.0 / repeats, 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--include-test", action="store_true", help="Also report held-out test set (use only for final winner).")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    samples = load_manifest(args.manifest)
    manifest_hash = sha256(args.manifest.read_bytes()).hexdigest()
    model, device, ckpt = load_model(args.checkpoint, args.device)
    if ckpt.get("manifest_sha256") != manifest_hash:
        raise ValueError("Checkpoint manifest_sha256 does not match --manifest.")
    arch, preprocess = checkpoint_metadata(ckpt)

    splits_to_run = ["validation", "test"] if args.include_test else ["validation"]
    report: dict = {
        "checkpoint": str(args.checkpoint),
        "checkpoint_sha256": sha256(args.checkpoint.read_bytes()).hexdigest(),
        "checkpoint_epoch": ckpt.get("epoch"),
        "arch": arch,
        "preprocess": preprocess,
        "manifest_sha256": manifest_hash,
    }

    val_thresholds: dict[str, float] | None = None
    first_path: Path | None = None
    for sp in splits_to_run:
        sp_samples = sorted((s for s in samples if s.split == sp), key=lambda s: s.filename)
        paths = [args.roi_dir / s.filename for s in sp_samples]
        if first_path is None:
            first_path = paths[0]
        feats = roi_embeddings(
            model, paths, device, batch_size=args.batch_size, arch=arch, preprocess=preprocess,
        )
        feat_map = {s.filename: feats[i] for i, s in enumerate(sp_samples)}
        report[sp] = {
            "huawei_all_pairs": eval_device_pair(sp_samples, feat_map, "h", "h"),
            "xiaomi_all_pairs": eval_device_pair(sp_samples, feat_map, "m", "m"),
            "cross_h1_to_m2": eval_device_pair(sp_samples, feat_map, "h", "m"),
            "cross_m1_to_h2": eval_device_pair(sp_samples, feat_map, "m", "h"),
        }
        if sp == "validation":
            os1n = eval_open_set_1n(sp_samples, feat_map, "h")
            report["open_set_1n_validation"] = os1n
            val_thresholds = {
                k: v["threshold"] for k, v in os1n["operating_points"].items()
            }
            val_thresholds["far_01pct_1to1"] = report["validation"]["huawei_all_pairs"]["thr_at_far_01pct"]
        else:
            report["open_set_1n_test"] = eval_open_set_1n(
                sp_samples, feat_map, "h", fixed_thresholds=val_thresholds,
            )

    assert first_path is not None
    report["cpu_emb_ms"] = measure_cpu_latency(args.checkpoint, first_path)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
