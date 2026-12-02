"""Хранение проверок в SQLite.

Полная карточка проверки лежит в колонке payload как JSON, а поля, по
которым нужен поиск и статистика, вынесены в отдельные колонки. Схема
версионируется через PRAGMA user_version: при старте применяются недостающие
миграции, при слишком новой версии базы приложение не запускается.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .domain import Check

SCHEMA_VERSION = 1

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS checks (
    uid             TEXT PRIMARY KEY,
    created_at      TEXT NOT NULL,
    full_name       TEXT NOT NULL,
    inn             TEXT NOT NULL,
    birth_date      TEXT NOT NULL,
    salary          TEXT NOT NULL,
    amount          TEXT NOT NULL,
    term_months     INTEGER NOT NULL,
    is_ip           INTEGER NOT NULL,
    is_sz           INTEGER NOT NULL,
    credit_history  TEXT NOT NULL,
    pdn_percent     TEXT NOT NULL,
    pdn_band        TEXT NOT NULL,
    decision_uids   TEXT NOT NULL,
    payload         TEXT NOT NULL,
    selected_uid    TEXT
);
CREATE INDEX IF NOT EXISTS idx_checks_created ON checks(created_at);
CREATE INDEX IF NOT EXISTS idx_checks_band ON checks(pdn_band);
"""


class ApplicationStore:
    """Хранилище проверок."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(path or "data/credflow.db")
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(self.path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        try:
            self._migrate()
        except Exception:
            self._connection.close()
            raise

    def _migrate(self) -> None:
        """Применяет миграции схемы."""
        with self._connection:
            version = self._connection.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    "Версия схемы %d новее поддерживаемой %d"
                    % (version, SCHEMA_VERSION)
                )
            # Номер версии сам по себе ничего не гарантирует: файл мог
            # достаться от другой версии приложения. Поэтому проверяем,
            # что нужная таблица действительно есть.
            if version < 1 or not self._has_table("checks"):
                self._connection.executescript(SCHEMA_V1)
                self._connection.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)

    def _has_table(self, name: str) -> bool:
        """Проверяет наличие таблицы в файле базы."""
        row = self._connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
            (name,),
        ).fetchone()
        return row is not None

    def close(self) -> None:
        """Закрывает соединение."""
        self._connection.close()

    def __enter__(self) -> "ApplicationStore":
        """Контекстный менеджер."""
        return self

    def __exit__(self, *args: object) -> None:
        """Закрывает соединение при выходе из блока."""
        self.close()

    def save(self, check: Check) -> None:
        """Сохраняет проверку."""
        data = check.to_dict()
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO checks (
                    uid, created_at, full_name, inn, birth_date, salary, amount,
                    term_months, is_ip, is_sz, credit_history, pdn_percent,
                    pdn_band, decision_uids, payload, selected_uid
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["uid"],
                    data["created_at"],
                    check.client.full_name,
                    check.client.inn,
                    check.client.birth_date.isoformat(),
                    str(check.loan.salary),
                    str(check.loan.amount),
                    check.loan.term_months,
                    int(check.fns.is_ip),
                    int(check.fns.is_sz),
                    check.fns.credit_history.value,
                    str(check.pdn.percent),
                    check.pdn.band.value,
                    json.dumps([d.uid for d in check.decisions]),
                    json.dumps(data, ensure_ascii=False),
                    check.selected_uid,
                ),
            )

    def get(self, uid: str) -> dict[str, Any] | None:
        """Возвращает карточку проверки или None."""
        row = self._connection.execute(
            "SELECT payload, selected_uid FROM checks WHERE uid = ?", (uid,)
        ).fetchone()
        if row is None:
            return None
        data = json.loads(row["payload"])
        data["selected_uid"] = row["selected_uid"]
        return data

    def set_selected(self, uid: str, decision_uid: str) -> dict[str, Any] | None:
        """Отмечает выбранное решение и возвращает обновлённую карточку."""
        data = self.get(uid)
        if data is None:
            return None
        with self._connection:
            self._connection.execute(
                "UPDATE checks SET selected_uid = ? WHERE uid = ?",
                (decision_uid, uid),
            )
        data["selected_uid"] = decision_uid
        return data

    def count(self, band: str | None = None) -> int:
        """Число проверок, при необходимости только по диапазону ПДН."""
        if band is None:
            row = self._connection.execute("SELECT COUNT(*) FROM checks").fetchone()
        else:
            row = self._connection.execute(
                "SELECT COUNT(*) FROM checks WHERE pdn_band = ?", (band,)
            ).fetchone()
        return int(row[0])

    def list(self, limit: int = 20, offset: int = 0) -> list[dict[str, Any]]:
        """Список последних проверок без полного payload."""
        rows = self._connection.execute(
            """
            SELECT uid, created_at, full_name, amount, pdn_percent, pdn_band,
                   decision_uids, selected_uid
            FROM checks
            ORDER BY created_at DESC, rowid DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()
        return [
            {
                "uid": row["uid"],
                "created_at": row["created_at"],
                "full_name": row["full_name"],
                "amount": row["amount"],
                "pdn_percent": row["pdn_percent"],
                "pdn_band": row["pdn_band"],
                "decision_uids": json.loads(row["decision_uids"]),
                "selected_uid": row["selected_uid"],
            }
            for row in rows
        ]

    def stats(self) -> dict[str, Any]:
        """Сводка по проверкам: всего, по диапазонам, по решениям."""
        total = self.count()
        by_band = {
            band: self.count(band)
            for band in ("low", "medium", "high")
        }
        by_decision: dict[str, int] = {}
        rows = self._connection.execute("SELECT decision_uids FROM checks")
        for row in rows:
            for uid in json.loads(row["decision_uids"]):
                by_decision[uid] = by_decision.get(uid, 0) + 1
        return {
            "total": total,
            "by_band": by_band,
            "by_decision": by_decision,
        }
