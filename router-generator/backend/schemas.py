"""
Pydantic models for the AI Manufacturing Router Generator.
Every data structure used across the pipeline is defined here.
"""

from __future__ import annotations
from pydantic import BaseModel, Field, model_validator
from typing import Optional, Any
from enum import Enum


# ── Utility: coerce None → "" for string fields ───────────────────────────────

def _null_to_str(data: Any, *fields: str) -> Any:
    """Replace None with '' for named string fields, and strip None from string lists.
    Also coerces dicts/lists to a readable string so Gemini 3's richer responses don't fail validation."""
    if not isinstance(data, dict):
        return data
    for key in fields:
        if key not in data:
            continue
        val = data[key]
        if val is None:
            data[key] = ""
        elif isinstance(val, dict):
            # e.g. {'length_width': '±0.015 inches', 'diameter': '±0.015 inches'}
            # → "length width: ±0.015 inches, diameter: ±0.015 inches"
            data[key] = ", ".join(
                f"{k.replace('_', ' ')}: {v}" for k, v in val.items() if v is not None
            )
        elif isinstance(val, list):
            data[key] = ", ".join(str(x) for x in val if x is not None)
        elif not isinstance(val, str):
            data[key] = str(val)
    return data


# ── Enums ──────────────────────────────────────────────────────────────────────

class FeatureType(str, Enum):
    HOLE = "hole"
    BLIND_HOLE = "blind_hole"
    COUNTERBORE = "counterbore"
    COUNTERSINK = "countersink"
    POCKET = "pocket"
    SLOT = "slot"
    KEYWAY = "keyway"
    EXTERNAL_PROFILE = "external_profile"
    SHOULDER = "shoulder"
    GROOVE = "groove"
    THREAD = "thread"
    WELD_JOINT = "weld_joint"
    BEND = "bend"
    BOSS = "boss"
    FILLET = "fillet"


class WorkCenter(str, Enum):
    CNC_MILL_3AXIS = "CNC_MILL_3AXIS"
    CNC_MILL_5AXIS = "CNC_MILL_5AXIS"
    CNC_LATHE = "CNC_LATHE"
    CNC_MILL_TURN = "CNC_MILL_TURN"
    MANUAL_LATHE = "MANUAL_LATHE"
    MANUAL_MILL = "MANUAL_MILL"
    SURFACE_GRINDER = "SURFACE_GRINDER"
    CYLINDRICAL_GRINDER = "CYLINDRICAL_GRINDER"
    JIG_BORE = "JIG_BORE"
    EDM_WIRE = "EDM_WIRE"
    EDM_SINKER = "EDM_SINKER"
    WELDER_GTAW = "WELDER_GTAW"
    WELDER_GMAW = "WELDER_GMAW"
    WELDER_SMAW = "WELDER_SMAW"
    INSPECT_CMM = "INSPECT_CMM"
    INSPECT_MANUAL = "INSPECT_MANUAL"
    HEAT_TREAT_FURNACE = "HEAT_TREAT_FURNACE"
    DEBURR_MANUAL = "DEBURR_MANUAL"
    DEBURR_VIBRATORY = "DEBURR_VIBRATORY"
    CLEAN = "CLEAN"
    PACK = "PACK"
    MARK = "MARK"
    OUTSIDE_PROCESSING = "OUTSIDE_PROCESSING"


class ChangeType(str, Enum):
    SETUP_REDUCTION = "SETUP_REDUCTION"
    OPERATION_COMBINED = "OPERATION_COMBINED"
    OUTSOURCE_RECOMMENDED = "OUTSOURCE_RECOMMENDED"


# ── Gemini Extraction Models ──────────────────────────────────────────────────

class ExtractedFeature(BaseModel):
    id: str = ""
    type: str = ""
    quantity: int = 1
    dimensions: dict = Field(default_factory=dict)
    depth: str = ""
    tolerance: str = ""
    gdt_refs: list[str] = Field(default_factory=list)
    process_implication: str = ""
    pre_coat_compensation: Optional[str] = None
    zone_region: dict = Field(default_factory=lambda: {"x_pct": 0.5, "y_pct": 0.5})

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        data = _null_to_str(data, "id", "type", "depth", "tolerance", "process_implication")
        if isinstance(data, dict):
            # Coerce dimensions: ensure dict, never null
            if data.get("dimensions") is None:
                data["dimensions"] = {}
            # quantity: ensure int
            if data.get("quantity") is None:
                data["quantity"] = 1
            # gdt_refs: ensure list of strings, no None items
            gdt = data.get("gdt_refs")
            if gdt is None:
                data["gdt_refs"] = []
            elif isinstance(gdt, list):
                data["gdt_refs"] = [str(x) for x in gdt if x is not None]
        return data


class GDTCallout(BaseModel):
    datum: str = ""
    tolerance_type: str = ""
    tolerance_value: str = ""
    modifier: str = ""
    applies_to_feature: str = ""
    machine_precision_tier: str = "standard"

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        return _null_to_str(
            data, "datum", "tolerance_type", "tolerance_value",
            "modifier", "applies_to_feature", "machine_precision_tier"
        )


