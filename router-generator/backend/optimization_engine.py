"""
Three-pass optimization engine: SMED setup grouping, operation consolidation, make-vs-buy.
Takes a costed baseline router and produces an optimized version with dollar savings.
"""

from __future__ import annotations
import copy
import json
import os
from schemas import (
    ManufacturingRouter,
    RouterOperation,
    OptimizationResult,
    OptimizationChange,
)

_DB_PATH = os.path.join(os.path.dirname(__file__), "price_database.json")


def _load_db() -> dict:
    with open(_DB_PATH, "r") as f:
        return json.load(f)


def _is_machining_wc(wc: str) -> bool:
    return wc in (
        "CNC_MILL_3AXIS", "CNC_MILL_5AXIS", "CNC_LATHE", "CNC_MILL_TURN",
        "MANUAL_LATHE", "MANUAL_MILL", "SURFACE_GRINDER", "CYLINDRICAL_GRINDER",
        "JIG_BORE", "EDM_WIRE", "EDM_SINKER",
    )


def _is_inspection_wc(wc: str) -> bool:
    return wc in ("INSPECT_CMM", "INSPECT_MANUAL")


def _is_compliance_op(op: RouterOperation) -> bool:
    return op.compliance_flag in ("HOLD_POINT", "WITNESS_POINT")


def _get_combined_rate(wc: str, db: dict) -> float:
    machine_rate = db["machine_hourly_rates"].get(wc, 50.0)
    labor_base = db["labor_rate_by_work_center"].get(wc, 25.0)
    burden = db["labor_rates"]["burden_multiplier"]
    return machine_rate + labor_base * burden


def _recalculate_op_cost(op: RouterOperation, batch_size: int, db: dict) -> float:
    """Recalculate a single op cost after modification."""
    if op.outside_processing and op.work_center == "OUTSIDE_PROCESSING":
        return op.op_cost  # Don't change outside processing costs
    rate = _get_combined_rate(op.work_center, db)
    overhead_pct = db["overhead"]["overhead_percent_of_direct"]
    tooling = db["overhead"]["tooling_cost_per_piece_default"]
    setup_per_piece = op.setup_time_min / max(batch_size, 1)
    time_hours = (setup_per_piece + op.cycle_time_min) / 60.0
    direct = time_hours * rate
    return round(direct + tooling + direct * overhead_pct, 2)


# ── PASS 1: SMED SETUP GROUPING ─────────────────────────────────────────────

def _pass1_smed(ops: list[RouterOperation], batch_size: int, db: dict) -> tuple[list[RouterOperation], list[OptimizationChange]]:
    """
    Analyze machining operations for fixture/tooling overlap.
    Combine operations that share the same work center and can share setup.
    """
    changes: list[OptimizationChange] = []
    result = list(ops)
    i = 0

    while i < len(result) - 1:
        op_a = result[i]
        op_b = result[i + 1]

        # Only combine machining operations
        if not (_is_machining_wc(op_a.work_center) and _is_machining_wc(op_b.work_center)):
            i += 1
            continue

        # Don't combine across compliance boundaries
        if _is_compliance_op(op_a) or _is_compliance_op(op_b):
            i += 1
            continue

        # Check if same work center or compatible
        same_wc = op_a.work_center == op_b.work_center
        compatible_wc = (
            {op_a.work_center, op_b.work_center} <= {"CNC_MILL_3AXIS", "CNC_MILL_5AXIS"}
            or {op_a.work_center, op_b.work_center} <= {"CNC_LATHE", "CNC_MILL_TURN"}
        )

        if not (same_wc or compatible_wc):
            i += 1
            continue

        # Check tooling overlap (at least 1 shared tool for simple heuristic)
        shared_tools = set(op_a.tooling) & set(op_b.tooling)
        same_fixture = op_a.fixtures == op_b.fixtures and op_a.fixtures != ""

        if not (shared_tools or same_fixture or same_wc):
            i += 1
            continue

        # Calculate savings
        original_setup_total = op_a.setup_time_min + op_b.setup_time_min
        combined_setup = max(op_a.setup_time_min, op_b.setup_time_min) * 1.1  # 10% overhead
        time_saved_min = original_setup_total - combined_setup
        if time_saved_min <= 5:  # Not worth combining if <5 min saved
            i += 1
            continue

        rate = _get_combined_rate(op_a.work_center, db)
        dollar_savings = (time_saved_min / 60.0) * rate
        per_piece_savings = dollar_savings / max(batch_size, 1)

        # Combine
        combined = copy.deepcopy(op_a)
        combined.description = (
            f"{op_a.description} | COMBINED WITH: {op_b.description} "
            f"[SMED optimization — shared {'fixture' if same_fixture else 'work center'}, "
            f"saves {time_saved_min:.0f}min setup × ${rate:.0f}/hr = ${dollar_savings:.2f}/batch "
            f"(${per_piece_savings:.2f}/piece)]"
        )
        combined.setup_time_min = combined_setup
        combined.cycle_time_min = op_a.cycle_time_min + op_b.cycle_time_min
        combined.tooling = list(set(op_a.tooling + op_b.tooling))
        combined.plpo_setup_time = combined_setup
        combined.plpo_machine_time = combined.cycle_time_min
        combined.plpo_labor_time = combined.cycle_time_min
        combined.plpo_description_short = combined.description[:40]
        combined.plpo_description_long = combined.description

        combined.op_cost = _recalculate_op_cost(combined, batch_size, db)

        result[i] = combined
        result.pop(i + 1)

        changes.append(OptimizationChange(
            type="SETUP_REDUCTION",
            description=(
                f"Operations {op_a.op_number} and {op_b.op_number} combined — "
                f"both use {op_a.work_center}{' and same fixture' if same_fixture else ''} — "
                f"saves {time_saved_min:.0f}min setup × ${rate:.0f}/hr = "
                f"${dollar_savings:.2f} per batch (${per_piece_savings:.2f}/piece)"
            ),
            dollar_savings=round(dollar_savings, 2),
            ops_affected=[op_a.op_number, op_b.op_number],
        ))
        # Don't increment i — check if the combined op can merge with next

    return result, changes


