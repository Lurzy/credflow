"""Каталог продуктов и правила подбора.

Каждое решение в коде передаётся по uid, а не по названию: название можно
поправить в интерфейсе, и подбор от этого не сломается. uid постоянные,
поэтому их можно хранить в базе и передавать в 1С.
"""

from __future__ import annotations

from dataclasses import dataclass

from .domain import Decision, PdnBand


@dataclass(frozen=True)
class Product:
    """Продукт из каталога.

    Атрибуты:
        uid: постоянный идентификатор.
        code: символьный код для логов и тестов.
        title: название для интерфейса и выгрузки.
        description: что сделать сотруднику.
    """

    uid: str
    code: str
    title: str
    description: str


DOCS = Product(
    uid="3f6a1d94-6c2b-4f57-9e0a-1c0b7d5e8a21",
    code="docs",
    title="Загрузить справку о доходах",
    description=(
        "Запросить у клиента справку о доходах за последние 6 месяцев "
        "и загрузить её в систему."
    ),
)

SELF_EMPLOYMENT = Product(
    uid="b81f2c47-5d3e-4a92-8f61-2e7c9a4d0b13",
    code="self_employment",
    title="Оформить самозанятость",
    description=(
        "Предложить клиенту оформить самозанятость. С этим статусом "
        "доступны продукты для самозанятых и предпринимателей."
    ),
)

LOAN_SZ_IP = Product(
    uid="5ad9c3e1-7f48-4b26-9c85-0a1e6d4f2b57",
    code="loan_sz_ip",
    title="Займ для Самозанятых и Индивидуальных предпринимателей",
    description=(
        "Оформить заём для самозанятых и индивидуальных предпринимателей "
        "по действующим условиям."
    ),
)

LOAN_REDUCED = Product(
    uid="e7c4b1d2-3a65-4f89-8d07-6b5c2e9a1f48",
    code="loan_reduced",
    title="Займ под 0.8% в день со снижением суммы",
    description=(
        "Выдать заём под 0.8 % в день. Сумму снизить до уровня, при котором "
        "нагрузка укладывается в допустимую."
    ),
)

LOAN_BASE = Product(
    uid="9b2d6f13-4c8a-4e57-8b39-5f0a7c2d6e91",
    code="loan_base",
    title="Займ под 0.8% в день",
    description="Выдать заём под 0.8 % в день на запрошенных условиях.",
)

BANKRUPTCY = Product(
    uid="c250e7a8-9b14-4d63-a0f5-7d2b8e1c6f34",
    code="bankruptcy",
    title="Оформить банкротство",
    description=(
        "Обсудить с клиентом внесудебное банкротство: нагрузка выше 80 %, "
        "дальнейшее кредитование только ухудшит положение."
    ),
)

CATALOG: tuple[Product, ...] = (
    DOCS,
    SELF_EMPLOYMENT,
    LOAN_SZ_IP,
    LOAN_REDUCED,
    LOAN_BASE,
    BANKRUPTCY,
)

BY_UID: dict[str, Product] = {product.uid: product for product in CATALOG}
BY_CODE: dict[str, Product] = {product.code: product for product in CATALOG}

# Правила подбора: диапазон ПДН и признак "клиент ИП или самозанятый".
# Порядок продуктов в кортеже задаёт порядок вывода на странице.
RULES: dict[tuple[PdnBand, bool], tuple[Product, ...]] = {
    (PdnBand.HIGH, False): (DOCS, SELF_EMPLOYMENT, BANKRUPTCY),
    (PdnBand.HIGH, True): (LOAN_SZ_IP,),
    (PdnBand.MEDIUM, False): (LOAN_REDUCED,),
    (PdnBand.MEDIUM, True): (LOAN_SZ_IP,),
    (PdnBand.LOW, False): (LOAN_BASE,),
    # В требованиях этот случай не описан. Клиенту с низким ПДН и статусом
    # ИП или самозанятого выдаём продукт для его статуса.
    (PdnBand.LOW, True): (LOAN_SZ_IP,),
}

REASONS: dict[tuple[PdnBand, bool], str] = {
    (PdnBand.HIGH, False): "ПДН больше 80 %, клиент не ИП и не самозанятый",
    (PdnBand.HIGH, True): "ПДН больше 80 %, клиент ИП или самозанятый",
    (PdnBand.MEDIUM, False): "ПДН от 50 до 80 %, клиент не ИП и не самозанятый",
    (PdnBand.MEDIUM, True): "ПДН от 50 до 80 %, клиент ИП или самозанятый",
    (PdnBand.LOW, False): "ПДН до 49 %, клиент не ИП и не самозанятый",
    (PdnBand.LOW, True): "ПДН до 49 %, клиент ИП или самозанятый",
}


def select(band: PdnBand, is_business: bool) -> tuple[Decision, ...]:
    """Подбирает продукты по диапазону ПДН и статусу клиента."""
    key = (band, is_business)
    products = RULES.get(key)
    if products is None:
        raise KeyError("Нет правила подбора для %s и %s" % (band.value, is_business))
    reason = REASONS[key]
    return tuple(
        Decision(
            uid=product.uid,
            code=product.code,
            title=product.title,
            description=product.description,
            reason=reason,
        )
        for product in products
    )


def by_uid(uid: str) -> Product | None:
    """Ищет продукт по uid."""
    return BY_UID.get(uid)


def catalog_dicts() -> list[dict[str, str]]:
    """Каталог для JSON, чтобы клиенты знали uid заранее."""
    return [
        {"uid": product.uid, "code": product.code, "title": product.title}
        for product in CATALOG
    ]