class SurfaceFinish(BaseModel):
    location: str = ""
    ra_value: float = 0.0
    process_implication: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        data = _null_to_str(data, "location", "process_implication")
        if isinstance(data, dict) and data.get("ra_value") is None:
            data["ra_value"] = 0.0
        return data


class WeldSymbol(BaseModel):
    joint_type: str = ""
    weld_type: str = ""
    size: str = ""
    length: str = ""
    pitch: str = ""
    process: str = ""
    all_around: bool = False
    field_weld: bool = False

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        return _null_to_str(data, "joint_type", "weld_type", "size", "length", "pitch", "process")


class ThreadCallout(BaseModel):
    form: str = ""
    nominal_size: str = ""
    pitch_or_tpi: str = ""
    thread_class: str = ""
    thread_type: str = "cut"
    depth: str = ""
    quantity: int = 1
    location: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        data = _null_to_str(data, "form", "nominal_size", "pitch_or_tpi", "thread_class",
                            "thread_type", "depth", "location")
        if isinstance(data, dict) and data.get("quantity") is None:
            data["quantity"] = 1
        return data


class NotesBlock(BaseModel):
    sequence_directives: list[str] = Field(default_factory=list)
    heat_treatment: list[str] = Field(default_factory=list)
    surface_treatment: list[str] = Field(default_factory=list)
    masking: list[str] = Field(default_factory=list)
    deburring: list[str] = Field(default_factory=list)
    nde_requirements: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    weld_standards: list[str] = Field(default_factory=list)
    match_drill: list[str] = Field(default_factory=list)
    tolerance_overrides: list[str] = Field(default_factory=list)
    undefined_tbd: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        list_fields = [
            "sequence_directives", "heat_treatment", "surface_treatment", "masking",
            "deburring", "nde_requirements", "certifications", "weld_standards",
            "match_drill", "tolerance_overrides", "undefined_tbd",
        ]
        for key in list_fields:
            val = data.get(key)
            if val is None:
                data[key] = []
            elif isinstance(val, list):
                # Remove None items, coerce to string
                data[key] = [str(x) for x in val if x is not None]
        return data


class ComplianceTriggers(BaseModel):
    pressure_vessel: bool = False
    nuclear: bool = False
    structural_weld: bool = False
    oil_gas: bool = False
    aerospace: bool = False
    defense: bool = False

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for key in ("pressure_vessel", "nuclear", "structural_weld", "oil_gas", "aerospace", "defense"):
            if data.get(key) is None:
                data[key] = False
        return data


class UncertaintyFlag(BaseModel):
    type: str = ""
    description: str = ""
    zone: str = ""

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        return _null_to_str(data, "type", "description", "zone")


class DrawingExtraction(BaseModel):
    part_number: str = ""
    revision_level: str = ""
    material_spec: str = ""
    tolerancing_standard: str = ""
    surface_finish_default: str = ""
    drawing_date: str = ""
    features: list[ExtractedFeature] = Field(default_factory=list)
    gdt_callouts: list[GDTCallout] = Field(default_factory=list)
    surface_finishes: list[SurfaceFinish] = Field(default_factory=list)
    notes: NotesBlock = Field(default_factory=NotesBlock)
    weld_symbols: list[WeldSymbol] = Field(default_factory=list)
    threads: list[ThreadCallout] = Field(default_factory=list)
    compliance_triggers: ComplianceTriggers = Field(default_factory=ComplianceTriggers)
    uncertainty_flags: list[UncertaintyFlag] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def coerce_nulls(cls, data: Any) -> Any:
        data = _null_to_str(
            data, "part_number", "revision_level", "material_spec",
            "tolerancing_standard", "surface_finish_default", "drawing_date"
        )
        if not isinstance(data, dict):
            return data
        # Ensure list fields are never None
        for key in ("features", "gdt_callouts", "surface_finishes",
                    "weld_symbols", "threads", "uncertainty_flags"):
            if data.get(key) is None:
                data[key] = []
        # Ensure nested objects are never None
        if data.get("notes") is None:
            data["notes"] = {}
        if data.get("compliance_triggers") is None:
            data["compliance_triggers"] = {}
        return data


# ── Router Operation Model ────────────────────────────────────────────────────

