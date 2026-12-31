"""Share the image-to-template pipeline between enrollment and verification."""

from hashlib import sha256
from io import BytesIO
from base64 import b64encode
import json
import math
from pathlib import Path
from threading import RLock
from time import perf_counter
from uuid import uuid4

import numpy as np
from PIL import Image, ImageDraw

from palmverify.matching import sample_similarities
from palmverify.storage import EnrollmentProjection, TemplateStore
from palmverify.vision.deep_matcher import cosine_similarity
from palmverify.vision.dfg_detector import DFG_CROP_VERSION
from palmverify.vision.encoders import load_encoder
from palmverify.vision.roi import CROP_VERSION, PalmCropper, decode_image, default_cropper_model

PERSON_SAMPLE_COUNT = 3
DEMO_IDENTIFY_THRESHOLD = 0.43


class TemplateExists(ValueError):
    pass


class SampleRejected(ValueError):
    def __init__(self, index: int, message: str):
        super().__init__(message)
        self.index = index


class PalmVerifier:
    def __init__(
        self, checkpoint: Path | None, calibration: Path, landmarker: Path, database: Path,
        device: str, dinov2: Path | None = None, identify_threshold: float | None = None,
        detector: Path | None = None,
    ):
        settings = json.loads(calibration.read_text(encoding="utf-8"))
        self.encoder = load_encoder(checkpoint, dinov2, device)
        if detector is not None:
            cropper_model = detector
        elif settings.get("crop_version") == CROP_VERSION:
            cropper_model = landmarker
        else:
            cropper_model = default_cropper_model(landmarker.parent, landmarker)
        self.cropper = PalmCropper(cropper_model, device=device)
        if not all((
            settings.get("crop_version") == self.cropper.crop_version,
            settings.get("encoder", "mobilefacenet") == self.encoder.name,
            settings.get("checkpoint_sha256") == self.encoder.fingerprint,
            settings.get("landmarker_sha256") == self.cropper.model_sha256,
        )):
            self.cropper.close()
            raise ValueError("Run evaluate_capture with the same checkpoint and palm cropper model.")
        self.threshold = float(settings["threshold"])
        if not math.isfinite(self.threshold):
            self.cropper.close()
            raise ValueError("The capture report must contain a finite threshold.")
        # A three-photo consistency check and a gallery search have different
        # operating points. Keep the original pair threshold for offline use.
        self.enrollment_threshold = self.threshold
        enrollment_report = calibration.with_suffix(".enrollment.json")
        if enrollment_report.is_file():
            enrollment = json.loads(enrollment_report.read_text(encoding="utf-8"))
            keys = ("checkpoint_sha256", "landmarker_sha256", "crop_version", "manifest_sha256")
            if any(enrollment[key] != settings[key] for key in keys):
                self.cropper.close()
                raise ValueError("Enrollment report does not match the capture calibration.")
            self.enrollment_threshold = float(enrollment["validation"]["triplet_gate"]["threshold"])
            if not -1 <= self.enrollment_threshold <= 1:
                self.cropper.close()
                raise ValueError("Invalid enrollment threshold.")
        # An explicit threshold retains the original cosine policy.
        self.matching = "mean_template"
        matching = calibration.with_suffix(".matching.json")
        if identify_threshold is None and matching.is_file():
            policy = json.loads(matching.read_text(encoding="utf-8"))
            fields = ("checkpoint_sha256", "landmarker_sha256", "crop_version", "manifest_sha256")
            if (any(policy.get(k) != settings.get(k) for k in fields)
                    or policy.get("method") != "max_sample_v1"
                    or not -1 <= float(policy["threshold"]) <= 1):
                self.cropper.close()
                raise ValueError("Invalid identification policy or mismatched calibration.")
            self.matching = policy["method"]
            identify_threshold = float(policy["threshold"])
        if identify_threshold is None:
            legacy_demo = self.encoder.name == "mobilefacenet" and self.cropper.crop_version == DFG_CROP_VERSION
            default = DEMO_IDENTIFY_THRESHOLD if legacy_demo else self.threshold
            identify_threshold = float(settings.get("identify_threshold", default))
        self.identify_threshold = identify_threshold
        if not -1 <= self.identify_threshold <= 1:
            self.cropper.close()
            raise ValueError("The identification threshold must be between -1 and 1.")
        self.version = ":".join(
            settings[key] for key in ("crop_version", "checkpoint_sha256", "landmarker_sha256")
        )
        self.store = TemplateStore(database)
        # The detector and encoder are independent. Serialize calls to each model
        # while allowing the next crop to overlap the previous embedding.
        self.crop_lock = RLock()
        self.encoder_lock = RLock()

    def close(self) -> None:
        self.cropper.close()

    def inspect(self, image: bytes) -> tuple[np.ndarray, dict]:
        """Return the feature and previews from the very same backend crop."""
        start = perf_counter()
        original = decode_image(image)
        with self.crop_lock:
            roi, points, corners = self.cropper.crop_details(original)
            cropped = perf_counter()
        with self.encoder_lock:
            feature = self.encoder.embed(self.encoder.from_image(roi).unsqueeze(0))[0]
            if not np.isfinite(feature).all() or np.linalg.norm(feature) < 1e-8:
                raise CaptureError("Invalid palm features. Try again.")
            embedded = perf_counter()
        preview = original.copy()
        preview.thumbnail((768, 768), Image.Resampling.BILINEAR)
        scale = np.array(preview.size) / np.array(original.size)
        draw = ImageDraw.Draw(preview)
        outline = [tuple(p) for p in corners * scale]
        draw.line(outline + [outline[0]], fill="#64efb8", width=3)
        for x, y in points * scale:
            draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#81b6ff")

        def data_url(picture: Image.Image) -> str:
            output = BytesIO()
            picture.save(output, "JPEG", quality=85)
            return "data:image/jpeg;base64," + b64encode(output.getvalue()).decode("ascii")

        return feature, {
            "original": data_url(preview), "roi": data_url(roi), "roi_size": list(roi.size),
            "landmarks": points.tolist(), "corners": corners.tolist(), "image_size": list(original.size),
            "crop_ms": round((cropped - start) * 1000, 1),
            "embedding_ms": round((embedded - cropped) * 1000, 1),
        }

    def check_sample(self, feature: np.ndarray, previous: list[np.ndarray]) -> None:
        if any(float(cosine_similarity(sample, feature)) < self.enrollment_threshold for sample in previous):
            raise SampleRejected(len(previous), "Samples differ. Use the same hand and retake.")

    def save_person_features(
        self, person_id: str | None, name: str, avatar: bytes | None,
        side: str, features: list[np.ndarray], replace: bool = False,
        *, projection: EnrollmentProjection | None = None,
    ) -> str:
        if len(features) != PERSON_SAMPLE_COUNT:
            raise ValueError("Exactly three enrollment samples are required.")
        for index, feature in enumerate(features):
            self.check_sample(feature, features[:index])
        template = np.mean(features, axis=0)
        template /= max(float(np.linalg.norm(template)), 1e-8)
        account = person_id or uuid4().hex
        if not self.store.save_person_hand(
            account, None if person_id else name, avatar, side, self.version, template, replace,
            projection=projection, samples=np.stack(features) if self.matching == "max_sample_v1" else None,
        ):
            raise TemplateExists("Hand already enrolled or profile unavailable. Select the other hand.")
        return account

    def people(self) -> list[dict]:
        return self.store.people(self.version, flag_fused=self.matching == "max_sample_v1")

    def identify(self, image: bytes) -> dict:
        start = perf_counter()
        query, debug = self.inspect(image)
        result = self.identify_feature(query)
        return {**result, "debug": debug, "server_ms": round((perf_counter() - start) * 1000, 1)}

    def identify_feature(self, query: np.ndarray) -> dict:
        multi = self.matching == "max_sample_v1"
        candidates = self.store.person_templates(self.version, with_samples=multi)
        result = {"threshold": self.identify_threshold, "matching": self.matching, "top_k": []}
        if not candidates:
            return {"status": "empty", **result}
        # Historical fused-only templates remain usable under the same, stricter cutoff.
        vectors = [np.atleast_2d(c[4]) for c in candidates]
        lengths = [len(v) for v in vectors]
        starts = np.cumsum([0] + lengths[:-1])
        similarities = sample_similarities(query[None, :], np.concatenate(vectors))[0]
        # Each slice belongs to one hand. Legacy templates have one vector, new ones have three.
        scores = np.maximum.reduceat(similarities, starts)
        if not np.isfinite(scores).all():
            raise CaptureError("Invalid score. Check the templates.")
        ranked = []
        seen = set()
        for index in np.argsort(scores)[::-1]:
            person_id, name, has_avatar, side, _ = candidates[index]
            if person_id in seen:
                continue
            seen.add(person_id)
            candidate = {"id": person_id, "name": name, "has_avatar": has_avatar,
                         "side": side, "score": float(scores[index]), "sample_count": lengths[index]}
            if lengths[index] == PERSON_SAMPLE_COUNT:
                # Keep enrollment order, shared with the three points on the PCA chart.
                start = starts[index]
                shots = similarities[start:start + PERSON_SAMPLE_COUNT]
                candidate.update(sample_scores=shots.tolist(), best_sample=int(np.argmax(shots)) + 1)
            ranked.append(candidate)
            if len(ranked) == 3:
                break
        result.update(top_k=ranked, score=ranked[0]["score"])
        if ranked[0]["score"] < self.identify_threshold:
            return {"status": "unknown", **result}
        return {"status": "matched", **result, **ranked[0]}
