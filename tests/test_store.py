"""Хранилище проверок в SQLite."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from datetime import datetime

from credflow.service import build_check
from credflow.store import SCHEMA_VERSION, ApplicationStore

from . import payload

NOW = datetime(2026, 10, 28, 12, 0, 0)


class StoreTests(unittest.TestCase):
    """Сохранение, чтение, список и статистика."""

    def setUp(self) -> None:
        self.store = ApplicationStore(":memory:")
        self.addCleanup(self.store.close)

    def make(self, **kwargs: object) -> str:
        """Сохраняет проверку и возвращает её uid."""
        check = build_check(payload(**kwargs), now=NOW)  # type: ignore[arg-type]
        self.store.save(check)
        return check.uid

    def test_save_and_get(self) -> None:
        uid = self.make()
        data = self.store.get(uid)
        self.assertIsNotNone(data)
        self.assertEqual(data["uid"], uid)

    def test_get_unknown(self) -> None:
        self.assertIsNone(self.store.get("1" * 32))

    def test_count(self) -> None:
        self.assertEqual(self.store.count(), 0)
        self.make()
        self.make()
        self.assertEqual(self.store.count(), 2)

    def test_count_by_band(self) -> None:
        self.make()
        self.make(salary="40000")
        self.make(salary="25000", term=6)
        self.assertEqual(self.store.count("low"), 1)
        self.assertEqual(self.store.count("medium"), 1)
        self.assertEqual(self.store.count("high"), 1)

    def test_list_returns_items(self) -> None:
        first = self.make()
        second = self.make()
        items = self.store.list()
        self.assertEqual(len(items), 2)
        self.assertIn(first, [item["uid"] for item in items])
        self.assertIn(second, [item["uid"] for item in items])

    def test_list_limit_and_offset(self) -> None:
        for _ in range(3):
            self.make()
        self.assertEqual(len(self.store.list(limit=2)), 2)
        self.assertEqual(len(self.store.list(limit=2, offset=2)), 1)

    def test_set_selected(self) -> None:
        uid = self.make()
        data = self.store.get(uid)
        decision_uid = data["decisions"][0]["uid"]
        updated = self.store.set_selected(uid, decision_uid)
        self.assertEqual(updated["selected_uid"], decision_uid)
        self.assertEqual(self.store.get(uid)["selected_uid"], decision_uid)

    def test_set_selected_unknown(self) -> None:
        self.assertIsNone(self.store.set_selected("2" * 32, "3" * 32))

    def test_stats(self) -> None:
        self.make()
        self.make(salary="25000", term=6)
        data = self.store.stats()
        self.assertEqual(data["total"], 2)
        self.assertEqual(sum(data["by_band"].values()), 2)
        self.assertTrue(data["by_decision"])

    def test_schema_version_stored(self) -> None:
        row = self.store._connection.execute("PRAGMA user_version").fetchone()
        self.assertEqual(row[0], SCHEMA_VERSION)


class MigrationGuardTests(unittest.TestCase):
    """База новее приложения не должна открываться."""

    def test_newer_schema_refused(self) -> None:
        handle, path = tempfile.mkstemp(suffix=".db")
        os.close(handle)
        self.addCleanup(self._remove, path)
        connection = sqlite3.connect(path)
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
        with self.assertRaises(RuntimeError):
            ApplicationStore(path)

    @staticmethod
    def _remove(path: str) -> None:
        """Удаляет временный файл, не падая, если он ещё занят."""
        try:
            os.remove(path)
        except OSError:
            pass


if __name__ == "__main__":
    unittest.main()
