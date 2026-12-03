"""Persist one versioned palm template per account and hand in SQLite."""

from contextlib import closing
from pathlib import Path
import sqlite3

import numpy as np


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
            database.execute(
                "CREATE TABLE IF NOT EXISTS people ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, avatar BLOB)"
            )

    def get(self, account: str, side: str) -> tuple[str, np.ndarray] | None:
        with closing(sqlite3.connect(self.path)) as database:
            row = database.execute(
                "SELECT version, feature FROM templates WHERE account = ? AND side = ?",
                (account, side),
            ).fetchone()
        if row is None:
            return None
        return row[0], np.frombuffer(row[1], dtype="<f4")

    def save_person_hand(
        self, person_id: str, name: str | None, avatar: bytes | None,
        side: str, version: str, feature: np.ndarray, replace: bool = False,
    ) -> bool:
        with closing(sqlite3.connect(self.path)) as database, database:
            if name is not None:
                database.execute(
                    "INSERT INTO people (id, name, avatar) VALUES (?, ?, ?)",
                    (person_id, name, avatar),
                )
            conflict = (
                "DO UPDATE SET version=excluded.version, feature=excluded.feature"
                if replace else "DO NOTHING"
            )
            row = database.execute(
                "INSERT INTO templates (account, side, version, feature) "
                "SELECT id, ?, ?, ? FROM people WHERE id = ? "
                f"ON CONFLICT(account, side) {conflict}",
                (side, version, feature.astype("<f4").tobytes(), person_id),
            )
            return row.rowcount == 1

    def people(self, version: str) -> list[dict]:
        with closing(sqlite3.connect(self.path)) as database:
            rows = database.execute(
                "SELECT people.id, name, avatar IS NOT NULL, templates.side "
                "FROM people LEFT JOIN templates ON people.id = templates.account "
                "AND templates.version = ? ORDER BY name, people.id, templates.side",
                (version,),
            ).fetchall()
        people = {}
        for person_id, name, has_avatar, side in rows:
            person = people.setdefault(person_id, {
                "id": person_id, "name": name, "has_avatar": bool(has_avatar), "sides": [],
            })
            if side is not None:
                person["sides"].append(side)
        return list(people.values())

    def person_templates(self, version: str) -> list[tuple[str, str, bool, str, np.ndarray]]:
        with closing(sqlite3.connect(self.path)) as database:
            rows = database.execute(
                "SELECT people.id, name, avatar IS NOT NULL, side, feature "
                "FROM templates JOIN people ON people.id = templates.account "
                "WHERE version = ? ORDER BY people.id, side",
                (version,),
            ).fetchall()
        return [
            (person_id, name, bool(has_avatar), side, np.frombuffer(feature, dtype="<f4"))
            for person_id, name, has_avatar, side, feature in rows
        ]

    def avatar(self, person_id: str) -> bytes | None:
        with closing(sqlite3.connect(self.path)) as database:
            row = database.execute("SELECT avatar FROM people WHERE id = ?", (person_id,)).fetchone()
        return row[0] if row else None

    def delete_person(self, person_id: str) -> bool:
        with closing(sqlite3.connect(self.path)) as database, database:
            database.execute("DELETE FROM templates WHERE account = ?", (person_id,))
            return database.execute("DELETE FROM people WHERE id = ?", (person_id,)).rowcount == 1

    def delete_hand(self, person_id: str, side: str) -> bool:
        with closing(sqlite3.connect(self.path)) as database, database:
            return database.execute(
                "DELETE FROM templates WHERE account = ? AND side = ? "
                "AND EXISTS (SELECT 1 FROM people WHERE id = ?)",
                (person_id, side, person_id),
            ).rowcount == 1
