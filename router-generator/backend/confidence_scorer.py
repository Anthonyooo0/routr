"""
Per-operation confidence scoring with rationale.
Starts at 100, applies deductions and bonuses, clamps 0-100.
Rationale is stored as newline-separated plain-English sentences.
"""

from __future__ import annotations
import re
from schemas import DrawingExtraction, ManufacturingRouter, RouterOperation

COMMON_ALLOYS = {
    "6061-T6", "6061", "4140", "304SS", "304", "316SS", "316",
    "1018", "A36", "17-4PH", "17-4", "7075-T6", "7075",
    "INCONEL 625", "TI-6AL-4V", "A516",
}

STANDARD_FEATURE_KEYWORDS = [
    "through hole", "thru-hole", "thru hole", "standard", "UNC",
    "drill", "center drill", "counterbore", "countersink",
]


def _is_common_alloy(material_spec: str) -> bool:
    upper = material_spec.upper().replace(" ", "").replace("-", "")
    for alloy in COMMON_ALLOYS:
        if alloy.upper().replace(" ", "").replace("-", "") in upper:
            return True
    return False


def _has_ultra_precision_gdt(extraction: DrawingExtraction) -> list[tuple[str, str, str]]:
    """Return list of (tolerance_type, tolerance_value, feature) for GDT tighter than ±0.02mm."""
    flags = []
    for gdt in extraction.gdt_callouts:
        val_str = gdt.tolerance_value
        m = re.search(r"(\d+\.?\d*)", val_str)
        if m:
            val = float(m.group(1))
            if "µm" in val_str or "um" in val_str:
                val /= 1000.0
            if val < 0.02:
                flags.append((gdt.tolerance_type, gdt.tolerance_value, gdt.applies_to_feature))
    return flags


def score_operation(op: RouterOperation, extraction: DrawingExtraction) -> RouterOperation:
    """Score a single operation and populate confidence_score and confidence_rationale."""
    score = 100
    warnings: list[str] = []   # things that reduced the score
    positives: list[str] = []  # things that raised the score
    why: list[str] = []        # why this operation exists (from router_engine rationale)

    # Keep the existing why-this-operation rationale from the router engine
    if op.confidence_rationale and op.confidence_rationale.strip():
        why.append(op.confidence_rationale.strip())

    op_desc_lower = op.description.lower()

    # ── Deductions ────────────────────────────────────────────────────────────

    # Unusual alloy
    if not _is_common_alloy(extraction.material_spec):
        score -= 25
        warnings.append(
            f"Uncommon material: {extraction.material_spec} is not a standard alloy. "
            f"Verify feeds, speeds, and tooling with your material supplier before production."
        )

    # Ultra-precision GDT
    ultra_flags = _has_ultra_precision_gdt(extraction)
    for tol_type, tol_val, feature in ultra_flags:
        if any(kw in op_desc_lower for kw in ["bore", "ream", "grind", "finish", "precision"]):
            score -= 20
            warnings.append(
                f"Extremely tight tolerance: {tol_type} of {tol_val} on {feature or 'this feature'}. "
                f"This is tighter than 0.02mm and requires validated process capability — confirm your machine can hold this."
            )
            break

    # Uncertainty flags from Gemini
    for uf in extraction.uncertainty_flags:
        uf_desc = uf.description if hasattr(uf, 'description') else str(uf)
        if any(kw in op_desc_lower for kw in uf_desc.lower().split()[:5]):
            score -= 25
            zone = f" (Drawing zone: {uf.zone})" if uf.zone else ""
            warnings.append(
                f"Drawing ambiguity detected{zone}: {uf_desc} "
                f"Have an engineer review the drawing before releasing this operation."
            )
            break

    # Outside processing
    if op.outside_processing:
        score -= 10
        warnings.append(
            f"Sent to outside vendor ({op.vendor_type or 'external supplier'}). "
            f"Lead time and quality depend on vendor — include receiving inspection on return."
        )

    # Compliance hold point
    if op.compliance_flag == "HOLD_POINT":
        score -= 10
        warnings.append(
            "This is a mandatory hold point — work cannot proceed until an authorized inspector "
            "signs off. Score is conservatively reduced; inspector verification is the final authority."
        )

    # ── Bonuses ───────────────────────────────────────────────────────────────

    if any(kw in op_desc_lower for kw in STANDARD_FEATURE_KEYWORDS):
        score += 10
        positives.append(
            "Standard, well-understood operation type with reliable process data."
        )

    if _is_common_alloy(extraction.material_spec):
        score += 5
        positives.append(
            f"{extraction.material_spec} is a commonly machined alloy — feeds, speeds, and tooling are well established."
        )

    # Clamp
    score = max(0, min(100, score))

    # ── Build clean rationale string (newline-separated, prefixed for UI parsing) ──
    parts: list[str] = []
    for w in why:
        parts.append(f"WHY:{w}")
    for w in warnings:
        parts.append(f"WARN:{w}")
    for p in positives:
        parts.append(f"GOOD:{p}")

    if not parts:
        parts.append("GOOD:Standard operation with no specific concerns identified.")

    op.confidence_score = score
    op.confidence_rationale = "\n".join(parts)
    return op


def score_all(router: ManufacturingRouter, extraction: DrawingExtraction) -> ManufacturingRouter:
    for op in router.operations:
        score_operation(op, extraction)
    return router
