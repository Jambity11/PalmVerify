"""Select on validation, freeze the decision, then report all fixed policies on held-out subjects."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from experiments.matching_features import MODEL, RUN, plan
from experiments.matching_methods import (
    TARGET, classifiers, curve, far_threshold, learned_scores, score_methods, threshold_candidates,
)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8")


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def load_split(run, split, variant=""):
    shots = json.loads((run/f"{variant}{split}-enrollments.json").read_text())
    rows = [s for s in plan() if s.split == split]
    cache = run/"features"
    def data(f):
        return np.load(cache/(f + ".npy"))
    hands = sorted({s.hand for s in rows if s.session == "1"})
    device = "m" if variant=="xiaomi-" else "h"
    gallery = np.stack([np.stack([data(f) for f in shots[f"{p}_1_{device}_{side}_"]]) for p, side in hands])
    probes = [s for s in rows if s.session == "2"]
    vectors = np.stack([data(s.filename.removesuffix("_ROI.jpeg")+".jpg") for s in probes])
    return hands, gallery, probes, vectors


def trial(data, size, models=None):
    hands, gallery, probes, vectors = data
    # Keep the same pool of strangers at every size. Exclude held-out gallery identities.
    subset = [j for j, s in enumerate(probes) if s.hand not in hands[size:]]
    probes = [probes[j] for j in subset]
    hands = hands[:size]
    x = vectors[subset]
    good = np.isfinite(x).all(axis=1)
    target = np.array([hands.index(s.hand) if s.hand in hands else -1 for s in probes])
    methods, design = score_methods(gallery[:size, :, :-1], gallery[:size, :, -1],
                                    x[good, :-1], x[good, -1])
    if models is None:
        return classifiers(design, methods["M0"][0] == target[good])
    for name, model in models.items():
        methods[name] = methods["M0"][0], learned_scores(model, design)
    outcomes = {}
    for name, (idx, scores) in methods.items():
        rank = np.full(len(x), -1)
        rank[good] = idx
        values = np.full(len(x), np.nan)
        values[good] = scores
        outcomes[name] = rank, values
    return hands, probes, target, outcomes


def metrics(target, rank, score, threshold):
    reg, imp = target >= 0, target < 0
    accepted = score >= threshold
    correct = (target == rank) & reg
    hits = int((correct & accepted).sum())
    wrong = int((reg & accepted & ~correct).sum())
    false = int((imp & accepted).sum())
    return dict(known=int(reg.sum()), unknown=int(imp.sum()),
                crop_fail_known=int((reg & ~np.isfinite(score)).sum()),
                crop_fail_unknown=int((imp & ~np.isfinite(score)).sum()),
                rank1=int(correct.sum()), hits=hits, wrong=wrong,
                missed=int(reg.sum())-hits-wrong, false_accepts=false,
                dir=hits/int(reg.sum()), far=false/int(imp.sum()))


def calibrate(run, validation, signature):
    hands, probes, target, methods = validation
    rank, score = methods["M0"]
    baseline = json.loads((MODEL/"capture_report.json").read_text())["identify_threshold"]
    thresholds, fit = threshold_candidates(score, target>=0, (target==rank)&(target>=0), baseline)
    candidates = {}
    for name in list(thresholds) + sorted(methods, key=lambda k: int(k[1:])):
        method = "M0" if name.startswith("T") else name
        idx, scores = methods[method]
        if name in thresholds:
            threshold = thresholds[name]
        else:
            threshold = far_threshold(scores[(target < 0) & np.isfinite(scores)])
        record = metrics(target, idx, scores, threshold)
        candidates[name] = {"method": method, "threshold": threshold, "validation": record}
    def order(k):
        v = candidates[k]["validation"]
        return -v["hits"], v["wrong"], v["false_accepts"]
    winner = min((k for k,v in candidates.items() if v["validation"]["far"] <= TARGET), key=order)
    return {"features": signature, "fit": fit, "target_far": TARGET,
            "rule": "validation FAR <= 2%, most exact accepts, fewest wrong accepts, fewest unknown accepts, table order",
            "winner": winner, "candidates": candidates}


def evaluate(run, split, size, result, candidates):
    hands, probes, target, methods = result
    summary, decisions = [], []
    device = np.array([p.device for p in probes])
    for name, item in candidates.items():
        rank, score = methods[item["method"]]
        t = item["threshold"]
        for group, keep in [("both", device != ""), ("h", device == "h"), ("m", device == "m")]:
            summary.append(dict(split=split, hands=size, device=group, policy=name, threshold=t,
                                **metrics(target[keep], rank[keep], score[keep], t)))
        if size != 40:
            continue
        for j,s in enumerate(probes):
            decision = ("crop_failure" if rank[j] < 0 else "rejected" if score[j] < t else
                        "false_accept" if target[j] < 0 else "correct" if target[j] == rank[j] else "wrong")
            decisions.append(dict(photo=s.filename.removesuffix("_ROI.jpeg")+".jpg", policy=name,
                                  registered=int(target[j] >= 0), best="_".join(hands[rank[j]]) if rank[j]>=0 else "",
                                  score=score[j] if rank[j]>=0 else "", threshold=t, decision=decision))
    if size == 40:
        write_csv(run/f"{split}-predictions.csv", decisions)
        rank, score = methods["M0"]
        reg = target>=0
        ts, hits, errors, false = curve(score, reg, (target==rank)&reg)
        write_csv(run/f"{split}-curve.csv", [
            dict(threshold=t, dir=h/reg.sum(), wrong=w/reg.sum(), far=f/(~reg).sum())
            for t,h,w,f in zip(ts, hits, errors, false)
        ])
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=RUN)
    parser.add_argument("--include-test", action="store_true", help="Requires a matching frozen validation report.")
    parser.add_argument("--export-m1", action="store_true", help="Export the validation-calibrated deployment candidate into the run directory.")
    parser.add_argument("--xiaomi-enrollment", action="store_true", help="Apply the same thresholds to a new enrollment device.")
    args = parser.parse_args()
    run = args.run
    if args.xiaomi_enrollment and not args.include_test:
        parser.error("Use --include-test after the primary protocol is frozen.")
    signature = json.loads((run/"features.json").read_text())
    settings = json.loads((MODEL/"capture_report.json").read_text())
    for key in ("manifest_sha256", "checkpoint_sha256", "landmarker_sha256", "crop_version"):
        if signature[key] != settings[key]:
            raise ValueError(f"Feature mismatch: {key}")
    for split in ("train", "validation"):
        signature[split+"_enrollment_sha256"] = sha256((run/f"{split}-enrollments.json").read_bytes()).hexdigest()
    with threadpool_limits(limits=1):
        models = trial(load_split(run, "train"), 28)
        data = load_split(run, "validation")
        val = trial(data, 40, models)
        policy = calibrate(run, val, signature)
        frozen = run/"selection.json"
        if args.include_test:
            if policy != json.loads(frozen.read_text(encoding="utf8")):
                raise ValueError("Validation selection changed. Check the frozen run before evaluating test.")
        else:
            save(frozen, policy)
        if args.export_m1:
            deploy = {k: signature[k] for k in ("manifest_sha256", "checkpoint_sha256", "landmarker_sha256", "crop_version")}
            chosen = policy["candidates"]["M1"]
            deploy.update(method="max_sample_v1", threshold=chosen["threshold"],
                          validation=chosen["validation"], source="docs/matching-study.md")
            save(run/"capture_report.matching.json", deploy)
        if args.xiaomi_enrollment:
            rows = []
            for split in ("validation", "test"):
                alternate = load_split(run, split, "xiaomi-")
                rows += evaluate(run, "xiaomi-"+split, 40, trial(alternate, 40, models), policy["candidates"])
            write_csv(run/"xiaomi-results.csv", rows)
            return
        print("selected on validation:", policy["winner"])
        candidates = policy["candidates"]
        rows = []
        for split in (["validation","test"] if args.include_test else ["validation"]):
            if split == "test":
                data = load_split(run, split)
            for size in (40, 20, 10):
                result = val if size==40 and split=="validation" else trial(data, size, models)
                rows += evaluate(run, split, size, result, candidates)
        for r in rows:
            if r["hands"]==40 and r["device"]=="both":
                print(r["split"],r["policy"],round(r["threshold"],6),r["hits"],r["wrong"],r["false_accepts"])
        write_csv(run/("results.csv" if args.include_test else "validation.csv"), rows)


if __name__ == "__main__":
    main()
