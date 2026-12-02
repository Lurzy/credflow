"""Работа с ФНС: сведения о статусе клиента и кредитной истории.

В рабочем контуре здесь был бы вызов ЕСИА, сервиса ФНС и бюро кредитных
историй. В учебном проекте стоит заглушка, которая берёт статус ИП и
самозанятого из формы, чтобы можно было прогнать любой сценарий подбора.
Заглушка и рабочий клиент реализуют один интерфейс, поэтому замена
сводится к одной строке в сборке сервиса.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from .domain import Client, CreditHistory, FnsProfile


class FnsUnavailable(Exception):
    """ФНС не ответила или ответила ошибкой."""


@dataclass(frozen=True)
class MockFnsInput:
    """Данные заглушки ФНС, которые приходят из формы.

    Атрибуты:
        is_ip: клиент зарегистрирован как ИП.
        is_sz: клиент зарегистрирован как самозанятый.
        credit_history: качество кредитной истории.
        monthly_payments: текущие платежи по кредитам, руб.
    """

    is_ip: bool = False
    is_sz: bool = False
    credit_history: CreditHistory = CreditHistory.GOOD
    monthly_payments: Decimal = Decimal("0.00")


class FnsClient(Protocol):
    """Интерфейс клиента ФНС."""

    def get_profile(self, client: Client, mock: MockFnsInput) -> FnsProfile:
        """Возвращает сведения о клиенте."""
        ...


class MockFnsClient:
    """Заглушка ФНС для учебного стенда.

    Статус ИП и самозанятого берётся из формы, число действующих договоров
    считается от ИНН, чтобы ответ не менялся между запусками.
    """

    def __init__(self, fail: bool = False) -> None:
        self._fail = fail

    def get_profile(self, client: Client, mock: MockFnsInput) -> FnsProfile:
        """Собирает ответ заглушки."""
        if self._fail:
            raise FnsUnavailable("Сервис ФНС недоступен")
        if not client.inn:
            raise FnsUnavailable("Не передан ИНН для запроса в ФНС")

        payments = mock.monthly_payments
        if payments > 0:
            active_loans = 1 + int(client.inn[-1]) % 3
        else:
            active_loans = 0

        return FnsProfile(
            is_ip=mock.is_ip,
            is_sz=mock.is_sz,
            credit_history=mock.credit_history,
            monthly_payments=payments,
            active_loans=active_loans,
            source="mock",
        )


class RealFnsClient:
    """Заготовка рабочего клиента ФНС.

    Пока не настроена: нужны адрес сервиса, сертификат и согласие клиента
    на запрос. Честно падает, чтобы её нельзя было принять за рабочую.
    """

    def __init__(self, endpoint: str | None = None) -> None:
        self.endpoint = endpoint

    def get_profile(self, client: Client, mock: MockFnsInput) -> FnsProfile:
        """Всегда сообщает, что рабочий контур не настроен."""
        raise FnsUnavailable(
            "Рабочий клиент ФНС не настроен: нужен адрес сервиса и согласие клиента"
        )


def build_client(use_mock: bool = True) -> FnsClient:
    """Возвращает клиент ФНС: заглушку или заготовку рабочего."""
    return MockFnsClient() if use_mock else RealFnsClient()
