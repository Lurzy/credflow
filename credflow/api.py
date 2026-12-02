from __future__ import annotations

import json
import logging
import re
from decimal import Decimal, InvalidOperation
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .domain import CreditHistory
from .fns import FnsClient, FnsUnavailable, MockFnsClient
from .products import catalog_dicts
from .service import (
    CheckNotFound,
    DecisionNotFound,
    ValidationError,
    create_check,
    get_check,
    select_decision,
    statistics,
)
from .store import ApplicationStore

logger = logging.getLogger("credflow.api")

WEB_DIR = Path(__file__).resolve().parent / "web"
UID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
MAX_BODY = 64 * 1024
MAX_PAGE_SIZE = 100

DECISION_CARD = """
      <article class="decision{selected_class}">
        <form method="post" action="/{check_uid}/select">
          <h3>{title}</h3>
          <p>{description}</p>
          <p class="reason">Причина: {reason}</p>
          <p class="uid">uid решения: <code>{uid}</code></p>
          <input type="hidden" name="decision_uid" value="{uid}">
          <button type="submit">Выбрать решение</button>
        </form>
      </article>"""


def load_template(name: str) -> str:
    """Читает шаблон страницы."""
    return (WEB_DIR / name).read_text(encoding="utf-8")


def render(template: str, values: dict[str, str]) -> str:
    """Подставляет значения вместо меток вида {{ИМЯ}}."""
    page = template
    for key, value in values.items():
        page = page.replace("{{%s}}" % key, value)
    return page


def fmt_money(value: Any) -> str:
    """Печатает сумму с пробелами и запятой в копейках."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    return f"{number:,.2f}".replace(",", " ").replace(".", ",")


def fmt_percent(value: Any) -> str:
    """Печатает процент с запятой."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    return f"{number:.2f}".replace(".", ",")


def history_options(selected: str) -> str:
    """Готовит пункты списка кредитной истории."""
    rows = []
    for item in CreditHistory:
        flag = " selected" if item.value == selected else ""
        rows.append(
            '<option value="%s"%s>%s</option>' % (item.value, flag, escape(item.title))
        )
    return "".join(rows)


def errors_block(errors: dict[str, str]) -> str:
    """Собирает блок ошибок под полями формы."""
    if not errors:
        return ""
    items = "".join(
        "<li><b>%s</b>: %s</li>" % (escape(field), escape(message))
        for field, message in errors.items()
    )
    return '<div class="errors">Проверьте поля:<ul>%s</ul></div>' % items


def decisions_block(data: dict[str, Any]) -> str:
    """Готовит карточки решений, каждое со своей формой."""
    selected = data.get("selected_uid")
    cards = []
    for decision in data["decisions"]:
        cards.append(
            DECISION_CARD.format(
                selected_class=" is-selected" if decision["uid"] == selected else "",
                check_uid=escape(data["uid"]),
                title=escape(decision["title"]),
                description=escape(decision["description"]),
                reason=escape(decision["reason"]),
                uid=escape(decision["uid"]),
            )
        )
    if not cards:
        return '<p class="empty">Решений нет.</p>'
    return "".join(cards)


def selected_banner(data: dict[str, Any]) -> str:
    """Сообщение о выбранном решении."""
    selected = data.get("selected_uid")
    if not selected:
        return ""
    title = next(
        (d["title"] for d in data["decisions"] if d["uid"] == selected),
        "неизвестный продукт",
    )
    return (
        '<div class="selected-banner">Выбрано решение: %s, uid <code>%s</code>. '
        "Его и нужно передать в 1С.</div>" % (escape(title), escape(selected))
    )


