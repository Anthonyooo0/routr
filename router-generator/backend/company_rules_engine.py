"""
Company Rules Engine — applies shop-specific rules on top of the AI-generated router.
Rules are loaded from company_rules.json (created with defaults if missing).
"""

from __future__ import annotations
import json
import os
from schemas import ManufacturingRouter, RouterOperation

_RULES_PATH = os.path.join(os.path.dirname(__file__), "company_rules.json")

_DEFAULT_RULES = {
    "min_setup_minutes": 0,
    "always_add_deburr_after_milling": False,
    "always_add_final_inspection": False,
    "cmm_tolerance_threshold_inches": 0.0,
    "default_queue_time_min": 60,
    "default_move_time_min": 15,
    "markup_percent": 0.0,
    "notes": "Edit this file to apply shop-specific rules to every generated router."
}


def _load_rules() -> dict:
    if not os.path.exists(_RULES_PATH):
        with open(_RULES_PATH, "w") as f:
            json.dump(_DEFAULT_RULES, f, indent=2)
        return dict(_DEFAULT_RULES)
    try:
        with open(_RULES_PATH, "r") as f:
            return json.load(f)
    except Exception:
        return dict(_DEFAULT_RULES)


def get_rules() -> dict:
    return _load_rules()


def save_rules(rules: dict) -> dict:
    with open(_RULES_PATH, "w") as f:
        json.dump(rules, f, indent=2)
    return rules


def apply_rules(router: ManufacturingRouter) -> ManufacturingRouter:
    """Apply company rules to a router and return the modified router."""
    rules = _load_rules()

    min_setup = rules.get("min_setup_minutes", 0)
    always_deburr = rules.get("always_add_deburr_after_milling", False)
    always_inspect = rules.get("always_add_final_inspection", False)
    markup_pct = rules.get("markup_percent", 0.0)

    # Apply minimum setup time
    if min_setup > 0:
        for op in router.operations:
            if op.setup_time_min < min_setup:
                op.setup_time_min = min_setup

    # Apply markup to op costs
    if markup_pct > 0:
        for op in router.operations:
            op.op_cost = round(op.op_cost * (1 + markup_pct / 100), 2)
        if router.total_cost:
            router.total_cost = round(router.total_cost * (1 + markup_pct / 100), 2)
        if router.per_piece_cost:
            router.per_piece_cost = round(router.per_piece_cost * (1 + markup_pct / 100), 2)

    # Ensure deburr exists after milling ops if rule enabled
    if always_deburr:
        mill_work_centers = {"CNC_MILL_3AXIS", "CNC_MILL_5AXIS", "CNC_MILL_TURN", "MANUAL_MILL"}
        has_mill = any(op.work_center in mill_work_centers for op in router.operations)
        has_deburr = any("DEBURR" in op.work_center for op in router.operations)
        if has_mill and not has_deburr:
            last_mill_idx = max(
                i for i, op in enumerate(router.operations) if op.work_center in mill_work_centers
            )
            deburr_op = RouterOperation(
                op_number=f"{(last_mill_idx + 1) * 10 + 5:03d}",
                work_center="DEBURR_MANUAL",
                description="Deburr all machined edges and surfaces. Max burr height 0.010\". Break all sharp corners. (Added by company rule.)",
                setup_time_min=5,
                cycle_time_min=10,
                queue_time_min=60,
                wait_time_min=0,
                move_time_min=15,
                tooling=["Hand files", "Deburring tool", "Scotch-Brite"],
                confidence_score=95,
                confidence_rationale="WHY:Company rule requires deburr after all milling operations\nGOOD:Standard deburr process",
            )
            router.operations.insert(last_mill_idx + 1, deburr_op)

    # Ensure final inspection exists if rule enabled
    if always_inspect:
        has_inspect = any("INSPECT" in op.work_center for op in router.operations)
        if not has_inspect:
            router.operations.append(RouterOperation(
                op_number=f"{len(router.operations) * 10 + 10:03d}",
                work_center="INSPECT_MANUAL",
                description="Final inspection — verify all dimensions and requirements before release. (Added by company rule.)",
                setup_time_min=10,
                cycle_time_min=15,
                queue_time_min=60,
                wait_time_min=0,
                move_time_min=15,
                tooling=["Calipers", "Micrometer", "Height gauge"],
                confidence_score=95,
                confidence_rationale="WHY:Company rule requires final inspection before all shipments\nGOOD:Standard inspection process",
            ))

    return router
