"""
Core manufacturing router sequencing engine.
Takes Gemini's extracted JSON and applies deterministic manufacturing logic
through 4 layers: Compliance → Sequencing → Feature Mapping → Assembly.
"""

from __future__ import annotations
import re
from schemas import (
    DrawingExtraction,
    RouterOperation,
    ManufacturingRouter,
)
from compliance_engine import (
    get_compliance_badges,
    build_asme_pressure_vessel_sequence,
    build_asme_post_weld_sequence,
    inject_nqa1_flags,
    inject_structural_weld_points,
)


def _next_op(counter: list[int]) -> str:
    counter[0] += 10
    return f"{counter[0]:03d}"


def _fmt_dims(dimensions: dict) -> str:
    """Format a feature dimensions dict as a readable string instead of raw repr."""
    if not dimensions:
        return "no dimensions recorded"
    return ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in dimensions.items())


def _drawing_ref(ext: DrawingExtraction) -> str:
    return f"DWG {ext.part_number} Rev {ext.revision_level}"


def _parse_tolerance_mm(tol_str: str) -> float | None:
    """Extract numeric tolerance value in mm from a tolerance string."""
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


def _parse_dimension_mm(dim) -> float | None:
    """Extract a numeric dimension value in mm."""
    if isinstance(dim, (int, float)):
        return float(dim)
    if isinstance(dim, str):
        m = re.search(r"(\d+\.?\d*)", dim)
        if m:
            return float(m.group(1))
    return None


def _detect_coating_type(extraction: DrawingExtraction) -> tuple[str, float]:
    """Detect surface treatment and return (type, compensation_per_side_mm)."""
    treatments = " ".join(extraction.notes.surface_treatment).upper()
    if "HARD ANODIZE" in treatments or "TYPE III" in treatments:
        return "hard_anodize_type_iii", 0.08
    if "ANODIZE" in treatments or "TYPE II" in treatments:
        return "anodize_type_ii", 0.04
    if "ZINC" in treatments or "NICKEL" in treatments:
        return "zinc_nickel_plate", 0.015
    if "PAINT" in treatments or "POWDER COAT" in treatments:
        return "paint_powder_coat", 0.05  # 0.10 total / 2 sides
    if "PASSIVAT" in treatments:
        return "passivate", 0.0
    return "", 0.0


def _detect_heat_treat_type(note: str) -> str:
    """Classify a heat treatment note."""
    upper = note.upper()
    if any(kw in upper for kw in ["ANNEAL", "NORMALIZ", "TEMPER"]):
        return "pre_machining"
    if any(kw in upper for kw in ["STRESS RELIEV", "STRESS-RELIEV", "AGE", "AGING"]):
        return "between_rough_finish"
    if any(kw in upper for kw in ["CARBURIZ", "QUENCH", "CASE HARDEN", "NITRID", "HARDEN"]):
        return "post_machining"
    return "between_rough_finish"


def _has_sequence_directive_for_heat_treat(extraction: DrawingExtraction) -> str | None:
    """Check if a sequence directive explicitly places heat treatment."""
    for d in extraction.notes.sequence_directives:
        upper = d.upper()
        if "STRESS RELIEV" in upper and "BEFORE" in upper and "FINISH" in upper:
            return "between_rough_finish"
        if "MACHINE AFTER" in upper and ("HEAT" in upper or "TREAT" in upper):
            return "pre_machining"
        if "DO NOT MACHINE AFTER" in upper and "HEAT" in upper:
            return "post_machining"
    return None


