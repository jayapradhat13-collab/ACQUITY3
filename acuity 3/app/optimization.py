import math
import sqlite3

from .analytics import clamp, get_product_inputs
from .security import iso_now, json_dumps


def predict_demand(inputs: dict, price: float, demand_shift_pct: float, competitor_aggression: float) -> tuple[float, float]:
    anchor = max(0.01, inputs["anchor_price"])
    elasticity = inputs["elasticity"]
    competitor_avg = max(0.01, inputs["competitor_avg"])

    own_price_effect = (price / anchor) ** elasticity
    competitor_gap = (competitor_avg - price) / competitor_avg
    competitive_multiplier = 1 + competitor_gap * 0.62 * (1 + competitor_aggression)
    competitive_multiplier = clamp(competitive_multiplier, 0.42, 1.55)

    demand = inputs["base_demand"] * own_price_effect * competitive_multiplier
    demand *= 1 + (demand_shift_pct / 100)
    demand = max(0.0, demand)

    reaction_risk = clamp(abs(competitor_gap) * (0.7 + competitor_aggression), 0, 1)
    return demand, reaction_risk


def optimize_product(
    conn: sqlite3.Connection,
    product_id: int,
    risk_tolerance: float = 0.45,
    strategy: str = "balanced",
    demand_shift_pct: float = 0,
    competitor_aggression: float = 0.25,
    margin_floor: float | None = None,
    capacity_stress: float = 1.0,
) -> dict:
    inputs = get_product_inputs(conn, product_id)
    product = inputs["product"]
    risk_tolerance = clamp(float(risk_tolerance), 0, 1)
    competitor_aggression = clamp(float(competitor_aggression), 0, 1)
    capacity_stress = clamp(float(capacity_stress), 0.55, 1.25)

    margin_floor_value = product["min_margin"] if margin_floor is None else max(product["min_margin"], float(margin_floor))
    min_price = max(product["min_price"], product["base_cost"] * (1 + margin_floor_value))
    max_price = max(min_price * 1.03, product["max_price"])
    available_capacity = max(0, int(product["capacity"] * capacity_stress) - product["on_hand"] - product["on_order"])
    starting_inventory = product["on_hand"] + product["on_order"]

    if strategy == "growth":
        service_target = min(0.995, product["target_service_level"] + 0.015)
        risk_penalty = 0.06 + 0.18 * risk_tolerance
    elif strategy == "margin":
        service_target = max(0.88, product["target_service_level"] - 0.018)
        risk_penalty = 0.11 + 0.25 * risk_tolerance
    else:
        service_target = product["target_service_level"]
        risk_penalty = 0.09 + 0.22 * risk_tolerance

    best = None
    candidates = []
    steps = 44
    for index in range(steps + 1):
        price = min_price + (max_price - min_price) * index / steps
        expected_demand, reaction_risk = predict_demand(inputs, price, demand_shift_pct, competitor_aggression)
        safety_stock = expected_demand * (service_target - 0.82) * 0.65
        desired_inventory = expected_demand * service_target + safety_stock
        replenishment = max(0, math.ceil(desired_inventory - starting_inventory))
        replenishment = min(available_capacity, replenishment)
        effective_inventory = starting_inventory + replenishment
        fulfilled_units = min(expected_demand, effective_inventory)

        stockout_units = max(0.0, expected_demand - effective_inventory)
        excess_units = max(0.0, effective_inventory - expected_demand)
        gross_profit = (price - product["base_cost"]) * fulfilled_units
        holding_cost = excess_units * product["base_cost"] * 0.035
        stockout_penalty = stockout_units * price * 0.16
        expected_profit = gross_profit - holding_cost - stockout_penalty

        stockout_risk = clamp(stockout_units / max(1, expected_demand), 0, 1)
        elasticity_risk = clamp(abs(inputs["elasticity"]) / 3.4, 0, 1)
        inventory_risk = clamp(abs(effective_inventory - desired_inventory) / max(1, desired_inventory), 0, 1)
        risk_score = clamp((reaction_risk * 0.36) + (stockout_risk * 0.34) + (elasticity_risk * 0.15) + (inventory_risk * 0.15), 0, 1)
        utility = expected_profit * (1 - risk_penalty * risk_score)

        candidate = {
            "productId": product["id"],
            "sku": product["sku"],
            "name": product["name"],
            "category": product["category_name"],
            "price": round(price, 2),
            "replenishmentQty": int(replenishment),
            "expectedDemand": round(expected_demand, 1),
            "expectedProfit": round(expected_profit, 2),
            "riskScore": round(risk_score, 3),
            "utility": utility,
            "elasticity": round(inputs["elasticity"], 3),
            "competitorAvg": round(inputs["competitor_avg"], 2),
            "serviceTarget": round(service_target, 3),
        }
        candidates.append(candidate)
        if best is None or candidate["utility"] > best["utility"]:
            best = candidate

    data_depth = clamp(len(inputs["demand_points"]) / 16, 0.35, 1)
    price_centering = 1 - abs((best["price"] - inputs["anchor_price"]) / max(inputs["anchor_price"], 1))
    confidence = clamp((data_depth * 0.55) + (price_centering * 0.25) + ((1 - best["riskScore"]) * 0.20), 0.42, 0.98)

    best["confidence"] = round(confidence, 3)
    best["explanation"] = (
        f"Elasticity {best['elasticity']} with competitor benchmark ${best['competitorAvg']:.2f}; "
        f"price chosen from margin, service-level, and capacity constraints."
    )
    best["priceCurve"] = [
        {"price": item["price"], "profit": item["expectedProfit"], "risk": item["riskScore"]}
        for item in candidates[::4]
    ]
    return best


