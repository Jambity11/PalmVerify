"""Read and use the fixed PCA basis prepared from demo enrollment photos."""

from dataclasses import dataclass
from hashlib import sha256
import json
import logging
from pathlib import Path

import numpy as np

from palmverify.storage import EnrollmentProjection, TemplateStore


def feature_digest(feature: np.ndarray) -> str:
    return sha256(feature.astype("<f4", copy=False).tobytes()).hexdigest()


@dataclass(frozen=True)
class PalmProjection:
    version: str
    center: np.ndarray
    axes: np.ndarray
    variance: list[float]
    groups: list[dict]

    @classmethod
    def load(cls, database: Path, version: str) -> "PalmProjection | None":
        path = database.with_suffix(".pca.json")
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["schema"] != 1 or data["version"] != version:
                raise ValueError("PCA file does not match the current model version.")
            center = np.asarray(data["center"], dtype=np.float64)
            axes = np.asarray(data["axes"], dtype=np.float64)
            variance = np.asarray(data["variance"], dtype=np.float64)
            if (
                center.ndim != 1 or not center.size or axes.shape != (2, center.size)
                or variance.shape != (2,) or not all(np.isfinite(a).all() for a in (center, axes, variance))
            ):
                raise ValueError("Invalid PCA basis.")
            for group in data["groups"]:
                points = np.asarray([photo["xy"] for photo in group["photos"]], dtype=np.float64)
                if points.shape != (3, 2) or not np.isfinite(points).all():
                    raise ValueError("Invalid enrollment coordinates.")
                if not all(isinstance(group[key], str) for key in ("person_id", "side", "digest")):
                    raise ValueError("Invalid enrollment reference.")
            return cls(version, center, axes, variance.tolist(), data["groups"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            logging.getLogger(__name__).warning("Palm PCA unavailable for %s: %s", path.name, error)
            return None

    def project(self, feature: np.ndarray) -> list[float] | None:
        if feature.shape != self.center.shape or not np.isfinite(feature).all():
            return None
        point = (feature - self.center) @ self.axes.T
        return point.tolist() if np.isfinite(point).all() else None

    @property
    def basis_id(self) -> str:
        digest = sha256(self.version.encode("utf-8"))
        digest.update(self.center.astype("<f8", copy=False).tobytes())
        digest.update(self.axes.astype("<f8", copy=False).tobytes())
        return digest.hexdigest()

    def project_enrollment(self, features: list[np.ndarray]) -> EnrollmentProjection | None:
        points = [self.project(feature) for feature in features]
        if any(point is None for point in points):
            return None
        return EnrollmentProjection(self.basis_id, np.asarray(points, dtype=np.float64))

    @property
    def plot_radius(self) -> float:
        # All unit-length palm features fit within these centered axes.
        extents = np.linalg.norm(self.axes, axis=1) + np.abs(self.axes @ self.center)
        return float(extents.max()) + .06

    def gallery(self, store: TemplateStore) -> list[dict]:
        enrollment = {(group["person_id"], group["side"]): group for group in self.groups}
        reference_colors: dict[str, int] = {}
        for group in self.groups:
            reference_colors.setdefault(group["person_id"], len(reference_colors))

        groups = []
        for person_id, label, side, feature, saved in store.gallery_templates(self.version, self.basis_id):
            point = self.project(feature)
            if point is None:
                continue
            source = enrollment.get((person_id, side))
            if saved is not None:
                photos = [{"name": f"Photo {index}", "xy": xy} for index, xy in enumerate(saved.tolist(), 1)]
            else:
                photos = source["photos"] if source and feature_digest(feature) == source["digest"] else []
            color = reference_colors.get(person_id)
            if color is None:
                color = len(reference_colors) + int(sha256(person_id.encode()).hexdigest()[:8], 16)
            groups.append({
                "person_id": person_id, "side": side, "name": label,
                "photos": photos, "template": point, "color_index": color,
                "reference": person_id in reference_colors,
            })
        return sorted(groups, key=lambda group: (
            reference_colors.get(group["person_id"], len(reference_colors)),
            group["name"], group["person_id"], group["side"],
        ))