def generate_router(extraction: DrawingExtraction, batch_size: int = 50) -> ManufacturingRouter:
    """
    Generate a complete manufacturing router from extracted drawing data.
    Applies all 4 layers in strict order.
    """
    drawing_ref = _drawing_ref(extraction)
    op_counter = [0]
    all_ops: list[RouterOperation] = []

    compliance_badges = get_compliance_badges(extraction.compliance_triggers)
    is_pressure_vessel = extraction.compliance_triggers.pressure_vessel
    is_nuclear = extraction.compliance_triggers.nuclear
    is_structural_weld = extraction.compliance_triggers.structural_weld
    has_welds = bool(extraction.weld_symbols)
    has_heat_treat = bool(extraction.notes.heat_treatment)
    has_deburring = bool(extraction.notes.deburring)
    has_surface_treatment = bool(extraction.notes.surface_treatment)
    coating_type, coat_comp_per_side = _detect_coating_type(extraction)

    # Detect if there are any milling/drilling ops that imply deburring
    has_machining_features = bool(extraction.features)
    needs_deburr = has_deburring or has_machining_features

    # ── LAYER 1: COMPLIANCE SCAN ──────────────────────────────────────────────

    if is_pressure_vessel:
        asme_pre_ops = build_asme_pressure_vessel_sequence(extraction, drawing_ref)
        all_ops.extend(asme_pre_ops)
        op_counter[0] = 30  # Continue from after ASME pre-ops (010, 020, 030)

    # ── LAYER 2 & 3: SEQUENCING + FEATURE MAPPING ────────────────────────────

    # Determine heat treatment placement
    ht_placement = None
    ht_note_text = ""
    if has_heat_treat:
        ht_note_text = extraction.notes.heat_treatment[0]
        directive_override = _has_sequence_directive_for_heat_treat(extraction)
        if directive_override:
            ht_placement = directive_override
        else:
            ht_placement = _detect_heat_treat_type(ht_note_text)

    # Find datum surfaces
    datum_a_feature = None
    datum_b_feature = None
    for gdt in extraction.gdt_callouts:
        if gdt.datum.upper() == "A" and datum_a_feature is None:
            datum_a_feature = gdt.applies_to_feature
        if gdt.datum.upper() == "B" and datum_b_feature is None:
            datum_b_feature = gdt.applies_to_feature

    # ── Pre-machining heat treatment ──
    if ht_placement == "pre_machining":
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="HEAT_TREAT_FURNACE",
            description=f"Heat Treatment (pre-machining) — {ht_note_text}. "
                        "Performed before machining to improve machinability and relieve casting/forging stress.",
            setup_time_min=30.0,
            cycle_time_min=180.0,
            queue_time_min=60.0,
            wait_time_min=120.0,
            move_time_min=30.0,
            tooling=["Furnace", "Thermocouples", "Chart recorder"],
            fixtures="Heat treat furnace basket",
            quality_requirements="Verify temperature and hold time per spec. Record on traveler.",
            drawing_ref=drawing_ref,
            compliance_flag="NONE",
            compliance_note="",
            outside_processing=True,
            vendor_type="HEAT_TREAT",
            confidence_rationale=f"Heat treatment placed before machining: '{ht_note_text}' (Zone 5 notes block).",
            plpo_op_number=op_num,
            plpo_work_center="HEAT_TREAT_FURNACE",
            plpo_setup_time=30.0,
            plpo_machine_time=180.0,
            plpo_labor_time=0.0,
            plpo_queue_time=60.0,
            plpo_move_time=30.0,
            plpo_wait_time=120.0,
            plpo_description_short="Heat Treat — Pre-Machining",
            plpo_description_long=f"Heat treatment pre-machining: {ht_note_text}",
            plpo_control_key="PP02",
        ))

    # ── DATUM A — First machining operation ──
    if datum_a_feature:
        op_num = _next_op(op_counter)
        # Find flatness tolerance on datum A
        datum_a_flatness = None
        for gdt in extraction.gdt_callouts:
            if gdt.datum.upper() == "A" and gdt.tolerance_type in ("flatness", "FLATNESS"):
                datum_a_flatness = gdt.tolerance_value
        wc = "SURFACE_GRINDER" if datum_a_flatness and _parse_tolerance_mm(datum_a_flatness) and _parse_tolerance_mm(datum_a_flatness) < 0.01 else "CNC_MILL_3AXIS"
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center=wc,
            description=f"{'Surface Grind' if wc == 'SURFACE_GRINDER' else 'CNC Mill'} — establish Datum A surface ({datum_a_feature}). "
                        f"This is the primary datum — all subsequent operations reference from this surface. "
                        f"{'Grinding required: flatness tolerance ' + str(datum_a_flatness) + ' (Zone 3 GD&T).' if wc == 'SURFACE_GRINDER' else 'Mill to finish dimension with 0.5mm stock for finish pass if needed.'}",
            setup_time_min=30.0 if wc == "CNC_MILL_3AXIS" else 20.0,
            cycle_time_min=15.0 if wc == "CNC_MILL_3AXIS" else 10.0,
            queue_time_min=60.0,
            wait_time_min=0.0,
            move_time_min=15.0,
            tooling=["Face mill 50mm" if wc == "CNC_MILL_3AXIS" else "Surface grinding wheel"],
            fixtures="Machine vise / fixture plate",
            quality_requirements=f"Flatness per drawing. {'Flatness ' + str(datum_a_flatness) + '.' if datum_a_flatness else 'Verify datum surface.'}",
            drawing_ref=drawing_ref,
            confidence_rationale=f"Datum A ({datum_a_feature}) machined first — all downstream positional accuracy depends on this surface (Zone 3 GD&T).",
            plpo_op_number=op_num,
            plpo_work_center=wc,
            plpo_setup_time=30.0 if wc == "CNC_MILL_3AXIS" else 20.0,
            plpo_machine_time=15.0 if wc == "CNC_MILL_3AXIS" else 10.0,
            plpo_labor_time=15.0 if wc == "CNC_MILL_3AXIS" else 10.0,
            plpo_queue_time=60.0,
            plpo_move_time=15.0,
            plpo_description_short=f"Establish Datum A — {'Grind' if wc == 'SURFACE_GRINDER' else 'Mill'}",
            plpo_description_long=f"Establish Datum A surface ({datum_a_feature})",
            plpo_control_key="PP01",
        ))

    # ── DATUM B — Second machining operation ──
    if datum_b_feature:
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="CNC_MILL_3AXIS",
            description=f"CNC Mill — establish Datum B surface ({datum_b_feature}). "
                        "Secondary datum — reference from Datum A. Mill to finish dimension.",
            setup_time_min=25.0,
            cycle_time_min=12.0,
            queue_time_min=30.0,
            wait_time_min=0.0,
            move_time_min=15.0,
            tooling=["Face mill 50mm", "Edge finder"],
            fixtures="Fixture referencing Datum A",
            quality_requirements="Perpendicularity/parallelism to Datum A per drawing.",
            drawing_ref=drawing_ref,
            confidence_rationale=f"Datum B ({datum_b_feature}) established second — must reference from Datum A (Zone 3 GD&T).",
            plpo_op_number=op_num,
            plpo_work_center="CNC_MILL_3AXIS",
            plpo_setup_time=25.0,
            plpo_machine_time=12.0,
            plpo_labor_time=12.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short="Establish Datum B — Mill",
            plpo_description_long=f"Establish Datum B surface ({datum_b_feature})",
            plpo_control_key="PP01",
        ))

    # ── ROUGHING OPERATIONS — all features ──
    rough_ops: list[RouterOperation] = []
    finish_ops: list[RouterOperation] = []

    for feature in extraction.features:
        ftype = feature.type.lower()
        tol = _parse_tolerance_mm(feature.tolerance)
        is_tight = tol is not None and tol <= 0.05

        # Get diameter if present
        diameter = None
        for dim_key in ("diameter", "dia", "d", "Ø", "bore"):
            if dim_key in feature.dimensions:
                diameter = _parse_dimension_mm(feature.dimensions[dim_key])
                break

        # Determine pre-coat compensation
        comp_note = ""
        if coat_comp_per_side > 0 and is_tight and diameter:
            pre_coat_dim = round(diameter - 2 * coat_comp_per_side, 3)
            comp_note = (
                f"Machine to Ø{pre_coat_dim}mm (pre-{coating_type.replace('_', ' ')} — "
                f"final Ø{diameter}mm after coating builds {coat_comp_per_side}mm/side)"
            )

        # ── HOLES ──
        if ftype in ("hole", "blind_hole", "counterbore", "countersink"):
            position_tol = None
            for gdt in extraction.gdt_callouts:
                if gdt.applies_to_feature == feature.id and gdt.tolerance_type in ("position", "POSITION"):
                    position_tol = _parse_tolerance_mm(gdt.tolerance_value)
                    break

            # Rough drilling
            op_num = _next_op(op_counter)
            if diameter and position_tol and position_tol <= 0.05:
                drill_desc = (
                    f"CNC Mill — center drill + drill {feature.quantity}x Ø{round(diameter - 0.2, 2)}mm "
                    f"(undersized for CNC bore with probing) {feature.depth}. "
                    f"Position tolerance {gdt.tolerance_value} requires probing-capable machining center. "
                    f"{comp_note}"
                )
                drill_wc = "CNC_MILL_3AXIS"
            elif diameter and (not position_tol or position_tol > 0.1) and diameter > 12:
                drill_desc = (
                    f"CNC Mill — center drill + drill {feature.quantity}x Ø{diameter}mm {feature.depth}. "
                    f"{comp_note}"
                )
                drill_wc = "CNC_MILL_3AXIS"
            else:
                undersized = round(diameter - 0.15, 2) if diameter else "undersized"
                drill_desc = (
                    f"CNC Mill — center drill + drill {feature.quantity}x Ø{undersized}mm "
                    f"(undersized — ream to final Ø{diameter}mm) {feature.depth}. "
                    f"{comp_note}"
                )
                drill_wc = "CNC_MILL_3AXIS"

            rough_ops.append(RouterOperation(
                op_number=op_num,
                work_center=drill_wc,
                description=drill_desc.strip(),
                setup_time_min=25.0,
                cycle_time_min=max(3.0, (feature.quantity or 1) * 1.5),
                queue_time_min=30.0,
                move_time_min=15.0,
                tooling=[f"Center drill #2", f"Drill Ø{round(diameter - 0.15, 2) if diameter else '?'}mm"],
                fixtures="CNC vise referencing datums",
                quality_requirements=f"Verify hole positions. {'Use probing cycle.' if position_tol and position_tol <= 0.05 else ''}",
                drawing_ref=drawing_ref,
                pre_coat_compensation=comp_note,
                confidence_rationale=f"Hole {feature.id}: {feature.type}, Ø{diameter}mm, tolerance {feature.tolerance} (Zone 2 feature).",
                plpo_op_number=op_num,
                plpo_work_center=drill_wc,
                plpo_setup_time=25.0,
                plpo_machine_time=max(3.0, (feature.quantity or 1) * 1.5),
                plpo_labor_time=max(3.0, (feature.quantity or 1) * 1.5),
                plpo_queue_time=30.0,
                plpo_move_time=15.0,
                plpo_description_short=f"Drill {feature.quantity}x Ø{diameter}mm holes",
                plpo_description_long=drill_desc.strip(),
                plpo_control_key="PP01",
            ))

            # Finish pass (ream or bore) if needed
            if position_tol and position_tol <= 0.1:
                op_num = _next_op(op_counter)
                if position_tol <= 0.05:
                    finish_desc = (
                        f"CNC Mill — precision bore {feature.quantity}x to final Ø{diameter}mm "
                        f"with in-process probing. Position tolerance {gdt.tolerance_value}. "
                        f"{comp_note}"
                    )
                    finish_tool = [f"Boring bar Ø{diameter}mm", "Touch probe"]
                else:
                    final_dim = round(diameter - 2 * coat_comp_per_side, 3) if comp_note else diameter
                    finish_desc = (
                        f"CNC Mill — ream {feature.quantity}x to final Ø{final_dim}mm. "
                        f"Tolerance {feature.tolerance}. {comp_note}"
                    )
                    finish_tool = [f"Reamer Ø{final_dim}mm"]

                finish_ops.append(RouterOperation(
                    op_number=op_num,
                    work_center="CNC_MILL_3AXIS",
                    description=finish_desc.strip(),
                    setup_time_min=15.0,
                    cycle_time_min=max(2.0, (feature.quantity or 1) * 1.0),
                    queue_time_min=30.0,
                    move_time_min=15.0,
                    tooling=finish_tool,
                    fixtures="Same setup as drilling — do not remove part",
                    quality_requirements=f"Measure bore diameter and position. {'CMM required.' if position_tol <= 0.05 else 'Go/No-Go gauge.'}",
                    drawing_ref=drawing_ref,
                    pre_coat_compensation=comp_note,
                    confidence_rationale=f"Finish pass for {feature.id}: position tol {position_tol}mm requires {'CNC bore with probing' if position_tol <= 0.05 else 'reaming'} (Zone 3 GD&T).",
                    plpo_op_number=op_num,
                    plpo_work_center="CNC_MILL_3AXIS",
                    plpo_setup_time=15.0,
                    plpo_machine_time=max(2.0, (feature.quantity or 1) * 1.0),
                    plpo_labor_time=max(2.0, (feature.quantity or 1) * 1.0),
                    plpo_queue_time=30.0,
                    plpo_move_time=15.0,
                    plpo_description_short=f"Finish bore/ream {feature.quantity}x Ø{diameter}mm",
                    plpo_description_long=finish_desc.strip(),
                    plpo_control_key="PP01",
                ))

            # Counterbore/countersink secondary op
            if ftype == "counterbore":
                op_num = _next_op(op_counter)
                cb_dia = feature.dimensions.get("counterbore_diameter", feature.dimensions.get("cb_dia", ""))
                cb_depth = feature.dimensions.get("counterbore_depth", feature.dimensions.get("cb_depth", ""))
                rough_ops.append(RouterOperation(
                    op_number=op_num,
                    work_center="CNC_MILL_3AXIS",
                    description=f"CNC Mill — counterbore {feature.quantity}x Ø{cb_dia}mm × {cb_depth}mm deep.",
                    setup_time_min=10.0,
                    cycle_time_min=max(2.0, (feature.quantity or 1) * 1.0),
                    queue_time_min=0.0,
                    move_time_min=0.0,
                    tooling=[f"Counterbore Ø{cb_dia}mm"],
                    fixtures="Same setup",
                    quality_requirements=f"Verify counterbore diameter and depth.",
                    drawing_ref=drawing_ref,
                    plpo_op_number=op_num,
                    plpo_work_center="CNC_MILL_3AXIS",
                    plpo_setup_time=10.0,
                    plpo_machine_time=max(2.0, (feature.quantity or 1) * 1.0),
                    plpo_labor_time=max(2.0, (feature.quantity or 1) * 1.0),
                    plpo_description_short=f"Counterbore {feature.quantity}x",
                    plpo_description_long=f"Counterbore {feature.quantity}x Ø{cb_dia}mm × {cb_depth}mm",
                    plpo_control_key="PP01",
                ))

            if ftype == "countersink":
                op_num = _next_op(op_counter)
                cs_angle = feature.dimensions.get("angle", "90°")
                rough_ops.append(RouterOperation(
                    op_number=op_num,
                    work_center="CNC_MILL_3AXIS",
                    description=f"CNC Mill — countersink {feature.quantity}x at {cs_angle}.",
                    setup_time_min=10.0,
                    cycle_time_min=max(1.5, (feature.quantity or 1) * 0.5),
                    queue_time_min=0.0,
                    move_time_min=0.0,
                    tooling=[f"Countersink {cs_angle}"],
                    fixtures="Same setup",
                    quality_requirements="Verify countersink depth.",
                    drawing_ref=drawing_ref,
                    plpo_op_number=op_num,
                    plpo_work_center="CNC_MILL_3AXIS",
                    plpo_setup_time=10.0,
                    plpo_machine_time=max(1.5, (feature.quantity or 1) * 0.5),
                    plpo_labor_time=max(1.5, (feature.quantity or 1) * 0.5),
                    plpo_description_short=f"Countersink {feature.quantity}x",
                    plpo_description_long=f"Countersink {feature.quantity}x at {cs_angle}",
                    plpo_control_key="PP01",
                ))

        # ── POCKETS AND SLOTS ──
        elif ftype in ("pocket", "slot", "keyway"):
            op_num = _next_op(op_counter)
            wall_tol = _parse_tolerance_mm(feature.tolerance)
            dims = feature.dimensions
            width = dims.get("width", dims.get("w", "?"))
            length = dims.get("length", dims.get("l", "?"))
            depth = feature.depth or dims.get("depth", dims.get("d", "?"))

            rough_ops.append(RouterOperation(
                op_number=op_num,
                work_center="CNC_MILL_3AXIS",
                description=f"CNC Mill — rough {ftype} {width}×{length}×{depth}, leave 0.3mm stock on walls and floor. "
                            f"Tolerance {feature.tolerance}.",
                setup_time_min=25.0,
                cycle_time_min=8.0,
                queue_time_min=30.0,
                move_time_min=15.0,
                tooling=["End mill (roughing)", "Edge finder"],
                fixtures="CNC vise referencing datums",
                quality_requirements="Verify pocket dimensions rough ±0.3mm.",
                drawing_ref=drawing_ref,
                confidence_rationale=f"{ftype.title()} {feature.id}: {width}×{length}×{depth}, tolerance {feature.tolerance} (Zone 2).",
                plpo_op_number=op_num,
                plpo_work_center="CNC_MILL_3AXIS",
                plpo_setup_time=25.0,
                plpo_machine_time=8.0,
                plpo_labor_time=8.0,
                plpo_queue_time=30.0,
                plpo_move_time=15.0,
                plpo_description_short=f"Rough {ftype} {width}×{length}",
                plpo_description_long=f"Rough {ftype} {width}×{length}×{depth}, 0.3mm stock",
                plpo_control_key="PP01",
            ))

            if wall_tol and wall_tol <= 0.05:
                op_num = _next_op(op_counter)
                finish_ops.append(RouterOperation(
                    op_number=op_num,
                    work_center="CNC_MILL_3AXIS",
                    description=f"CNC Mill — finish {ftype} to final dimensions {width}×{length}×{depth}. "
                                f"Wall tolerance {feature.tolerance} — separate finish pass with sharp tool, reduced feedrate.",
                    setup_time_min=15.0,
                    cycle_time_min=6.0,
                    queue_time_min=30.0,
                    move_time_min=15.0,
                    tooling=["End mill (finishing, sharp)", "Edge finder"],
                    fixtures="Same setup — do not remove part",
                    quality_requirements=f"Measure wall dimensions to {feature.tolerance}. CMM if ≤0.05mm.",
                    drawing_ref=drawing_ref,
                    confidence_rationale=f"Finish pass for {ftype} {feature.id}: wall tol {feature.tolerance} requires separate finish op (Zone 2).",
                    plpo_op_number=op_num,
                    plpo_work_center="CNC_MILL_3AXIS",
                    plpo_setup_time=15.0,
                    plpo_machine_time=6.0,
                    plpo_labor_time=6.0,
                    plpo_queue_time=30.0,
                    plpo_move_time=15.0,
                    plpo_description_short=f"Finish {ftype} to final dim",
                    plpo_description_long=f"Finish {ftype} {width}×{length}×{depth} to tolerance {feature.tolerance}",
                    plpo_control_key="PP01",
                ))

        # ── TURNED FEATURES ──
        elif ftype in ("shoulder", "groove", "external_profile", "boss"):
            op_num = _next_op(op_counter)
            process_5axis = feature.process_implication and "5-axis" in feature.process_implication.lower()
            wc = "CNC_MILL_5AXIS" if process_5axis else "CNC_LATHE"

            rough_ops.append(RouterOperation(
                op_number=op_num,
                work_center=wc,
                description=f"{'5-Axis CNC' if process_5axis else 'CNC Lathe'} — rough {ftype} {feature.id}, "
                            f"leave 0.3mm stock. Dims: {_fmt_dims(feature.dimensions)}.",
                setup_time_min=30.0,
                cycle_time_min=10.0,
                queue_time_min=60.0,
                move_time_min=15.0,
                tooling=["OD turning insert CNMG" if wc == "CNC_LATHE" else "Ball end mill"],
                fixtures="3-jaw chuck" if wc == "CNC_LATHE" else "5-axis fixture",
                quality_requirements=f"Verify rough dimensions ±0.3mm.",
                drawing_ref=drawing_ref,
                confidence_rationale=f"{ftype.title()} {feature.id}: {_fmt_dims(feature.dimensions)} (Zone 2).",
                plpo_op_number=op_num,
                plpo_work_center=wc,
                plpo_setup_time=30.0,
                plpo_machine_time=10.0,
                plpo_labor_time=10.0,
                plpo_queue_time=60.0,
                plpo_move_time=15.0,
                plpo_description_short=f"Rough {ftype}",
                plpo_description_long=f"Rough {ftype} {feature.id}, 0.3mm stock",
                plpo_control_key="PP01",
            ))

            # Check if cylindrical grinding needed
            for gdt in extraction.gdt_callouts:
                if gdt.applies_to_feature == feature.id:
                    gtol = _parse_tolerance_mm(gdt.tolerance_value)
                    if gtol and gtol <= 0.01 and gdt.tolerance_type in ("cylindricity", "circularity", "roundness"):
                        op_num = _next_op(op_counter)
                        finish_ops.append(RouterOperation(
                            op_number=op_num,
                            work_center="CYLINDRICAL_GRINDER",
                            description=f"Cylindrical Grind — finish {ftype} {feature.id} to achieve "
                                        f"{gdt.tolerance_type} {gdt.tolerance_value}. Standard turning cannot achieve this.",
                            setup_time_min=20.0,
                            cycle_time_min=15.0,
                            queue_time_min=60.0,
                            move_time_min=30.0,
                            tooling=["Grinding wheel"],
                            fixtures="Centers / collet",
                            quality_requirements=f"{gdt.tolerance_type} {gdt.tolerance_value}. Roundness gauge.",
                            drawing_ref=drawing_ref,
                            confidence_rationale=f"Grinding required: {gdt.tolerance_type} {gdt.tolerance_value} on {feature.id} (Zone 3 GD&T).",
                            plpo_op_number=op_num,
                            plpo_work_center="CYLINDRICAL_GRINDER",
                            plpo_setup_time=20.0,
                            plpo_machine_time=15.0,
                            plpo_labor_time=15.0,
                            plpo_queue_time=60.0,
                            plpo_move_time=30.0,
                            plpo_description_short=f"Cyl Grind {ftype}",
                            plpo_description_long=f"Cylindrical grind {ftype} {feature.id} to {gdt.tolerance_type} {gdt.tolerance_value}",
                            plpo_control_key="PP01",
                        ))

        # ── WELD JOINTS ──
        elif ftype == "weld_joint":
            pass  # Handled in weld_symbols section below

    # ── THREADS ──
    for thread in extraction.threads:
        op_num = _next_op(op_counter)
        is_npt = thread.form.upper() in ("NPT", "NPTF")
        is_class_3b = thread.thread_class.upper() in ("3B", "3A")
        is_rolled = thread.thread_type.lower() == "rolled"

        if is_npt:
            tap_desc = f"Tapered tap {thread.form} {thread.nominal_size} — NOT a straight tap"
            tool = f"Tapered tap {thread.form} {thread.nominal_size}"
        elif is_rolled:
            tap_desc = f"Roll tap {thread.nominal_size}-{thread.pitch_or_tpi} {thread.form} (larger pre-drill — rolled threads displace material)"
            tool = f"Roll tap {thread.nominal_size}-{thread.pitch_or_tpi}"
        elif is_class_3b:
            tap_desc = f"Ground tap {thread.nominal_size}-{thread.pitch_or_tpi} {thread.form} Class {thread.thread_class} — 100% go/no-go inspection required"
            tool = f"Ground tap {thread.nominal_size}-{thread.pitch_or_tpi} Class {thread.thread_class}"
        else:
            tap_desc = f"Tap {thread.nominal_size}-{thread.pitch_or_tpi} {thread.form} Class {thread.thread_class}"
            tool = f"Standard tap {thread.nominal_size}-{thread.pitch_or_tpi}"

        rough_ops.append(RouterOperation(
            op_number=op_num,
            work_center="CNC_MILL_3AXIS",
            description=f"CNC Mill — {tap_desc}. {thread.quantity}x at {thread.location}. Depth: {thread.depth}.",
            setup_time_min=15.0,
            cycle_time_min=max(2.0, thread.quantity * 1.0),
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=[tool, f"Thread gauge {'go/no-go' if is_class_3b else 'standard'}",
                     f"{'Pipe thread gauge' if is_npt else 'Thread ring/plug gauge'}"],
            fixtures="Same setup as drilling",
            quality_requirements=f"{'100% go/no-go gauge inspection (Class 3B).' if is_class_3b else 'Thread gauge check.'} "
                                 f"{'Pipe thread gauge required.' if is_npt else ''}",
            drawing_ref=drawing_ref,
            confidence_rationale=f"Thread {thread.nominal_size}-{thread.pitch_or_tpi} {thread.form}: "
                                 f"{'Class 3B requires ground tap + 100% inspection' if is_class_3b else ''}"
                                 f"{'NPT requires tapered tap' if is_npt else ''}"
                                 f"{'Rolled thread requires larger pre-drill' if is_rolled else ''} (Zone 7).",
            plpo_op_number=op_num,
            plpo_work_center="CNC_MILL_3AXIS",
            plpo_setup_time=15.0,
            plpo_machine_time=max(2.0, thread.quantity * 1.0),
            plpo_labor_time=max(2.0, thread.quantity * 1.0),
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short=f"Tap {thread.quantity}x {thread.nominal_size}",
            plpo_description_long=f"{tap_desc}. {thread.quantity}x at {thread.location}",
            plpo_control_key="PP01",
        ))

    # ── SURFACE FINISH OPERATIONS ──
    for sf in extraction.surface_finishes:
        if sf.ra_value <= 0.4:
            op_num = _next_op(op_counter)
            if sf.ra_value <= 0.1:
                wc, process = "SURFACE_GRINDER", "Superfinishing"
            elif sf.ra_value <= 0.4:
                wc, process = "SURFACE_GRINDER", "Lapping/Honing"
            else:
                wc, process = "SURFACE_GRINDER", "Precision Grinding"
            finish_ops.append(RouterOperation(
                op_number=op_num,
                work_center=wc,
                description=f"{process} — achieve Ra {sf.ra_value}µm on {sf.location}. "
                            f"{sf.process_implication}",
                setup_time_min=20.0,
                cycle_time_min=20.0,
                queue_time_min=60.0,
                move_time_min=30.0,
                tooling=["Grinding wheel / lapping compound"],
                fixtures="Surface plate / grinding fixture",
                quality_requirements=f"Ra {sf.ra_value}µm. Profilometer measurement required.",
                drawing_ref=drawing_ref,
                confidence_rationale=f"Ra {sf.ra_value}µm surface finish on {sf.location} requires {process} (Zone 4 surface finish callout).",
                plpo_op_number=op_num,
                plpo_work_center=wc,
                plpo_setup_time=20.0,
                plpo_machine_time=20.0,
                plpo_labor_time=20.0,
                plpo_queue_time=60.0,
                plpo_move_time=30.0,
                plpo_description_short=f"{process} Ra {sf.ra_value}µm",
                plpo_description_long=f"{process} to Ra {sf.ra_value}µm on {sf.location}",
                plpo_control_key="PP01",
            ))
        elif sf.ra_value <= 0.8:
            op_num = _next_op(op_counter)
            finish_ops.append(RouterOperation(
                op_number=op_num,
                work_center="SURFACE_GRINDER",
                description=f"Precision Grinding — achieve Ra {sf.ra_value}µm on {sf.location}. "
                            "Standard machining cannot achieve this finish.",
                setup_time_min=20.0,
                cycle_time_min=15.0,
                queue_time_min=60.0,
                move_time_min=30.0,
                tooling=["Surface grinding wheel"],
                fixtures="Magnetic chuck / grinding fixture",
                quality_requirements=f"Ra {sf.ra_value}µm. Profilometer measurement.",
                drawing_ref=drawing_ref,
                confidence_rationale=f"Ra {sf.ra_value}µm surface finish on {sf.location} requires precision grinding — standard turning/milling cannot achieve this (Zone 4).",
                plpo_op_number=op_num,
                plpo_work_center="SURFACE_GRINDER",
                plpo_setup_time=20.0,
                plpo_machine_time=15.0,
                plpo_labor_time=15.0,
                plpo_queue_time=60.0,
                plpo_move_time=30.0,
                plpo_description_short=f"Grind Ra {sf.ra_value}µm",
                plpo_description_long=f"Precision grind {sf.location} to Ra {sf.ra_value}µm",
                plpo_control_key="PP01",
            ))

    # ── Assemble operations in correct sequence ──
    # Roughing first
    all_ops.extend(rough_ops)

    # ── Between rough/finish heat treatment ──
    if ht_placement == "between_rough_finish":
        # Inspection before heat treat
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="INSPECT_MANUAL",
            description="In-Process Inspection — verify all rough dimensions before heat treatment. "
                        "Inspect first, then heat treat.",
            setup_time_min=10.0,
            cycle_time_min=20.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Calipers", "Micrometers"],
            fixtures="Inspection bench",
            quality_requirements="All rough dimensions within ±0.3mm of final.",
            drawing_ref=drawing_ref,
            confidence_rationale="Inspection before heat treatment — verify rough dims are correct before committing to furnace (Layer 2 Rule 5).",
            plpo_op_number=op_num,
            plpo_work_center="INSPECT_MANUAL",
            plpo_setup_time=10.0,
            plpo_machine_time=20.0,
            plpo_labor_time=20.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short="Inspect before Heat Treat",
            plpo_description_long="In-process inspection of rough dims before heat treatment",
            plpo_control_key="QM01",
        ))

        # Heat treatment
        op_num = _next_op(op_counter)
        directive_text = ""
        for d in extraction.notes.sequence_directives:
            if "STRESS" in d.upper() or "HEAT" in d.upper() or "RELIEV" in d.upper():
                directive_text = d
                break
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="HEAT_TREAT_FURNACE",
            description=f"Stress Relief / Heat Treatment — {ht_note_text}. "
                        f"Placed AFTER rough machining, BEFORE finish machining. "
                        f"Heavy roughing cuts introduce internal stress — stress relief eliminates distortion before finishing. "
                        f"{'Sequence directive from drawing notes: \"' + directive_text + '\"' if directive_text else ''}",
            setup_time_min=30.0,
            cycle_time_min=180.0,
            queue_time_min=60.0,
            wait_time_min=120.0,
            move_time_min=30.0,
            tooling=["Furnace", "Thermocouples", "Chart recorder"],
            fixtures="Heat treat furnace basket",
            quality_requirements="Verify temperature and hold time per spec. Record on traveler.",
            drawing_ref=drawing_ref,
            outside_processing=True,
            vendor_type="HEAT_TREAT",
            confidence_rationale=f"Stress relief placed after rough machining, before finish machining: "
                                 f"'{ht_note_text}' (Zone 5 notes block). "
                                 f"{'Sequence directive confirms: \"' + directive_text + '\"' if directive_text else 'Standard heat treat sequencing applied.'}",
            plpo_op_number=op_num,
            plpo_work_center="HEAT_TREAT_FURNACE",
            plpo_setup_time=30.0,
            plpo_machine_time=180.0,
            plpo_labor_time=0.0,
            plpo_queue_time=60.0,
            plpo_move_time=30.0,
            plpo_wait_time=120.0,
            plpo_description_short="Stress Relief / Heat Treatment",
            plpo_description_long=f"Heat treatment: {ht_note_text}. After roughing, before finishing.",
            plpo_control_key="PP02",
        ))

    # ── FINISH OPERATIONS ──
    all_ops.extend(finish_ops)

    # ── Post-machining heat treatment ──
    if ht_placement == "post_machining":
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="HEAT_TREAT_FURNACE",
            description=f"Heat Treatment (post-machining) — {ht_note_text}. "
                        "Placed after all machining — surface hardening makes subsequent machining extremely difficult.",
            setup_time_min=30.0,
            cycle_time_min=240.0,
            queue_time_min=60.0,
            wait_time_min=120.0,
            move_time_min=30.0,
            tooling=["Furnace", "Thermocouples"],
            fixtures="Heat treat furnace basket",
            quality_requirements="Hardness test after treatment. Record results.",
            drawing_ref=drawing_ref,
            outside_processing=True,
            vendor_type="HEAT_TREAT",
            confidence_rationale=f"Post-machining heat treatment: '{ht_note_text}' (Zone 5). Placed after all machining per standard sequencing.",
            plpo_op_number=op_num,
            plpo_work_center="HEAT_TREAT_FURNACE",
            plpo_setup_time=30.0,
            plpo_machine_time=240.0,
            plpo_labor_time=0.0,
            plpo_queue_time=60.0,
            plpo_move_time=30.0,
            plpo_wait_time=120.0,
            plpo_description_short="Heat Treat — Post-Machining",
            plpo_description_long=f"Post-machining heat treatment: {ht_note_text}",
            plpo_control_key="PP02",
        ))

    # ── Inspection after critical machining ──
    has_tight_features = any(
        _parse_tolerance_mm(f.tolerance) is not None and _parse_tolerance_mm(f.tolerance) <= 0.05
        for f in extraction.features
    )
    if has_tight_features or finish_ops:
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="INSPECT_CMM",
            description="CMM Inspection — verify all critical dimensions after finish machining. "
                        "Measure all GD&T callouts, tight-tolerance features, and datum relationships.",
            setup_time_min=20.0,
            cycle_time_min=30.0,
            queue_time_min=60.0,
            move_time_min=15.0,
            tooling=["CMM", "Probes", "Gauge blocks"],
            fixtures="CMM granite table",
            quality_requirements="All GD&T per drawing. Record actuals on CMM report.",
            drawing_ref=drawing_ref,
            compliance_flag="WITNESS_POINT" if is_pressure_vessel else "NONE",
            confidence_rationale="CMM inspection placed after finish machining — verify all tight-tolerance features before proceeding (Layer 2 Rule 5).",
            plpo_op_number=op_num,
            plpo_work_center="INSPECT_CMM",
            plpo_setup_time=20.0,
            plpo_machine_time=30.0,
            plpo_labor_time=30.0,
            plpo_queue_time=60.0,
            plpo_move_time=15.0,
            plpo_description_short="CMM Inspection",
            plpo_description_long="CMM inspection of all critical dimensions and GD&T",
            plpo_control_key="QM01",
        ))

    # ── WELDING OPERATIONS ──
    for i, weld in enumerate(extraction.weld_symbols):
        weld_process = weld.process.upper() if weld.process else "GTAW"
        weld_wc = f"WELDER_{weld_process}" if f"WELDER_{weld_process}" in [e.value for e in __import__('schemas').WorkCenter] else "WELDER_GTAW"

        # Fit-up and tack
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center=weld_wc,
            description=f"Weld Fit-Up & Tack — {weld.joint_type} joint, {weld.weld_type} weld, size {weld.size}. "
                        f"Verify fit-up dimensions before welding. {'All-around weld.' if weld.all_around else ''}",
            setup_time_min=20.0,
            cycle_time_min=15.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Welding fixtures", "Tack welding equipment", "Weld gauges"],
            fixtures="Welding positioner / table",
            quality_requirements="Fit-up gap and alignment per WPS. Tack welds acceptable.",
            drawing_ref=drawing_ref,
            compliance_flag="WITNESS_POINT",
            compliance_note="Fit-up inspection — inspector may witness before full welding.",
            plpo_op_number=op_num,
            plpo_work_center=weld_wc,
            plpo_setup_time=20.0,
            plpo_machine_time=15.0,
            plpo_labor_time=15.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short=f"Weld Fit-Up & Tack #{i+1}",
            plpo_description_long=f"Fit-up & tack: {weld.joint_type} {weld.weld_type} weld, size {weld.size}",
            plpo_control_key="PP01",
        ))

        # Full weld
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center=weld_wc,
            description=f"Weld — {weld.joint_type} joint, {weld.weld_type} weld per WPS. Size {weld.size}, "
                        f"length {weld.length}. Record WPS number, welder qualification stamp, heat input.",
            setup_time_min=15.0,
            cycle_time_min=30.0,
            queue_time_min=30.0,
            wait_time_min=15.0,
            move_time_min=15.0,
            tooling=[f"{weld_process} welding equipment", "Filler metal per WPS"],
            fixtures="Welding positioner",
            quality_requirements="Weld per WPS. Record welder ID, WPS #, heat input. Visual inspect after.",
            drawing_ref=drawing_ref,
            plpo_op_number=op_num,
            plpo_work_center=weld_wc,
            plpo_setup_time=15.0,
            plpo_machine_time=30.0,
            plpo_labor_time=30.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_wait_time=15.0,
            plpo_description_short=f"Weld {weld.weld_type} #{i+1}",
            plpo_description_long=f"Weld {weld.joint_type} {weld.weld_type} per WPS, size {weld.size}",
            plpo_control_key="PP01",
        ))

        # Post-weld VT
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="INSPECT_MANUAL",
            description=f"Post-Weld Visual Inspection — inspect weld #{i+1} for surface defects, undercut, porosity.",
            setup_time_min=5.0,
            cycle_time_min=15.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Weld gauges", "Flashlight", "Magnifying glass"],
            fixtures="Inspection area",
            quality_requirements="VT per applicable weld standard. No surface defects.",
            drawing_ref=drawing_ref,
            compliance_flag="WITNESS_POINT" if is_structural_weld else "NONE",
            plpo_op_number=op_num,
            plpo_work_center="INSPECT_MANUAL",
            plpo_setup_time=5.0,
            plpo_machine_time=15.0,
            plpo_labor_time=15.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short=f"Post-Weld VT #{i+1}",
            plpo_description_long=f"Post-weld visual inspection of weld #{i+1}",
            plpo_control_key="QM01",
        ))

    # ── ASME post-weld sequence (PWHT → NDE → hydro etc.) ──
    if is_pressure_vessel and has_welds:
        asme_post = build_asme_post_weld_sequence(extraction, drawing_ref, op_counter[0] + 10)
        all_ops.extend(asme_post)
        op_counter[0] = int(asme_post[-1].op_number)

    # ── DEBURRING ──
    if needs_deburr:
        op_num = _next_op(op_counter)
        deburr_note = extraction.notes.deburring[0] if extraction.notes.deburring else "Remove all burrs, break all sharp edges"
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="DEBURR_MANUAL",
            description=f"Deburr — {deburr_note}. All machined edges and holes.",
            setup_time_min=5.0,
            cycle_time_min=10.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Deburring tools", "Files", "Scotch-Brite"],
            fixtures="Deburring bench",
            quality_requirements="No sharp edges. All burrs removed. Visual inspection.",
            drawing_ref=drawing_ref,
            confidence_rationale=f"Deburring: {'Drawing note: \"' + deburr_note + '\" (Zone 5)' if extraction.notes.deburring else 'Standard deburring after machining operations (Layer 2 Rule 6)'}.",
            plpo_op_number=op_num,
            plpo_work_center="DEBURR_MANUAL",
            plpo_setup_time=5.0,
            plpo_machine_time=10.0,
            plpo_labor_time=10.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short="Deburr all edges",
            plpo_description_long=f"Deburr: {deburr_note}",
            plpo_control_key="PP01",
        ))

    # ── CLEANING (before coating/inspection/assembly) ──
    if has_surface_treatment or has_welds:
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="CLEAN",
            description="Clean — solvent wash and/or alkaline clean. Remove all chips, coolant, oils, and contaminants "
                        "before surface treatment. Part must be clean and dry.",
            setup_time_min=5.0,
            cycle_time_min=10.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Solvent tank", "Compressed air"],
            fixtures="Cleaning station",
            quality_requirements="Visual — no chips, oil, or contaminants. White glove test if required.",
            drawing_ref=drawing_ref,
            plpo_op_number=op_num,
            plpo_work_center="CLEAN",
            plpo_setup_time=5.0,
            plpo_machine_time=10.0,
            plpo_labor_time=10.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short="Clean before coating",
            plpo_description_long="Solvent/alkaline clean before surface treatment",
            plpo_control_key="PP01",
        ))

    # ── SURFACE TREATMENT / COATING (always after all machining and welding) ──
    if has_surface_treatment:
        for treatment in extraction.notes.surface_treatment:
            op_num = _next_op(op_counter)
            # Check for masking
            masking_note = ""
            if extraction.notes.masking:
                masking_note = f" Mask: {', '.join(extraction.notes.masking)}."

            all_ops.append(RouterOperation(
                op_number=op_num,
                work_center="OUTSIDE_PROCESSING",
                description=f"Surface Treatment — {treatment}.{masking_note} "
                            f"{'RULE: Coating placed after all machining, welding, and NDT (Layer 2 Rule 3).' if has_welds else ''}",
                setup_time_min=10.0,
                cycle_time_min=60.0,
                queue_time_min=60.0,
                wait_time_min=30.0,
                move_time_min=30.0,
                tooling=["Per vendor process"],
                fixtures="Racking per vendor",
                quality_requirements=f"Verify coating thickness, adhesion, appearance per spec. Incoming inspection on return.",
                drawing_ref=drawing_ref,
                outside_processing=True,
                vendor_type="PLATING",
                confidence_rationale=f"Surface treatment: '{treatment}' (Zone 5 notes block). "
                                     f"Dimensional compensation: {coat_comp_per_side}mm/side applied to all tight-tolerance features.",
                plpo_op_number=op_num,
                plpo_work_center="OUTSIDE_PROCESSING",
                plpo_setup_time=10.0,
                plpo_machine_time=60.0,
                plpo_labor_time=0.0,
                plpo_queue_time=60.0,
                plpo_move_time=30.0,
                plpo_wait_time=30.0,
                plpo_description_short=f"Surface Treatment — {treatment[:25]}",
                plpo_description_long=f"Surface treatment: {treatment}",
                plpo_control_key="PP02",
            ))

        # Incoming inspection after outside processing returns
        op_num = _next_op(op_counter)
        all_ops.append(RouterOperation(
            op_number=op_num,
            work_center="INSPECT_MANUAL",
            description="Incoming Inspection (post-coating) — verify coating quality, thickness, adhesion, appearance. "
                        "Check tight-tolerance features have not been over-coated.",
            setup_time_min=5.0,
            cycle_time_min=15.0,
            queue_time_min=30.0,
            move_time_min=15.0,
            tooling=["Coating thickness gauge", "Adhesion test kit", "Calipers"],
            fixtures="Inspection bench",
            quality_requirements="Coating thickness per spec. Feature dimensions within tolerance after coating.",
            drawing_ref=drawing_ref,
            plpo_op_number=op_num,
            plpo_work_center="INSPECT_MANUAL",
            plpo_setup_time=5.0,
            plpo_machine_time=15.0,
            plpo_labor_time=15.0,
            plpo_queue_time=30.0,
            plpo_move_time=15.0,
            plpo_description_short="Incoming Insp — Post-Coating",
            plpo_description_long="Incoming inspection after surface treatment returns from vendor",
            plpo_control_key="QM01",
        ))

    # ── NDE REQUIREMENTS (non-pressure-vessel) ──
    if extraction.notes.nde_requirements and not is_pressure_vessel:
        for nde in extraction.notes.nde_requirements:
            op_num = _next_op(op_counter)
            all_ops.append(RouterOperation(
                op_number=op_num,
                work_center="INSPECT_MANUAL",
                description=f"NDE — {nde}. Performed after all heat treatment and machining.",
                setup_time_min=15.0,
                cycle_time_min=30.0,
                queue_time_min=60.0,
                move_time_min=15.0,
                tooling=["NDE equipment per method"],
                fixtures="NDE station",
                quality_requirements=f"NDE per {nde}. Record results.",
                drawing_ref=drawing_ref,
                outside_processing=True,
                vendor_type="NDT",
                compliance_flag="HOLD_POINT" if is_structural_weld else "NONE",
                plpo_op_number=op_num,
                plpo_work_center="INSPECT_MANUAL",
                plpo_setup_time=15.0,
                plpo_machine_time=30.0,
                plpo_labor_time=30.0,
                plpo_queue_time=60.0,
                plpo_move_time=15.0,
                plpo_description_short=f"NDE — {nde[:30]}",
                plpo_description_long=f"NDE: {nde}",
                plpo_control_key="QM01",
            ))

    # ── MARKING ──
    op_num = _next_op(op_counter)
    all_ops.append(RouterOperation(
        op_number=op_num,
        work_center="MARK",
        description=f"Mark — engrave part number {extraction.part_number} Rev {extraction.revision_level}. "
                    "Vibro-peen or laser etch per drawing requirements.",
        setup_time_min=5.0,
        cycle_time_min=3.0,
        queue_time_min=30.0,
        move_time_min=15.0,
        tooling=["Vibro-peen marker / laser engraver"],
        fixtures="Marking bench",
        quality_requirements="Part number and revision legible. Correct location per drawing.",
        drawing_ref=drawing_ref,
        plpo_op_number=op_num,
        plpo_work_center="MARK",
        plpo_setup_time=5.0,
        plpo_machine_time=3.0,
        plpo_labor_time=3.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_description_short=f"Mark {extraction.part_number}",
        plpo_description_long=f"Mark part number {extraction.part_number} Rev {extraction.revision_level}",
        plpo_control_key="PP01",
    ))

    # ── FINAL INSPECTION ──
    op_num = _next_op(op_counter)
    all_ops.append(RouterOperation(
        op_number=op_num,
        work_center="INSPECT_CMM",
        description="Final Inspection — complete dimensional inspection per drawing. Verify all critical features, "
                    "surface finishes, thread gauging, coating quality. Complete inspection report.",
        setup_time_min=20.0,
        cycle_time_min=30.0,
        queue_time_min=60.0,
        move_time_min=15.0,
        tooling=["CMM", "Micrometers", "Surface profilometer", "Thread gauges", "Coating gauge"],
        fixtures="CMM granite table",
        quality_requirements="All dimensions per drawing. Complete first-article inspection report if required.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT" if is_pressure_vessel else "NONE",
        compliance_note="Final inspection — all hold points must be signed before release." if is_pressure_vessel else "",
        confidence_rationale="Final inspection — mandatory last manufacturing operation before packaging (Layer 2 Rule 6).",
        plpo_op_number=op_num,
        plpo_work_center="INSPECT_CMM",
        plpo_setup_time=20.0,
        plpo_machine_time=30.0,
        plpo_labor_time=30.0,
        plpo_queue_time=60.0,
        plpo_move_time=15.0,
        plpo_description_short="Final Inspection",
        plpo_description_long="Final dimensional inspection per drawing — all features",
        plpo_control_key="QM01",
    ))

    # ── PACKAGING ──
    op_num = _next_op(op_counter)
    all_ops.append(RouterOperation(
        op_number=op_num,
        work_center="PACK",
        description="Package — clean, wrap in VCI paper or poly bag, label with part number, revision, PO number. "
                    "Box and prepare for shipment.",
        setup_time_min=5.0,
        cycle_time_min=5.0,
        queue_time_min=30.0,
        move_time_min=15.0,
        tooling=["VCI paper", "Poly bags", "Labels", "Packaging material"],
        fixtures="Packing station",
        quality_requirements="Correct labeling. Adequate protection. Packing slip matches order.",
        drawing_ref=drawing_ref,
        plpo_op_number=op_num,
        plpo_work_center="PACK",
        plpo_setup_time=5.0,
        plpo_machine_time=5.0,
        plpo_labor_time=5.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_description_short="Package for shipment",
        plpo_description_long="Clean, wrap, label, and package for shipment",
        plpo_control_key="PP01",
    ))

    # ── Apply compliance modifications ──
    if is_nuclear:
        all_ops = inject_nqa1_flags(all_ops)
    if is_structural_weld:
        all_ops = inject_structural_weld_points(all_ops, drawing_ref)

    # ── Renumber all operations sequentially ──
    for i, op in enumerate(all_ops):
        num = f"{(i + 1) * 10:03d}"
        op.op_number = num
        op.plpo_op_number = num

    # ── Build the router ──
    router = ManufacturingRouter(
        part_number=extraction.part_number,
        revision_level=extraction.revision_level,
        material_spec=extraction.material_spec,
        batch_size=batch_size,
        operations=all_ops,
        compliance_badges=compliance_badges,
    )

    return router
