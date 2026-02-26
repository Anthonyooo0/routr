"""
Operation-level cost calculation engine.
Loads rates from price_database.json, calculates per-op and total costs.
"""

from __future__ import annotations
import json
import os
from schemas import ManufacturingRouter, RouterOperation

_DB_PATH = os.path.join(os.path.dirname(__file__), "price_database.json")


def _load_db() -> dict:
    with open(_DB_PATH, "r") as f:
        return json.load(f)


def _guess_material_category(material_spec: str) -> str:
    """Map a material spec string to a pricing category."""
    upper = material_spec.upper()
    if any(kw in upper for kw in ["6061", "7075", "2024", "ALUMINUM", "AL "]):
        return "aluminum"
    if any(kw in upper for kw in ["304", "316", "STAINLESS", "17-4"]):
        return "stainless"
    if any(kw in upper for kw in ["TITANIUM", "TI-6AL", "TI 6AL"]):
        return "titanium"
    if any(kw in upper for kw in ["INCONEL", "625", "718"]):
        return "inconel"
    if any(kw in upper for kw in ["BRASS", "C360"]):
        return "brass"
    if any(kw in upper for kw in ["COPPER", "C110"]):
        return "copper"
    return "steel"


def _guess_waste_factor(material_spec: str, has_complex_features: bool) -> float:
    """Determine waste factor based on material and complexity."""
    db = _load_db()
    wf = db["waste_factors"]
    cat = _guess_material_category(material_spec)
    if cat == "aluminum":
        return wf["cnc_aluminum_complex"] if has_complex_features else wf["cnc_aluminum_simple"]
    if cat == "stainless":
        return wf["cnc_stainless"]
    if cat == "titanium":
        return wf["cnc_titanium"]
    if cat == "steel":
        return wf["cnc_steel_complex"] if has_complex_features else wf["cnc_steel_simple"]
    return wf["default"]


def _get_material_price(material_spec: str) -> float:
    db = _load_db()
    prices = db["material_prices_per_kg"]
    upper = material_spec.upper().replace(" ", "").replace("-", "")
    for key, price in prices.items():
        if key == "default":
            continue
        if key.upper().replace(" ", "").replace("-", "") in upper or upper in key.upper().replace(" ", "").replace("-", ""):
            return price
    # Fuzzy: check partial
    for key, price in prices.items():
        if key == "default":
            continue
        parts = key.upper().replace("-", "").split()
        for p in parts:
            if len(p) >= 3 and p in upper:
                return price
    return prices["default"]


def _get_scrap_price(material_spec: str) -> float:
    db = _load_db()
    cat = _guess_material_category(material_spec)
    return db["scrap_prices_per_kg"].get(cat, db["scrap_prices_per_kg"]["default"])


def calculate_operation_cost(
    op: RouterOperation,
    batch_size: int,
    db: dict,
    rate_overrides: dict | None = None,
) -> float:
    """Calculate cost for a single operation."""
    machine_rates = db["machine_hourly_rates"]
    labor_rates = db["labor_rate_by_work_center"]
    burden = db["labor_rates"]["burden_multiplier"]
    overhead_pct = db["overhead"]["overhead_percent_of_direct"]
    tooling_per_piece = db["overhead"]["tooling_cost_per_piece_default"]

    wc = op.work_center
    machine_rate = (rate_overrides or {}).get(wc) or machine_rates.get(wc, 50.0)
    labor_base = labor_rates.get(wc, 25.0)
    labor_burdened = labor_base * burden

    if op.outside_processing and wc == "OUTSIDE_PROCESSING":
        # Outside processing — use flat rate estimates
        outside_rates = db["outside_processing_rates"]
        desc_lower = op.description.lower()
        if "heat treat" in desc_lower or "pwht" in desc_lower or "stress reliev" in desc_lower:
            return outside_rates.get("heat_treat_per_piece", 12.0)
        if "anodize" in desc_lower and "type iii" in desc_lower:
            return outside_rates.get("anodize_type_iii_per_piece", 15.0)
        if "anodize" in desc_lower:
            return outside_rates.get("anodize_type_ii_per_piece", 8.0)
        if "zinc" in desc_lower:
            return outside_rates.get("zinc_plate_per_piece", 6.0)
        if "nickel" in desc_lower:
            return outside_rates.get("nickel_plate_per_piece", 10.0)
        if "passivat" in desc_lower:
            return outside_rates.get("passivation_per_piece", 5.0)
        if "paint" in desc_lower:
            return outside_rates.get("paint_per_piece", 12.0)
        if "powder" in desc_lower:
            return outside_rates.get("powder_coat_per_piece", 10.0)
        return 15.0  # Generic outside processing

    # Standard formula: [(setup/batch) + cycle] / 60 × (machine + labor) + tooling + overhead
    setup_per_piece = op.setup_time_min / max(batch_size, 1)
    time_hours = (setup_per_piece + op.cycle_time_min) / 60.0
    direct_cost = time_hours * (machine_rate + labor_burdened)
    total = direct_cost + tooling_per_piece + (direct_cost * overhead_pct)
    return round(total, 2)


def calculate_material_cost(
    material_spec: str,
    estimated_weight_kg: float = 2.0,
    has_complex_features: bool = False,
) -> dict:
    """Calculate material cost including waste."""
    material_price = _get_material_price(material_spec)
    scrap_price = _get_scrap_price(material_spec)
    waste_factor = _guess_waste_factor(material_spec, has_complex_features)

    raw_stock_weight = estimated_weight_kg * (1 + waste_factor)
    scrap_weight = raw_stock_weight - estimated_weight_kg
    material_cost = raw_stock_weight * material_price - scrap_weight * scrap_price

    return {
        "material_price_per_kg": material_price,
        "raw_stock_weight_kg": round(raw_stock_weight, 2),
        "finished_weight_kg": estimated_weight_kg,
        "scrap_weight_kg": round(scrap_weight, 2),
        "waste_factor": waste_factor,
        "scrap_recovery": round(scrap_weight * scrap_price, 2),
        "material_cost": round(material_cost, 2),
    }


def calculate_costs(
    router: ManufacturingRouter,
    batch_size: int,
    rate_overrides: dict | None = None,
) -> ManufacturingRouter:
    """Calculate costs for all operations and aggregate totals."""
    db = _load_db()

    total_ops_cost = 0.0
    for op in router.operations:
        cost = calculate_operation_cost(op, batch_size, db, rate_overrides)
        op.op_cost = cost
        total_ops_cost += cost

    # Material cost estimate
    has_complex = len(router.operations) > 10
    mat_info = calculate_material_cost(router.material_spec, 2.0, has_complex)
    material_cost = mat_info["material_cost"]

    # Packaging
    packaging_cost = db["overhead"]["packaging_cost_per_piece"]

    total_per_piece = material_cost + total_ops_cost + packaging_cost
    total_batch = total_per_piece * batch_size

    router.material_cost = material_cost
    router.total_cost = round(total_batch, 2)
    router.per_piece_cost = round(total_per_piece, 2)
    router.batch_size = batch_size

    return router