# ── PASS 2: OPERATION CONSOLIDATION ──────────────────────────────────────────

def _pass2_consolidation(ops: list[RouterOperation], batch_size: int, db: dict) -> tuple[list[RouterOperation], list[OptimizationChange]]:
    """
    Evaluate adjacent operations for consolidation beyond SMED.
    More aggressive — looks at re-fixturing costs vs combined setup.
    """
    changes: list[OptimizationChange] = []
    result = list(ops)
    i = 0

    while i < len(result) - 1:
        op_a = result[i]
        op_b = result[i + 1]

        # Skip non-machining, compliance, and inspection ops
        if not _is_machining_wc(op_a.work_center) or not _is_machining_wc(op_b.work_center):
            i += 1
            continue
        if _is_compliance_op(op_a) or _is_compliance_op(op_b):
            i += 1
            continue
        if op_a.work_center != op_b.work_center:
            i += 1
            continue

        # Already combined by SMED? Skip if description contains COMBINED
        if "COMBINED WITH" in op_a.description:
            i += 1
            continue

        # Check if combining violates cycle time rule (3x limit)
        max_single = max(op_a.cycle_time_min, op_b.cycle_time_min)
        if (op_a.cycle_time_min + op_b.cycle_time_min) > 3 * max_single:
            i += 1
            continue

        # Calculate consolidation savings (eliminating one queue + move time)
        queue_saved = op_b.queue_time_min
        move_saved = op_b.move_time_min
        setup_saved = op_b.setup_time_min * 0.8  # 80% of second setup saved

        rate = _get_combined_rate(op_a.work_center, db)
        dollar_savings = (setup_saved / 60.0) * rate
        if dollar_savings < 5.0:  # Not worth it under $5
            i += 1
            continue

        # Consolidate
        combined = copy.deepcopy(op_a)
        combined.description = (
            f"{op_a.description} | CONSOLIDATED: {op_b.description} "
            f"[Saves ${dollar_savings:.2f}/batch by eliminating redundant setup]"
        )
        combined.setup_time_min = op_a.setup_time_min + op_b.setup_time_min * 0.2
        combined.cycle_time_min = op_a.cycle_time_min + op_b.cycle_time_min
        combined.tooling = list(set(op_a.tooling + op_b.tooling))
        combined.plpo_setup_time = combined.setup_time_min
        combined.plpo_machine_time = combined.cycle_time_min
        combined.plpo_labor_time = combined.cycle_time_min
        combined.plpo_description_short = combined.description[:40]
        combined.plpo_description_long = combined.description

        combined.op_cost = _recalculate_op_cost(combined, batch_size, db)

        result[i] = combined
        result.pop(i + 1)

        changes.append(OptimizationChange(
            type="OPERATION_COMBINED",
            description=(
                f"Operations {op_a.op_number} and {op_b.op_number} consolidated on {op_a.work_center} — "
                f"eliminates redundant setup, saves ${dollar_savings:.2f}/batch"
            ),
            dollar_savings=round(dollar_savings, 2),
            ops_affected=[op_a.op_number, op_b.op_number],
        ))

    return result, changes


# ── PASS 3: MAKE VS BUY ─────────────────────────────────────────────────────

