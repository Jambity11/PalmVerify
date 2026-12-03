"""Run full ROI training, held-out evaluation and optional camera calibration."""

import argparse
from pathlib import Path
import subprocess
import sys

from experiments.prepare_mpd import MANIFEST, ROOT
from palmverify.vision.roi import LANDMARK_MODEL


def run(module: str, *arguments: str) -> None:
    print(f"== {module} ==", flush=True)
    subprocess.run([sys.executable, "-m", module, *arguments], check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roi-dir", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, help="Folder containing extracted PalmSet JPG files.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--run-dir", type=Path, default=ROOT / "artifacts" / "mobilefacenet")
    parser.add_argument("--landmarker", type=Path, default=ROOT / "artifacts" / LANDMARK_MODEL)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    parser.add_argument("--epochs", type=int, default=26)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not args.roi_dir.is_dir() or not args.manifest.is_file():
        parser.error("Provide the extracted ROI directory and the sample manifest.")
    jpeg_count = sum(path.is_file() and path.suffix.lower() == ".jpeg" for path in args.roi_dir.iterdir())
    if jpeg_count != 16_000:
        parser.error(f"Expected 16,000 ROI JPEGs; found {jpeg_count}.")
    if args.raw_dir:
        if not args.raw_dir.is_dir() or not any(args.raw_dir.glob("*.jpg")):
            parser.error("--raw-dir must contain extracted PalmSet JPG files.")
        if not args.landmarker.is_file():
            run("experiments.download_landmarker", "--output", str(args.landmarker))

    common = (
        "--roi-dir", str(args.roi_dir), "--manifest", str(args.manifest),
        "--device", args.device, "--batch-size", str(args.batch_size),
    )
    worker_args = ("--workers", str(args.workers))
    best = args.run_dir / "best.pt"
    resume = ("--resume",) if args.resume else ()
    run(
        "experiments.train", *common, *worker_args,
        "--run-dir", str(args.run_dir), "--epochs", str(args.epochs), *resume,
    )
    run(
        "experiments.evaluate", *common, *worker_args,
        "--checkpoint", str(best), "--output", str(args.run_dir / "roi_report.json"),
    )
    if args.raw_dir:
        run(
            "experiments.evaluate_capture", *common, "--checkpoint", str(best),
            "--raw-dir", str(args.raw_dir), "--landmarker", str(args.landmarker),
            "--output", str(args.run_dir / "capture_report.json"),
        )


if __name__ == "__main__":
    main()
