"""Правила подбора продуктов по ПДН и статусу клиента."""

from __future__ import annotations

import unittest

from credflow.domain import PdnBand
from credflow.products import BY_UID, CATALOG, by_uid, catalog_dicts, select


class CatalogTests(unittest.TestCase):
    """Каталог продуктов."""

    def test_six_products(self) -> None:
        self.assertEqual(len(CATALOG), 6)

    def test_uids_unique(self) -> None:
        uids = [product.uid for product in CATALOG]
        self.assertEqual(len(uids), len(set(uids)))

    def test_uid_format(self) -> None:
        for product in CATALOG:
            self.assertEqual(len(product.uid), 36)
            self.assertEqual(product.uid.count("-"), 4)

    def test_by_uid(self) -> None:
        product = by_uid(CATALOG[0].uid)
        self.assertIsNotNone(product)
        self.assertEqual(product.code, CATALOG[0].code)

    def test_by_uid_unknown(self) -> None:
        self.assertIsNone(by_uid("00000000-0000-0000-0000-000000000000"))

    def test_catalog_dicts(self) -> None:
        data = catalog_dicts()
        self.assertEqual(len(data), 6)
        self.assertEqual(set(data[0]), {"uid", "code", "title"})

    def test_by_uid_map_matches(self) -> None:
        self.assertEqual(len(BY_UID), 6)


class RuleTests(unittest.TestCase):
    """Шесть комбинаций ПДН и статуса клиента."""

    def titles(self, band: PdnBand, business: bool) -> list[str]:
        return [decision.title for decision in select(band, business)]

    def test_high_private(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.HIGH, False),
            [
                "Загрузить справку о доходах",
                "Оформить самозанятость",
                "Оформить банкротство",
            ],
        )

    def test_high_business(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.HIGH, True),
            ["Займ для Самозанятых и Индивидуальных предпринимателей"],
        )

    def test_medium_private(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.MEDIUM, False),
            ["Займ под 0.8% в день со снижением суммы"],
        )

    def test_medium_business(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.MEDIUM, True),
            ["Займ для Самозанятых и Индивидуальных предпринимателей"],
        )

    def test_low_private(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.LOW, False), ["Займ под 0.8% в день"]
        )

    def test_low_business(self) -> None:
        self.assertEqual(
            self.titles(PdnBand.LOW, True),
            ["Займ для Самозанятых и Индивидуальных предпринимателей"],
        )

    def test_every_decision_has_uid_from_catalog(self) -> None:
        for band in PdnBand:
            for business in (False, True):
                for decision in select(band, business):
                    self.assertIn(decision.uid, BY_UID)
                    self.assertEqual(BY_UID[decision.uid].title, decision.title)

    def test_reason_mentions_band(self) -> None:
        for band in PdnBand:
            for business in (False, True):
                for decision in select(band, business):
                    self.assertTrue(decision.reason)
                    self.assertIn("ПДН", decision.reason)

    def test_high_private_has_three(self) -> None:
        self.assertEqual(len(select(PdnBand.HIGH, False)), 3)


if __name__ == "__main__":
    unittest.main()