def _pass3_make_vs_buy(ops: list[RouterOperation], batch_size: int, db: dict) -> tuple[list[RouterOperation], list[OptimizationChange]]:
    """
    Flag operations as outsource candidates and calculate make vs buy comparison.
    """
    changes: list[OptimizationChange] = []
    outside_rates = db["outside_processing_rates"]

    for op in ops:
        desc_lower = op.description.lower()
        wc = op.work_center

        # Already outside processing — skip
        if op.outside_processing:
            continue

        # Heat treat — compare in-house vs outside
        if wc == "HEAT_TREAT_FURNACE":
            in_house_cost = op.op_cost
            outside_cost = outside_rates.get("heat_treat_per_piece", 12.0)
            if outside_cost < in_house_cost * 0.85:  # At least 15% savings
                savings = in_house_cost - outside_cost
                op.outside_processing = True
                op.vendor_type = "HEAT_TREAT"
                op.op_cost = outside_cost
                op.plpo_control_key = "PP02"
                op.description += f" [OUTSOURCE RECOMMENDED: in-house ${in_house_cost:.2f} vs. outside ${outside_cost:.2f} — saves ${savings:.2f}/piece]"
                changes.append(OptimizationChange(
                    type="OUTSOURCE_RECOMMENDED",
                    description=f"Heat treatment at Op {op.op_number}: outsource saves ${savings:.2f}/piece (in-house ${in_house_cost:.2f} vs outside ${outside_cost:.2f})",
                    dollar_savings=round(savings * batch_size, 2),
                    ops_affected=[op.op_number],
                ))

        # Grinding — check if precision
        if wc in ("SURFACE_GRINDER", "CYLINDRICAL_GRINDER"):
            in_house_cost = op.op_cost
            outside_cost = (op.cycle_time_min / 60.0) * outside_rates.get("precision_grinding_per_hour", 95.0) / max(batch_size, 1)
            if outside_cost < in_house_cost * 0.80:
                savings = in_house_cost - outside_cost
                changes.append(OptimizationChange(
                    type="OUTSOURCE_RECOMMENDED",
                    description=f"Grinding at Op {op.op_number}: consider outsource — saves ${savings:.2f}/piece",
                    dollar_savings=round(savings * batch_size, 2),
                    ops_affected=[op.op_number],
                ))

    return ops, changes


def optimize(router: ManufacturingRouter, batch_size: int) -> OptimizationResult:
    """Run all three optimization passes and return the optimized router with savings."""
    db = _load_db()
    baseline_cost = router.total_cost
    baseline_per_piece = router.per_piece_cost

    # Deep copy for optimization
    opt_router = copy.deepcopy(router)
    all_changes: list[OptimizationChange] = []

    # Pass 1: SMED
    opt_ops, smed_changes = _pass1_smed(opt_router.operations, batch_size, db)
    opt_router.operations = opt_ops
    all_changes.extend(smed_changes)

    # Pass 2: Consolidation
    opt_ops, consol_changes = _pass2_consolidation(opt_router.operations, batch_size, db)
    opt_router.operations = consol_changes and opt_ops or opt_ops  # always use opt_ops
    all_changes.extend(consol_changes)

    # Pass 3: Make vs Buy
    opt_ops, mvb_changes = _pass3_make_vs_buy(opt_router.operations, batch_size, db)
    opt_router.operations = opt_ops
    all_changes.extend(mvb_changes)

    # Renumber operations
    for i, op in enumerate(opt_router.operations):
        num = f"{(i + 1) * 10:03d}"
        op.op_number = num
        op.plpo_op_number = num

    # Recalculate totals
    total_ops_cost = sum(op.op_cost for op in opt_router.operations)
    opt_router.per_piece_cost = round(opt_router.material_cost + total_ops_cost + 1.50, 2)  # +packaging
    opt_router.total_cost = round(opt_router.per_piece_cost * batch_size, 2)

    total_savings = baseline_cost - opt_router.total_cost
    savings_pct = (total_savings / baseline_cost * 100) if baseline_cost > 0 else 0

    # Build summary
    smed_count = sum(1 for c in all_changes if c.type == "SETUP_REDUCTION")
    consol_count = sum(1 for c in all_changes if c.type == "OPERATION_COMBINED")
    outsource_count = sum(1 for c in all_changes if c.type == "OUTSOURCE_RECOMMENDED")
    smed_savings = sum(c.dollar_savings for c in all_changes if c.type == "SETUP_REDUCTION")
    consol_savings = sum(c.dollar_savings for c in all_changes if c.type == "OPERATION_COMBINED")
    outsource_savings = sum(c.dollar_savings for c in all_changes if c.type == "OUTSOURCE_RECOMMENDED")

    summary_parts = []
    if smed_count:
        summary_parts.append(f"{smed_count} setup reduction(s) saving ${smed_savings:.2f}")
    if consol_count:
        summary_parts.append(f"{consol_count} operation consolidation(s) saving ${consol_savings:.2f}")
    if outsource_count:
        summary_parts.append(f"{outsource_count} outsource recommendation(s) saving ${outsource_savings:.2f}")

    summary = (
        f"Optimization reduced total batch cost from ${baseline_cost:.2f} to ${opt_router.total_cost:.2f} "
        f"({savings_pct:.1f}% reduction). "
        + ("; ".join(summary_parts) + "." if summary_parts else "No optimizations applicable — baseline router is already efficient.")
    )

    return OptimizationResult(
        optimized_router=opt_router,
        changes_made=all_changes,
        total_baseline_cost=baseline_cost,
        total_optimized_cost=opt_router.total_cost,
        total_savings_dollars=round(total_savings, 2),
        total_savings_percent=round(savings_pct, 1),
        optimization_summary=summary,
    )
