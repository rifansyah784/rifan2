import hashlib
import hmac
import json
import math
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8000
DB_PATH = ROOT / "ruangbaja.sqlite3"
SESSION_COOKIE = "ruangbaja_session"
SESSIONS = {}

PRODUCTS = {
    "jendela": {
        "name": "Jendela aluminium + kaca",
        "price_per_m2": 850_000,
        "unit": "m²",
    },
    "pintu": {
        "name": "Pintu aluminium + kaca",
        "price_per_m2": 1_250_000,
        "unit": "m²",
    },
    "partisi": {
        "name": "Partisi aluminium + kaca",
        "price_per_m2": 1_100_000,
        "unit": "m²",
    },
    "etalase": {
        "name": "Etalase aluminium + kaca",
        "price_per_m2": 1_300_000,
        "unit": "m²",
    },
    "pagar": {
        "name": "Pagar besi",
        "price_per_m2": 1_100_000,
        "unit": "m²",
    },
    "teralis": {
        "name": "Teralis besi",
        "price_per_m2": 750_000,
        "unit": "m²",
    },
}
ALUMINIUM_PRODUCTS = {"jendela", "pintu", "partisi", "etalase"}
GLASS_TYPES = {"Kaca bening", "Kaca es", "Kaca tempered"}
FRAME_COLORS = {"Hitam", "Putih", "Cokelat", "Custom (konsultasi)"}
DEFAULT_ACCOUNTS = {
    "admin": ("admin", "RUANGBAJA_ADMIN_PASSWORD", "AdminRuangBaja2026!"),
    "kasir": ("cashier", "RUANGBAJA_KASIR_PASSWORD", "KasirRuangBaja2026!"),
}


@contextmanager
def _connect_database():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, 200_000
    )
    return f"{salt.hex()}:{password_hash.hex()}"


def _verify_password(password, stored_hash):
    salt_hex, expected_hash = stored_hash.split(":", 1)
    actual_hash = _hash_password(password, bytes.fromhex(salt_hex)).split(":", 1)[1]
    return hmac.compare_digest(actual_hash, expected_hash)


def initialize_database():
    """Create dashboard tables and seed default products and accounts."""
    with _connect_database() as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS products (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                price_per_m2 INTEGER NOT NULL,
                unit TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                role TEXT NOT NULL,
                password_hash TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_type TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                amount INTEGER NOT NULL,
                transaction_date TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )

        for product_id, product in PRODUCTS.items():
            connection.execute(
                """INSERT OR IGNORE INTO products (id, name, price_per_m2, unit)
                   VALUES (?, ?, ?, ?)""",
                (
                    product_id,
                    product["name"],
                    product["price_per_m2"],
                    product["unit"],
                ),
            )
        for username, (role, env_name, default_password) in DEFAULT_ACCOUNTS.items():
            password = os.environ.get(env_name) or default_password
            if len(password) < 12:
                raise ValueError(f"Kata sandi awal untuk {username} minimal 12 karakter.")
            connection.execute(
                """INSERT OR IGNORE INTO users (username, role, password_hash)
                   VALUES (?, ?, ?)""",
                (
                    username,
                    role,
                    _hash_password(password),
                ),
            )

        for product in connection.execute(
            "SELECT id, name, price_per_m2, unit FROM products"
        ):
            PRODUCTS[product["id"]] = {
                "name": product["name"],
                "price_per_m2": product["price_per_m2"],
                "unit": product["unit"],
            }


def validate_price(payload):
    if not isinstance(payload, dict):
        raise ValueError("Data harga tidak valid.")
    price = payload.get("price_per_m2")
    if isinstance(price, bool) or not isinstance(price, (int, float)):
        raise ValueError("Harga harus berupa angka.")
    if isinstance(price, float) and (
        not math.isfinite(price) or not price.is_integer()
    ):
        raise ValueError("Harga harus berupa bilangan bulat yang valid.")
    if not 1 <= price <= 1_000_000_000:
        raise ValueError("Harga harus antara Rp1 dan Rp1.000.000.000.")
    return int(price)


