"""Download the versioned official MediaPipe Hand Landmarker model."""

import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import is_zipfile

from experiments.prepare_mpd import ROOT
from palmverify.vision.roi import LANDMARK_MODEL, LANDMARK_URL


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts" / LANDMARK_MODEL)
    args = parser.parse_args()
    if args.output.is_file() and is_zipfile(args.output):
        print(args.output)
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.output.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with urlopen(LANDMARK_URL, timeout=60) as response:
            with temporary.open("wb") as stream:
                stream.write(response.read())
        if not is_zipfile(temporary):
            raise ValueError("The download is not a valid MediaPipe task archive.")
        temporary.replace(args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(args.output)


if __name__ == "__main__":
    main()
