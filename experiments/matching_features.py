"""Cache only the MPD images needed for open-set identification, using the demo JPEG path."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

import numpy as np
import torch

from experiments.evaluate_capture import RAW_DIR
from experiments.prepare_demo_pca import demo_capture
from experiments.prepare_mpd import MANIFEST, load_manifest
from palmverify.vision.roi import CaptureError, PalmCropper, decode_image
from palmverify.vision.encoders import load_encoder

RUN = Path("artifacts/runs/open-set-v1")
MODEL = Path("artifacts/mobilenetv2_gdc")
DETECTOR = Path("artifacts/dfg_detector.pt")


def plan(enroll_device="h"):
    samples = load_manifest(MANIFEST)
    for split in ("train", "validation", "test"):
        people = sorted({s.subject for s in samples if s.split == split})
        # Fixed subset, separate from all calibration and evaluation subjects.
        if split == "train":
            people = people[:28]
        for s in samples:
            if s.subject not in people:
                continue
            if s.session == "1":
                if s.device != ("h" if split=="train" else enroll_device) or s.subject not in people[:len(people)//2] or int(s.photo) > 3:
                    continue
            elif split == "train" and int(s.photo) > 3:
                continue
            yield s


def quality(roi):
    pixels = np.asarray(roi.convert("L"), dtype=np.float32)
    return float(np.log1p(np.var(np.diff(pixels, n=2, axis=0)) + np.var(np.diff(pixels, n=2, axis=1))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=RUN)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--list-missing", action="store_true")
    parser.add_argument("--xiaomi-enrollment", action="store_true", help="Separate robustness run; keep the primary enrollment files.")
    parser.add_argument("--validation-only", action="store_true", help="Prepare train/validation before test.")
    args = parser.parse_args()
    run = args.run
    run.mkdir(exist_ok=True, parents=True)
    raw = {p.name.lower(): p for d in (run/"raw", args.raw_dir) for p in d.glob("*.jpg")}
    items = [(s, s.filename.removesuffix("_ROI.jpeg") + ".jpg") for s in plan("m" if args.xiaomi_enrollment else "h")
             if not args.validation_only or s.split != "test"]
    missing = [name for _, name in items if name not in raw and not (run/"features"/(name+".npy")).exists()]
    if args.list_missing:
        reserve = {n[:-6] + f"{i:02}.jpg" for s,n in items if s.session == "1" for i in range(4, 11)}
        missing = sorted(set(missing) | (reserve - raw.keys()))
        (run/"missing.txt").write_text("".join(str(Path("PalmSet")/f)+"\n" for f in missing), encoding="ascii")
        print(f"{len(missing)} originals to extract")
        return
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    encoder = load_encoder(MODEL/"best.pt", None, "cpu")
    detector = PalmCropper(DETECTOR)
    calibration = json.loads((MODEL/"capture_report.json").read_text())
    signature = {"checkpoint_sha256": encoder.fingerprint, "landmarker_sha256": detector.model_sha256,
                 "manifest_sha256": sha256(MANIFEST.read_bytes()).hexdigest(), "crop_version": detector.crop_version}
    if any(calibration[k] != v for k, v in signature.items()):
        raise ValueError("Invalid calibration or manifest")
    signature["protocol"] = "demo-1280-q91-v1"
    meta = run/"features.json"
    if meta.exists() and json.loads(meta.read_text()) != signature:
        raise ValueError("Choose an empty feature cache for this run.")
    meta.write_text(json.dumps(signature, indent=2))
    cache = run/"features"
    cache.mkdir(exist_ok=True)
    start = monotonic()

    def process(name):
        out = cache/(name + ".npy")
        if out.exists():
            return
        image = decode_image(demo_capture(raw[name]))
        try:
            roi = detector.crop(image)
            feature = encoder.embed(encoder.from_image(roi).unsqueeze(0))[0]
            data = np.append(feature, np.float32(quality(roi)))
        except CaptureError:
            data = np.full(513, np.nan, dtype=np.float32)
        temp = out.with_suffix(".tmp.npy")
        np.save(temp, data)
        temp.replace(out)

    jobs = [n for _,n in items if n in raw and not (cache/(n+".npy")).exists()]
    print(len(jobs), "to encode,", len(missing), "absent", flush=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for i, _ in enumerate(pool.map(process, jobs), 1):
            if i % 50 == 0 or i == len(jobs):
                print(f"{i}/{len(jobs)} in {monotonic()-start:.1f}s", flush=True)
    if missing:
        raise SystemExit("Missing input, rerun after extraction.")
    # Use only session 1 to replace failed enrollment shots, in original order.
    gate = json.loads((MODEL/"capture_report.enrollment.json").read_text())["validation"]["triplet_gate"]["threshold"]
    enrollments = {}
    for prefix in sorted({n[:-6] for s,n in items if s.session == "1"}):
        # If the first frame blocks the entire sequence, restart enrollment.
        for first in range(1, 9):
            accepted, vectors = [], []
            for i in range(first, 11):
                name = prefix + f"{i:02}.jpg"
                process(name)
                x = np.load(cache/(name+".npy"))[:-1]
                if np.isfinite(x).all() and all(np.sum(x*v) >= gate for v in vectors):
                    accepted.append(name)
                    vectors.append(x)
                if len(vectors) == 3:
                    break
            if len(vectors) == 3:
                break
        if len(accepted) != 3:
            raise ValueError(f"Could not enroll {prefix} with three consistent shots")
        enrollments[prefix] = accepted
    for part in ("train", "validation", "test"):
        people = {s.subject for s,n in items if s.split == part}
        if people:
            selected = {k:v for k,v in enrollments.items() if k.split("_")[0] in people}
            prefix_label = "xiaomi-" if args.xiaomi_enrollment else ""
            (run/f"{prefix_label}{part}-enrollments.json").write_text(json.dumps(selected, indent=2))
    detector.close()


if __name__ == "__main__":
    main()
