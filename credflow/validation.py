from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from .domain import Client, CreditHistory, LoanRequest
from .fns import MockFnsInput

MIN_AGE = 18
MAX_AGE = 70
MIN_SALARY = Decimal("1000.00")
MAX_SALARY = Decimal("10000000.00")
MIN_AMOUNT = Decimal("1000.00")
MAX_AMOUNT = Decimal("1000000.00")
MIN_TERM_MONTHS = 1
MAX_TERM_MONTHS = 36


class ValidationError(Exception):
    """Ошибка проверки полей запроса."""

    def __init__(self, message: str, errors: dict[str, str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.errors = errors or {}

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "error": "validation_error",
            "message": self.message,
            "fields": dict(self.errors),
        }


def parse_money(value: Any, field: str, errors: dict[str, str]) -> Decimal | None:
    """Разбирает денежное значение: пробелы, запятая, точка."""
    if value is None or (isinstance(value, str) and not value.strip()):
        errors[field] = "Поле обязательно"
        return None
    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    text = text.replace(",", ".")
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        errors[field] = "Нужно число, например 85000 или 85000,50"
        return None
    if not number.is_finite():
        errors[field] = "Нужно конечное число"
        return None
    return number


def parse_int(value: Any, field: str, errors: dict[str, str]) -> int | None:
    """Разбирает целое значение."""
    if value is None or (isinstance(value, str) and not value.strip()):
        errors[field] = "Поле обязательно"
        return None
    try:
        return int(str(value).strip())
    except ValueError:
        errors[field] = "Нужно целое число"
        return None


def parse_bool(value: Any) -> bool:
    """Понимает true, "on", "1", "да", "true"."""
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "on", "yes", "да"}


def parse_date(value: Any, field: str, errors: dict[str, str]) -> date | None:
    """Принимает 1990-05-17 и 17.05.1990."""
    if value is None or (isinstance(value, str) and not value.strip()):
        errors[field] = "Поле обязательно"
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    errors[field] = "Дата в формате 1990-05-17 или 17.05.1990"
    return None


def verify_inn_checksum(inn: str) -> bool:
    """Проверяет контрольные суммы ИНН из 10 или 12 цифр."""
    if not inn.isdigit():
        return False
    digits = [int(char) for char in inn]
    if len(digits) == 10:
        weights = [2, 4, 10, 3, 5, 9, 4, 6, 8]
        control = sum(d * w for d, w in zip(digits, weights)) % 11 % 10
        return digits[9] == control
    if len(digits) == 12:
        weights_11 = [7, 2, 4, 10, 3, 5, 9, 4, 6, 8]
        weights_12 = [3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8]
        control_11 = sum(d * w for d, w in zip(digits, weights_11)) % 11 % 10
        control_12 = sum(d * w for d, w in zip(digits, weights_12)) % 11 % 10
        return digits[10] == control_11 and digits[11] == control_12
    return False


def normalize_inn(value: Any, errors: dict[str, str]) -> str:
    """Проверяет формат и контрольные суммы ИНН."""
    text = "" if value is None else str(value).strip().replace(" ", "")
    if not text:
        errors["client.inn"] = "Поле обязательно"
        return ""
    if not text.isdigit() or len(text) not in (10, 12):
        errors["client.inn"] = "ИНН из 10 или 12 цифр"
        return ""
    if not verify_inn_checksum(text):
        errors["client.inn"] = "Контрольная сумма ИНН не сходится"
    return text


def normalize_name(value: Any, errors: dict[str, str]) -> str:
    """Проверяет ФИО: минимум два слова из букв."""
    text = " ".join(str(value or "").split())
    if not text:
        errors["client.full_name"] = "Поле обязательно"
        return ""
    words = text.split(" ")
    if len(words) < 2:
        errors["client.full_name"] = "Нужны фамилия и имя"
        return text
    for word in words:
        if len(word) < 2 or not all(ch.isalpha() or ch == "-" for ch in word):
            errors["client.full_name"] = "В ФИО только буквы и дефис"
            break
    return text


