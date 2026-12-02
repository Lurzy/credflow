"""Расчёт ПДН и границы диапазонов."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from credflow.domain import Client, CreditHistory, FnsProfile, LoanRequest, PdnBand
from credflow.pdn import calculate, classify, money

CLIENT = Client(
    full_name="Иванов Иван Иванович",
    inn="7707083893",
    birth_date=date(1990, 5, 17),
)


def profile(payments: str = "0") -> FnsProfile:
    """Ответ ФНС с заданными платежами."""
    return FnsProfile(
        is_ip=False,
        is_sz=False,
        credit_history=CreditHistory.GOOD,
        monthly_payments=Decimal(payments),
        active_loans=1 if Decimal(payments) > 0 else 0,
    )


class ClassifyTests(unittest.TestCase):
    """Границы диапазонов."""

    def test_zero_is_low(self) -> None:
        self.assertIs(classify(Decimal("0")), PdnBand.LOW)

    def test_49_99_is_low(self) -> None:
        self.assertIs(classify(Decimal("49.99")), PdnBand.LOW)

    def test_50_is_medium(self) -> None:
        self.assertIs(classify(Decimal("50")), PdnBand.MEDIUM)

    def test_79_is_medium(self) -> None:
        self.assertIs(classify(Decimal("79")), PdnBand.MEDIUM)

    def test_80_is_medium(self) -> None:
        self.assertIs(classify(Decimal("80")), PdnBand.MEDIUM)

    def test_80_01_is_high(self) -> None:
        self.assertIs(classify(Decimal("80.01")), PdnBand.HIGH)

    def test_150_is_high(self) -> None:
        self.assertIs(classify(Decimal("150")), PdnBand.HIGH)


class CalculateTests(unittest.TestCase):
    """Формула ПДН."""

    def test_without_existing_loans(self) -> None:
        loan = LoanRequest(
            salary=Decimal("85000"), amount=Decimal("300000"), term_months=12
        )
        result = calculate(CLIENT, loan, profile())
        self.assertEqual(result.new_payment, Decimal("25000.00"))
        self.assertEqual(result.total_payments, Decimal("25000.00"))
        self.assertEqual(result.percent, Decimal("29.41"))
        self.assertIs(result.band, PdnBand.LOW)

    def test_with_existing_loans(self) -> None:
        loan = LoanRequest(
            salary=Decimal("85000"), amount=Decimal("300000"), term_months=12
        )
        result = calculate(CLIENT, loan, profile("20000"))
        self.assertEqual(result.total_payments, Decimal("45000.00"))
        self.assertEqual(result.percent, Decimal("52.94"))
        self.assertIs(result.band, PdnBand.MEDIUM)

    def test_high_band(self) -> None:
        loan = LoanRequest(
            salary=Decimal("25000"), amount=Decimal("300000"), term_months=6
        )
        result = calculate(CLIENT, loan, profile())
        self.assertEqual(result.percent, Decimal("200.00"))
        self.assertIs(result.band, PdnBand.HIGH)

    def test_income_is_echoed(self) -> None:
        loan = LoanRequest(
            salary=Decimal("40000"), amount=Decimal("300000"), term_months=12
        )
        self.assertEqual(calculate(CLIENT, loan, profile()).income, Decimal("40000"))

    def test_rounding_to_kopecks(self) -> None:
        loan = LoanRequest(
            salary=Decimal("30000"), amount=Decimal("10000"), term_months=4
        )
        result = calculate(CLIENT, loan, profile())
        self.assertEqual(result.new_payment, Decimal("2500.00"))
        self.assertEqual(result.percent, Decimal("8.33"))

    def test_money_rounds_half_up(self) -> None:
        self.assertEqual(money(Decimal("1.005")), Decimal("1.01"))
        self.assertEqual(money(Decimal("1.004")), Decimal("1.00"))

    def test_payment_and_percent_consistent(self) -> None:
        loan = LoanRequest(
            salary=Decimal("60000"), amount=Decimal("120000"), term_months=12
        )
        result = calculate(CLIENT, loan, profile("5000"))
        expected = (
            (result.total_payments / Decimal("60000") * 100)
            .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        )
        self.assertEqual(result.percent, expected)


if __name__ == "__main__":
    unittest.main()