class RouterOperation(BaseModel):
    op_number: str = ""
    work_center: str = ""
    description: str = ""
    setup_time_min: float = 0.0
    cycle_time_min: float = 0.0
    queue_time_min: float = 60.0
    wait_time_min: float = 0.0
    move_time_min: float = 15.0
    tooling: list[str] = Field(default_factory=list)
    fixtures: str = ""
    quality_requirements: str = ""
    drawing_ref: str = ""
    compliance_flag: str = "NONE"
    compliance_note: str = ""
    outside_processing: bool = False
    vendor_type: str = ""
    pre_coat_compensation: str = ""
    confidence_score: int = 85
    confidence_rationale: str = ""
    op_cost: float = 0.0
    # ERP fields
    plpo_op_number: str = ""
    plpo_work_center: str = ""
    plpo_setup_time: float = 0.0
    plpo_machine_time: float = 0.0
    plpo_labor_time: float = 0.0
    plpo_queue_time: float = 60.0
    plpo_move_time: float = 15.0
    plpo_wait_time: float = 0.0
    plpo_description_short: str = ""
    plpo_description_long: str = ""
    plpo_control_key: str = "PP01"


class ManufacturingRouter(BaseModel):
    part_number: str = ""
    revision_level: str = ""
    material_spec: str = ""
    batch_size: int = 50
    operations: list[RouterOperation] = Field(default_factory=list)
    total_cost: float = 0.0
    material_cost: float = 0.0
    per_piece_cost: float = 0.0
    compliance_badges: list[str] = Field(default_factory=list)


# ── Optimization Models ───────────────────────────────────────────────────────

class OptimizationChange(BaseModel):
    type: str = ""
    description: str = ""
    dollar_savings: float = 0.0
    ops_affected: list[str] = Field(default_factory=list)


class OptimizationResult(BaseModel):
    optimized_router: ManufacturingRouter = Field(default_factory=ManufacturingRouter)
    changes_made: list[OptimizationChange] = Field(default_factory=list)
    total_baseline_cost: float = 0.0
    total_optimized_cost: float = 0.0
    total_savings_dollars: float = 0.0
    total_savings_percent: float = 0.0
    optimization_summary: str = ""


# ── DFM Model ─────────────────────────────────────────────────────────────────

class DFMIssue(BaseModel):
    feature_id: str = ""
    severity: str = "warn"   # "info" | "warn" | "critical"
    issue_type: str = ""
    description: str = ""
    recommendation: str = ""


# ── Standards Compliance Model ─────────────────────────────────────────────────

class StandardsFlag(BaseModel):
    standard: str = ""        # e.g. "ASTM A36", "ASME B1.1"
    severity: str = "info"    # "info" | "warn" | "critical"
    category: str = ""        # "material" | "thread" | "surface_finish" | "gdt" | "compliance"
    description: str = ""
    recommendation: str = ""


# ── API Response Models ───────────────────────────────────────────────────────

class AnalyzeResponse(BaseModel):
    extraction_summary: DrawingExtraction = Field(default_factory=DrawingExtraction)
    baseline_router: ManufacturingRouter = Field(default_factory=ManufacturingRouter)
    optimized_router: ManufacturingRouter = Field(default_factory=ManufacturingRouter)
    changes: list[OptimizationChange] = Field(default_factory=list)
    total_savings_dollars: float = 0.0
    total_savings_percent: float = 0.0
    processing_time_seconds: float = 0.0
    process_selection: Optional[ProcessSelectionSchema] = None
    drawing_session_id: str = ""
    dfm_issues: list[DFMIssue] = Field(default_factory=list)
    standards_flags: list[StandardsFlag] = Field(default_factory=list)


class ExportRequest(BaseModel):
    router: ManufacturingRouter
    export_type: str = "standard"
    company_name: str = "Manufacturing Corp"


class QuoteRequest(BaseModel):
    router: ManufacturingRouter
    company_name: str = "Manufacturing Corp"
    customer_name: str = ""
    customer_contact: str = ""
    qty_breaks: list[int] = Field(default_factory=lambda: [1, 10, 50, 100, 500])
    lead_time_days: int = 14
    valid_days: int = 30
    notes: str = ""


# ── Process Selection Models ──────────────────────────────────────────────────

class ProcessAlternativeSchema(BaseModel):
    process: str = ""
    estimated_cost: float = 0.0
    note: str = ""


class ToleranceRelaxationSchema(BaseModel):
    feature_id: str = ""
    feature_description: str = ""
    current_tolerance: str = ""
    suggested_tolerance: str = ""
    savings_per_piece: float = 0.0
    rationale: str = ""


class MaterialOptimizationSchema(BaseModel):
    current_material: str = ""
    suggested_material: str = ""
    cost_reduction_percent: float = 0.0
    rationale: str = ""
    risks: str = ""


class ProcessSelectionSchema(BaseModel):
    part_type: str = ""
    primary_process: str = ""
    secondary_processes: list[str] = Field(default_factory=list)
    process_rationale: str = ""
    alternative_processes: list[ProcessAlternativeSchema] = Field(default_factory=list)
    estimated_cost_primary: float = 0.0
    estimated_lead_time_days: int = 3
    cost_drivers: list[str] = Field(default_factory=list)
    optimization_opportunities: list[str] = Field(default_factory=list)
    tolerance_relaxations: list[ToleranceRelaxationSchema] = Field(default_factory=list)
    material_optimizations: list[MaterialOptimizationSchema] = Field(default_factory=list)
