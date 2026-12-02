"""Сценарий проверки клиента.

Порядок такой: проверить запрос, сходить в ФНС, посчитать ПДН, подобрать
продукты, сохранить проверку с уникальным uid. Всё, что выше по стеку,
работает только с этой функцией и не знает, откуда пришли данные.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from .domain import Check
from .fns import FnsClient, MockFnsClient
from .pdn import calculate
from .products import by_uid, select
from .store import ApplicationStore
from .validation import ValidationError, validate_payload


class CheckNotFound(Exception):
    """Проверка с таким uid не найдена."""


class DecisionNotFound(Exception):
    """Решение с таким uid не относится к проверке."""


def build_check(
    payload: dict[str, Any],
    fns_client: FnsClient | None = None,
    now: datetime | None = None,
) -> Check:
    """Собирает проверку без сохранения."""
    client, loan, mock = validate_payload(payload)
    profile = (fns_client or MockFnsClient()).get_profile(client, mock)
    pdn = calculate(client, loan, profile)
    decisions = select(pdn.band, profile.is_business)
    return Check(
        uid=uuid4().hex,
        created_at=now or datetime.now(),
        client=client,
        loan=loan,
        fns=profile,
        pdn=pdn,
        decisions=decisions,
    )


def create_check(
    store: ApplicationStore,
    payload: dict[str, Any],
    fns_client: FnsClient | None = None,
    now: datetime | None = None,
) -> Check:
    """Собирает проверку и сохраняет её."""
    check = build_check(payload, fns_client=fns_client, now=now)
    store.save(check)
    return check


def get_check(store: ApplicationStore, uid: str) -> dict[str, Any]:
    """Возвращает карточку проверки или бросает CheckNotFound."""
    data = store.get(uid)
    if data is None:
        raise CheckNotFound("Проверка %s не найдена" % uid)
    return data


def select_decision(
    store: ApplicationStore, check_uid: str, decision_uid: str
) -> dict[str, Any]:
    """Отмечает выбранное решение внутри проверки."""
    data = get_check(store, check_uid)
    allowed = {decision["uid"] for decision in data["decisions"]}
    if decision_uid not in allowed:
        raise DecisionNotFound(
            "Решение %s не относится к проверке %s" % (decision_uid, check_uid)
        )
    updated = store.set_selected(check_uid, decision_uid)
    if updated is None:
        raise CheckNotFound("Проверка %s не найдена" % check_uid)
    return updated


def statistics(store: ApplicationStore) -> dict[str, Any]:
    """Сводка по проверкам с названиями решений вместо одних uid."""
    data = store.stats()
    named: dict[str, dict[str, Any]] = {}
    for uid, count in data["by_decision"].items():
        product = by_uid(uid)
        named[uid] = {
            "count": count,
            "title": product.title if product else "Неизвестный продукт",
        }
    data["by_decision"] = named
    return data


__all__ = [
    "CheckNotFound",
    "DecisionNotFound",
    "ValidationError",
    "build_check",
    "create_check",
    "get_check",
    "select_decision",
    "statistics",
]
