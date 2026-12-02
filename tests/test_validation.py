"""Проверки входа: ИНН, ФИО, даты, суммы, срок и блок заглушки ФНС."""

from __future__ import annotations

import unittest
from datetime import date

from credflow.domain import CreditHistory
from credflow.validation import (
    ValidationError,
    normalize_inn,
    parse_bool,
    parse_date,
    verify_inn_checksum,
    validate_payload,
)

from . import VALID_INN_10, VALID_INN_12, payload

TODAY = date(2026, 10, 28)


class InnTests(unittest.TestCase):
    """Контрольные суммы и формат ИНН."""

    def test_valid_inn_10(self) -> None:
        self.assertTrue(verify_inn_checksum(VALID_INN_10))

    def test_valid_inn_12(self) -> None:
        self.assertTrue(verify_inn_checksum(VALID_INN_12))

    def test_invalid_inn_10(self) -> None:
        self.assertFalse(verify_inn_checksum("7707083894"))

    def test_invalid_inn_12(self) -> None:
        self.assertFalse(verify_inn_checksum("500100732251"))

    def test_inn_with_letters(self) -> None:
        self.assertFalse(verify_inn_checksum("77070838AA"))

    def test_inn_wrong_length(self) -> None:
        self.assertFalse(verify_inn_checksum("77070838"))

    def test_normalize_keeps_digits(self) -> None:
        errors: dict[str, str] = {}
        self.assertEqual(normalize_inn("7707 083 893", errors), VALID_INN_10)
        self.assertEqual(errors, {})

    def test_normalize_reports_bad_checksum(self) -> None:
        errors: dict[str, str] = {}
        normalize_inn("7707083894", errors)
        self.assertIn("client.inn", errors)


class ParsingTests(unittest.TestCase):
    """Разбор дат, флагов и сумм."""

    def test_date_iso(self) -> None:
        errors: dict[str, str] = {}
        self.assertEqual(parse_date("1990-05-17", "f", errors), date(1990, 5, 17))

    def test_date_dotted(self) -> None:
        errors: dict[str, str] = {}
        self.assertEqual(parse_date("17.05.1990", "f", errors), date(1990, 5, 17))

    def test_date_broken(self) -> None:
        errors: dict[str, str] = {}
        self.assertIsNone(parse_date("17 мая", "f", errors))
        self.assertIn("f", errors)

    def test_bools(self) -> None:
        self.assertTrue(parse_bool(True))
        self.assertTrue(parse_bool("on"))
        self.assertTrue(parse_bool("1"))
        self.assertFalse(parse_bool(None))
        self.assertFalse(parse_bool("off"))


class PayloadTests(unittest.TestCase):
    """Проверка всего запроса."""

    def test_good_payload(self) -> None:
        client, loan, mock = validate_payload(payload(), today=TODAY)
        self.assertEqual(client.inn, VALID_INN_10)
        self.assertEqual(loan.term_months, 12)
        self.assertFalse(mock.is_ip)

    def test_age_exactly_18(self) -> None:
        data = payload()
        data["client"]["birth_date"] = date(2008, 10, 28).isoformat()
        client, _, _ = validate_payload(data, today=TODAY)
        self.assertEqual(client.birth_date, date(2008, 10, 28))

    def test_age_17_rejected(self) -> None:
        data = payload()
        data["client"]["birth_date"] = date(2008, 10, 29).isoformat()
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(data, today=TODAY)
        self.assertIn("client.birth_date", ctx.exception.errors)

    def test_age_70_accepted(self) -> None:
        data = payload()
        data["client"]["birth_date"] = date(1956, 10, 28).isoformat()
        validate_payload(data, today=TODAY)

    def test_age_71_rejected(self) -> None:
        data = payload()
        data["client"]["birth_date"] = date(1955, 10, 27).isoformat()
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(data, today=TODAY)
        self.assertIn("client.birth_date", ctx.exception.errors)

    def test_amount_above_limit(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(payload(amount="1000001"), today=TODAY)
        self.assertIn("loan.amount", ctx.exception.errors)

    def test_amount_at_limit(self) -> None:
        validate_payload(payload(amount="1000000"), today=TODAY)

    def test_term_out_of_range(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(payload(term=37), today=TODAY)
        self.assertIn("loan.term_months", ctx.exception.errors)

    def test_salary_negative(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(payload(salary="-1"), today=TODAY)
        self.assertIn("loan.salary", ctx.exception.errors)

    def test_single_word_name(self) -> None:
        data = payload()
        data["client"]["full_name"] = "Иванов"
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(data, today=TODAY)
        self.assertIn("client.full_name", ctx.exception.errors)

    def test_name_with_digits(self) -> None:
        data = payload()
        data["client"]["full_name"] = "Иванов Иван 1"
        with self.assertRaises(ValidationError):
            validate_payload(data, today=TODAY)

    def test_money_with_comma(self) -> None:
        _, loan, _ = validate_payload(payload(salary="85 000,50"), today=TODAY)
        self.assertEqual(str(loan.salary), "85000.50")

    def test_money_broken(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(payload(salary="много"), today=TODAY)
        self.assertIn("loan.salary", ctx.exception.errors)

    def test_mock_flags(self) -> None:
        _, _, mock = validate_payload(payload(is_ip=True, is_sz=True), today=TODAY)
        self.assertTrue(mock.is_ip)
        self.assertTrue(mock.is_sz)

    def test_mock_history(self) -> None:
        _, _, mock = validate_payload(payload(history="bad"), today=TODAY)
        self.assertIs(mock.credit_history, CreditHistory.BAD)

    def test_mock_history_unknown(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload(payload(history="чудо"), today=TODAY)
        self.assertIn("mock_fns.credit_history", ctx.exception.errors)

    def test_not_a_dict(self) -> None:
        with self.assertRaises(ValidationError):
            validate_payload(["не объект"], today=TODAY)  # type: ignore[arg-type]

    def test_errors_have_fields(self) -> None:
        with self.assertRaises(ValidationError) as ctx:
            validate_payload({"client": {}, "loan": {}}, today=TODAY)
        self.assertIn("client.full_name", ctx.exception.errors)
        self.assertIn("loan.amount", ctx.exception.errors)


if __name__ == "__main__":
    unittest.main()