class CredFlowHandler(BaseHTTPRequestHandler):
    """Обработчик запросов."""

    server_version = "CredFlow/%s" % __version__
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------- общее

    def log_message(self, fmt: str, *args: Any) -> None:
        """Пишет строку журнала в общий лог."""
        logger.info("%s - %s", self.address_string(), fmt % args)

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        """Отправляет ответ с телом."""
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_html(self, code: int, page: str) -> None:
        """Отправляет HTML."""
        self._send(code, page.encode("utf-8"), "text/html; charset=utf-8")

    def _send_json(self, code: int, payload: Any) -> None:
        """Отправляет JSON."""
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8")

    def _redirect(self, location: str) -> None:
        """Отвечает 303 на другой адрес."""
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _not_found(self) -> None:
        """Отвечает 404 в зависимости от раздела."""
        if self.path.startswith("/api/"):
            self._send_json(
                404, {"error": "not_found", "message": "Маршрут не найден"}
            )
        else:
            self._send_html(
                404,
                "<!DOCTYPE html><meta charset='utf-8'>"
                "<h1>404</h1><p>Страница не найдена.</p>"
                "<p><a href='/'>Новая проверка</a></p>",
            )

    def _method_not_allowed(self) -> None:
        """Отвечает 405."""
        self._send_json(
            405, {"error": "method_not_allowed", "message": "Метод не поддерживается"}
        )

    def _read_body(self) -> bytes:
        """Читает тело запроса с ограничением размера."""
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("Слишком большое тело запроса")
        return self.rfile.read(length) if length else b""

    def _read_json(self) -> Any:
        """Читает JSON, бросает ValueError с понятным текстом."""
        raw = self._read_body()
        if not raw:
            raise ValueError("Пустое тело запроса")
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("Тело запроса не разобрано как JSON: %s" % error)

    # ------------------------------------------------------------- маршруты

    def do_GET(self) -> None:
        """Обрабатывает GET."""
        self._dispatch(self._handle_get)

    def do_POST(self) -> None:
        """Обрабатывает POST."""
        self._dispatch(self._handle_post)

    def do_HEAD(self) -> None:
        """HEAD повторяет GET без тела."""
        self._dispatch(self._handle_get)

    def do_PUT(self) -> None:
        """PUT не поддерживается."""
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        """DELETE не поддерживается."""
        self._method_not_allowed()

    def _dispatch(self, callback: Any) -> None:
        """Выполняет обработчик и не даёт исключению уронить процесс."""
        try:
            callback()
        except (BrokenPipeError, ConnectionResetError):
            logger.warning("Клиент закрыл соединение: %s", self.path)
        except Exception:
            logger.exception("Необработанная ошибка при запросе %s", self.path)
            try:
                self._send_json(
                    500,
                    {"error": "internal_error", "message": "Внутренняя ошибка"},
                )
            except Exception:
                logger.exception("Не удалось отправить ответ 500")

    def _parts(self) -> tuple[str, list[str]]:
        """Разбирает путь на чистый путь и части."""
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        self._query = parse_qs(parsed.query)
        return path, [part for part in path.split("/") if part]

    def _handle_get(self) -> None:
        """Маршрутизация GET."""
        path, parts = self._parts()

        if path in ("/", "/index.html"):
            self._send_html(200, self._index_page())
            return
        if path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return

        if path in ("/api", "/api/"):
            self._send_html(200, load_template("api.html"))
            return

        if parts[:1] == ["api"]:
            self._api_get(parts)
            return

        if len(parts) == 1 and UID_PATTERN.match(parts[0]):
            self._show_check(parts[0])
            return

        self._not_found()

    def _api_get(self, parts: list[str]) -> None:
        """Маршруты /api."""
        if parts == ["api", "health"]:
            self._send_json(
                200,
                {"status": "ok", "service": "CredFlow", "version": __version__},
            )
            return
        if parts == ["api", "products"]:
            self._send_json(200, {"products": catalog_dicts()})
            return
        if parts == ["api", "stats"]:
            self._send_json(200, statistics(self.server.store))
            return
        if parts == ["api", "checks"]:
            self._list_checks()
            return
        if len(parts) == 3 and parts[:2] == ["api", "checks"]:
            try:
                data = get_check(self.server.store, parts[2])
            except CheckNotFound:
                self._send_json(
                    404, {"error": "not_found", "message": "Проверка не найдена"}
                )
                return
            self._send_json(200, data)
            return
        self._not_found()

    def _list_checks(self) -> None:
        """Список проверок с постраничностью."""
        try:
            limit = int(self._query.get("limit", ["20"])[0])
            offset = int(self._query.get("offset", ["0"])[0])
        except ValueError:
            self._send_json(
                400, {"error": "invalid_query", "message": "limit и offset это числа"}
            )
            return
        if not (1 <= limit <= MAX_PAGE_SIZE):
            self._send_json(
                400,
                {
                    "error": "invalid_query",
                    "message": "limit от 1 до %d" % MAX_PAGE_SIZE,
                },
            )
            return
        if offset < 0:
            self._send_json(
                400,
                {"error": "invalid_query", "message": "offset не может быть меньше нуля"},
            )
            return
        items = self.server.store.list(limit=limit, offset=offset)
        self._send_json(
            200,
            {
                "total": self.server.store.count(),
                "limit": limit,
                "offset": offset,
                "items": items,
            },
        )

    def _handle_post(self) -> None:
        """Маршрутизация POST."""
        path, parts = self._parts()

        if path == "/check":
            self._submit_form()
            return
        if len(parts) == 2 and UID_PATTERN.match(parts[0]) and parts[1] == "select":
            self._select(parts[0])
            return
        if path == "/api/checks":
            self._submit_json()
            return

        self._not_found()

    # ------------------------------------------------------------- страницы

    def _index_page(self, values: dict[str, str] | None = None) -> str:
        """Главная страница с формой."""
        default = {
            "ERRORS": "",
            "FULL_NAME": "",
            "INN": "",
            "BIRTH_DATE": "",
            "SALARY": "",
            "AMOUNT": "",
            "TERM": "12",
            "IS_IP_CHECKED": "",
            "IS_SZ_CHECKED": "",
            "HISTORY_OPTIONS": history_options("good"),
            "PAYMENTS": "0",
        }
        if values:
            default.update(values)
        return render(load_template("index.html"), default)

    def _show_check(self, uid: str) -> None:
        """Страница проверки по uid."""
        try:
            data = get_check(self.server.store, uid)
        except CheckNotFound:
            self._send_html(
                404,
                "<!DOCTYPE html><meta charset='utf-8'>"
                "<h1>404</h1><p>Проверка не найдена.</p>"
                "<p><a href='/'>Новая проверка</a></p>",
            )
            return

        values = {
            "UID": escape(data["uid"]),
            "CREATED": escape(data["created_at"].replace("T", " ")),
            "FULL_NAME": escape(data["client"]["full_name"]),
            "INN": escape(data["client"]["inn"]),
            "BIRTH_DATE": escape(data["client"]["birth_date"]),
            "SALARY": fmt_money(data["loan"]["salary"]),
            "AMOUNT": fmt_money(data["loan"]["amount"]),
            "TERM": str(data["loan"]["term_months"]),
            "PDN_PERCENT": fmt_percent(data["pdn"]["percent"]),
            "PDN_BAND": escape(data["pdn"]["band"]),
            "PDN_BAND_TITLE": escape(data["pdn"]["band_title"]),
            "PDN_RANGE": escape(data["pdn"]["band_range"]),
            "NEW_PAYMENT": fmt_money(data["pdn"]["new_payment"]),
            "TOTAL_PAYMENTS": fmt_money(data["pdn"]["total_payments"]),
            "MONTHLY_PAYMENTS": fmt_money(data["fns"]["monthly_payments"]),
            "STATUS": escape(data["fns"]["status_title"]),
            "CREDIT_HISTORY": escape(data["fns"]["credit_history_title"]),
            "ACTIVE_LOANS": str(data["fns"]["active_loans"]),
            "SOURCE": escape(data["fns"]["source"]),
            "DECISIONS": decisions_block(data),
            "SELECTED_BANNER": selected_banner(data),
        }
        self._send_html(200, render(load_template("result.html"), values))

    # ------------------------------------------------------------- приём

    def _form_dict(self) -> dict[str, str]:
        """Разбирает тело формы в словарь первых значений."""
        raw = self._read_body()
        return {
            key: values[0]
            for key, values in parse_qs(
                raw.decode("utf-8"), keep_blank_values=True
            ).items()
        }

    def _form_payload(self, form: dict[str, str]) -> dict[str, Any]:
        """Переводит форму в структуру запроса бэкенда."""
        return {
            "client": {
                "full_name": form.get("full_name", ""),
                "inn": form.get("inn", ""),
                "birth_date": form.get("birth_date", ""),
            },
            "loan": {
                "salary": form.get("salary", ""),
                "amount": form.get("amount", ""),
                "term_months": form.get("term_months", ""),
            },
            "mock_fns": {
                "is_ip": "is_ip" in form,
                "is_sz": "is_sz" in form,
                "credit_history": form.get("credit_history", "good"),
                "monthly_payments": form.get("monthly_payments", "0"),
            },
        }

    def _submit_form(self) -> None:
        """Приём формы с главной страницы."""
        form = self._form_dict()
        payload = self._form_payload(form)
        try:
            check = create_check(
                self.server.store, payload, fns_client=self.server.fns_client
            )
        except ValidationError as error:
            self._send_html(
                400,
                self._index_page(
                    {
                        "ERRORS": errors_block(error.errors),
                        "FULL_NAME": escape(form.get("full_name", "")),
                        "INN": escape(form.get("inn", "")),
                        "BIRTH_DATE": escape(form.get("birth_date", "")),
                        "SALARY": escape(form.get("salary", "")),
                        "AMOUNT": escape(form.get("amount", "")),
                        "TERM": escape(form.get("term_months", "")),
                        "IS_IP_CHECKED": "checked" if "is_ip" in form else "",
                        "IS_SZ_CHECKED": "checked" if "is_sz" in form else "",
                        "HISTORY_OPTIONS": history_options(
                            form.get("credit_history", "good")
                        ),
                        "PAYMENTS": escape(form.get("monthly_payments", "0")),
                    }
                ),
            )
            return
        except FnsUnavailable as error:
            self._send_html(
                502,
                "<!DOCTYPE html><meta charset='utf-8'>"
                "<h1>ФНС недоступна</h1><p>%s</p><p><a href='/'>Назад</a></p>"
                % escape(str(error)),
            )
            return
        self._redirect("/" + check.uid)

    def _submit_json(self) -> None:
        """Приём заявки от бэкенда."""
        try:
            payload = self._read_json()
        except ValueError as error:
            self._send_json(400, {"error": "invalid_json", "message": str(error)})
            return
        try:
            check = create_check(
                self.server.store, payload, fns_client=self.server.fns_client
            )
        except ValidationError as error:
            self._send_json(400, error.to_dict())
            return
        except FnsUnavailable as error:
            self._send_json(502, {"error": "fns_unavailable", "message": str(error)})
            return
        data = check.to_dict()
        data["url"] = self.server.base_url + "/" + check.uid
        self._send_json(201, data)

    def _select(self, check_uid: str) -> None:
        """Отмечает выбранное решение и возвращает на страницу проверки."""
        form = self._form_dict()
        decision_uid = form.get("decision_uid", "").strip()
        if not decision_uid:
            self._send_json(
                400,
                {"error": "invalid_payload", "message": "Не передан decision_uid"},
            )
            return
        try:
            select_decision(self.server.store, check_uid, decision_uid)
        except CheckNotFound:
            self._send_json(
                404, {"error": "not_found", "message": "Проверка не найдена"}
            )
            return
        except DecisionNotFound as error:
            self._send_json(
                400, {"error": "decision_not_found", "message": str(error)}
            )
            return
        self._redirect("/" + check_uid)


class CredFlowServer(ThreadingHTTPServer):
    """Сервер с хранилищем и клиентом ФНС."""

    daemon_threads = True

    def __init__(
        self,
        address: tuple[str, int],
        store: ApplicationStore,
        fns_client: FnsClient | None = None,
    ) -> None:
        super().__init__(address, CredFlowHandler)
        self.store = store
        self.fns_client = fns_client or MockFnsClient()
        host, port = self.server_address[0], self.server_address[1]
        self.base_url = "http://%s:%d" % (host, port)


def create_server(
    host: str,
    port: int,
    store: ApplicationStore,
    fns_client: FnsClient | None = None,
) -> CredFlowServer:
    """Создаёт сервер, но не запускает его."""
    return CredFlowServer((host, port), store, fns_client=fns_client)


def serve(server: CredFlowServer) -> None:
    """Запускает сервер и слушает до остановки."""
    print("CredFlow слушает %s" % server.base_url)
    print("Форма: %s/  (Ctrl+C для остановки)" % server.base_url)
    try:
        server.serve_forever()
    finally:
        server.server_close()
