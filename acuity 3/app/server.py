import json
import mimetypes
import sqlite3
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import config
from .analytics import dashboard_summary
from .database import connect, initialize_database
from .goods import add_competitor_price, create_user_goods, goods_types, list_user_goods
from .optimization import audit, generate_recommendations, run_simulation
from .security import (
    expired_session_cookie,
    hash_password,
    iso_now,
    new_token,
    parse_cookies,
    parse_iso,
    response_security_headers,
    session_cookie,
    token_digest,
    utc_now,
    verify_password,
)


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class AcuityHandler(BaseHTTPRequestHandler):
    server_version = "AcuityServer/1.0"

    def do_OPTIONS(self):
        self.send_response(204)
        for key, value in response_security_headers().items():
            if key != "Content-Type":
                self.send_header(key, value)
        self.send_header("Allow", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-CSRF-Token")
        self.end_headers()

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    def dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path.startswith("/api/"):
                self.handle_api(method, path, parse_qs(parsed.query))
                return
            if method != "GET":
                raise HttpError(405, "Method not allowed")
            self.serve_static(path)
        except HttpError as exc:
            self.send_json(exc.status, {"error": exc.message})
        except json.JSONDecodeError:
            self.send_json(400, {"error": "Malformed JSON payload"})
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})
        except Exception as exc:
            self.send_json(500, {"error": "Internal server error", "detail": str(exc)})

    def handle_api(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        client_ip = self.client_address[0]
        if not self.server.rate_limiter.allow(f"{client_ip}:global", 180, 60):
            raise HttpError(429, "Too many requests")

        if path == "/api/auth/login" and method == "POST":
            self.login(client_ip)
            return
        if path == "/api/auth/signup" and method == "POST":
            self.signup(client_ip)
            return
        if path == "/api/auth/me" and method == "GET":
            self.me()
            return

        with connect() as conn:
            user, session = self.require_auth(conn)

            if path == "/api/auth/logout" and method == "POST":
                self.require_csrf(session)
                conn.execute("UPDATE sessions SET revoked_at = ? WHERE id = ?", (iso_now(), session["id"]))
                audit(conn, user["id"], "auth.logout", client_ip, {})
                self.send_json(200, {"ok": True}, {"Set-Cookie": expired_session_cookie()})
                return

            if path == "/api/dashboard" and method == "GET":
                self.send_json(200, dashboard_summary(conn))
                return

            if path == "/api/products" and method == "GET":
                self.send_json(200, {"products": self.products(conn)})
                return

            if path == "/api/goods/types" and method == "GET":
                self.send_json(200, {"types": goods_types(conn)})
                return

            if path == "/api/goods" and method == "GET":
                self.send_json(200, {"goods": list_user_goods(conn, user["id"])})
                return

            if path == "/api/goods" and method == "POST":
                self.require_csrf(session)
                item = create_user_goods(conn, user["id"], self.read_json())
                audit(conn, user["id"], "goods.created", client_ip, {"goodsId": item["id"], "sku": item["sku"]})
                self.send_json(201, {"item": item})
                return

            if path == "/api/goods/competitors" and method == "POST":
                self.require_csrf(session)
                item = add_competitor_price(conn, user["id"], self.read_json())
                audit(conn, user["id"], "goods.competitor_added", client_ip, {"goodsId": item["id"]})
                self.send_json(201, {"item": item})
                return

            if path == "/api/recommendations" and method == "GET":
                risk_tolerance = self.query_float(query, "riskTolerance", 0.45, 0, 1)
                strategy = self.query_text(query, "strategy", "balanced", {"balanced", "growth", "margin"})
                items = generate_recommendations(conn, user["id"], risk_tolerance=risk_tolerance, strategy=strategy)
                audit(conn, user["id"], "recommendations.generated", client_ip, {"count": len(items), "strategy": strategy})
                self.send_json(200, {"recommendations": items})
                return

            if path == "/api/simulations" and method == "POST":
                self.require_csrf(session)
                payload = self.read_json()
                result = run_simulation(conn, user["id"], payload)
                audit(conn, user["id"], "simulation.created", client_ip, {"simulationId": result["simulationId"]})
                self.send_json(201, result)
                return

            if path == "/api/feedback" and method == "POST":
                self.require_csrf(session)
                result = self.feedback(conn, user["id"])
                audit(conn, user["id"], "feedback.recorded", client_ip, {"productId": result["productId"]})
                self.send_json(201, result)
                return

            if path == "/api/audit" and method == "GET":
                if "admin" not in user["roles"]:
                    raise HttpError(403, "Admin role required")
                self.send_json(200, {"events": self.audit_events(conn)})
                return

        raise HttpError(404, "Route not found")

    def signup(self, client_ip: str) -> None:
        if not self.server.rate_limiter.allow(f"{client_ip}:signup", 4, 15 * 60):
            raise HttpError(429, "Too many signup attempts")
        payload = self.read_json()
        email = str(payload.get("email", "")).strip().lower()
        full_name = str(payload.get("fullName", "")).strip()[:120]
        password = str(payload.get("password", ""))
        if not email or "@" not in email:
            raise HttpError(400, "A valid email is required")
        if not full_name:
            raise HttpError(400, "Full name is required")
        if len(password) < 10 or not any(ch.isdigit() for ch in password) or not any(ch.isalpha() for ch in password):
            raise HttpError(400, "Password must be at least 10 characters and include letters and numbers")

        with connect() as conn:
            salt, password_hash = hash_password(password)
            try:
                cursor = conn.execute(
                    """
                    INSERT INTO users(email, password_hash, password_salt, full_name, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (email, password_hash, salt, full_name, iso_now()),
                )
            except sqlite3.IntegrityError as exc:
                raise HttpError(409, "An account with this email already exists") from exc
            user_id = cursor.lastrowid
            analyst_role = conn.execute("SELECT id FROM roles WHERE name = ?", ("analyst",)).fetchone()
            if analyst_role:
                conn.execute("INSERT INTO user_roles(user_id, role_id) VALUES (?, ?)", (user_id, analyst_role["id"]))
            audit(conn, user_id, "auth.signup", client_ip, {"email": email})
            self.create_session_response(conn, user_id, client_ip, status=201)

    def login(self, client_ip: str) -> None:
        if not self.server.rate_limiter.allow(f"{client_ip}:login", 6, 15 * 60):
            raise HttpError(429, "Too many login attempts")
        payload = self.read_json()
        email = str(payload.get("email", "")).strip().lower()
        password = str(payload.get("password", ""))
        if not email or not password:
            raise HttpError(400, "Email and password are required")

        with connect() as conn:
            user = conn.execute(
                """
                SELECT id, email, full_name, password_hash, password_salt, is_active
                FROM users
                WHERE email = ?
                """,
                (email,),
            ).fetchone()
            if not user or not user["is_active"] or not verify_password(password, user["password_salt"], user["password_hash"]):
                audit(conn, user["id"] if user else None, "auth.failed", client_ip, {"email": email})
                raise HttpError(401, "Invalid credentials")

            audit(conn, user["id"], "auth.login", client_ip, {})
            self.create_session_response(conn, user["id"], client_ip, status=200)

    def create_session_response(self, conn, user_id: int, client_ip: str, status: int) -> None:
        user = conn.execute(
            "SELECT id, email, full_name FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        session_token = new_token()
        csrf_token = new_token()
        now = utc_now()
        expires_at = (now + timedelta(seconds=config.SESSION_TTL_SECONDS)).isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT INTO sessions(
                user_id, token_hash, csrf_token_hash, user_agent, ip_address,
                expires_at, created_at, last_seen_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                token_digest(session_token),
                token_digest(csrf_token),
                self.headers.get("User-Agent", "")[:240],
                client_ip,
                expires_at,
                iso_now(),
                iso_now(),
            ),
        )
        roles = self.user_roles(conn, user_id)
        self.send_json(
            status,
            {
                "user": {
                    "id": user["id"],
                    "email": user["email"],
                    "fullName": user["full_name"],
                    "roles": roles,
                },
                "csrfToken": csrf_token,
            },
            {"Set-Cookie": session_cookie(session_token, config.SESSION_TTL_SECONDS)},
        )

    def me(self) -> None:
        with connect() as conn:
            user, session = self.authenticate(conn)
            if not user:
                self.send_json(200, {"authenticated": False})
                return
            csrf_token = new_token()
            conn.execute(
                "UPDATE sessions SET csrf_token_hash = ?, last_seen_at = ? WHERE id = ?",
                (token_digest(csrf_token), iso_now(), session["id"]),
            )
            self.send_json(
                200,
                {
                    "authenticated": True,
                    "user": {
                        "id": user["id"],
                        "email": user["email"],
                        "fullName": user["full_name"],
                        "roles": user["roles"],
                    },
                    "csrfToken": csrf_token,
                },
            )

    def authenticate(self, conn):
        token = parse_cookies(self.headers.get("Cookie")).get(config.SESSION_COOKIE)
        if not token:
            return None, None
        row = conn.execute(
            """
            SELECT s.*, u.email, u.full_name, u.is_active,
                   GROUP_CONCAT(r.name) AS roles
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            LEFT JOIN user_roles ur ON ur.user_id = u.id
            LEFT JOIN roles r ON r.id = ur.role_id
            WHERE s.token_hash = ? AND s.revoked_at IS NULL
            GROUP BY s.id
            """,
            (token_digest(token),),
        ).fetchone()
        if not row or not row["is_active"]:
            return None, None
        if parse_iso(row["expires_at"]) <= utc_now():
            conn.execute("UPDATE sessions SET revoked_at = ? WHERE id = ?", (iso_now(), row["id"]))
            return None, None
        conn.execute("UPDATE sessions SET last_seen_at = ? WHERE id = ?", (iso_now(), row["id"]))
        user = {
            "id": row["user_id"],
            "email": row["email"],
            "full_name": row["full_name"],
            "roles": [role for role in (row["roles"] or "").split(",") if role],
        }
        return user, row

    def require_auth(self, conn):
        user, session = self.authenticate(conn)
        if not user:
            raise HttpError(401, "Authentication required")
        return user, session

    def require_csrf(self, session) -> None:
        token = self.headers.get("X-CSRF-Token", "")
        if not token or token_digest(token) != session["csrf_token_hash"]:
            raise HttpError(403, "Invalid CSRF token")

    def products(self, conn):
        rows = conn.execute(
            """
            SELECT p.id, p.sku, p.name, c.name AS category, p.base_cost, p.min_margin,
                   p.target_service_level, p.lead_time_days, pc.min_price, pc.max_price,
                   COALESCE(SUM(ip.on_hand), 0) AS on_hand,
                   COALESCE(SUM(ip.on_order), 0) AS on_order,
                   COALESCE(MAX(ip.capacity), 0) AS capacity
            FROM products p
            JOIN categories c ON c.id = p.category_id
            JOIN pricing_constraints pc ON pc.product_id = p.id
            LEFT JOIN inventory_positions ip ON ip.product_id = p.id
            WHERE p.is_active = 1
            GROUP BY p.id
            ORDER BY p.name
            """
        ).fetchall()
        return [
            {
                "id": row["id"],
                "sku": row["sku"],
                "name": row["name"],
                "category": row["category"],
                "cost": row["base_cost"],
                "minMargin": row["min_margin"],
                "targetServiceLevel": row["target_service_level"],
                "leadTimeDays": row["lead_time_days"],
                "priceBounds": {"min": row["min_price"], "max": row["max_price"]},
                "inventory": {"onHand": row["on_hand"], "onOrder": row["on_order"], "capacity": row["capacity"]},
            }
            for row in rows
        ]

    def feedback(self, conn, user_id: int) -> dict:
        payload = self.read_json()
        product_id = int(payload.get("productId", 0))
        observed_price = float(payload.get("observedPrice", 0))
        observed_units = int(payload.get("observedUnits", -1))
        competitor_price = float(payload.get("competitorPrice", 0))
        notes = str(payload.get("notes", "")).strip()[:500]
        if product_id <= 0 or observed_price <= 0 or observed_units < 0 or competitor_price <= 0:
            raise HttpError(400, "Product, observed price, units, and competitor price are required")
        exists = conn.execute("SELECT 1 FROM products WHERE id = ? AND is_active = 1", (product_id,)).fetchone()
        if not exists:
            raise HttpError(404, "Product not found")
        now = iso_now()
        conn.execute(
            """
            INSERT INTO market_feedback(product_id, observed_price, observed_units, competitor_price, notes, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (product_id, observed_price, observed_units, competitor_price, notes, user_id, now),
        )
        conn.execute(
            """
            INSERT INTO demand_observations(product_id, price, units_sold, promotion_index, seasonality_index, observed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (product_id, observed_price, observed_units, 1.0, 1.0, now),
        )
        competitor = conn.execute("SELECT id FROM competitors ORDER BY id LIMIT 1").fetchone()
        if competitor:
            conn.execute(
                "INSERT INTO competitor_prices(product_id, competitor_id, price, observed_at) VALUES (?, ?, ?, ?)",
                (product_id, competitor["id"], competitor_price, now),
            )
        return {"ok": True, "productId": product_id}

    def audit_events(self, conn):
        rows = conn.execute(
            """
            SELECT a.id, a.event_type, a.ip_address, a.metadata, a.created_at,
                   COALESCE(u.email, 'system') AS actor
            FROM audit_logs a
            LEFT JOIN users u ON u.id = a.user_id
            ORDER BY a.created_at DESC
            LIMIT 50
            """
        ).fetchall()
        return [
            {
                "id": row["id"],
                "eventType": row["event_type"],
                "actor": row["actor"],
                "ipAddress": row["ip_address"],
                "metadata": json.loads(row["metadata"] or "{}"),
                "createdAt": row["created_at"],
            }
            for row in rows
        ]

    def user_roles(self, conn, user_id: int) -> list[str]:
        rows = conn.execute(
            """
            SELECT r.name
            FROM roles r
            JOIN user_roles ur ON ur.role_id = r.id
            WHERE ur.user_id = ?
            ORDER BY r.name
            """,
            (user_id,),
        ).fetchall()
        return [row["name"] for row in rows]

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        if length > config.JSON_MAX_BYTES:
            raise HttpError(413, "Payload too large")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def query_float(self, query, name: str, default: float, low: float, high: float) -> float:
        try:
            value = float(query.get(name, [default])[0])
        except (TypeError, ValueError):
            value = default
        return max(low, min(high, value))

    def query_text(self, query, name: str, default: str, allowed: set[str]) -> str:
        value = str(query.get(name, [default])[0])
        return value if value in allowed else default

    def send_json(self, status: int, data: dict, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=True).encode("utf-8")
        self.send_response(status)
        for key, value in response_security_headers("application/json; charset=utf-8").items():
            self.send_header(key, value)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, request_path: str) -> None:
        if request_path in {"", "/"}:
            relative = "index.html"
        elif request_path.startswith("/static/"):
            relative = unquote(request_path[len("/static/"):])
        else:
            raise HttpError(404, "Not found")

        target = (config.STATIC_DIR / relative).resolve()
        static_root = config.STATIC_DIR.resolve()
        if not target.is_relative_to(static_root) or not target.exists() or not target.is_file():
            raise HttpError(404, "Not found")

        content_type = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        body = target.read_bytes()
        self.send_response(200)
        for key, value in response_security_headers(content_type).items():
            self.send_header(key, value)
        if target.name == "index.html":
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args) -> None:
        print(f"{self.address_string()} - {fmt % args}")


def run() -> None:
    initialize_database()
    from .security import RateLimiter

    server = ThreadingHTTPServer((config.HOST, config.PORT), AcuityHandler)
    server.rate_limiter = RateLimiter()
    print(f"ACUITY running at http://{config.HOST}:{config.PORT}")
    print(f"Login: {config.DEFAULT_ADMIN_EMAIL} / {config.DEFAULT_ADMIN_PASSWORD}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nACUITY stopped")
    finally:
        server.server_close()
