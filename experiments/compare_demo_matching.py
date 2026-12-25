"""Compare mean templates against max scores on the same demo enrollment and queries."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import torch

from experiments.prepare_demo_pca import demo_capture
from experiments.prepare_mpd import MANIFEST, load_manifest
from palmverify.verification import PERSON_SAMPLE_COUNT, PalmVerifier
from palmverify.vision.deep_matcher import cosine_similarity
from palmverify.vision.roi import CaptureError

METHODS = ("mean_template", "max_sample")
RAW_DIRS = ("MPDv2/original palms/PalmSet/PalmSet", "artifacts/mpd-demo-10-source/PalmSet")


def enrollment_features(verifier, profiles):
    templates = {(row[0], row[3]): row[4] for row in verifier.store.person_templates(verifier.version)}
    means, samples = [], []
    for profile in profiles:
        photos = profile["enrollment_photos"]
        if len(photos) != PERSON_SAMPLE_COUNT:
            raise ValueError(f"Expected three enrollment photos for {profile['name']}.")
        features = np.stack([verifier.inspect(demo_capture(Path(photo)))[0] for photo in photos])
        template = templates[(profile["person_id"], profile["side"])]
        mean = features.mean(axis=0)
        mean /= max(float(np.linalg.norm(mean)), 1e-8)
        if not np.allclose(mean, template, atol=2e-5, rtol=1e-4):
            raise ValueError(f"The enrolled template for {profile['name']} differs from the three source photos.")
        samples.append(features)
        means.append(template)
    return np.stack(means), np.stack(samples)


def query_files(profiles, manifest, roots):
    subjects = {p["subject"]: p["side"][0] for p in profiles}
    index = {(row.subject, row.device, row.photo): row for row in load_manifest(manifest)
             if row.subject in subjects and row.session == "2" and row.side == subjects[row.subject]}
    for subject in subjects:
        for device in ("h", "m"):
            for number in range(1, 11):
                row = index[(subject, device, f"{number:02}")]
                if row.split != "validation":
                    raise ValueError(f"Unexpected split for {row.filename}: {row.split}.")
                name = row.filename.removesuffix("_ROI.jpeg") + ".jpg"
                path = next((root / name for root in roots if (root / name).is_file()), None)
                if path is None:
                    raise FileNotFoundError(f"Missing required query photo: {name}")
                yield subject, device, path


def score_query(scores, correct_index, profiles, threshold):
    best = int(np.argmax(scores))
    highest = float(scores[best])
    accepted = highest >= threshold
    other_score = float(np.delete(scores, correct_index).max())
    return {
        "top1": profiles[best]["subject"], "top1_correct": best == correct_index,
        "outcome": ("correct" if best == correct_index else "wrong_identity") if accepted else "unmatched",
        "best_score": highest, "genuine_score": float(scores[correct_index]),
        "best_other_score": other_score, "would_accept_with_own_template_removed": other_score >= threshold,
    }


def summarize(rows):
    valid = [row for row in rows if "capture_error" not in row]
    result = {
        "queries": len(rows), "usable": len(valid), "capture_failed": len(rows) - len(valid),
        "methods": {},
    }
    for method in METHODS:
        decisions = [row[method] for row in valid]
        outcomes = Counter(decision["outcome"] for decision in decisions)
        result["methods"][method] = {
            "top1_correct": sum(d["top1_correct"] for d in decisions),
            "correct": outcomes["correct"], "wrong_identity": outcomes["wrong_identity"],
            "unmatched": outcomes["unmatched"],
            "would_accept_with_own_template_removed": sum(d["would_accept_with_own_template_removed"] for d in decisions),
        }
    paired = Counter((row["mean_template"]["outcome"] == "correct",
                      row["max_sample"]["outcome"] == "correct") for row in valid)
    result["paired_correct"] = {
        "both": paired[(True, True)], "mean_only": paired[(True, False)],
        "max_only": paired[(False, True)], "neither": paired[(False, False)],
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("demo.json"))
    parser.add_argument("--enrollment", type=Path, default=Path("artifacts/mpd-demo-10.json"))
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--raw-dir", type=Path, action="append")
    parser.add_argument("--report", type=Path, default=Path("artifacts/runs/template-fusion-mpd10/report.json"))
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    enrollment = json.loads(args.enrollment.read_text(encoding="utf-8-sig"))
    profiles = enrollment["profiles"]
    database = Path(config["database"])
    roots = args.raw_dir or [Path(directory) for directory in RAW_DIRS]
    if not database.is_file() or database.resolve() != Path(enrollment["database"]).resolve():
        parser.error("The configuration and enrollment record must reference the same existing database.")
    if sha256(args.manifest.read_bytes()).hexdigest() != enrollment["manifest_sha256"]:
        parser.error("The query manifest differs from the enrollment manifest.")
    if len(profiles) < 2 or len({p["subject"] for p in profiles}) != len(profiles):
        parser.error("The comparison requires distinct subjects with one enrolled hand each.")
    queries = list(query_files(profiles, args.manifest, roots))
    if config.get("device", "cpu") == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    verifier = PalmVerifier(
        Path(config["checkpoint"]), Path(config["calibration"]),
        Path(config.get("landmarker", "artifacts/hand_landmarker.task")), database,
        config.get("device", "cpu"), identify_threshold=config.get("identify_threshold"), detector=Path(config["detector"]),
    )
    threshold = verifier.identify_threshold
    rows = []
    try:
        if enrollment["model_version"] != verifier.version:
            raise ValueError("The enrollment record uses a different model version.")
        means, samples = enrollment_features(verifier, profiles)
        indices = {profile["subject"]: i for i, profile in enumerate(profiles)}
        for subject, device, path in queries:
            row = {"subject": subject, "device": device, "photo": path.as_posix()}
            try:
                query, _ = verifier.inspect(demo_capture(path))
            except CaptureError as error:
                row["capture_error"] = str(error)
            else:
                scores = {
                    "mean_template": cosine_similarity(means, query),
                    "max_sample": cosine_similarity(samples, query).max(axis=1),
                }
                for method, method_scores in scores.items():
                    row[method] = score_query(method_scores, indices[subject], profiles, threshold)
            rows.append(row)
            if len(rows) % 20 == 0:
                print(f"Processed {len(rows)}/{len(queries)} query photos", flush=True)
    finally:
        verifier.close()

    summary = {"overall": summarize(rows)}
    summary.update({device: summarize([row for row in rows if row["device"] == device]) for device in ("h", "m")})
    report = {
        "protocol": "MPD validation subjects; session 1 Huawei enrollment and session 2 queries, same hand",
        "model_version": verifier.version, "manifest_sha256": enrollment["manifest_sha256"],
        "threshold": threshold, "enrollment": args.enrollment.as_posix(),
        "subjects": [p["subject"] for p in profiles], "summary": summary, "queries": rows,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(args.report)


if __name__ == "__main__":
    main()
