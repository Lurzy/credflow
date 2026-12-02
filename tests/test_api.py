"""HTTP-интерфейс: форма, страница проверки и JSON для бэкенда."""

from __future__ import annotations

import http.client
import json
import threading
import unittest
from urllib.parse import urlencode

from credflow.api import create_server
from credflow.products import LOAN_BASE, LOAN_SZ_IP
from credflow.store import ApplicationStore

from . import payload


class ApiTests(unittest.TestCase):
    """Сервер на свободном порту в отдельном потоке."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.store = ApplicationStore(":memory:")
        cls.server = create_server("127.0.0.1", 0, cls.store)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(
            target=cls.server.serve_forever, daemon=True
        )
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.store.close()
        cls.thread.join(timeout=5)

    # ---------------------------------------------------------- помощники

    def call(
        self,
        method: str,
        path: str,
        body: bytes | None = None,
        content_type: str | None = None,
    ) -> tuple[int, bytes, dict[str, str]]:
        """Выполняет запрос и возвращает код, тело и заголовки."""
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {"Content-Type": content_type} if content_type else {}
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            data = response.read()
            return response.status, data, dict(response.getheaders())
        finally:
            connection.close()

    def post_json(self, path: str, data: object) -> tuple[int, bytes, dict[str, str]]:
        """POST с JSON."""
        return self.call(
            "POST", path, json.dumps(data).encode("utf-8"), "application/json"
        )

    def post_form(
        self, path: str, data: dict[str, str]
    ) -> tuple[int, bytes, dict[str, str]]:
        """POST с формой."""
        return self.call(
            "POST",
            path,
            urlencode(data).encode("utf-8"),
            "application/x-www-form-urlencoded",
        )

    def create(self, **kwargs: object) -> dict[str, object]:
        """Создаёт проверку через API и возвращает ответ."""
        status, body, _ = self.post_json("/api/checks", payload(**kwargs))  # type: ignore[arg-type]
        self.assertEqual(status, 201)
        return json.loads(body)

    # ---------------------------------------------------------- служебное

    def test_health(self) -> None:
        status, body, headers = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_products_catalog(self) -> None:
        status, body, _ = self.call("GET", "/api/products")
        self.assertEqual(status, 200)
        products = json.loads(body)["products"]
        self.assertEqual(len(products), 6)
        self.assertTrue(all("uid" in item for item in products))

    def test_index_page(self) -> None:
        status, body, _ = self.call("GET", "/")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("Рассчитать решение", page)
        self.assertIn("Заглушка ФНС", page)

    def test_index_links_to_api_page(self) -> None:
        _, body, _ = self.call("GET", "/")
        page = body.decode("utf-8")
        self.assertIn('href="/api"', page)
        self.assertIn("Проверить API", page)

    def test_index_has_history_modal(self) -> None:
        _, body, _ = self.call("GET", "/")
        page = body.decode("utf-8")
        self.assertIn("История проверок", page)
        self.assertIn('<dialog id="history">', page)
        self.assertIn("open-history", page)
        self.assertIn("/api/checks?limit=", page)

    def test_api_page(self) -> None:
        status, body, headers = self.call("GET", "/api")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        page = body.decode("utf-8")
        for endpoint in (
            "/api/health",
            "/api/products",
            "/api/checks",
            "/api/stats",
        ):
            self.assertIn(endpoint, page)
        self.assertIn("Проверка API", page)
        self.assertIn("<textarea", page)

    def test_api_page_with_slash(self) -> None:
        status, body, _ = self.call("GET", "/api/")
        self.assertEqual(status, 200)
        self.assertIn("Проверка API", body.decode("utf-8"))

    def test_api_page_is_not_json(self) -> None:
        _, body, headers = self.call("GET", "/api")
        self.assertIn("text/html", headers["Content-Type"])
        with self.assertRaises(json.JSONDecodeError):
            json.loads(body)

    def test_head_index(self) -> None:
        status, body, _ = self.call("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")

    def test_unknown_api_route(self) -> None:
        status, body, _ = self.call("GET", "/api/nothing")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], "not_found")

    def test_unknown_page(self) -> None:
        status, _, _ = self.call("GET", "/nothing")
        self.assertEqual(status, 404)

    def test_put_not_allowed(self) -> None:
        status, body, _ = self.call("PUT", "/api/checks")
        self.assertEqual(status, 405)
        self.assertEqual(json.loads(body)["error"], "method_not_allowed")

    # ---------------------------------------------------------- проверки

    def test_create_check(self) -> None:
        data = self.create()
        self.assertEqual(len(data["uid"]), 32)
        self.assertIn(data["uid"], data["url"])
        self.assertEqual(data["pdn"]["band"], "low")
        self.assertEqual(len(data["decisions"]), 1)
        self.assertEqual(data["decisions"][0]["uid"], LOAN_BASE.uid)

    def test_get_check(self) -> None:
        created = self.create()
        status, body, _ = self.call("GET", "/api/checks/" + created["uid"])
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["uid"], created["uid"])

    def test_get_unknown_check(self) -> None:
        status, body, _ = self.call("GET", "/api/checks/" + "a" * 32)
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"], "not_found")

    def test_high_pdn_returns_three(self) -> None:
        data = self.create(salary="25000", term=6)
        self.assertEqual(len(data["decisions"]), 3)

    def test_business_client_gets_sz_product(self) -> None:
        data = self.create(is_ip=True)
        self.assertEqual(data["decisions"][0]["uid"], LOAN_SZ_IP.uid)

    def test_validation_error(self) -> None:
        bad = payload()
        bad["client"]["inn"] = "7707083894"
        status, body, _ = self.post_json("/api/checks", bad)
        self.assertEqual(status, 400)
        error = json.loads(body)
        self.assertEqual(error["error"], "validation_error")
        self.assertIn("client.inn", error["fields"])

    def test_invalid_json(self) -> None:
        status, body, _ = self.call(
            "POST", "/api/checks", b"{oops", "application/json"
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid_json")

    def test_empty_body(self) -> None:
        status, body, _ = self.call("POST", "/api/checks", b"", "application/json")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid_json")

    def test_list_checks(self) -> None:
        self.create()
        status, body, _ = self.call("GET", "/api/checks?limit=5")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertGreaterEqual(data["total"], 1)
        self.assertLessEqual(len(data["items"]), 5)

    def test_list_bad_limit(self) -> None:
        status, body, _ = self.call("GET", "/api/checks?limit=0")
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid_query")

    def test_stats(self) -> None:
        self.create()
        status, body, _ = self.call("GET", "/api/stats")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertIn("by_band", data)
        self.assertGreaterEqual(data["total"], 1)

    # ---------------------------------------------------------- страницы

    def test_check_page(self) -> None:
        created = self.create(salary="25000", term=6)
        status, body, _ = self.call("GET", "/" + created["uid"])
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("Загрузить справку о доходах", page)
        self.assertIn("Оформить банкротство", page)
        self.assertIn(created["decisions"][0]["uid"], page)
        self.assertIn('action="/%s/select"' % created["uid"], page)

    def test_check_page_unknown(self) -> None:
        status, _, _ = self.call("GET", "/" + "b" * 32)
        self.assertEqual(status, 404)

    def test_form_redirects_to_check(self) -> None:
        form = {
            "full_name": "Петров Пётр Петрович",
            "inn": "500100732259",
            "birth_date": "1985-03-12",
            "salary": "85000",
            "amount": "300000",
            "term_months": "12",
            "credit_history": "good",
            "monthly_payments": "0",
        }
        status, _, headers = self.post_form("/check", form)
        self.assertEqual(status, 303)
        location = headers["Location"]
        self.assertRegex(location, r"^/[0-9a-f]{32}$")
        page_status, page, _ = self.call("GET", location)
        self.assertEqual(page_status, 200)
        self.assertIn("Петров Пётр Петрович", page.decode("utf-8"))

    def test_form_with_checkboxes(self) -> None:
        form = {
            "full_name": "Сидоров Сидор Сидорович",
            "inn": "7707083893",
            "birth_date": "1980-01-01",
            "salary": "85000",
            "amount": "300000",
            "term_months": "12",
            "is_sz": "on",
        }
        status, _, headers = self.post_form("/check", form)
        self.assertEqual(status, 303)
        _, page, _ = self.call("GET", headers["Location"])
        self.assertIn("Самозанятый", page.decode("utf-8"))
        self.assertIn(LOAN_SZ_IP.title, page.decode("utf-8"))

    def test_form_error_stays_on_index(self) -> None:
        form = {
            "full_name": "Иванов Иван Иванович",
            "inn": "123",
            "birth_date": "1990-05-17",
            "salary": "85000",
            "amount": "300000",
            "term_months": "12",
        }
        status, body, _ = self.post_form("/check", form)
        self.assertEqual(status, 400)
        self.assertIn("Проверьте поля", body.decode("utf-8"))

    def test_select_decision(self) -> None:
        created = self.create(salary="25000", term=6)
        decision_uid = created["decisions"][1]["uid"]
        status, _, headers = self.post_form(
            "/%s/select" % created["uid"], {"decision_uid": decision_uid}
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], "/" + created["uid"])
        _, page, _ = self.call("GET", "/" + created["uid"])
        self.assertIn("Выбрано решение", page.decode("utf-8"))

    def test_select_foreign_decision(self) -> None:
        created = self.create()
        status, body, _ = self.post_form(
            "/%s/select" % created["uid"], {"decision_uid": LOAN_SZ_IP.uid}
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "decision_not_found")

    def test_select_without_uid(self) -> None:
        created = self.create()
        status, body, _ = self.post_form("/%s/select" % created["uid"], {})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid_payload")


if __name__ == "__main__":
    unittest.main()
