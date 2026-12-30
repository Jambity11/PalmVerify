"""Store a fused template and optional enrollment samples per account and hand."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

import numpy as np


@dataclass(frozen=True)
class EnrollmentProjection:
    basis_id: str
    points: np.ndarray


class TemplateStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as database, database:
            database.execute(
                "CREATE TABLE IF NOT EXISTS templates ("
                "account TEXT NOT NULL, side TEXT NOT NULL, version TEXT NOT NULL, "
                "feature BLOB NOT NULL, PRIMARY KEY (account, side))"
            )
            columns = {row[1] for row in database.execute("PRAGMA table_info(templates)")}
            if "samples" not in columns:
                database.execute("ALTER TABLE templates ADD COLUMN samples BLOB")
            database.execute(
                "CREATE TABLE IF NOT EXISTS people ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, avatar BLOB)"
            )
            database.execute(
                "CREATE TABLE IF NOT EXISTS pca_samples ("
                "account TEXT NOT NULL, side TEXT NOT NULL, basis_id TEXT NOT NULL, "
                "points BLOB NOT NULL CHECK(length(points) = 48), PRIMARY KEY (account, side))"
            )

    def get(self, account: str, side: str, version: str | None = None) -> tuple[str, np.ndarray] | None:
        with closing(sqlite3.connect(self.path)) as database:
            if version is None:
                row = database.execute(
                    "SELECT version, feature FROM templates WHERE account = ? AND side = ?",
                    (account, side),
                ).fetchone()
            else:
                row = database.execute(
                    "SELECT version, feature FROM templates WHERE account = ? AND side = ? AND version = ?",
                    (account, side, version),
                ).fetchone()
        if row is None:
            return None
        return row[0], np.frombuffer(row[1], dtype="<f4")

    def save_person_hand(
        self, person_id: str, name: str | None, avatar: bytes | None,
        side: str, version: str, feature: np.ndarray, replace: bool = False,
        *, projection: EnrollmentProjection | None = None, samples: np.ndarray | None = None,
    ) -> bool:
        packed = None
        if samples is not None:
            samples = np.asarray(samples, dtype="<f4")
            if samples.shape != (3, feature.size) or not np.isfinite(samples).all():
                raise ValueError("Expected three finite enrollment vectors.")
            packed = samples.tobytes()
        projected = None
        if projection is not None:
            points = np.asarray(projection.points, dtype="<f8")
            if points.shape != (3, 2) or not np.isfinite(points).all():
                raise ValueError("Expected three finite PCA coordinates.")
            projected = points.tobytes()
        with closing(sqlite3.connect(self.path)) as database, database:
            if name is not None:
                database.execute(
                    "INSERT INTO people (id, name, avatar) VALUES (?, ?, ?)",
                    (person_id, name, avatar),
                )
            conflict = (
                "DO UPDATE SET version=excluded.version, feature=excluded.feature, samples=excluded.samples"
                if replace else
                "DO UPDATE SET version=excluded.version, feature=excluded.feature, samples=excluded.samples "
                "WHERE templates.version != excluded.version"
            )
            row = database.execute(
                "INSERT INTO templates (account, side, version, feature, samples) "
                "SELECT id, ?, ?, ?, ? FROM people WHERE id = ? "
                f"ON CONFLICT(account, side) {conflict}",
                (side, version, feature.astype("<f4").tobytes(), packed, person_id),
            )
            if row.rowcount != 1:
                return False
            database.execute("DELETE FROM pca_samples WHERE account = ? AND side = ?", (person_id, side))
            if projection is not None:
                database.execute(
                    "INSERT INTO pca_samples (account, side, basis_id, points) VALUES (?, ?, ?, ?)",
                    (person_id, side, projection.basis_id, projected),
                )
            return True

    def people(self, version: str, *, flag_fused: bool = False) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as database:
            rows = database.execute(
                "SELECT people.id, name, avatar IS NOT NULL, templates.side, templates.version, "
                "templates.samples IS NULL "
                "FROM people LEFT JOIN templates ON people.id = templates.account "
                "ORDER BY name, people.id, templates.side"
            ).fetchall()
        people = {}
        for person_id, name, has_avatar, side, saved_version, fused_only in rows:
            person = people.setdefault(person_id, {
                "id": person_id, "name": name, "has_avatar": bool(has_avatar),
                "sides": [], "outdated_sides": [],
            })
            if side is not None:
                person["sides" if saved_version == version else "outdated_sides"].append(side)
                if flag_fused and saved_version == version and fused_only:
                    person.setdefault("fused_sides", []).append(side)
        return list(people.values())

    def person_templates(self, version: str, *, with_samples: bool = False) -> list[tuple[str, str, bool, str, np.ndarray]]:
        with closing(sqlite3.connect(self.path)) as database:
            rows = database.execute(
                "SELECT people.id, name, avatar IS NOT NULL, side, feature, samples "
                "FROM templates JOIN people ON people.id = templates.account "
                "WHERE version = ? ORDER BY people.id, side",
                (version,),
            ).fetchall()
        return [
            (person_id, name, bool(has_avatar), side,
             np.frombuffer(samples, dtype="<f4").reshape(3, -1) if with_samples and samples is not None
             else np.frombuffer(feature, dtype="<f4"))
            for person_id, name, has_avatar, side, feature, samples in rows
        ]

    def gallery_templates(
        self, version: str, basis_id: str,
    ) -> list[tuple[str, str, str, np.ndarray, np.ndarray | None]]:
        with closing(sqlite3.connect(self.path)) as database:
            rows = database.execute(
                "SELECT people.id, name, templates.side, feature, points "
                "FROM templates JOIN people ON people.id = templates.account "
                "LEFT JOIN pca_samples ON pca_samples.account = templates.account "
                "AND pca_samples.side = templates.side AND pca_samples.basis_id = ? "
                "WHERE templates.version = ?",
                (basis_id, version),
            ).fetchall()
        return [
            (person_id, name, side, np.frombuffer(feature, dtype="<f4"),
             np.frombuffer(points, dtype="<f8").reshape(3, 2) if points is not None else None)
            for person_id, name, side, feature, points in rows
        ]

    def avatar(self, person_id: str) -> bytes | None:
        with closing(sqlite3.connect(self.path)) as database:
            row = database.execute("SELECT avatar FROM people WHERE id = ?", (person_id,)).fetchone()
        return row[0] if row else None

    def delete_person(self, person_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as database, database:
            database.execute("DELETE FROM pca_samples WHERE account = ?", (person_id,))
            database.execute("DELETE FROM templates WHERE account = ?", (person_id,))
            return database.execute("DELETE FROM people WHERE id = ?", (person_id,)).rowcount == 1

    def delete_hand(self, person_id: str, side: str) -> bool:
        with closing(sqlite3.connect(self.path)) as database, database:
            deleted = database.execute(
                "DELETE FROM templates WHERE account = ? AND side = ? "
                "AND EXISTS (SELECT 1 FROM people WHERE id = ?)",
                (person_id, side, person_id),
            ).rowcount == 1
            if deleted:
                database.execute("DELETE FROM pca_samples WHERE account = ? AND side = ?", (person_id, side))
            return deleted