def generate_recommendations(
    conn: sqlite3.Connection,
    user_id: int,
    risk_tolerance: float = 0.45,
    strategy: str = "balanced",
) -> list[dict]:
    products = conn.execute("SELECT id FROM products WHERE is_active = 1 ORDER BY id").fetchall()
    recommendations = [
        optimize_product(conn, row["id"], risk_tolerance=risk_tolerance, strategy=strategy)
        for row in products
    ]
    now = iso_now()
    conn.executemany(
        """
        INSERT INTO recommendations(
            product_id, recommended_price, replenishment_qty, expected_demand,
            expected_profit, confidence, risk_score, explanation, created_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                item["productId"],
                item["price"],
                item["replenishmentQty"],
                item["expectedDemand"],
                item["expectedProfit"],
                item["confidence"],
                item["riskScore"],
                item["explanation"],
                user_id,
                now,
            )
            for item in recommendations
        ],
    )
    return recommendations


def run_simulation(conn: sqlite3.Connection, user_id: int, payload: dict) -> dict:
    scenario_name = str(payload.get("scenarioName") or "Scenario").strip()[:80]
    demand_shift_pct = clamp(float(payload.get("demandShiftPct", 0)), -40, 40)
    competitor_aggression = clamp(float(payload.get("competitorAggression", 0.25)), 0, 1)
    capacity_stress = clamp(float(payload.get("capacityStress", 1.0)), 0.55, 1.25)
    risk_tolerance = clamp(float(payload.get("riskTolerance", 0.45)), 0, 1)
    margin_floor = clamp(float(payload.get("marginFloor", 0.2)), 0.05, 0.75)
    strategy = str(payload.get("strategy") or "balanced")
    if strategy not in {"balanced", "growth", "margin"}:
        strategy = "balanced"

    now = iso_now()
    cursor = conn.execute(
        """
        INSERT INTO simulations(
            scenario_name, demand_shift_pct, competitor_aggression,
            capacity_stress, risk_tolerance, margin_floor, created_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (scenario_name, demand_shift_pct, competitor_aggression, capacity_stress, risk_tolerance, margin_floor, user_id, now),
    )
    simulation_id = cursor.lastrowid
    products = conn.execute("SELECT id FROM products WHERE is_active = 1 ORDER BY id").fetchall()
    items = [
        optimize_product(
            conn,
            row["id"],
            risk_tolerance=risk_tolerance,
            strategy=strategy,
            demand_shift_pct=demand_shift_pct,
            competitor_aggression=competitor_aggression,
            margin_floor=margin_floor,
            capacity_stress=capacity_stress,
        )
        for row in products
    ]
    conn.executemany(
        """
        INSERT INTO simulation_items(
            simulation_id, product_id, scenario_price, replenishment_qty,
            expected_demand, expected_profit, risk_score
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                simulation_id,
                item["productId"],
                item["price"],
                item["replenishmentQty"],
                item["expectedDemand"],
                item["expectedProfit"],
                item["riskScore"],
            )
            for item in items
        ],
    )
    total_profit = sum(item["expectedProfit"] for item in items)
    avg_risk = sum(item["riskScore"] for item in items) / max(1, len(items))
    return {
        "simulationId": simulation_id,
        "scenarioName": scenario_name,
        "totalProfit": round(total_profit, 2),
        "averageRisk": round(avg_risk, 3),
        "items": items,
    }


def audit(conn: sqlite3.Connection, user_id: int | None, event_type: str, ip: str, metadata: dict) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs(user_id, event_type, ip_address, metadata, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, event_type, ip, json_dumps(metadata), iso_now()),
    )
