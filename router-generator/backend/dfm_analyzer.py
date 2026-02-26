"""
Design for Manufacturability (DFM) analyzer.
Rule-based engine — no Gemini call. Analyzes extracted drawing data
and returns a list of DFMIssue objects flagging potential manufacturability problems.
"""

from __future__ import annotations
import re
from schemas import DrawingExtraction, DFMIssue


def _parse_tolerance_inches(tol_str: str) -> float | None:
    """Parse a tolerance string like '±0.001\"' or '±0.5°' and return the absolute value in inches.
    Returns None if not parseable or if it's angular."""
    if not tol_str:
        return None
    tol_str = tol_str.strip()
    # Skip angular
    if "°" in tol_str or "deg" in tol_str.lower():
        return None
    # Match ±X.XXX or +/-X.XXX in inches or mm
    m = re.search(r"[±+\-]?\s*([\d.]+)", tol_str)
    if not m:
        return None
    val = float(m.group(1))
    # If mm unit detected, convert
    if "mm" in tol_str.lower():
        val = val / 25.4
    return val


def _parse_dim_inches(dim_str: str) -> float | None:
    """Parse a dimension like '2.500\"' or '64mm' to inches. Returns None if unparseable."""
    if not dim_str:
        return None
    dim_str = str(dim_str).strip().strip('"').strip()
    m = re.search(r"([\d.]+)", dim_str)
    if not m:
        return None
    val = float(m.group(1))
    if "mm" in dim_str.lower():
        val = val / 25.4
    return val


