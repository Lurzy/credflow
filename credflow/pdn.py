"""Расчёт показателя долговой нагрузки.

ПДН = (платёж по новой заявке + текущие платежи по кредитам) / доход * 100.

Платёж по новой заявке здесь оценочный: сумма делится на срок без процентов.
График и точный платёж считает 1С, в промышленной версии оттуда же приходит
готовый ПДН. Для подбора продукта такой оценки достаточно, и это прямо
описано в README, а не спрятано.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .domain import Client, FnsProfile, LoanRequest, PdnBand, PdnResult

# Границы диапазонов: больше 80 это высокий, от 50 это средний.
HIGH_THRESHOLD = Decimal("80")
MEDIUM_THRESHOLD = Decimal("50")

CENT = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    """Округляет до копеек по правилу ROUND_HALF_UP."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def classify(percent: Decimal) -> PdnBand:
    """Относит ПДН к диапазону.

    Границы трактуются так: больше 80 это высокий, от 50 до 80 включительно
    средний, меньше 50 низкий. Значение ровно 80 попадает в средний, чтобы
    ни одно число не оказалось вне диапазонов.
    """
    if percent > HIGH_THRESHOLD:
        return PdnBand.HIGH
    if percent >= MEDIUM_THRESHOLD:
        return PdnBand.MEDIUM
    return PdnBand.LOW


def calculate(client: Client, loan: LoanRequest, fns: FnsProfile) -> PdnResult:
    """Считает ПДН по данным заявки и ответу ФНС."""
    del client  # данные клиента в расчёте не участвуют, оставлены для сигнатуры
    new_payment = money(loan.amount / loan.term_months)
    total = money(new_payment + fns.monthly_payments)
    percent = (total / loan.salary * 100).quantize(CENT, rounding=ROUND_HALF_UP)
    return PdnResult(
        percent=percent,
        band=classify(percent),
        new_payment=new_payment,
        total_payments=total,
        income=loan.salary,
    )
