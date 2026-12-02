"""Заглушка ФНС и заготовка рабочего клиента."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from credflow.domain import Client, CreditHistory, FnsProfile
from credflow.fns import (
    FnsUnavailable,
    MockFnsClient,
    MockFnsInput,
    RealFnsClient,
    build_client,
)

CLIENT = Client(
    full_name="Иванов Иван Иванович", inn="7707083893", birth_date=date(1990, 5, 17)
)


def mock_input(**kwargs: object) -> MockFnsInput:
    """Заглушка входа с значениями по умолчанию."""
    data = {
        "is_ip": False,
        "is_sz": False,
        "credit_history": CreditHistory.GOOD,
        "monthly_payments": Decimal("0"),
    }
    data.update(kwargs)
    return MockFnsInput(**data)  # type: ignore[arg-type]


class MockClientTests(unittest.TestCase):
    """Поведение заглушки."""

    def test_defaults_are_private_person(self) -> None:
        profile = MockFnsClient().get_profile(CLIENT, mock_input())
        self.assertFalse(profile.is_ip)
        self.assertFalse(profile.is_sz)
        self.assertFalse(profile.is_business)
        self.assertEqual(profile.status_title, "Физическое лицо")

    def test_ip_flag(self) -> None:
        profile = MockFnsClient().get_profile(CLIENT, mock_input(is_ip=True))
        self.assertTrue(profile.is_ip)
        self.assertTrue(profile.is_business)
        self.assertEqual(profile.status_title, "Индивидуальный предприниматель")

    def test_sz_flag(self) -> None:
        profile = MockFnsClient().get_profile(CLIENT, mock_input(is_sz=True))
        self.assertTrue(profile.is_sz)
        self.assertEqual(profile.status_title, "Самозанятый")

    def test_both_flags(self) -> None:
        profile = MockFnsClient().get_profile(
            CLIENT, mock_input(is_ip=True, is_sz=True)
        )
        self.assertEqual(profile.status_title, "ИП и самозанятый")

    def test_no_loans_without_payments(self) -> None:
        profile = MockFnsClient().get_profile(CLIENT, mock_input())
        self.assertEqual(profile.active_loans, 0)

    def test_loans_counted_with_payments(self) -> None:
        profile = MockFnsClient().get_profile(
            CLIENT, mock_input(monthly_payments=Decimal("12000"))
        )
        self.assertGreaterEqual(profile.active_loans, 1)
        self.assertLessEqual(profile.active_loans, 3)

    def test_history_passed_through(self) -> None:
        profile = MockFnsClient().get_profile(
            CLIENT, mock_input(credit_history=CreditHistory.BAD)
        )
        self.assertIs(profile.credit_history, CreditHistory.BAD)

    def test_source_is_mock(self) -> None:
        profile = MockFnsClient().get_profile(CLIENT, mock_input())
        self.assertEqual(profile.source, "mock")

    def test_payments_passed_through(self) -> None:
        profile = MockFnsClient().get_profile(
            CLIENT, mock_input(monthly_payments=Decimal("15000"))
        )
        self.assertEqual(profile.monthly_payments, Decimal("15000"))

    def test_failure_mode(self) -> None:
        with self.assertRaises(FnsUnavailable):
            MockFnsClient(fail=True).get_profile(CLIENT, mock_input())

    def test_empty_inn(self) -> None:
        broken = Client(full_name="Иванов Иван", inn="", birth_date=date(1990, 5, 17))
        with self.assertRaises(FnsUnavailable):
            MockFnsClient().get_profile(broken, mock_input())


class RealClientTests(unittest.TestCase):
    """Рабочий клиент пока не настроен."""

    def test_real_client_refuses(self) -> None:
        with self.assertRaises(FnsUnavailable):
            RealFnsClient().get_profile(CLIENT, mock_input())

    def test_build_client_mock(self) -> None:
        self.assertIsInstance(build_client(True), MockFnsClient)

    def test_build_client_real(self) -> None:
        self.assertIsInstance(build_client(False), RealFnsClient)


class ProfileModelTests(unittest.TestCase):
    """Модель ответа ФНС."""

    def test_to_dict_has_titles(self) -> None:
        profile = FnsProfile(
            is_ip=True,
            is_sz=False,
            credit_history=CreditHistory.NEUTRAL,
            monthly_payments=Decimal("5000"),
            active_loans=2,
        )
        data = profile.to_dict()
        self.assertEqual(data["status_title"], "Индивидуальный предприниматель")
        self.assertEqual(data["credit_history_title"], "Нейтральная")
        self.assertTrue(data["is_business"])


if __name__ == "__main__":
    unittest.main()
