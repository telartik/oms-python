import json
import os
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from checkout_service import CheckoutService
from customer import Customer
from delivery import DeliveryGraph
from logger_config import setup_logger
from order import Order
from payment import Payment
from product import DigitalProduct, PhysicalProduct
from storage import ConsoleNotifier, JsonOrderRepository

BASE_DIR = Path(__file__).parent
logger = setup_logger(name="online_store_web", log_file="shop.log")

city_map = DeliveryGraph()
city_map.add_edge("Склад", "Центр", 5.0)
city_map.add_edge("Склад", "Вишенька", 9.2)
city_map.add_edge("Склад", "Поділля", 6.5)
city_map.add_edge("Склад", "Замостя", 4.0)


def get_orders_file() -> str:
    return os.environ.get("SHOP_ORDERS_FILE", str(BASE_DIR / "orders.json"))


def build_product(product_type: str):
    if product_type == "antivirus":
        return DigitalProduct(
            name="Антивірус Pro (1 рік)",
            price=1200.0,
            category="Програмне забезпечення",
            product_id=201,
            brand="CyberGuard",
            license_key="CG-2026-X9K4-8821",
            file_size_mb=420.0,
        )
    return PhysicalProduct(
        name="Ноутбук Lenovo",
        price=25000.0,
        category="Електроніка",
        product_id=101,
        brand="Lenovo",
        stock_quantity=5,
        weight_kg=1.8,
    )


class StoreHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        logger.info("HTTP %s - %s", self.address_string(), format % args)

    def _send_json(self, status_code: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)
        logger.info("Відповідь %s %s -> %d", self.command, self.path, status_code)

    def _send_file(self, filename: str, content_type: str) -> None:
        file_path = BASE_DIR / filename
        if not file_path.exists():
            logger.warning("Файл не знайдено: %s", file_path)
            self.send_error(404, "File not found")
            return
        raw = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            self._send_file("index.html", "text/html; charset=utf-8")
        elif self.path == "/app.js":
            self._send_file("app.js", "application/javascript; charset=utf-8")
        elif self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            logger.warning("Невідомий GET-маршрут: %s", self.path)
            self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        if self.path != "/api/checkout":
            logger.warning("Невідомий POST-маршрут: %s", self.path)
            self.send_error(404, "Not Found")
            return

        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length)

        try:
            data = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Отримано некоректний JSON у POST /api/checkout")
            self._send_json(400, {"ok": False, "error": "Некоректний JSON у запиті"})
            return

        try:
            full_name = str(data.get("customer_name", "Гість Магазину")).strip() or "Гість Магазину"
            parts = full_name.split(" ", 1)
            name = parts[0]
            surname = parts[1] if len(parts) > 1 else ""

            balance = float(data.get("balance", 0))
            product_type = str(data.get("product_type", "laptop"))
            destination = str(data.get("destination", "Центр"))

            logger.info(
                "POST /api/checkout | клієнт='%s' | товар='%s' | баланс=%.2f | район='%s'",
                full_name,
                product_type,
                balance,
                destination,
            )

            product = build_product(product_type)
            customer = Customer(
                name=name,
                surname=surname,
                phone="+380970000000",
                address=f"м. Вінниця, район {destination}",
                balance=balance,
            )

            order_id = int(time.time() * 1000) % 1_000_000_000
            order = Order(
                order_id=order_id,
                customer=customer,
                products=[product],
                order_date=date.today().strftime("%d.%m.%Y"),
            )
            order.calculate_total()
            payment = Payment(1, order, order.total_price, method="Web / Баланс")

            repository = JsonOrderRepository(file_path=get_orders_file(), logger=logger)
            notifier = ConsoleNotifier(logger=logger)
            service = CheckoutService(repository=repository, notifier=notifier, logger=logger)

            ok = service.process_order(
                order=order,
                payment=payment,
                city_map=city_map,
                start_point="Склад",
                destination=destination,
                courier="Нова Пошта",
            )

            self._send_json(
                200 if ok else 400,
                {
                    "ok": ok,
                    "order_id": order.order_id,
                    "product": product.name,
                    "requires_delivery": product.requires_delivery(),
                    "total_price": order.total_price,
                    "status": order.status,
                    "balance_left": customer.balance,
                },
            )
        except (TypeError, ValueError) as exc:
            logger.warning("Помилка валідації запиту /api/checkout: %s", exc)
            self._send_json(400, {"ok": False, "error": "Некоректні дані запиту"})
        except Exception:
            logger.exception("Непередбачена помилка під час обробки /api/checkout")
            self._send_json(500, {"ok": False, "error": "Внутрішня помилка сервера"})


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), StoreHandler)
    logger.info("Сервер запущено: http://%s:%d", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Сервер зупинено")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server()
