"""
Process Selection Engine — runs BEFORE the router engine.

Classifies part geometry from the Gemini extraction and recommends the
optimal manufacturing process using 5 decision trees. Always evaluates
all viable options and recommends the cheapest that meets tolerance and
lead time requirements. Never assumes CNC machining by default.
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field

from schemas import DrawingExtraction


# ── Output Models ─────────────────────────────────────────────────────────────

@dataclass
class ProcessAlternative:
    process: str
    estimated_cost: float
    note: str


@dataclass
class ToleranceRelaxation:
    feature_id: str
    feature_description: str
    current_tolerance: str
    suggested_tolerance: str
    savings_per_piece: float
    rationale: str


@dataclass
class MaterialOptimization:
    current_material: str
    suggested_material: str
    cost_reduction_percent: float
    rationale: str
    risks: str


@dataclass
class ProcessSelectionResult:
    part_type: str = ""
    primary_process: str = ""
    secondary_processes: list[str] = field(default_factory=list)
    process_rationale: str = ""
    alternative_processes: list[ProcessAlternative] = field(default_factory=list)
    estimated_cost_primary: float = 0.0
    estimated_lead_time_days: int = 3
    cost_drivers: list[str] = field(default_factory=list)
    optimization_opportunities: list[str] = field(default_factory=list)
    tolerance_relaxations: list[ToleranceRelaxation] = field(default_factory=list)
    material_optimizations: list[MaterialOptimization] = field(default_factory=list)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _parse_mm(value) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        m = re.search(r"(\d+\.?\d*)", value)
        if m:
            return float(m.group(1))
    return None


def _parse_tolerance_mm(tol_str: str) -> float | None:
    if not tol_str:
        return None
    m = re.search(r"[±+\-]?\s*(\d+\.?\d*)\s*(mm|µm|um)?", tol_str, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = (m.group(2) or "mm").lower()
    if unit in ("µm", "um"):
        val /= 1000.0
    return val


def _material_category(material_spec: str) -> str:
    upper = material_spec.upper()
    if any(k in upper for k in ["6061", "7075", "2024", "5052", "ALUM", "AL "]):
        return "aluminum"
    if any(k in upper for k in ["304", "316", "17-4", "STAINLESS", "SS "]):
        return "stainless"
    if any(k in upper for k in ["TITANIUM", "TI-6AL", "TI 6"]):
        return "titanium"
    if any(k in upper for k in ["INCONEL", "625", "718", "HASTELLOY"]):
        return "superalloy"
    if any(k in upper for k in ["BRASS", "C360", "BRONZE"]):
        return "copper_alloy"
    if any(k in upper for k in ["GAUGE", "SHEET", "HOT ROLL", "COLD ROLL", "A36", "1018", "1045", "4140", "4340"]):
        return "steel"
    return "steel"


def _estimate_part_envelope_mm(extraction: DrawingExtraction) -> tuple[float, float, float]:
    """Rough estimate of part bounding box (X, Y, Z) in mm from features."""
    dims = []
    for f in extraction.features:
        for v in f.dimensions.values():
            val = _parse_mm(v)
            if val:
                dims.append(val)
    if not dims:
        return 100.0, 100.0, 50.0
    max_dim = max(dims)
    med_dim = sorted(dims)[len(dims) // 2] if len(dims) > 1 else max_dim * 0.5
    min_dim = min(dims) if len(dims) > 2 else max_dim * 0.1
    return max_dim, med_dim, min_dim


def _tightest_tolerance(extraction: DrawingExtraction) -> float:
    """Return the tightest tolerance value on the part in mm."""
    tols = []
    for f in extraction.features:
        v = _parse_tolerance_mm(f.tolerance)
        if v:
            tols.append(v)
    for g in extraction.gdt_callouts:
        v = _parse_tolerance_mm(g.tolerance_value)
        if v:
            tols.append(v)
    return min(tols) if tols else 0.1


def _has_feature_type(extraction: DrawingExtraction, *types: str) -> bool:
    return any(f.type.lower() in types for f in extraction.features)


def _count_feature_types(extraction: DrawingExtraction) -> int:
    return len({f.type.lower() for f in extraction.features})


def _has_bent_features(extraction: DrawingExtraction) -> bool:
    return _has_feature_type(extraction, "bend") or any(
        "bend" in n.lower() or "form" in n.lower() or "brake" in n.lower()
        for n in extraction.notes.sequence_directives + extraction.notes.undefined_tbd
    )


def _has_rotational_features(extraction: DrawingExtraction) -> bool:
    return _has_feature_type(extraction, "shoulder", "groove", "external_profile") or any(
        "lathe" in (f.process_implication or "").lower() or "turn" in (f.process_implication or "").lower()
        for f in extraction.features
    )


def _has_complex_3d(extraction: DrawingExtraction) -> bool:
    return any(
        "5-axis" in (f.process_implication or "").lower() or
        "undercut" in (f.process_implication or "").lower() or
        "freeform" in (f.process_implication or "").lower()
        for f in extraction.features
    ) or _count_feature_types(extraction) >= 6


# ── Part Classification ───────────────────────────────────────────────────────

def classify_part(extraction: DrawingExtraction) -> str:
    """Classify the part into one of 5 primary categories."""
    x, y, z = _estimate_part_envelope_mm(extraction)
    min_dim = min(x, y, z)
    mat = _material_category(extraction.material_spec)

    # SHEET_METAL: thin material + bends
    if _has_bent_features(extraction) and min_dim < 6:
        return "SHEET_METAL"

    # COMPLEX_3D: freeform, undercuts, or many unique setups
    if _has_complex_3d(extraction) and len(extraction.features) >= 5:
        return "COMPLEX_3D"

    # ROTATIONAL: dominant turned features
    if _has_rotational_features(extraction) and not _has_feature_type(extraction, "pocket", "slot"):
        return "ROTATIONAL"

    # FLAT_PROFILE: thin, uniform, no deep pockets
    deep_pockets = any(
        f.type.lower() in ("pocket", "slot") and
        _parse_mm(f.dimensions.get("depth", 0) or f.depth or 0) is not None and
        (_parse_mm(f.dimensions.get("depth", f.depth or "0") or "0") or 0) > 25
        for f in extraction.features
    )
    if min_dim < 75 and not deep_pockets and not _has_rotational_features(extraction) and not _has_bent_features(extraction):
        # Further confirm with lack of multi-face features
        if _count_feature_types(extraction) <= 4:
            return "FLAT_PROFILE"

    return "PRISMATIC"


# ── Decision Tree 1: Flat Profile ─────────────────────────────────────────────

def _tree_flat_profile(extraction: DrawingExtraction, batch_size: int, x: float, y: float, z: float) -> ProcessSelectionResult:
    mat = _material_category(extraction.material_spec)
    thickness = min(x, y, z)
    tightest = _tightest_tolerance(extraction)
    perimeter_mm = 2 * (x + y)
    perimeter_ft = perimeter_mm / 304.8

    # Estimate laser vs waterjet vs plasma
    has_haz_concern = mat in ("titanium", "superalloy") or bool(extraction.notes.heat_treatment)
    laser_viable = (
        (mat == "aluminum" and thickness <= 15) or
        (mat == "steel" and thickness <= 25) or
        (mat == "stainless" and thickness <= 20) or
        (mat == "copper_alloy" and thickness <= 6)
    )
    plasma_viable = mat in ("steel", "stainless") and thickness >= 3 and tightest >= 0.5

    # Cost estimates
    laser_cost = perimeter_ft * 2.5 + 100  # programming setup
    waterjet_cost = perimeter_ft * 5.0 + 150
    plasma_cost = perimeter_ft * 1.0 + 50
    cnc_billet_cost = (x * y * thickness / 1e6) * 7.8 * 3.80 * 1.65 + (len(extraction.features) * 8.0)  # rough billet + machining

    # Need secondary CNC?
    needs_secondary_cnc = tightest < 0.1 or any(
        "H7" in f.tolerance or "H6" in f.tolerance
        for f in extraction.features
    )
    secondary_ops = []
    secondary_cost = 0.0
    if needs_secondary_cnc:
        secondary_ops = ["CNC_MILL_3AXIS for precision holes/bores after cutting"]
        secondary_cost = len([f for f in extraction.features if "H7" in f.tolerance or tightest < 0.1]) * 12.0

    # Stamping check
    stamping_viable = batch_size >= 500 and _count_feature_types(extraction) <= 3
    stamping_tooling = 8000
    stamping_per_piece = 0.80
    stamping_total = stamping_tooling / batch_size + stamping_per_piece

    # Pick primary
    if has_haz_concern or not laser_viable:
        primary = "WATERJET_CUT"
        primary_cost = waterjet_cost + secondary_cost
        rationale = (
            f"Waterjet cutting recommended: "
            f"{'Heat-sensitive material requires no HAZ — waterjet is the only thermal-process-free option. ' if has_haz_concern else ''}"
            f"{'Material thickness ({:.0f}mm) exceeds laser limits for {}. '.format(thickness, mat) if not laser_viable else ''}"
            f"Estimated cut time ~{perimeter_ft*1.5:.0f} min at ~${waterjet_cost:.0f} operating cost. "
            f"{'Secondary CNC boring required for {:.2f}mm tolerance features — adds ~${:.0f}. '.format(tightest, secondary_cost) if needs_secondary_cnc else ''}"
            f"Total estimated: ${primary_cost:.0f} vs ${cnc_billet_cost:.0f} for full CNC from billet."
        )
        alternatives = [
            ProcessAlternative("CNC_MILL_3AXIS", cnc_billet_cost, f"Full billet machining: ${cnc_billet_cost:.0f} — significantly more expensive for a flat 2D profile"),
        ]
        if laser_viable and not has_haz_concern:
            alternatives.insert(0, ProcessAlternative("LASER_CUT", laser_cost + secondary_cost,
                f"Laser viable at {thickness:.0f}mm but waterjet preferred due to {'HAZ concern' if has_haz_concern else 'material type'}"))
    elif laser_viable and not has_haz_concern:
        primary = "LASER_CUT"
        primary_cost = laser_cost + secondary_cost
        rationale = (
            f"Laser cutting recommended: {mat} at {thickness:.0f}mm is within laser capability. "
            f"Profile cut (~{perimeter_ft:.1f} ft) estimated at ${laser_cost:.0f} including programming. "
            f"{'Secondary CNC boring for precision holes adds ~${:.0f}. '.format(secondary_cost) if needs_secondary_cnc else ''}"
            f"Total ${primary_cost:.0f} vs ${cnc_billet_cost:.0f} for full CNC from billet — "
            f"{((cnc_billet_cost - primary_cost) / cnc_billet_cost * 100):.0f}% savings."
        )
        alternatives = [
            ProcessAlternative("WATERJET_CUT", waterjet_cost + secondary_cost,
                f"Waterjet: ${waterjet_cost + secondary_cost:.0f} — 30-50% slower than laser at this thickness, higher abrasive cost, but HAZ-free if needed"),
            ProcessAlternative("CNC_MILL_3AXIS", cnc_billet_cost,
                f"Full billet CNC: ${cnc_billet_cost:.0f} — justified only if all features are 3D and cannot be cut flat"),
        ]
    else:
        primary = "PLASMA_CUT"
        primary_cost = plasma_cost + secondary_cost
        rationale = (
            f"Plasma cutting viable: {mat} steel at {thickness:.0f}mm, tolerance requirement {tightest:.1f}mm allows plasma cut quality. "
            f"Cheapest process at ${plasma_cost:.0f}. If tighter edge quality needed, upgrade to laser."
        )
        alternatives = [
            ProcessAlternative("LASER_CUT", laser_cost + secondary_cost, f"Laser: ${laser_cost:.0f} — better edge quality, tighter tolerances"),
            ProcessAlternative("WATERJET_CUT", waterjet_cost + secondary_cost, f"Waterjet: ${waterjet_cost:.0f} — HAZ-free, best edge quality"),
        ]

    if stamping_viable and stamping_total < primary_cost * 0.7:
        alternatives.append(ProcessAlternative("STAMPING",
            stamping_tooling + stamping_per_piece * batch_size,
            f"Stamping viable at batch {batch_size}: tooling ${stamping_tooling:,} + ${stamping_per_piece:.2f}/pc = ${stamping_total:.2f}/pc amortized. Breakeven at ~{int(stamping_tooling / (primary_cost - stamping_per_piece))} pieces."))

    cost_drivers = [
        f"Cut perimeter length: {perimeter_mm:.0f}mm ({perimeter_ft:.1f} ft) drives process time",
        f"Material: {extraction.material_spec} — {mat} at {thickness:.0f}mm thickness",
    ]
    if needs_secondary_cnc:
        cost_drivers.append(f"Secondary CNC required for {tightest:.3f}mm tolerance features")

    opps = []
    opps.append(
        f"This is a flat 2D profile — {'laser' if laser_viable and not has_haz_concern else 'waterjet'} cutting "
        f"should replace any CNC billet machining of the profile shape, saving "
        f"~${cnc_billet_cost - primary_cost:.0f}/piece."
    )
    if needs_secondary_cnc:
        opps.append("Only tight-tolerance holes require secondary CNC — cut the blank first, then bore only those holes.")

    return ProcessSelectionResult(
        part_type="FLAT_PROFILE",
        primary_process=primary,
        secondary_processes=secondary_ops,
        process_rationale=rationale,
        alternative_processes=alternatives,
        estimated_cost_primary=round(primary_cost, 2),
        estimated_lead_time_days=2 if primary == "LASER_CUT" else 3,
        cost_drivers=cost_drivers,
        optimization_opportunities=opps,
    )


# ── Decision Tree 2: Prismatic ────────────────────────────────────────────────

def _tree_prismatic(extraction: DrawingExtraction, batch_size: int, x: float, y: float, z: float) -> ProcessSelectionResult:
    mat = _material_category(extraction.material_spec)
    tightest = _tightest_tolerance(extraction)
    volume_cm3 = (x * y * z) / 1000
    material_prices = {"aluminum": 8.5, "stainless": 9.8, "titanium": 85, "superalloy": 55, "steel": 3.8, "copper_alloy": 9.5}
    mat_price = material_prices.get(mat, 5.0)
    waste_factor = {"aluminum": 0.65, "stainless": 0.80, "titanium": 0.90, "superalloy": 0.90, "steel": 0.70, "copper_alloy": 0.75}.get(mat, 0.70)
    billet_weight_kg = volume_cm3 * 2.7 / 1000 * (1 + waste_factor)  # density ~2.7 for al, rough
    density = {"aluminum": 2.7, "stainless": 8.0, "titanium": 4.5, "superalloy": 8.4, "steel": 7.8, "copper_alloy": 8.5}.get(mat, 7.8)
    billet_weight_kg = volume_cm3 * density / 1000 * (1 + waste_factor)
    billet_cost = billet_weight_kg * mat_price
    num_ops = max(len(extraction.features), 3)
    machining_cost = num_ops * 8.5 + 45  # rough op cost estimate
    cnc_total = billet_cost + machining_cost

    # Casting viability
    castable = mat in ("aluminum", "steel", "copper_alloy")
    casting_viable = batch_size >= 25 and castable and volume_cm3 > 100
    investment_viable = batch_size >= 50 and mat in ("stainless", "steel", "superalloy")

    # Die casting
    die_cast_viable = batch_size >= 1000 and mat == "aluminum"

    # Forging
    forging_viable = batch_size >= 100 and mat in ("steel", "aluminum", "titanium")

    alternatives = []
    cost_drivers = [
        f"Billet material ({extraction.material_spec}): ${billet_cost:.0f} (~{waste_factor*100:.0f}% waste factor)",
        f"Machining: {num_ops} estimated operations at ~${machining_cost:.0f}",
    ]

    if casting_viable:
        pattern_cost = 3000
        casting_per_piece = cnc_total * 0.45
        casting_total = (pattern_cost / batch_size) + casting_per_piece
        if casting_total < cnc_total * 0.85:
            alternatives.append(ProcessAlternative(
                "SAND_CAST_MACHINE",
                casting_total,
                f"Sand casting: pattern ${pattern_cost:,} amortized = ${pattern_cost/batch_size:.0f}/pc + casting/machining ${casting_per_piece:.0f} = ${casting_total:.0f}/pc. Breakeven at ~{int(pattern_cost/(cnc_total-casting_per_piece))} pieces."
            ))

    if investment_viable:
        tooling = 12000
        inv_per_piece = cnc_total * 0.40
        inv_total = (tooling / batch_size) + inv_per_piece
        alternatives.append(ProcessAlternative(
            "INVESTMENT_CAST_MACHINE",
            inv_total,
            f"Investment casting: tooling ${tooling:,} + ${inv_per_piece:.0f}/pc machining = ${inv_total:.0f}/pc at batch {batch_size}. Best for complex {mat} geometry."
        ))

    if die_cast_viable:
        die_tooling = 30000
        die_per_piece = 1.50
        die_total = (die_tooling / batch_size) + die_per_piece
        alternatives.append(ProcessAlternative(
            "DIE_CAST_MACHINE",
            die_total,
            f"Die casting at qty {batch_size}: tooling ${die_tooling:,} amortized = ${die_per_piece:.2f}/pc + minimal machining. Breakeven at ~{int(die_tooling/(cnc_total-die_per_piece))} pieces."
        ))

    if forging_viable:
        forge_tooling = 15000
        forge_per_piece = cnc_total * 0.50
        forge_total = (forge_tooling / batch_size) + forge_per_piece
        alternatives.append(ProcessAlternative(
            "FORGE_MACHINE",
            forge_total,
            f"Forging: better grain structure for structural loads. Tooling ${forge_tooling:,} + machining = ${forge_total:.0f}/pc. Recommend for fatigue-critical parts."
        ))

    # Determine best recommendation
    all_options = [(cnc_total, "CNC_MILL_3AXIS", "CNC machining from billet")] + [
        (a.estimated_cost, a.process, a.note) for a in alternatives
    ]
    all_options.sort(key=lambda x: x[0])
    best_cost, best_process, best_note = all_options[0]

    if best_process == "CNC_MILL_3AXIS":
        rationale = (
            f"CNC machining from billet is the best option at batch size {batch_size}. "
            f"No casting or forging process breaks even below {batch_size} pieces at this part size. "
            f"Material: ${billet_cost:.0f}, Machining: ${machining_cost:.0f}, Total: ${cnc_total:.0f}/pc."
        )
        lead_time = 5
    else:
        savings = cnc_total - best_cost
        rationale = (
            f"{best_process.replace('_', ' ').title()} recommended at batch size {batch_size}. "
            f"Saves ~${savings:.0f}/piece vs. CNC billet machining. "
            f"{best_note}"
        )
        lead_time = 25 if "CAST" in best_process else 15

    opps = []
    if batch_size < 25:
        opps.append(f"At batch size {batch_size}, CNC from billet is correct. Re-evaluate casting at 25+ pieces.")
    if billet_cost > machining_cost * 2:
        opps.append(f"Material cost (${billet_cost:.0f}) dominates — near-net-shape process (casting/forging) would significantly reduce cost at higher volumes.")

    return ProcessSelectionResult(
        part_type="PRISMATIC",
        primary_process=best_process,
        secondary_processes=["CNC_MILL_3AXIS for critical features"] if best_process != "CNC_MILL_3AXIS" else [],
        process_rationale=rationale,
        alternative_processes=[a for a in alternatives if a.process != best_process] + (
            [ProcessAlternative("CNC_MILL_3AXIS", cnc_total, f"CNC billet: ${cnc_total:.0f}/pc — always viable, no tooling investment")] if best_process != "CNC_MILL_3AXIS" else []
        ),
        estimated_cost_primary=round(best_cost, 2),
        estimated_lead_time_days=lead_time,
        cost_drivers=cost_drivers,
        optimization_opportunities=opps,
    )


# ── Decision Tree 3: Rotational ───────────────────────────────────────────────

def _tree_rotational(extraction: DrawingExtraction, batch_size: int, x: float, y: float, z: float) -> ProcessSelectionResult:
    diameter = min(x, y)
    length = z if z > diameter else max(x, y)
    tightest = _tightest_tolerance(extraction)
    mat = _material_category(extraction.material_spec)

    needs_grinding = tightest < 0.01 or any(
        sf.ra_value <= 0.8 for sf in extraction.surface_finishes
    )
    swiss_viable = diameter < 32 and length > diameter * 3 and batch_size >= 200

    lathe_cost = 35.0 + len(extraction.features) * 4.5
    grind_cost = lathe_cost + 18.0 if needs_grinding else 0
    swiss_setup = 1200
    swiss_per_piece = lathe_cost * 0.35
    swiss_total = (swiss_setup / batch_size) + swiss_per_piece

    primary = "CNC_LATHE"
    primary_cost = lathe_cost + grind_cost
    rationale = (
        f"CNC lathe is the primary process for this rotational part (~Ø{diameter:.0f}mm × {length:.0f}mm). "
        f"{'Cylindrical grinding required after turning: Ra ≤0.8µm or tolerance ≤0.01mm specified. ' if needs_grinding else ''}"
        f"Estimated: ${primary_cost:.0f}/pc at batch {batch_size}."
    )
    alternatives = []
    if swiss_viable and swiss_total < lathe_cost * 0.7:
        alternatives.append(ProcessAlternative(
            "SWISS_SCREW_MACHINE",
            swiss_total,
            f"Swiss screw machine: setup ${swiss_setup} amortized + ${swiss_per_piece:.0f}/pc = ${swiss_total:.0f}/pc. "
            f"Diameter {diameter:.0f}mm < 32mm qualifies. Breaks even at ~{int(swiss_setup/(lathe_cost-swiss_per_piece))} pieces."
        ))
    if needs_grinding:
        alternatives.append(ProcessAlternative(
            "CNC_LATHE_CENTERLESS_GRIND",
            lathe_cost + 10.0,
            f"Centerless grinding after turning: ±0.002–0.005mm OD tolerance, Ra 0.1–0.4µm. Cheaper than cylindrical grinding for simple OD work at volume."
        ))

    cost_drivers = [
        f"Turning: {len(extraction.features)} features, estimated {len(extraction.features) * 3} min cycle",
        f"{'Grinding adds ~$18/pc for Ra ≤0.8µm requirement' if needs_grinding else 'No grinding required'}",
    ]

    return ProcessSelectionResult(
        part_type="ROTATIONAL",
        primary_process=primary,
        secondary_processes=["CYLINDRICAL_GRINDER"] if needs_grinding else [],
        process_rationale=rationale,
        alternative_processes=alternatives,
        estimated_cost_primary=round(primary_cost, 2),
        estimated_lead_time_days=3,
        cost_drivers=cost_drivers,
        optimization_opportunities=[
            f"Swiss screw machine viable at {batch_size} pieces for Ø{diameter:.0f}mm diameter — evaluate if volume increases."
        ] if not swiss_viable and diameter < 32 else [],
    )


# ── Decision Tree 4: Sheet Metal ──────────────────────────────────────────────

def _tree_sheet_metal(extraction: DrawingExtraction, batch_size: int, x: float, y: float, z: float) -> ProcessSelectionResult:
    thickness = min(x, y, z)
    mat = _material_category(extraction.material_spec)
    num_bends = sum(1 for f in extraction.features if f.type.lower() == "bend")
    blank_area_m2 = (x * y) / 1e6

    laser_cost = (x + y) / 304.8 * 2.5 + 100 + num_bends * 15  # cut + brake time
    stamp_tooling = 8000 + num_bends * 2000
    stamp_per_piece = 0.60
    stamp_total = (stamp_tooling / batch_size) + stamp_per_piece

    if batch_size >= 500 and stamp_total < laser_cost * 0.65:
        primary = "STAMP_FORM"
        primary_cost = stamp_total
        rationale = (
            f"Stamping recommended at batch size {batch_size}: tooling ${stamp_tooling:,} amortized = ${stamp_tooling/batch_size:.0f}/pc + ${stamp_per_piece:.2f}/pc forming = ${stamp_total:.0f}/pc. "
            f"Laser+brake at ${laser_cost:.0f}/pc would be ${(laser_cost-stamp_total)*batch_size:,.0f} more expensive over this batch. "
            f"Breakeven at ~{int(stamp_tooling/(laser_cost-stamp_per_piece))} pieces."
        )
        alternatives = [ProcessAlternative("LASER_CUT_BRAKE_PRESS", laser_cost,
            f"Laser + brake press: ${laser_cost:.0f}/pc — no tooling investment, better for low-medium volume or frequent design changes")]
    else:
        primary = "LASER_CUT_BRAKE_PRESS"
        primary_cost = laser_cost
        rationale = (
            f"Laser cut + CNC brake press recommended: {mat} sheet, {thickness:.1f}mm thickness, {num_bends} bend(s). "
            f"No tooling investment. Laser cuts blank (~{(x+y)/304.8:.1f} ft cut), "
            f"brake press forms {num_bends} bend(s). Estimated ${laser_cost:.0f}/pc at batch {batch_size}. "
            f"{'Stamping becomes viable at ~' + str(int(stamp_tooling/(laser_cost-stamp_per_piece))) + ' pieces.' if batch_size < 500 else ''}"
        )
        alternatives = [ProcessAlternative("STAMP_FORM", stamp_total,
            f"Stamping: tooling ${stamp_tooling:,} + ${stamp_per_piece:.2f}/pc — viable at {int(stamp_tooling/(laser_cost-stamp_per_piece))}+ pieces")]

    return ProcessSelectionResult(
        part_type="SHEET_METAL",
        primary_process=primary,
        secondary_processes=[],
        process_rationale=rationale,
        alternative_processes=alternatives,
        estimated_cost_primary=round(primary_cost, 2),
        estimated_lead_time_days=2 if primary == "LASER_CUT_BRAKE_PRESS" else 21,
        cost_drivers=[
            f"Sheet blank: {x:.0f}×{y:.0f}mm {thickness:.1f}mm {mat}",
            f"{num_bends} bend(s) — each adds ~$15 press brake setup time",
        ],
        optimization_opportunities=[
            f"Design for standard bend radii (1× material thickness) to avoid tooling changes.",
            f"Nest multiple parts per sheet to improve material utilization (target >70%).",
        ],
    )


# ── Decision Tree 5: Complex 3D ───────────────────────────────────────────────

def _tree_complex_3d(extraction: DrawingExtraction, batch_size: int, x: float, y: float, z: float) -> ProcessSelectionResult:
    mat = _material_category(extraction.material_spec)
    volume_cm3 = (x * y * z) / 1000

    five_axis_cost = len(extraction.features) * 12.0 + 85.0
    additive_cost_per_cm3 = {"titanium": 18.0, "superalloy": 22.0, "stainless": 12.0, "steel": 8.0, "aluminum": 6.0}.get(mat, 10.0)
    additive_cost = volume_cm3 * additive_cost_per_cm3 * 0.4 + 150  # near-net-shape ~40% volume

    has_internal_channels = any(
        "channel" in (f.process_implication or "").lower() or "internal" in (f.process_implication or "").lower()
        for f in extraction.features
    )
    buy_to_fly = 1 + {"aluminum": 0.65, "titanium": 0.90, "superalloy": 0.90, "stainless": 0.80, "steel": 0.70}.get(mat, 0.70)

    if (has_internal_channels or (mat in ("titanium", "superalloy") and buy_to_fly > 8)) and batch_size <= 10:
        primary = "METAL_ADDITIVE_DMLS"
        primary_cost = additive_cost
        rationale = (
            f"Metal additive (DMLS/SLM) recommended: "
            f"{'Internal channels detected — cannot be machined conventionally. ' if has_internal_channels else ''}"
            f"{'Buy-to-fly ratio from billet would exceed 8:1 — additive near-net-shape brings this to ~1.5:1. ' if mat in ('titanium', 'superalloy') else ''}"
            f"Estimated ${additive_cost:.0f}/pc. Note: post-machining of critical features still required."
        )
        alternatives = [ProcessAlternative("CNC_MILL_5AXIS", five_axis_cost,
            f"5-axis CNC: ${five_axis_cost:.0f}/pc — possible if no trapped geometry, but high buy-to-fly ratio")]
    else:
        primary = "CNC_MILL_5AXIS"
        primary_cost = five_axis_cost
        rationale = (
            f"5-axis CNC machining recommended for this complex 3D part. "
            f"Estimated {_count_feature_types(extraction)} unique feature types requiring multiple orientations. "
            f"5-axis consolidates to fewer setups vs. 3-axis (1.5–2× hourly rate but eliminates re-fixturing). "
            f"Estimated ${five_axis_cost:.0f}/pc at batch {batch_size}."
        )
        alternatives = []
        if additive_cost < five_axis_cost * 0.8 and batch_size <= 5:
            alternatives.append(ProcessAlternative("METAL_ADDITIVE_DMLS", additive_cost,
                f"Additive at ${additive_cost:.0f}/pc — consider for 1-5 pieces with internal features or extreme complexity"))

    return ProcessSelectionResult(
        part_type="COMPLEX_3D",
        primary_process=primary,
        secondary_processes=["CNC_MILL_3AXIS for critical tolerance features after additive build"] if primary == "METAL_ADDITIVE_DMLS" else [],
        process_rationale=rationale,
        alternative_processes=alternatives,
        estimated_cost_primary=round(primary_cost, 2),
        estimated_lead_time_days=5 if primary == "CNC_MILL_5AXIS" else 10,
        cost_drivers=[
            f"Complex geometry: {_count_feature_types(extraction)} feature types, likely 4+ setups",
            f"Material: {extraction.material_spec} — {mat} buy-to-fly factor {buy_to_fly:.1f}×",
        ],
        optimization_opportunities=[
            "Review if any features can be eliminated or simplified to reduce setup count.",
            "Confirm 5-axis is required — some complex-looking parts can be done on 3-axis with clever fixturing at lower cost.",
        ],
    )


# ── Tolerance Relaxation Scanner ──────────────────────────────────────────────

def _scan_tolerance_relaxations(extraction: DrawingExtraction) -> list[ToleranceRelaxation]:
    results = []

    for f in extraction.features:
        tol = _parse_tolerance_mm(f.tolerance)
        ftype = f.type.lower()
        dim_vals = list(f.dimensions.values())

        # Clearance holes toleranced unnecessarily tight
        if ftype in ("hole", "blind_hole") and tol is not None and tol < 0.1:
            is_bearing = "H6" in f.tolerance or "H7" in f.tolerance
            is_clearance = any("clearance" in str(v).lower() for v in dim_vals)
            if not is_bearing:
                results.append(ToleranceRelaxation(
                    feature_id=f.id,
                    feature_description=f"{ftype} {f.dimensions}",
                    current_tolerance=f.tolerance,
                    suggested_tolerance="±0.2mm",
                    savings_per_piece=8.50,
                    rationale=(
                        f"Feature {f.id} ({ftype}): tolerance {f.tolerance} appears tighter than needed for a clearance hole. "
                        f"ISO standard bolt clearance allows ±0.2mm position. "
                        f"Relaxing eliminates the boring/reaming operation and saves ~$8.50/piece. "
                        f"Confirm with design engineer that this hole is not a precision fit."
                    )
                ))

        # Non-datum surfaces with very tight flatness
        if ftype == "external_profile" and tol is not None and tol < 0.02:
            results.append(ToleranceRelaxation(
                feature_id=f.id,
                feature_description=f"External profile {f.dimensions}",
                current_tolerance=f.tolerance,
                suggested_tolerance="±0.05mm",
                savings_per_piece=6.00,
                rationale=(
                    f"Feature {f.id} external profile: tolerance {f.tolerance} is extremely tight. "
                    f"If this surface does not mate with a precision component, ±0.05mm is typically sufficient "
                    f"and saves the dedicated finish pass (~$6/piece). Verify function with design engineer."
                )
            ))

    # GD&T callouts
    for gdt in extraction.gdt_callouts:
        tol = _parse_tolerance_mm(gdt.tolerance_value)
        if tol is None:
            continue

        if gdt.tolerance_type in ("position", "POSITION") and tol < 0.1:
            results.append(ToleranceRelaxation(
                feature_id=gdt.applies_to_feature,
                feature_description=f"Position callout on {gdt.applies_to_feature}",
                current_tolerance=gdt.tolerance_value,
                suggested_tolerance="⊕0.2mm",
                savings_per_piece=10.00,
                rationale=(
                    f"Position tolerance {gdt.tolerance_value} on {gdt.applies_to_feature}. "
                    f"If this is a standard bolt clearance hole, position ±0.2mm is sufficient per ISO 286. "
                    f"Tightening to {gdt.tolerance_value} requires CNC probing cycle — saves ~$10/piece if relaxed. "
                    f"Do not relax if this is a press-fit, bearing seat, or precision locating feature."
                )
            ))

        if gdt.tolerance_type in ("flatness", "FLATNESS") and tol < 0.05:
            results.append(ToleranceRelaxation(
                feature_id=gdt.applies_to_feature,
                feature_description=f"Flatness callout on {gdt.applies_to_feature}",
                current_tolerance=gdt.tolerance_value,
                suggested_tolerance="0.1mm",
                savings_per_piece=12.00,
                rationale=(
                    f"Flatness {gdt.tolerance_value} on {gdt.applies_to_feature}. "
                    f"Flatness < 0.05mm may require surface grinding rather than milling (~$12 extra/piece). "
                    f"If this surface is not a datum or sealing surface, 0.1mm flatness is achievable by milling alone. "
                    f"Confirm whether grinding is functionally required."
                )
            ))

    return results


# ── Material Optimization Scanner ─────────────────────────────────────────────

def _scan_material_optimizations(extraction: DrawingExtraction) -> list[MaterialOptimization]:
    results = []
    mat = extraction.material_spec.upper()
    has_weld = bool(extraction.weld_symbols)
    has_corrosion_note = any(
        "corros" in n.lower() or "food" in n.lower() or "sanit" in n.lower()
        for n in extraction.notes.certifications + extraction.notes.undefined_tbd
    )
    is_structural = extraction.compliance_triggers.structural_weld or extraction.compliance_triggers.pressure_vessel

    # 304 SS where plain steel would work
    if "304" in mat and not has_corrosion_note and not is_structural and not has_weld:
        results.append(MaterialOptimization(
            current_material=extraction.material_spec,
            suggested_material="1018 Cold-Rolled Steel + Zinc Plate",
            cost_reduction_percent=62,
            rationale=(
                "304 stainless is specified but no corrosion, food-grade, or structural weld requirement is present on the drawing. "
                "1018 steel with zinc electroplating achieves equivalent corrosion protection for most industrial environments "
                "at approximately 60-65% lower material cost. Zinc plate adds ~$6/piece."
            ),
            risks="Do not substitute if part contacts food, potable water, saline/marine environment, or if weld quality requires austenitic filler. Confirm corrosion environment with engineer."
        ))

    # 303 vs 304 for machined parts
    if "304" in mat and len(extraction.features) > 5 and not has_weld:
        results.append(MaterialOptimization(
            current_material=extraction.material_spec,
            suggested_material="303 Stainless Steel (Free-Machining)",
            cost_reduction_percent=18,
            rationale=(
                "303 stainless is the free-machining grade — cuts 20-30% faster than 304 on the same tooling. "
                "At this part's complexity (many machining operations), switching to 303 saves machine time and extends tool life. "
                "Material cost is similar; savings come from cycle time reduction."
            ),
            risks="303 cannot be welded (sulfur content causes hot cracking). 303 has slightly lower corrosion resistance than 304 in chloride environments. Do not use for pressure vessel or structural weld applications."
        ))

    # 17-4PH H900 vs H1025
    if "17-4" in mat and "H900" in mat:
        results.append(MaterialOptimization(
            current_material=extraction.material_spec,
            suggested_material="17-4PH H1025",
            cost_reduction_percent=8,
            rationale=(
                "H1025 condition is easier to source, less brittle than H900, and typically has equivalent or better toughness. "
                "H900 has higher yield strength (1170 MPa vs 1000 MPa) but lower ductility. "
                "Unless the yield strength of H900 is specifically required by analysis, H1025 is the more forgiving choice."
            ),
            risks="Yield strength reduction: 1170 MPa → 1000 MPa. Confirm structural analysis allows this. Source traceability is the same — both are 17-4PH."
        ))

    # Aluminum 6061-T6 where 6061-T4 or 5052 works
    if "6061-T6" in mat or "6061 T6" in mat:
        if not is_structural and not any("fatigue" in n.lower() for n in extraction.notes.certifications):
            results.append(MaterialOptimization(
                current_material=extraction.material_spec,
                suggested_material="6061-T4 Aluminum",
                cost_reduction_percent=10,
                rationale=(
                    "6061-T4 has lower yield strength than T6 (145 MPa vs 276 MPa) but identical machinability. "
                    "If the part is not load-bearing or fatigue-critical, T4 achieves the same cost with slightly lower material cost "
                    "and better formability. Machines identically to T6."
                ),
                risks="Do not substitute if structural load analysis was performed for T6 strength. T4 is not suitable for fatigue-critical components."
            ))

    return results


# ── Public Entry Point ────────────────────────────────────────────────────────

def run_process_selection(extraction: DrawingExtraction, batch_size: int = 50) -> ProcessSelectionResult:
    """Main entry point — classify part, run decision tree, scan for optimizations."""
    x, y, z = _estimate_part_envelope_mm(extraction)
    part_type = classify_part(extraction)

    if part_type == "FLAT_PROFILE":
        result = _tree_flat_profile(extraction, batch_size, x, y, z)
    elif part_type == "ROTATIONAL":
        result = _tree_rotational(extraction, batch_size, x, y, z)
    elif part_type == "SHEET_METAL":
        result = _tree_sheet_metal(extraction, batch_size, x, y, z)
    elif part_type == "COMPLEX_3D":
        result = _tree_complex_3d(extraction, batch_size, x, y, z)
    else:
        result = _tree_prismatic(extraction, batch_size, x, y, z)

    # Run optimization scanners on all part types
    result.tolerance_relaxations = _scan_tolerance_relaxations(extraction)
    result.material_optimizations = _scan_material_optimizations(extraction)

    return result
