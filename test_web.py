import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import server


class TestWebIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp_dir = tempfile.TemporaryDirectory()
        cls.orders_path = str(Path(cls.tmp_dir.name) / "test_orders.json")
        cls.prev_orders_env = os.environ.get("SHOP_ORDERS_FILE")
        os.environ["SHOP_ORDERS_FILE"] = cls.orders_path

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.StoreHandler)
        cls.port = cls.httpd.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        if cls.prev_orders_env is None:
            os.environ.pop("SHOP_ORDERS_FILE", None)
        else:
            os.environ["SHOP_ORDERS_FILE"] = cls.prev_orders_env
        cls.tmp_dir.cleanup()

    def _post_json(self, path: str, raw_body: bytes) -> tuple[int, dict]:
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=raw_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_get_index_and_js(self) -> None:
        with urllib.request.urlopen(f"{self.base_url}/", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type", ""))

        with urllib.request.urlopen(f"{self.base_url}/app.js", timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("javascript", resp.headers.get("Content-Type", ""))

    def test_get_unknown_returns_404(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base_url}/unknown", timeout=5)
        self.assertEqual(ctx.exception.code, 404)

    def test_checkout_physical_success(self) -> None:
        payload = json.dumps({
            "customer_name": "Тест Клієнт",
            "balance": 30000,
            "product_type": "laptop",
            "destination": "Центр",
        }).encode("utf-8")

        status, data = self._post_json("/api/checkout", payload)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertTrue(data["requires_delivery"])
        self.assertEqual(data["status"], "Доставлено")
        self.assertEqual(data["balance_left"], 5000.0)

    def test_checkout_digital_success(self) -> None:
        payload = json.dumps({
            "customer_name": "Цифровий Клієнт",
            "balance": 2000,
            "product_type": "antivirus",
            "destination": "Центр",
        }).encode("utf-8")

        status, data = self._post_json("/api/checkout", payload)
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertFalse(data["requires_delivery"])
        self.assertEqual(data["balance_left"], 800.0)

    def test_checkout_insufficient_balance(self) -> None:
        payload = json.dumps({
            "customer_name": "Бідний Клієнт",
            "balance": 500,
            "product_type": "laptop",
            "destination": "Вишенька",
        }).encode("utf-8")

        status, data = self._post_json("/api/checkout", payload)
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        self.assertEqual(data["status"], "Помилка оплати")

    def test_checkout_invalid_json(self) -> None:
        status, data = self._post_json("/api/checkout", b"{broken json")
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])


if __name__ == "__main__":
    unittest.main()
