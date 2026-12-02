from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any


class CreditHistory(str, Enum):
    """Качество кредитной истории из ответа ФНС (данные БКИ)."""

    GOOD = "good"
    NEUTRAL = "neutral"
    NONE = "none"
    BAD = "bad"

    @property
    def title(self) -> str:
        """Человекочитаемое название."""
        return {
            CreditHistory.GOOD: "Хорошая",
            CreditHistory.NEUTRAL: "Нейтральная",
            CreditHistory.NONE: "Истории нет",
            CreditHistory.BAD: "Негативная",
        }[self]


class PdnBand(str, Enum):
    """Диапазон показателя долговой нагрузки."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"

    @property
    def title(self) -> str:
        """Название диапазона для интерфейса."""
        return {
            PdnBand.LOW: "Низкий",
            PdnBand.MEDIUM: "Средний",
            PdnBand.HIGH: "Высокий",
        }[self]

    @property
    def range_title(self) -> str:
        """Границы диапазона в процентах."""
        return {
            PdnBand.LOW: "0 - 49 %",
            PdnBand.MEDIUM: "50 - 80 %",
            PdnBand.HIGH: "больше 80 %",
        }[self]


@dataclass(frozen=True)
class Client:
    """Клиент в том виде, в котором его прислал бэкенд.

    Атрибуты:
        full_name: ФИО одной строкой.
        inn: ИНН, 10 или 12 цифр.
        birth_date: дата рождения.
    """

    full_name: str
    inn: str
    birth_date: date

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "full_name": self.full_name,
            "inn": self.inn,
            "birth_date": self.birth_date.isoformat(),
        }


@dataclass(frozen=True)
class LoanRequest:
    """Параметры заявки от бэкенда.

    График платежей здесь не считается, его строит 1С. Сервису нужны только
    доход, сумма и срок, чтобы оценить нагрузку.

    Атрибуты:
        salary: доход в месяц, руб.
        amount: запрашиваемая сумма, руб.
        term_months: срок в месяцах.
    """

    salary: Decimal
    amount: Decimal
    term_months: int

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "salary": str(self.salary),
            "amount": str(self.amount),
            "term_months": self.term_months,
        }


@dataclass(frozen=True)
class FnsProfile:
    """Сведения о клиенте из ФНС и БКИ.

    Атрибуты:
        is_ip: клиент зарегистрирован как индивидуальный предприниматель.
        is_sz: клиент зарегистрирован как самозанятый.
        credit_history: качество кредитной истории.
        monthly_payments: текущие платежи по действующим кредитам, руб.
        active_loans: число действующих договоров.
        source: откуда получены данные, mock или fns.
    """

    is_ip: bool
    is_sz: bool
    credit_history: CreditHistory
    monthly_payments: Decimal
    active_loans: int
    source: str = "mock"

    @property
    def is_business(self) -> bool:
        """Клиент является ИП или самозанятым."""
        return self.is_ip or self.is_sz

    @property
    def status_title(self) -> str:
        """Статус клиента одной строкой."""
        if self.is_ip and self.is_sz:
            return "ИП и самозанятый"
        if self.is_ip:
            return "Индивидуальный предприниматель"
        if self.is_sz:
            return "Самозанятый"
        return "Физическое лицо"

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "is_ip": self.is_ip,
            "is_sz": self.is_sz,
            "is_business": self.is_business,
            "status_title": self.status_title,
            "credit_history": self.credit_history.value,
            "credit_history_title": self.credit_history.title,
            "monthly_payments": str(self.monthly_payments),
            "active_loans": self.active_loans,
            "source": self.source,
        }


@dataclass(frozen=True)
class PdnResult:
    """Расчёт показателя долговой нагрузки.

    Атрибуты:
        percent: ПДН в процентах.
        band: диапазон ПДН.
        new_payment: платёж по новой заявке, руб.
        total_payments: все платежи в месяц, руб.
        income: доход в месяц, руб.
    """

    percent: Decimal
    band: PdnBand
    new_payment: Decimal
    total_payments: Decimal
    income: Decimal

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "percent": str(self.percent),
            "band": self.band.value,
            "band_title": self.band.title,
            "band_range": self.band.range_title,
            "new_payment": str(self.new_payment),
            "total_payments": str(self.total_payments),
            "income": str(self.income),
        }


@dataclass(frozen=True)
class Decision:
    """Подобранное решение. В коде оно передаётся только по uid.

    Атрибуты:
        uid: постоянный идентификатор продукта.
        code: символьный код для логов и тестов.
        title: название продукта.
        description: что делать клиенту.
        reason: почему продукт выбран.
    """

    uid: str
    code: str
    title: str
    description: str
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "uid": self.uid,
            "code": self.code,
            "title": self.title,
            "description": self.description,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class Check:
    """Проверка клиента: вход, ответ ФНС, ПДН и подобранные решения.

    Атрибуты:
        uid: уникальный идентификатор проверки.
        created_at: момент создания.
        client: данные клиента.
        loan: параметры заявки.
        fns: ответ ФНС и БКИ.
        pdn: расчёт долговой нагрузки.
        decisions: подобранные продукты в порядке приоритета.
        selected_uid: uid выбранного решения, если сотрудник его отметил.
    """

    uid: str
    created_at: datetime
    client: Client
    loan: LoanRequest
    fns: FnsProfile
    pdn: PdnResult
    decisions: tuple[Decision, ...]
    selected_uid: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Представление для JSON."""
        return {
            "uid": self.uid,
            "created_at": self.created_at.isoformat(timespec="seconds"),
            "client": self.client.to_dict(),
            "loan": self.loan.to_dict(),
            "fns": self.fns.to_dict(),
            "pdn": self.pdn.to_dict(),
            "decisions": [decision.to_dict() for decision in self.decisions],
            "selected_uid": self.selected_uid,
        }
