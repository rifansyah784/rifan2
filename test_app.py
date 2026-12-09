import http.cookiejar
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import app
from app import CatalogHandler, calculate_quote, validate_price, validate_transaction


class DashboardApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_db_path = app.DB_PATH
        cls.original_products = {
            product_id: product.copy() for product_id, product in app.PRODUCTS.items()
        }
        cls.temp_directory = tempfile.TemporaryDirectory()
        app.DB_PATH = Path(cls.temp_directory.name) / "test.sqlite3"
        app.SESSIONS.clear()
        app.initialize_database()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), CatalogHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever)
        cls.server_thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server_thread.join()
        cls.server.server_close()
        app.DB_PATH = cls.original_db_path
        app.PRODUCTS.clear()
        app.PRODUCTS.update(cls.original_products)
        app.SESSIONS.clear()
        cls.temp_directory.cleanup()

    def setUp(self):
        cookie_jar = http.cookiejar.CookieJar()
        self.client = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(cookie_jar)
        )

    def request(self, path, method="GET", payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        return self.client.open(request)

    def login(self, username, password):
        return self.request(
            "/api/login",
            "POST",
            {"username": username, "password": password},
        )

    def test_cashier_can_change_prices_but_cannot_add_transactions(self):
        self.login("kasir", "KasirRuangBaja2026!")
        response = self.request(
            "/api/admin/products/jendela",
            "PUT",
            {"price_per_m2": 900_000},
        )
        self.assertEqual(json.loads(response.read())["price_per_m2"], 900_000)
        products = json.loads(self.request("/api/products").read())["products"]
        window = next(product for product in products if product["id"] == "jendela")
        self.assertEqual(window["price_per_m2"], 900_000)
        quote = json.loads(
            self.request(
                "/api/calculate",
                "POST",
                {
                    "product": "jendela",
                    "width_mm": 1000,
                    "height_mm": 1000,
                    "quantity": 1,
                    "glass_type": "Kaca bening",
                    "frame_color": "Hitam",
                },
            ).read()
        )
        self.assertEqual(quote["price_per_m2"], 900_000)

        with self.assertRaises(urllib.error.HTTPError) as error:
            self.request(
                "/api/admin/transactions",
                "POST",
                {
                    "type": "expense",
                    "category": "Belanja bahan pokok",
                    "description": "Pembelian aluminium",
                    "amount": 500_000,
                    "date": "2026-12-02",
                },
            )
        self.assertEqual(error.exception.code, 403)

    def test_admin_can_record_material_expense(self):
        self.login("admin", "AdminRuangBaja2026!")
        self.request(
            "/api/admin/transactions",
            "POST",
            {
                "type": "expense",
                "category": "Belanja bahan pokok",
                "description": "Pembelian kaca",
                "amount": 275_000,
                "date": "2026-12-02",
            },
        )
        self.request(
            "/api/admin/transactions",
            "POST",
            {
                "type": "income",
                "category": "Penjualan",
                "description": "Pelunasan pesanan",
                "amount": 400_000,
                "date": "2026-12-02",
            },
        )

        result = json.loads(self.request("/api/admin/transactions").read())
        self.assertEqual(result["summary"]["income"], 400_000)
        self.assertEqual(result["summary"]["expense"], 275_000)
        self.assertTrue(
            all(transaction["created_by"] == "admin" for transaction in result["transactions"])
        )

    def test_rejects_fractional_and_invalid_finance_values(self):
        with self.assertRaisesRegex(ValueError, "bilangan bulat"):
            validate_price({"price_per_m2": 123.5})
        with self.assertRaisesRegex(ValueError, "Kategori"):
            validate_transaction(
                {
                    "type": "expense",
                    "category": " ",
                    "description": "Beli material",
                    "amount": 100,
                    "date": "2026-12-02",
                }
            )
        with self.assertRaisesRegex(ValueError, "Nominal"):
            validate_transaction(
                {
                    "type": "income",
                    "category": "Penjualan",
                    "description": "Pesanan",
                    "amount": 10.5,
                    "date": "2026-12-02",
                }
            )


class CalculateQuoteTests(unittest.TestCase):
    def test_calculates_area_price_and_quantity(self):
        quote = calculate_quote(
            {
                "product": "jendela",
                "width_mm": 1200,
                "height_mm": 1500,
                "quantity": 2,
                "glass_type": "Kaca es",
                "frame_color": "Hitam",
            }
        )

        self.assertEqual(quote["area_per_item"], 1.8)
        self.assertEqual(quote["price_per_m2"], 850_000)
        self.assertEqual(quote["total"], 3_060_000)
        self.assertEqual(quote["glass_type"], "Kaca es")
        self.assertEqual(quote["frame_color"], "Hitam")

    def test_rejects_unknown_product(self):
        with self.assertRaisesRegex(ValueError, "pilih produk"):
            calculate_quote(
                {
                    "product": "tidak-ada",
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 1,
                }
            )

    def test_rejects_out_of_range_dimensions_and_quantity(self):
        with self.assertRaisesRegex(ValueError, "Lebar dan tinggi"):
            calculate_quote(
                {
                    "product": "jendela",
                    "width_mm": 99,
                    "height_mm": 1500,
                    "quantity": 1,
                }
            )
        with self.assertRaisesRegex(ValueError, "Jumlah"):
            calculate_quote(
                {
                    "product": "jendela",
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 101,
                }
            )

    def test_rejects_fractional_quantity_and_non_string_product(self):
        with self.assertRaisesRegex(ValueError, "bilangan bulat"):
            calculate_quote(
                {
                    "product": "jendela",
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 1.5,
                }
            )
        with self.assertRaisesRegex(ValueError, "pilih produk"):
            calculate_quote(
                {
                    "product": [],
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 1,
                }
            )

    def test_requires_supported_aluminium_variants(self):
        with self.assertRaisesRegex(ValueError, "variasi kaca"):
            calculate_quote(
                {
                    "product": "jendela",
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 1,
                    "glass_type": "Kaca ajaib",
                    "frame_color": "Hitam",
                }
            )
        with self.assertRaisesRegex(ValueError, "variasi kaca"):
            calculate_quote(
                {
                    "product": "jendela",
                    "width_mm": 1200,
                    "height_mm": 1500,
                    "quantity": 1,
                    "glass_type": [],
                    "frame_color": "Hitam",
                }
            )

    def test_iron_products_do_not_include_glass_variants(self):
        quote = calculate_quote(
            {
                "product": "pagar",
                "width_mm": 2000,
                "height_mm": 1200,
                "quantity": 1,
            }
        )

        self.assertEqual(quote["glass_type"], "")
        self.assertEqual(quote["frame_color"], "")


if __name__ == "__main__":
    unittest.main()
