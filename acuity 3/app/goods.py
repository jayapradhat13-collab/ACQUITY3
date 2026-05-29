from datetime import date
import sqlite3

from .analytics import clamp
from .security import iso_now


def parse_day(value: str | None, field_name: str, required: bool = True) -> date | None:
    if not value:
        if required:
            raise ValueError(f"{field_name} is required")
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ValueError(f"{field_name} must use YYYY-MM-DD") from exc


def goods_types(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, code, name, description, requires_expiry, freshness_sensitive,
               default_shelf_life_days, markdown_start_ratio, hard_stop_at_expiry
        FROM goods_types
        ORDER BY id
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "code": row["code"],
            "name": row["name"],
            "description": row["description"],
            "requiresExpiry": bool(row["requires_expiry"]),
            "freshnessSensitive": bool(row["freshness_sensitive"]),
            "defaultShelfLifeDays": row["default_shelf_life_days"],
            "markdownStartRatio": row["markdown_start_ratio"],
            "hardStopAtExpiry": bool(row["hard_stop_at_expiry"]),
        }
        for row in rows
    ]


def create_user_goods(conn: sqlite3.Connection, owner_user_id: int, payload: dict) -> dict:
    type_id = int(payload.get("goodsTypeId", 0))
    goods_type = conn.execute("SELECT * FROM goods_types WHERE id = ?", (type_id,)).fetchone()
    if not goods_type:
        raise ValueError("Choose a valid goods type")

    sku = str(payload.get("sku", "")).strip().upper()[:40]
    name = str(payload.get("name", "")).strip()[:120]
    category_name = str(payload.get("categoryName", "")).strip()[:80]
    if not sku or not name or not category_name:
        raise ValueError("SKU, item name, and category are required")

    unit_cost = float(payload.get("unitCost", 0))
    current_price = float(payload.get("currentPrice", 0))
    market_price = float(payload.get("marketPrice", 0))
    min_margin = clamp(float(payload.get("minMargin", 0.12)), 0, 2)
    quantity = int(payload.get("quantity", 0))
    manufacturing_date = parse_day(payload.get("manufacturingDate"), "Manufacturing date")
    expiry_date = parse_day(payload.get("expiryDate"), "Expiry date", required=bool(goods_type["requires_expiry"]))
    if expiry_date and expiry_date <= manufacturing_date:
        raise ValueError("Expiry date must be after manufacturing date")
    if unit_cost < 0 or current_price <= 0 or market_price <= 0 or quantity < 0:
        raise ValueError("Cost, prices, and quantity must be valid positive values")

    storage_note = str(payload.get("storageNote", "")).strip()[:300]
    now = iso_now()
    cursor = conn.execute(
        """
        INSERT INTO user_goods(
            owner_user_id, goods_type_id, sku, name, category_name, unit_cost,
            current_price, market_price, min_margin, quantity, manufacturing_date,
            expiry_date, storage_note, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            owner_user_id,
            type_id,
            sku,
            name,
            category_name,
            unit_cost,
            current_price,
            market_price,
            min_margin,
            quantity,
            manufacturing_date.isoformat(),
            expiry_date.isoformat() if expiry_date else None,
            storage_note,
            now,
            now,
        ),
    )
    goods_id = cursor.lastrowid
    competitor_rows = competitor_payload_rows(goods_id, payload.get("competitors", []))
    if competitor_rows:
        conn.executemany(
            """
            INSERT INTO goods_competitor_prices(goods_id, company_name, price, source_label, observed_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            competitor_rows,
        )
    return goods_with_pricing(conn, owner_user_id, goods_id)


def add_competitor_price(conn: sqlite3.Connection, owner_user_id: int, payload: dict) -> dict:
    goods_id = int(payload.get("goodsId", 0))
    assert_owner(conn, owner_user_id, goods_id)
    company = str(payload.get("companyName", "")).strip()[:80]
    price = float(payload.get("price", 0))
    if not company or price <= 0:
        raise ValueError("Company name and competitor price are required")
    conn.execute(
        """
        INSERT INTO goods_competitor_prices(goods_id, company_name, price, source_label, observed_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (goods_id, company, price, str(payload.get("sourceLabel", "Manual benchmark"))[:80], iso_now()),
    )
    return goods_with_pricing(conn, owner_user_id, goods_id)


def competitor_payload_rows(goods_id: int, competitors: list[dict]) -> list[tuple]:
    rows = []
    now = iso_now()
    for item in competitors[:6]:
        company = str(item.get("companyName", "")).strip()[:80]
        if not company:
            continue
        try:
            price = float(item.get("price", 0))
        except (TypeError, ValueError):
            continue
        if price <= 0:
            continue
        source = str(item.get("sourceLabel", "Manual benchmark")).strip()[:80] or "Manual benchmark"
        rows.append((goods_id, company, price, source, now))
    return rows


def list_user_goods(conn: sqlite3.Connection, owner_user_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT g.*, gt.code AS type_code, gt.name AS type_name, gt.description AS type_description,
               gt.requires_expiry, gt.freshness_sensitive, gt.default_shelf_life_days,
               gt.markdown_start_ratio, gt.hard_stop_at_expiry
        FROM user_goods g
        JOIN goods_types gt ON gt.id = g.goods_type_id
        WHERE g.owner_user_id = ?
        ORDER BY g.updated_at DESC, g.id DESC
        """,
        (owner_user_id,),
    ).fetchall()
    return [serialize_goods(conn, row) for row in rows]


def goods_with_pricing(conn: sqlite3.Connection, owner_user_id: int, goods_id: int) -> dict:
    row = conn.execute(
        """
        SELECT g.*, gt.code AS type_code, gt.name AS type_name, gt.description AS type_description,
               gt.requires_expiry, gt.freshness_sensitive, gt.default_shelf_life_days,
               gt.markdown_start_ratio, gt.hard_stop_at_expiry
        FROM user_goods g
        JOIN goods_types gt ON gt.id = g.goods_type_id
        WHERE g.owner_user_id = ? AND g.id = ?
        """,
        (owner_user_id, goods_id),
    ).fetchone()
    if not row:
        raise ValueError("Goods item not found")
    return serialize_goods(conn, row)


def assert_owner(conn: sqlite3.Connection, owner_user_id: int, goods_id: int) -> None:
    exists = conn.execute(
        "SELECT 1 FROM user_goods WHERE id = ? AND owner_user_id = ?",
        (goods_id, owner_user_id),
    ).fetchone()
    if not exists:
        raise ValueError("Goods item not found")


def serialize_goods(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    competitors = list_competitors(conn, row["id"])
    pricing = calculate_goods_pricing(dict(row), competitors)
    now = iso_now()
    conn.execute(
        """
        INSERT INTO goods_pricing_snapshots(
            goods_id, recommended_price, floor_price, market_price, freshness_score,
            days_to_expiry, action_label, explanation, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["id"],
            pricing["recommendedPrice"],
            pricing["floorPrice"],
            pricing["effectiveMarketPrice"],
            pricing["freshnessScore"],
            pricing["daysToExpiry"],
            pricing["actionLabel"],
            pricing["explanation"],
            now,
        ),
    )
    return {
        "id": row["id"],
        "sku": row["sku"],
        "name": row["name"],
        "categoryName": row["category_name"],
        "goodsType": {
            "id": row["goods_type_id"],
            "code": row["type_code"],
            "name": row["type_name"],
            "description": row["type_description"],
        },
        "unitCost": row["unit_cost"],
        "currentPrice": row["current_price"],
        "marketPrice": row["market_price"],
        "minMargin": row["min_margin"],
        "quantity": row["quantity"],
        "manufacturingDate": row["manufacturing_date"],
        "expiryDate": row["expiry_date"],
        "storageNote": row["storage_note"],
        "competitors": competitors,
        "pricing": pricing,
    }


def list_competitors(conn: sqlite3.Connection, goods_id: int) -> list[dict]:
    rows = conn.execute(
        """
        SELECT company_name, price, source_label, observed_at
        FROM goods_competitor_prices
        WHERE goods_id = ?
        ORDER BY observed_at DESC, id DESC
        LIMIT 12
        """,
        (goods_id,),
    ).fetchall()
    return [
        {
            "companyName": row["company_name"],
            "price": row["price"],
            "sourceLabel": row["source_label"],
            "observedAt": row["observed_at"],
        }
        for row in rows
    ]


def calculate_goods_pricing(goods: dict, competitors: list[dict]) -> dict:
    today = date.today()
    mfg = parse_day(goods.get("manufacturing_date"), "Manufacturing date")
    expiry = parse_day(goods.get("expiry_date"), "Expiry date", required=False)
    unit_cost = float(goods["unit_cost"])
    current_price = float(goods["current_price"])
    listed_market = float(goods["market_price"])
    min_margin = float(goods["min_margin"])
    floor_price = round(unit_cost * (1 + min_margin), 2)

    competitor_prices = [float(item["price"]) for item in competitors if float(item["price"]) > 0]
    competitor_avg = sum(competitor_prices) / len(competitor_prices) if competitor_prices else None
    effective_market = competitor_avg if competitor_avg else listed_market

    days_to_expiry = None
    freshness_score = 1.0
    total_shelf_life = max(1, int(goods.get("default_shelf_life_days") or 1))
    if expiry:
        total_shelf_life = max(1, (expiry - mfg).days)
        days_to_expiry = (expiry - today).days
        freshness_score = clamp(days_to_expiry / total_shelf_life, 0, 1)
    elif goods.get("freshness_sensitive"):
        age_days = max(0, (today - mfg).days)
        freshness_score = clamp(1 - (age_days / total_shelf_life), 0, 1)

    markdown_start = float(goods.get("markdown_start_ratio") or 0.5)
    if goods.get("freshness_sensitive"):
        if freshness_score >= markdown_start:
            modifier = 1.01
            action_label = "Fresh market match"
        elif freshness_score >= 0.5:
            modifier = 0.95
            action_label = "Light freshness markdown"
        elif freshness_score >= 0.25:
            modifier = 0.86
            action_label = "Accelerated sell-through"
        elif freshness_score > 0:
            modifier = 0.76
            action_label = "Urgent clearance above cost"
        else:
            modifier = 0.0 if goods.get("hard_stop_at_expiry") else 0.68
            action_label = "Expired hold" if goods.get("hard_stop_at_expiry") else "End-window clearance"
    else:
        modifier = 0.99
        action_label = "Competitive price match"

    if modifier == 0.0:
        recommended = floor_price
        sellable = False
    else:
        raw_price = effective_market * modifier
        competitive_cap = effective_market * 1.04
        recommended = min(competitive_cap, raw_price)
        recommended = max(floor_price, recommended)
        sellable = True

    loss_shield = recommended <= floor_price + 0.01
    cheapest = min(competitor_prices) if competitor_prices else listed_market
    position_vs_market = ((recommended - effective_market) / effective_market) if effective_market else 0
    position_vs_cheapest = ((recommended - cheapest) / cheapest) if cheapest else 0
    gross_margin = ((recommended - unit_cost) / recommended) if recommended else 0

    if not sellable:
        explanation = "Expiry has passed or reached the hard stop; hold sale or write off unless policy allows exception. Floor price is shown to prevent loss."
    elif loss_shield:
        explanation = "Loss shield is active: recommended price is at the minimum profitable floor, so discounts should not go lower."
    elif freshness_score < 0.5 and goods.get("freshness_sensitive"):
        explanation = "Freshness is declining, so the recommendation marks down toward market price while staying above cost and margin floor."
    else:
        explanation = "Recommendation balances current market price, competitor benchmarks, freshness, and your required margin floor."

    return {
        "recommendedPrice": round(recommended, 2),
        "floorPrice": floor_price,
        "effectiveMarketPrice": round(effective_market, 2),
        "listedMarketPrice": round(listed_market, 2),
        "competitorAveragePrice": round(competitor_avg, 2) if competitor_avg else None,
        "cheapestCompetitorPrice": round(cheapest, 2) if cheapest else None,
        "freshnessScore": round(freshness_score, 3),
        "daysToExpiry": days_to_expiry,
        "grossMargin": round(gross_margin, 3),
        "lossShieldActive": bool(loss_shield),
        "sellable": sellable,
        "actionLabel": action_label,
        "positionVsMarket": round(position_vs_market, 3),
        "positionVsCheapest": round(position_vs_cheapest, 3),
        "explanation": explanation,
    }
