"""Сценарий проверки: сборка, сохранение, выбор решения."""

from __future__ import annotations

import unittest
from datetime import date, datetime
from decimal import Decimal

from credflow.products import DOCS, LOAN_BASE, LOAN_REDUCED, LOAN_SZ_IP
from credflow.service import (
    CheckNotFound,
    DecisionNotFound,
    build_check,
    create_check,
    get_check,
    select_decision,
    statistics,
)
from credflow.store import ApplicationStore

from . import payload

NOW = datetime(2026, 10, 28, 12, 0, 0)


class BuildTests(unittest.TestCase):
    """Сборка проверки без хранилища."""

    def test_uid_format(self) -> None:
        check = build_check(payload(), now=NOW)
        self.assertEqual(len(check.uid), 32)
        self.assertTrue(all(ch in "0123456789abcdef" for ch in check.uid))

    def test_uids_differ(self) -> None:
        first = build_check(payload(), now=NOW)
        second = build_check(payload(), now=NOW)
        self.assertNotEqual(first.uid, second.uid)

    def test_low_pdn_private(self) -> None:
        check = build_check(payload(), now=NOW)
        self.assertEqual([d.uid for d in check.decisions], [LOAN_BASE.uid])

    def test_medium_pdn_private(self) -> None:
        check = build_check(payload(salary="40000"), now=NOW)
        self.assertEqual([d.uid for d in check.decisions], [LOAN_REDUCED.uid])

    def test_high_pdn_private(self) -> None:
        check = build_check(payload(salary="25000", term=6), now=NOW)
        self.assertEqual(len(check.decisions), 3)
        self.assertEqual(check.decisions[0].uid, DOCS.uid)

    def test_high_pdn_business(self) -> None:
        check = build_check(payload(salary="25000", term=6, is_sz=True), now=NOW)
        self.assertEqual([d.uid for d in check.decisions], [LOAN_SZ_IP.uid])

    def test_payments_raise_pdn(self) -> None:
        check = build_check(payload(salary="85000", payments="20000"), now=NOW)
        self.assertEqual(check.pdn.percent, Decimal("52.94"))
        self.assertEqual(check.pdn.band.value, "medium")

    def test_created_at_used(self) -> None:
        check = build_check(payload(), now=NOW)
        self.assertEqual(check.created_at, NOW)

    def test_client_and_loan_filled(self) -> None:
        check = build_check(payload(), now=NOW)
        self.assertEqual(check.client.inn, "7707083893")
        self.assertEqual(check.loan.term_months, 12)
        self.assertEqual(check.client.birth_date, date(1990, 5, 17))


class StoreFlowTests(unittest.TestCase):
    """Сохранение и выбор решения."""

    def setUp(self) -> None:
        self.store = ApplicationStore(":memory:")
        self.addCleanup(self.store.close)

    def test_create_and_get(self) -> None:
        check = create_check(self.store, payload(), now=NOW)
        data = get_check(self.store, check.uid)
        self.assertEqual(data["uid"], check.uid)
        self.assertEqual(data["client"]["full_name"], "Иванов Иван Иванович")
        self.assertEqual(len(data["decisions"]), 1)

    def test_get_unknown(self) -> None:
        with self.assertRaises(CheckNotFound):
            get_check(self.store, "0" * 32)

    def test_select_decision(self) -> None:
        check = create_check(self.store, payload(), now=NOW)
        data = select_decision(self.store, check.uid, LOAN_BASE.uid)
        self.assertEqual(data["selected_uid"], LOAN_BASE.uid)

    def test_select_foreign_decision(self) -> None:
        check = create_check(self.store, payload(), now=NOW)
        with self.assertRaises(DecisionNotFound):
            select_decision(self.store, check.uid, DOCS.uid)

    def test_select_unknown_check(self) -> None:
        with self.assertRaises(CheckNotFound):
            select_decision(self.store, "0" * 32, LOAN_BASE.uid)

    def test_statistics_names_products(self) -> None:
        create_check(self.store, payload(), now=NOW)
        data = statistics(self.store)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["by_decision"][LOAN_BASE.uid]["count"], 1)
        self.assertEqual(data["by_decision"][LOAN_BASE.uid]["title"], LOAN_BASE.title)


if __name__ == "__main__":
    unittest.main()
