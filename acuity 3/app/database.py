import math
import sqlite3
from pathlib import Path

from . import config
from .security import hash_password, iso_now, json_dumps


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    db_path = Path(path or config.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database(path: Path | str | None = None) -> None:
    db_path = Path(path or config.DATABASE_PATH)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as conn:
        for migration in sorted(config.MIGRATIONS_DIR.glob("*.sql")):
            conn.executescript(migration.read_text(encoding="utf-8"))
        seed_database(conn)


def seed_database(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return

    now = iso_now()
    conn.executemany(
        "INSERT INTO roles(name, description) VALUES (?, ?)",
        [
            ("admin", "Platform administrator"),
            ("analyst", "Pricing and inventory analyst"),
        ],
    )

    salt, password_hash = hash_password(config.DEFAULT_ADMIN_PASSWORD)
    conn.execute(
        """
        INSERT INTO users(email, password_hash, password_salt, full_name, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (config.DEFAULT_ADMIN_EMAIL, password_hash, salt, "Acuity Administrator", now),
    )
    user_id = conn.execute("SELECT id FROM users WHERE email = ?", (config.DEFAULT_ADMIN_EMAIL,)).fetchone()[0]
    role_ids = conn.execute("SELECT id FROM roles").fetchall()
    conn.executemany(
        "INSERT INTO user_roles(user_id, role_id) VALUES (?, ?)",
        [(user_id, row["id"]) for row in role_ids],
    )

    categories = ["Consumer Electronics", "Home Essentials", "Beauty", "Grocery"]
    conn.executemany("INSERT INTO categories(name) VALUES (?)", [(name,) for name in categories])

    category_ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM categories")}
    products = [
        ("ACE-100", "Auralink Smart Speaker", "Consumer Electronics", 42.0, 0.24, 0.94, 9),
        ("ACE-210", "PulseFit Band", "Consumer Electronics", 26.5, 0.28, 0.95, 7),
        ("HME-430", "Breeze Air Purifier Filter", "Home Essentials", 18.0, 0.22, 0.97, 12),
        ("BTY-120", "Glow Serum 30ml", "Beauty", 9.5, 0.42, 0.96, 6),
        ("GRC-780", "Cold Brew Concentrate", "Grocery", 5.8, 0.30, 0.98, 4),
    ]
    conn.executemany(
        """
        INSERT INTO products(sku, name, category_id, base_cost, min_margin, target_service_level, lead_time_days)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (sku, name, category_ids[category], cost, margin, service, lead)
            for sku, name, category, cost, margin, service, lead in products
        ],
    )

    conn.execute("INSERT INTO inventory_locations(name) VALUES (?)", ("Main fulfillment center",))
    location_id = conn.execute("SELECT id FROM inventory_locations").fetchone()[0]

    product_rows = conn.execute("SELECT id, sku, base_cost, min_margin FROM products ORDER BY id").fetchall()
    inventory = {
        "ACE-100": (360, 120, 260, 900),
        "ACE-210": (510, 80, 310, 1100),
        "HME-430": (220, 240, 290, 820),
        "BTY-120": (780, 160, 420, 1400),
        "GRC-780": (430, 220, 380, 1200),
    }
    conn.executemany(
        """
        INSERT INTO inventory_positions(product_id, location_id, on_hand, on_order, reorder_point, capacity, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (row["id"], location_id, *inventory[row["sku"]], now)
            for row in product_rows
        ],
    )

    competitors = [
        ("Northstar Retail", "marketplace"),
        ("QuickCart", "quick-commerce"),
        ("ValueNest", "discount"),
    ]
    conn.executemany("INSERT INTO competitors(name, channel) VALUES (?, ?)", competitors)
    competitor_rows = conn.execute("SELECT id, name FROM competitors ORDER BY id").fetchall()

    price_targets = {
        "ACE-100": 69.0,
        "ACE-210": 43.0,
        "HME-430": 31.0,
        "BTY-120": 19.0,
        "GRC-780": 11.0,
    }
    constraint_rows = []
    for row in product_rows:
        anchor = price_targets[row["sku"]]
        minimum = max(row["base_cost"] * (1 + row["min_margin"]), anchor * 0.78)
        maximum = anchor * 1.32
        constraint_rows.append((row["id"], round(minimum, 2), round(maximum, 2), 0.34))
    conn.executemany(
        """
        INSERT INTO pricing_constraints(product_id, min_price, max_price, max_discount_pct)
        VALUES (?, ?, ?, ?)
        """,
        constraint_rows,
    )

    demand_baselines = {
        "ACE-100": (88, -1.35),
        "ACE-210": (136, -1.55),
        "HME-430": (102, -0.95),
        "BTY-120": (210, -1.75),
        "GRC-780": (250, -1.20),
    }
    demand_rows = []
    competitor_price_rows = []
    for row in product_rows:
        anchor = price_targets[row["sku"]]
        base_units, elasticity = demand_baselines[row["sku"]]
        for week in range(16):
            seasonal = 0.92 + 0.12 * math.sin((week + row["id"]) / 2.6)
            promo = 1.0 + (0.12 if week in (3, 9, 14) else 0.0)
            price = anchor * (0.94 + 0.015 * week + 0.035 * math.sin(week + row["id"]))
            demand = base_units * ((price / anchor) ** elasticity) * seasonal * promo
            observed_at = f"2026-0{2 + week // 4}-{7 + (week % 4) * 5:02d}T09:00:00+00:00"
            demand_rows.append((row["id"], round(price, 2), int(max(0, round(demand))), round(promo, 3), round(seasonal, 3), observed_at))

            for comp in competitor_rows:
                comp_modifier = 1 + ((comp["id"] - 2) * 0.025) + 0.035 * math.sin(week / 2 + comp["id"])
                competitor_price_rows.append((row["id"], comp["id"], round(anchor * comp_modifier, 2), observed_at))

    conn.executemany(
        """
        INSERT INTO demand_observations(product_id, price, units_sold, promotion_index, seasonality_index, observed_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        demand_rows,
    )
    conn.executemany(
        """
        INSERT INTO competitor_prices(product_id, competitor_id, price, observed_at)
        VALUES (?, ?, ?, ?)
        """,
        competitor_price_rows,
    )

    conn.execute(
        """
        INSERT INTO audit_logs(user_id, event_type, ip_address, metadata, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, "system.seeded", "127.0.0.1", json_dumps({"products": len(products)}), now),
    )
