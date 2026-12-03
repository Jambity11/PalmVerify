"""Index the extracted MPD 2.0 ROI images and split them by subject."""

import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass, fields
from pathlib import Path
from random import Random
import re

ROOT = Path(__file__).resolve().parents[1]
ROI_DIR = ROOT / "MPDv2" / "generations" / "2-ROI verification" / "ROI"
MANIFEST = ROOT / "artifacts" / "mpd_roi.csv"
SPLIT_SEED = 42
ROI_NAME = re.compile(
    r"(?P<subject>[0-9]{3})_(?P<session>[12])_(?P<device>[hm])_"
    r"(?P<side>[lr])_(?P<photo>0[1-9]|10)_ROI\.jpeg",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Sample:
    filename: str
    subject: str
    session: str
    device: str
    side: str
    photo: str
    split: str

    @property
    def hand(self) -> tuple[str, str]:
        return self.subject, self.side


def load_manifest(path: Path) -> list[Sample]:
    with path.open(encoding="utf-8", newline="") as stream:
        samples = [Sample(**row) for row in csv.DictReader(stream)]
    subjects = defaultdict(set)
    for sample in samples:
        subjects[sample.split].add(sample.subject)
    if set(subjects) != {"train", "validation", "test"}:
        raise ValueError("The manifest must contain train, validation and test samples.")
    if len(set.union(*subjects.values())) != sum(map(len, subjects.values())):
        raise ValueError("A subject appears in multiple splits.")
    return samples


def prepare_manifest(roi_dir: Path, output: Path) -> None:
    if not roi_dir.is_dir():
        raise ValueError(f"ROI directory does not exist: {roi_dir}")

    rows = []
    sample_keys = set()
    for path in sorted(roi_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".jpeg":
            continue
        match = ROI_NAME.fullmatch(path.name)
        if match is None:
            raise ValueError(f"Invalid ROI filename: {path.name}")
        key = match.groups()
        key = tuple(value.lower() for value in key)
        if key in sample_keys:
            raise ValueError(f"Duplicate ROI sample: {path.name}")
        sample_keys.add(key)
        rows.append((path.name, *key))

    subjects = sorted({row[1] for row in rows})
    # Each subject contributes two sessions, two devices, two hands and ten photos.
    if len(subjects) != 200 or len(rows) != 16_000:
        raise ValueError(f"Expected 200 subjects and 16000 images, found {len(subjects)} and {len(rows)}")

    Random(SPLIT_SEED).shuffle(subjects)
    split_by_subject = {
        subject: split
        for split, group in (
            ("train", subjects[:120]),
            ("validation", subjects[120:160]),
            ("test", subjects[160:]),
        )
        for subject in group
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(field.name for field in fields(Sample))
        writer.writerows((*row, split_by_subject[row[1]]) for row in rows)
    print(f"{len(rows)} images · {len(subjects)} subjects · 120 train / 40 validation / 40 test")
    print(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--roi-dir", type=Path, default=ROI_DIR)
    parser.add_argument("--output", type=Path, default=MANIFEST)
    args = parser.parse_args()
    prepare_manifest(args.roi_dir, args.output)


if __name__ == "__main__":
    main()
