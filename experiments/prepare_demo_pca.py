"""Prepare the fixed PCA view for the imported MPD demo enrollment."""

import argparse
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np
from PIL import Image, ImageOps
import torch

from palmverify.projection import feature_digest
from palmverify.verification import PERSON_SAMPLE_COUNT, PalmVerifier


def demo_capture(path: Path) -> bytes:
    """Reproduce the image size and JPEG quality used for the demo import."""
    with Image.open(path) as image:
        photo = ImageOps.exif_transpose(image).convert("RGB")
        photo.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    with BytesIO() as stream:
        photo.save(stream, "JPEG", quality=91)
        return stream.getvalue()


def prepare(verifier: PalmVerifier, enrollment: dict) -> dict:
    if enrollment["model_version"] != verifier.version:
        raise ValueError("The enrollment record uses a different model version.")
    templates = {(row[0], row[3]): row[4] for row in verifier.store.person_templates(verifier.version)}
    profiles, rows = [], []
    for profile in enrollment["profiles"]:
        key = (profile["person_id"], profile["side"])
        if key not in templates:
            raise ValueError(f"Missing template for {profile['name']}.")
        paths = [Path(path) for path in profile["enrollment_photos"]]
        if len(paths) != PERSON_SAMPLE_COUNT:
            raise ValueError(f"Expected three enrollment photos for {profile['name']}.")
        features = [verifier.inspect(demo_capture(path))[0] for path in paths]
        merged = np.mean(features, axis=0)
        merged /= max(float(np.linalg.norm(merged)), 1e-8)
        template = templates[key]
        if not np.allclose(template, merged, atol=2e-5, rtol=1e-4):
            raise ValueError(f"The current template for {profile['name']} differs from the recorded photos.")
        profiles.append((key, paths, feature_digest(template)))
        rows.extend(features)

    samples = np.asarray(rows, dtype=np.float64)
    if samples.ndim != 2 or len(samples) < 3 or not np.isfinite(samples).all():
        raise ValueError("PCA requires at least three valid enrollment features.")
    center = samples.mean(axis=0)
    centered = samples - center
    _, singular_values, directions = np.linalg.svd(centered, full_matrices=False)
    if singular_values[1] <= 1e-10:
        raise ValueError("Enrollment features do not span two PCA directions.")
    axes = directions[:2]
    # Pick a consistent orientation for each otherwise sign-ambiguous direction.
    anchors = np.abs(axes).argmax(axis=1)
    axes *= np.sign(axes[np.arange(2), anchors])[:, None]
    variance = singular_values[:2] ** 2 / np.sum(singular_values ** 2)
    positions = (centered @ axes.T).tolist()
    groups = []
    for index, ((person_id, side), paths, digest) in enumerate(profiles):
        groups.append({
            "person_id": person_id, "side": side, "digest": digest,
            "photos": [{"name": path.name, "xy": positions[index * PERSON_SAMPLE_COUNT + offset]}
                       for offset, path in enumerate(paths)],
        })
    return {"schema": 1, "version": verifier.version, "center": center.tolist(),
            "axes": axes.tolist(), "variance": variance.tolist(), "groups": groups}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("demo.json"))
    parser.add_argument("--enrollment", type=Path, default=Path("artifacts/mpd-demo-10.json"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    enrollment = json.loads(args.enrollment.read_text(encoding="utf-8-sig"))
    database = Path(config["database"])
    if not database.is_file() or database.resolve() != Path(enrollment["database"]).resolve():
        parser.error("The demo configuration and enrollment record must refer to the same existing database.")
    if config.get("device", "cpu") == "cpu":
        torch.set_num_threads(min(4, torch.get_num_threads()))
    verifier = PalmVerifier(
        Path(config["checkpoint"]) if config.get("checkpoint") else None,
        Path(config["calibration"]), Path(config.get("landmarker", "artifacts/hand_landmarker.task")),
        database, config.get("device", "cpu"),
        dinov2=Path(config["dinov2"]) if config.get("dinov2") else None,
        detector=Path(config["detector"]) if config.get("detector") else None,
    )
    try:
        data = prepare(verifier, enrollment)
    finally:
        verifier.close()
    output = database.with_suffix(".pca.json")
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(data, stream, ensure_ascii=False, indent=2)
    try:
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"{len(data['groups'])} hands, {sum(len(group['photos']) for group in data['groups'])} photos: {output}")


if __name__ == "__main__":
    main()