def check_age(birth_date: date, today: date, errors: dict[str, str]) -> None:
    """Проверяет возраст от 18 до 70 полных лет."""
    age = today.year - birth_date.year - (
        (today.month, today.day) < (birth_date.month, birth_date.day)
    )
    if age < MIN_AGE:
        errors["client.birth_date"] = "Возраст меньше 18 лет"
    elif age > MAX_AGE:
        errors["client.birth_date"] = "Возраст больше 70 лет"


def parse_mock_fns(payload: dict[str, Any], errors: dict[str, str]) -> MockFnsInput:
    """Разбирает блок заглушки ФНС.

    В рабочем контуре эти данные приходят из ФНС и БКИ, а в учебном их
    выставляет форма, чтобы можно было прогнать любой сценарий.
    """
    block = payload.get("mock_fns") or {}
    if not isinstance(block, dict):
        errors["mock_fns"] = "Ожидается объект"
        block = {}

    history_raw = str(block.get("credit_history") or "good").strip().lower()
    try:
        history = CreditHistory(history_raw)
    except ValueError:
        errors["mock_fns.credit_history"] = "Неизвестная кредитная история"
        history = CreditHistory.GOOD

    payments = parse_money(
        block.get("monthly_payments", "0"), "mock_fns.monthly_payments", errors
    )
    if payments is not None and payments < 0:
        errors["mock_fns.monthly_payments"] = "Платежи не могут быть отрицательными"
        payments = Decimal("0.00")

    return MockFnsInput(
        is_ip=parse_bool(block.get("is_ip")),
        is_sz=parse_bool(block.get("is_sz")),
        credit_history=history,
        monthly_payments=payments if payments is not None else Decimal("0.00"),
    )


def validate_payload(
    payload: dict[str, Any], today: date | None = None
) -> tuple[Client, LoanRequest, MockFnsInput]:
    """Проверяет запрос и возвращает модели.

    Ожидаемая структура:
        {"client": {"full_name", "inn", "birth_date"},
         "loan": {"salary", "amount", "term_months"},
         "mock_fns": {"is_ip", "is_sz", "credit_history", "monthly_payments"}}
    """
    if not isinstance(payload, dict):
        raise ValidationError("Тело запроса должно быть объектом JSON")

    client_block = payload.get("client") or {}
    loan_block = payload.get("loan") or {}
    if not isinstance(client_block, dict) or not isinstance(loan_block, dict):
        raise ValidationError(
            "Блоки client и loan должны быть объектами",
            {"client": "Ожидается объект", "loan": "Ожидается объект"},
        )

    errors: dict[str, str] = {}
    now = today or date.today()

    full_name = normalize_name(client_block.get("full_name"), errors)
    inn = normalize_inn(client_block.get("inn"), errors)
    birth_date = parse_date(client_block.get("birth_date"), "client.birth_date", errors)
    if birth_date is not None:
        check_age(birth_date, now, errors)

    salary = parse_money(loan_block.get("salary"), "loan.salary", errors)
    if salary is not None and not (MIN_SALARY <= salary <= MAX_SALARY):
        errors["loan.salary"] = "Доход от 1000 до 10 000 000 рублей"

    amount = parse_money(loan_block.get("amount"), "loan.amount", errors)
    if amount is not None and not (MIN_AMOUNT <= amount <= MAX_AMOUNT):
        errors["loan.amount"] = "Сумма от 1000 до 1 000 000 рублей"

    term = parse_int(loan_block.get("term_months"), "loan.term_months", errors)
    if term is not None and not (MIN_TERM_MONTHS <= term <= MAX_TERM_MONTHS):
        errors["loan.term_months"] = "Срок от 1 до 36 месяцев"

    mock = parse_mock_fns(payload, errors)

    if errors:
        raise ValidationError("Заявка не прошла проверку", errors)

    return (
        Client(full_name=full_name, inn=inn, birth_date=birth_date),
        LoanRequest(salary=salary, amount=amount, term_months=term),
        mock,
    )