def validate_transaction(payload):
    if not isinstance(payload, dict):
        raise ValueError("Data transaksi tidak valid.")

    transaction_type = payload.get("type")
    if not isinstance(transaction_type, str) or transaction_type not in {
        "income",
        "expense",
    }:
        raise ValueError("Jenis transaksi harus pemasukan atau pengeluaran.")

    category = payload.get("category")
    description = payload.get("description")
    if (
        not isinstance(category, str)
        or not category.strip()
        or len(category.strip()) > 60
    ):
        raise ValueError("Kategori wajib diisi (maksimal 60 karakter).")
    if (
        not isinstance(description, str)
        or not description.strip()
        or len(description.strip()) > 160
    ):
        raise ValueError("Keterangan wajib diisi (maksimal 160 karakter).")

    amount = payload.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise ValueError("Nominal harus berupa angka.")
    if isinstance(amount, float) and (
        not math.isfinite(amount) or not amount.is_integer()
    ):
        raise ValueError("Nominal harus berupa bilangan bulat yang valid.")
    if not 1 <= amount <= 1_000_000_000_000:
        raise ValueError("Nominal harus antara Rp1 dan Rp1.000.000.000.000.")

    transaction_date = payload.get("date")
    if not isinstance(transaction_date, str):
        raise ValueError("Tanggal transaksi tidak valid.")
    try:
        date.fromisoformat(transaction_date)
    except ValueError:
        raise ValueError("Tanggal transaksi tidak valid.") from None

    return {
        "type": transaction_type,
        "category": category.strip(),
        "description": description.strip(),
        "amount": int(amount),
        "date": transaction_date,
    }


def _request_payload(handler, max_length=4096):
    try:
        content_length = int(handler.headers.get("Content-Length", "0"))
        if not 1 <= content_length <= max_length:
            raise ValueError("Data permintaan kosong atau terlalu besar.")
        return json.loads(handler.rfile.read(content_length))
    except (ValueError, json.JSONDecodeError):
        raise ValueError("Data permintaan tidak valid.") from None


def calculate_quote(payload):
    """Validate calculator input and return an itemized price estimate."""
    if not isinstance(payload, dict):
        raise ValueError("Data kalkulator tidak valid.")

    product_id = payload.get("product")
    if not isinstance(product_id, str) or product_id not in PRODUCTS:
        raise ValueError("Silakan pilih produk yang tersedia.")

    try:
        if any(
            isinstance(payload.get(key), bool)
            for key in ("width_mm", "height_mm", "quantity")
        ):
            raise ValueError
        width_mm = float(payload.get("width_mm"))
        height_mm = float(payload.get("height_mm"))
        quantity_value = float(payload.get("quantity"))
    except (TypeError, ValueError):
        raise ValueError("Ukuran dan jumlah harus berupa angka.") from None

    if not all(math.isfinite(value) for value in (width_mm, height_mm, quantity_value)):
        raise ValueError("Ukuran harus berupa angka yang valid.")
    if not 100 <= width_mm <= 20_000 or not 100 <= height_mm <= 20_000:
        raise ValueError("Lebar dan tinggi harus antara 100 sampai 20.000 mm.")
    if not quantity_value.is_integer():
        raise ValueError("Jumlah harus berupa bilangan bulat.")
    quantity = int(quantity_value)
    if not 1 <= quantity <= 100:
        raise ValueError("Jumlah harus antara 1 sampai 100 unit.")

    product = PRODUCTS[product_id]
    glass_type = payload.get("glass_type", "")
    frame_color = payload.get("frame_color", "")
    if product_id in ALUMINIUM_PRODUCTS:
        if (
            not isinstance(glass_type, str)
            or glass_type not in GLASS_TYPES
            or not isinstance(frame_color, str)
            or frame_color not in FRAME_COLORS
        ):
            raise ValueError("Silakan pilih variasi kaca dan warna rangka.")
    else:
        glass_type = ""
        frame_color = ""

    area_per_item = width_mm * height_mm / 1_000_000
    subtotal = round(area_per_item * product["price_per_m2"] * quantity)
    return {
        "product": product["name"],
        "glass_type": glass_type,
        "frame_color": frame_color,
        "area_per_item": round(area_per_item, 2),
        "quantity": quantity,
        "price_per_m2": product["price_per_m2"],
        "subtotal": subtotal,
        "total": subtotal,
    }


class CatalogHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/products":
            products = [
                {
                    "id": product_id,
                    "name": product["name"],
                    "price_per_m2": product["price_per_m2"],
                    "unit": product["unit"],
                }
                for product_id, product in PRODUCTS.items()
            ]
            self._send_json(200, {"products": products})
            return
        if path == "/api/session":
            session = self._get_session()
            self._send_json(
                200,
                {"user": {"username": session[0], "role": session[1]}}
                if session
                else {"user": None},
            )
            return
        if path == "/api/admin/transactions":
            if not self._require_role("admin"):
                return
            with _connect_database() as connection:
                transactions = [
                    dict(row)
                    for row in connection.execute(
                        """SELECT id, transaction_type AS type, category, description,
                                  amount, transaction_date AS date, created_by
                           FROM transactions ORDER BY transaction_date DESC, id DESC
                           LIMIT 200"""
                    )
                ]
                summary = connection.execute(
                    """SELECT
                       COALESCE(SUM(CASE WHEN transaction_type = 'income'
                                            THEN amount ELSE 0 END), 0) AS income,
                       COALESCE(SUM(CASE WHEN transaction_type = 'expense'
                                            THEN amount ELSE 0 END), 0) AS expense
                       FROM transactions"""
                ).fetchone()
            self._send_json(
                200,
                {"transactions": transactions, "summary": dict(summary)},
            )
            return
        super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/login":
            try:
                payload = _request_payload(self, 2048)
                username = payload.get("username") if isinstance(payload, dict) else None
                password = payload.get("password") if isinstance(payload, dict) else None
                if not isinstance(username, str) or not isinstance(password, str):
                    raise ValueError("Username dan kata sandi wajib diisi.")
                with _connect_database() as connection:
                    user = connection.execute(
                        "SELECT username, role, password_hash FROM users WHERE username = ?",
                        (username.strip(),),
                    ).fetchone()
                if not user or not _verify_password(password, user["password_hash"]):
                    self._send_json(401, {"error": "Username atau kata sandi salah."})
                    return
            except ValueError as error:
                self._send_json(400, {"error": str(error)})
                return

            session_id = secrets.token_urlsafe(32)
            SESSIONS[session_id] = (user["username"], user["role"])
            self._send_json(
                200,
                {"user": {"username": user["username"], "role": user["role"]}},
                cookie=f"{SESSION_COOKIE}={session_id}; Path=/; HttpOnly; SameSite=Strict",
            )
            return

        if path == "/api/admin/transactions":
            if not self._require_role("admin"):
                return
            try:
                payload = validate_transaction(_request_payload(self))
            except ValueError as error:
                self._send_json(400, {"error": str(error)})
                return
            session = self._get_session()
            with _connect_database() as connection:
                cursor = connection.execute(
                    """INSERT INTO transactions
                       (transaction_type, category, description, amount,
                        transaction_date, created_by, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        payload["type"],
                        payload["category"],
                        payload["description"],
                        payload["amount"],
                        payload["date"],
                        session[0],
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                payload["id"] = cursor.lastrowid
                payload["created_by"] = session[0]
            self._send_json(201, payload)
            return

        if path != "/api/calculate":
            self._send_json(404, {"error": "Alamat tidak ditemukan."})
            return

        try:
            result = calculate_quote(_request_payload(self))
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return

        self._send_json(200, result)

    def do_PUT(self):
        path_parts = urlparse(self.path).path.strip("/").split("/")
        if len(path_parts) != 4 or path_parts[:3] != ["api", "admin", "products"]:
            self._send_json(404, {"error": "Alamat tidak ditemukan."})
            return
        if not self._require_role("admin", "cashier"):
            return
        product_id = path_parts[3]
        if product_id not in PRODUCTS:
            self._send_json(404, {"error": "Produk tidak ditemukan."})
            return
        try:
            price = validate_price(_request_payload(self))
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return

        with _connect_database() as connection:
            connection.execute(
                "UPDATE products SET price_per_m2 = ? WHERE id = ?",
                (price, product_id),
            )
        PRODUCTS[product_id]["price_per_m2"] = price
        self._send_json(200, {"id": product_id, "price_per_m2": price})

    def do_DELETE(self):
        if urlparse(self.path).path != "/api/logout":
            self._send_json(404, {"error": "Alamat tidak ditemukan."})
            return
        session_id = self._session_id()
        if session_id:
            SESSIONS.pop(session_id, None)
        self._send_json(
            200,
            {"message": "Anda telah keluar."},
            cookie=f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0",
        )

    def _session_id(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except (CookieError, ValueError):
            return None
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _get_session(self):
        session_id = self._session_id()
        return SESSIONS.get(session_id) if session_id else None

    def _require_role(self, *roles):
        session = self._get_session()
        if not session:
            self._send_json(401, {"error": "Silakan masuk terlebih dahulu."})
            return False
        if session[1] not in roles:
            self._send_json(403, {"error": "Anda tidak memiliki akses ke fitur ini."})
            return False
        return True

    def _send_json(self, status, data, cookie=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    initialize_database()
    server = ThreadingHTTPServer((HOST, PORT), CatalogHandler)
    print(f"Website siap di http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
    finally:
        server.server_close()
