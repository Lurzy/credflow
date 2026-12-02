"""Тесты проекта CredFlow.

Хранилище в тестах работает в памяти (":memory:"), поэтому временные файлы
не нужны и после прогона в каталоге ничего не остаётся.
"""

from __future__ import annotations

from typing import Any

VALID_INN_10 = "7707083893"
VALID_INN_12 = "500100732259"


def payload(
    salary: str = "85000",
    amount: str = "300000",
    term: Any = 12,
    is_ip: bool = False,
    is_sz: bool = False,
    payments: str = "0",
    history: str = "good",
) -> dict[str, Any]:
    """Собирает запрос бэкенда для тестов."""
    return {
        "client": {
            "full_name": "Иванов Иван Иванович",
            "inn": VALID_INN_10,
            "birth_date": "1990-05-17",
        },
        "loan": {"salary": salary, "amount": amount, "term_months": term},
        "mock_fns": {
            "is_ip": is_ip,
            "is_sz": is_sz,
            "credit_history": history,
            "monthly_payments": payments,
        },
    }