def run_dfm_analysis(extraction: DrawingExtraction) -> list[DFMIssue]:
    issues: list[DFMIssue] = []

    # ── Rule 1: Extremely tight tolerances (< ±0.001") ───────────────────────
    for feat in extraction.features:
        tol = _parse_tolerance_inches(feat.tolerance)
        if tol is not None and tol < 0.001:
            issues.append(DFMIssue(
                feature_id=feat.id,
                severity="critical",
                issue_type="ULTRA_TIGHT_TOLERANCE",
                description=f"{feat.id} has tolerance {feat.tolerance} — below ±0.001\". Requires jig bore or EDM.",
                recommendation="Confirm tolerance is functional requirement. If yes, route through jig bore or EDM. Expect 3-5× cost premium.",
            ))
        elif tol is not None and tol < 0.003:
            issues.append(DFMIssue(
                feature_id=feat.id,
                severity="warn",
                issue_type="TIGHT_TOLERANCE",
                description=f"{feat.id} has tolerance {feat.tolerance} — requires precision grinding or boring. Standard CNC mill cannot hold this reliably.",
                recommendation="Add dedicated finish pass or jig bore operation. Verify this tolerance is required — relaxing to ±0.003\" may save significant cost.",
            ))

    # ── Rule 2: High depth-to-width ratio (deep pockets/slots > 4:1) ─────────
    for feat in extraction.features:
        if feat.type not in ("pocket", "slot", "blind_hole"):
            continue
        dims = feat.dimensions or {}
        depth_str = feat.depth or dims.get("depth", "")
        depth = _parse_dim_inches(depth_str)
        width_str = dims.get("width", "") or dims.get("diameter", "")
        width = _parse_dim_inches(width_str)
        if depth and width and width > 0:
            ratio = depth / width
            if ratio > 6:
                issues.append(DFMIssue(
                    feature_id=feat.id,
                    severity="critical",
                    issue_type="EXTREME_DEPTH_TO_WIDTH",
                    description=f"{feat.id} ({feat.type}) depth/width ratio ≈ {ratio:.1f}:1 — tool deflection and chatter likely.",
                    recommendation="Consider EDM wire or sinker. If machining, use pecking cycle with HSS stub drills. Check for special extended-reach tooling.",
                ))
            elif ratio > 4:
                issues.append(DFMIssue(
                    feature_id=feat.id,
                    severity="warn",
                    issue_type="DEEP_FEATURE",
                    description=f"{feat.id} ({feat.type}) depth/width ratio ≈ {ratio:.1f}:1 — above 4:1 threshold for standard tooling.",
                    recommendation="Use extended-reach end mill or boring bar. Reduce feed rate by ~40%. Verify tool clearance.",
                ))

    # ── Rule 3: Difficult material + tight tolerance combination ──────────────
    hard_materials = ["inconel", "titanium", "ti-6al", "waspaloy", "hastelloy"]
    mat_lower = extraction.material_spec.lower()
    is_hard = any(kw in mat_lower for kw in hard_materials)
    if is_hard:
        for feat in extraction.features:
            tol = _parse_tolerance_inches(feat.tolerance)
            if tol is not None and tol < 0.005:
                issues.append(DFMIssue(
                    feature_id=feat.id,
                    severity="critical",
                    issue_type="HARD_MATERIAL_TIGHT_TOL",
                    description=f"{feat.id}: {feat.tolerance} tolerance on {extraction.material_spec} — high-temp alloy with tight tolerance is extremely challenging.",
                    recommendation="Plan for carbide tooling, slow feeds, flood coolant. Expect 4-6× cycle time vs steel. Consider outsourcing to specialist.",
                ))

    # ── Rule 4: Multiple simultaneous GD&T datums (setup complexity) ─────────
    datums = set()
    for gdt in extraction.gdt_callouts:
        if gdt.datum:
            datums.add(gdt.datum.strip())
    if len(datums) >= 3:
        issues.append(DFMIssue(
            feature_id="",
            severity="warn",
            issue_type="MULTI_DATUM_COMPLEXITY",
            description=f"Drawing references {len(datums)} GD&T datums ({', '.join(sorted(datums))}). Complex fixturing required to establish all datum planes.",
            recommendation="Design a dedicated CMM fixture referencing all datums simultaneously. Consider if all datums are truly required or if some are over-constrained.",
        ))

    # ── Rule 5: Non-standard thread sizes ────────────────────────────────────
    STANDARD_THREADS = {
        "unc": ["1/4-20", "5/16-18", "3/8-16", "7/16-14", "1/2-13", "5/8-11", "3/4-10", "7/8-9", "1-8"],
        "unf": ["1/4-28", "5/16-24", "3/8-24", "7/16-20", "1/2-20", "5/8-18", "3/4-16"],
        "metric": ["m3", "m4", "m5", "m6", "m8", "m10", "m12", "m16", "m20"],
    }
    all_standard = [t for tlist in STANDARD_THREADS.values() for t in tlist]
    for thread in extraction.threads:
        size_str = f"{thread.nominal_size}-{thread.pitch_or_tpi}".lower().replace(" ", "")
        nom = thread.nominal_size.lower().replace(" ", "")
        is_standard = any(s in size_str or s in nom for s in all_standard)
        if not is_standard and thread.nominal_size:
            issues.append(DFMIssue(
                feature_id="",
                severity="warn",
                issue_type="NON_STANDARD_THREAD",
                description=f"Thread {thread.nominal_size}-{thread.pitch_or_tpi} may be non-standard. Special tap/die required.",
                recommendation="Verify thread is intentionally non-standard. If possible, replace with nearest UNC/UNF/Metric equivalent to use standard tooling.",
            ))

    # ── Rule 6: Weld + tight tolerance on welded feature ─────────────────────
    if extraction.weld_symbols:
        for feat in extraction.features:
            tol = _parse_tolerance_inches(feat.tolerance)
            if tol is not None and tol < 0.010:
                issues.append(DFMIssue(
                    feature_id=feat.id,
                    severity="warn",
                    issue_type="WELD_WITH_TIGHT_TOLERANCE",
                    description=f"Assembly has weld joints but {feat.id} requires {feat.tolerance}. Weld distortion can violate this tolerance.",
                    recommendation="Machine critical features AFTER welding and stress relief. Add weld sequence controls and consider pre-distortion compensation.",
                ))
                break  # one flag for this condition is enough

    # ── Rule 7: GD&T true position tighter than ±0.005" ─────────────────────
    for gdt in extraction.gdt_callouts:
        if gdt.tolerance_type.lower() in ("true_position", "position", "true position"):
            # Parse ø value from e.g. "Ø0.014\" MMC"
            m = re.search(r"[\d.]+", gdt.tolerance_value or "")
            if m:
                pos_tol = float(m.group()) / 2  # diameter → radius
                if "mm" in (gdt.tolerance_value or "").lower():
                    pos_tol /= 25.4
                if pos_tol < 0.005:
                    issues.append(DFMIssue(
                        feature_id=gdt.applies_to_feature,
                        severity="warn",
                        issue_type="TIGHT_TRUE_POSITION",
                        description=f"True position {gdt.tolerance_value} on {gdt.applies_to_feature} — requires CMM verification and precision fixturing.",
                        recommendation="Jig bore or CNC probe cycle for hole location. Verify datum setup matches print exactly.",
                    ))

    # ── Rule 8: Surface finish requiring grinding (Ra ≤ 32 µin) ─────────────
    for sf in extraction.surface_finishes:
        if sf.ra_value > 0 and sf.ra_value <= 32:
            issues.append(DFMIssue(
                feature_id="",
                severity="warn",
                issue_type="PRECISION_SURFACE_FINISH",
                description=f"Ra {sf.ra_value}µin on '{sf.location}' — below 32µin requires grinding or hard turning, not standard milling.",
                recommendation="Add surface grinder or cylindrical grinder operation. Allow stock for grinding allowance (typically 0.010-0.020\").",
            ))

    # ── Rule 9: Compliance triggers → flag additional requirements ────────────
    ct = extraction.compliance_triggers
    if ct.aerospace:
        issues.append(DFMIssue(
            feature_id="",
            severity="info",
            issue_type="AEROSPACE_COMPLIANCE",
            description="Aerospace compliance trigger detected. AS9100 / NADCAP requirements likely apply.",
            recommendation="Verify AS9100 Rev D certification for all work centers. NADCAP approval required for NDT, heat treat, welding if applicable.",
        ))
    if ct.pressure_vessel:
        issues.append(DFMIssue(
            feature_id="",
            severity="critical",
            issue_type="PRESSURE_VESSEL_COMPLIANCE",
            description="Pressure vessel compliance trigger detected. ASME Section VIII / PED requirements apply.",
            recommendation="All welding must be performed by certified welders. NDT (RT/UT) required. Third-party inspection witness points needed.",
        ))
    if ct.nuclear:
        issues.append(DFMIssue(
            feature_id="",
            severity="critical",
            issue_type="NUCLEAR_COMPLIANCE",
            description="Nuclear compliance trigger detected. ASME NQA-1 / 10CFR50 Appendix B requirements apply.",
            recommendation="Full quality plan required before starting work. Contact QA for Level 1 nuclear procedure package.",
        ))

    # ── Rule 10: Underdefined drawing (no tolerances on several features) ─────
    no_tol_count = sum(1 for f in extraction.features if not f.tolerance)
    if no_tol_count >= 3:
        issues.append(DFMIssue(
            feature_id="",
            severity="warn",
            issue_type="INCOMPLETE_TOLERANCING",
            description=f"{no_tol_count} features have no explicit tolerance callout. Title block general tolerance will apply — verify this is acceptable.",
            recommendation=f"Clarify tolerances for untolerated features with design engineering before releasing to manufacturing. General tolerance may not suit all features.",
        ))

    return issues
