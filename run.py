"""Точка входа CredFlow.

Запуск сервера:
    python run.py --port 8000

Демонстрация подбора в консоли:
    python run.py --demo
"""

from __future__ import annotations

import argparse
import sys

from credflow.api import create_server, serve
from credflow.fns import MockFnsClient, RealFnsClient
from credflow.service import build_check
from credflow.store import ApplicationStore

DEMO_SCENARIOS: list[tuple[str, dict[str, object]]] = [
    (
        "Низкий ПДН, физическое лицо",
        {
            "salary": "85000",
            "amount": "300000",
            "term_months": 12,
            "is_ip": False,
            "is_sz": False,
        },
    ),
    (
        "Средний ПДН, физическое лицо",
        {
            "salary": "40000",
            "amount": "300000",
            "term_months": 12,
            "is_ip": False,
            "is_sz": False,
        },
    ),
    (
        "Высокий ПДН, физическое лицо",
        {
            "salary": "25000",
            "amount": "300000",
            "term_months": 6,
            "is_ip": False,
            "is_sz": False,
        },
    ),
    (
        "Высокий ПДН, самозанятый",
        {
            "salary": "25000",
            "amount": "300000",
            "term_months": 6,
            "is_ip": False,
            "is_sz": True,
        },
    ),
    (
        "Средний ПДН, индивидуальный предприниматель",
        {
            "salary": "40000",
            "amount": "300000",
            "term_months": 12,
            "is_ip": True,
            "is_sz": False,
        },
    ),
]


def demo_payload(scenario: dict[str, object]) -> dict[str, object]:
    """Собирает запрос бэкенда для демонстрации."""
    return {
        "client": {
            "full_name": "Иванов Иван Иванович",
            "inn": "7707083893",
            "birth_date": "1990-05-17",
        },
        "loan": {
            "salary": scenario["salary"],
            "amount": scenario["amount"],
            "term_months": scenario["term_months"],
        },
        "mock_fns": {
            "is_ip": scenario["is_ip"],
            "is_sz": scenario["is_sz"],
            "credit_history": "good",
            "monthly_payments": "0",
        },
    }


def run_demo() -> int:
    """Печатает подбор решений для нескольких сценариев."""
    print("CredFlow: демонстрация подбора решений")
    print("=" * 78)
    for title, scenario in DEMO_SCENARIOS:
        check = build_check(
            demo_payload(scenario), fns_client=MockFnsClient(), now=None
        )
        data = check.to_dict()
        pdn = data["pdn"]
        print()
        print(title)
        print("-" * 78)
        print(
            "доход %s, сумма %s, срок %s мес."
            % (
                data["loan"]["salary"],
                data["loan"]["amount"],
                data["loan"]["term_months"],
            )
        )
        print(
            "ПДН %s %% (%s), платёж по заявке %s, всего в месяц %s"
            % (
                pdn["percent"],
                pdn["band_title"],
                pdn["new_payment"],
                pdn["total_payments"],
            )
        )
        print("статус клиента: %s" % data["fns"]["status_title"])
        print("решения:")
        for decision in data["decisions"]:
            print("  %-62s %s" % (decision["title"], decision["uid"]))
    print()
    print("=" * 78)
    print("uid проверки выдаётся при каждом расчёте, в демонстрации он не печатается")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Разбирает аргументы командной строки."""
    parser = argparse.ArgumentParser(
        description="CredFlow: подбор продуктов по заявке на заём"
    )
    parser.add_argument("--host", default="127.0.0.1", help="адрес для прослушивания")
    parser.add_argument("--port", type=int, default=8000, help="порт")
    parser.add_argument("--db", default="data/credflow.db", help="путь к файлу SQLite")
    parser.add_argument(
        "--fns",
        choices=("mock", "real"),
        default="mock",
        help="клиент ФНС: заглушка или заготовка рабочего",
    )
    parser.add_argument("--demo", action="store_true", help="показать демонстрацию")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Выбирает режим работы."""
    args = parse_args(argv)
    if args.demo:
        return run_demo()

    store = ApplicationStore(args.db)
    client = MockFnsClient() if args.fns == "mock" else RealFnsClient()
    server = create_server(args.host, args.port, store, fns_client=client)
    try:
        serve(server)
    except KeyboardInterrupt:
        print("\nОстановлено")
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
