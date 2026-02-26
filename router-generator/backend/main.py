"""
FastAPI application — all API endpoints for the AI Manufacturing Router Generator.
"""

from __future__ import annotations
import io
import csv
import json
import os
import time
import uuid
from datetime import datetime

from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, Response

from schemas import (
    AnalyzeResponse,
    ExportRequest,
    QuoteRequest,
    ManufacturingRouter,
    ProcessSelectionSchema,
    ProcessAlternativeSchema,
    ToleranceRelaxationSchema,
    MaterialOptimizationSchema,
    StandardsFlag,
)
from gemini_client import analyze_drawing
from router_engine import generate_router
from cost_model import calculate_costs
from optimization_engine import optimize
from confidence_scorer import score_all
from process_selector import run_process_selection
from dfm_analyzer import run_dfm_analysis
from standards_checker import run_standards_check
from company_rules_engine import apply_rules, get_rules, save_rules
import knowledge_base as kb
import similarity_engine as sim

app = FastAPI(
    title="AI Manufacturing Router Generator",
    version="1.0.0",
    description="Gemini 3-powered engineering drawing analysis and manufacturing router generation",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

ALLOWED_MIME = {
    "image/png", "image/jpeg", "image/webp", "image/jpg",
    "application/pdf",
}
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB

# In-memory drawing store: session_id → PNG bytes
_drawing_store: dict[str, bytes] = {}

# Analysis store: session_id → {features, operations} for annotation
_analysis_store: dict[str, dict] = {}


def _mime_from_filename(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
        "pdf": "application/pdf",
    }.get(ext, "image/png")


async def _pdf_to_image(pdf_bytes: bytes) -> tuple[bytes, str]:
    """Convert first page of PDF to PNG image bytes."""
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page = doc[0]
        pix = page.get_pixmap(dpi=200)
        img_bytes = pix.tobytes("png")
        doc.close()
        return img_bytes, "image/png"
    except ImportError:
        raise HTTPException(
            status_code=400,
            detail="PDF support requires PyMuPDF. Install with: pip install PyMuPDF",
        )


# ── POST /api/analyze ────────────────────────────────────────────────────────

@app.post("/api/analyze")
async def analyze_endpoint(
    file: UploadFile = File(...),
    batch_size: int = Form(50),
    company_name: str = Form("Manufacturing Corp"),
    shop_rates: str = Form("{}"),
):
    start = time.time()

    # Validate file
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=413, detail="File too large (max 20MB)")

    mime = file.content_type or _mime_from_filename(file.filename or "image.png")
    if mime not in ALLOWED_MIME:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {mime}")

    # Convert PDF to image if needed
    if mime == "application/pdf":
        content, mime = await _pdf_to_image(content)

    # Store drawing image so the frontend can render it with pin overlays
    session_id = str(uuid.uuid4())
    _drawing_store[session_id] = content
    # Analysis data stored after extraction (see below)

    # Step 1: Gemini extraction
    try:
        extraction = await analyze_drawing(content, mime)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Gemini API error: {str(e)}")

    # Step 2: Generate router
    baseline_router = generate_router(extraction, batch_size)

    # Parse shop rate overrides
    try:
        rate_overrides = json.loads(shop_rates) if shop_rates and shop_rates != "{}" else None
    except Exception:
        rate_overrides = None

    # Step 3: Calculate costs (with optional shop rate overrides)
    baseline_router = calculate_costs(baseline_router, batch_size, rate_overrides)

    # Step 4: Score confidence
    baseline_router = score_all(baseline_router, extraction)

    # Step 4b: Apply company rules
    baseline_router = apply_rules(baseline_router)

    # Step 5: Optimize
    opt_result = optimize(baseline_router, batch_size)

    # Score optimized router too
    opt_result.optimized_router = score_all(opt_result.optimized_router, extraction)

    # Step 6: Process selection (runs on extracted data — no Gemini call needed)
    ps_raw = run_process_selection(extraction, batch_size)
    process_selection = ProcessSelectionSchema(
        part_type=ps_raw.part_type,
        primary_process=ps_raw.primary_process,
        secondary_processes=ps_raw.secondary_processes,
        process_rationale=ps_raw.process_rationale,
        alternative_processes=[
            ProcessAlternativeSchema(process=a.process, estimated_cost=a.estimated_cost, note=a.note)
            for a in ps_raw.alternative_processes
        ],
        estimated_cost_primary=ps_raw.estimated_cost_primary,
        estimated_lead_time_days=ps_raw.estimated_lead_time_days,
        cost_drivers=ps_raw.cost_drivers,
        optimization_opportunities=ps_raw.optimization_opportunities,
        tolerance_relaxations=[
            ToleranceRelaxationSchema(
                feature_id=t.feature_id,
                feature_description=t.feature_description,
                current_tolerance=t.current_tolerance,
                suggested_tolerance=t.suggested_tolerance,
                savings_per_piece=t.savings_per_piece,
                rationale=t.rationale,
            )
            for t in ps_raw.tolerance_relaxations
        ],
        material_optimizations=[
            MaterialOptimizationSchema(
                current_material=m.current_material,
                suggested_material=m.suggested_material,
                cost_reduction_percent=m.cost_reduction_percent,
                rationale=m.rationale,
                risks=m.risks,
            )
            for m in ps_raw.material_optimizations
        ],
    )

    # Store features, ops, tolerance relaxations, and metadata for all downstream endpoints
    _analysis_store[session_id] = {
        "features": [f.model_dump() for f in extraction.features],
        "operations": [op.model_dump() for op in baseline_router.operations],
        "meta": {
            "part_number": extraction.part_number,
            "revision_level": extraction.revision_level,
            "material_spec": extraction.material_spec,
            "batch_size": batch_size,
            "per_piece_cost": baseline_router.per_piece_cost,
            "total_cost": baseline_router.total_cost,
            "company_name": company_name,
        },
        "tolerance_relaxations": [
            {
                "feature_id": t.feature_id,
                "feature_description": t.feature_description,
                "current_tolerance": t.current_tolerance,
                "suggested_tolerance": t.suggested_tolerance,
                "savings_per_piece": t.savings_per_piece,
                "rationale": t.rationale,
            }
            for t in ps_raw.tolerance_relaxations
        ],
    }

    # Step 7: DFM analysis
    dfm_issues = run_dfm_analysis(extraction)

    # Step 8: Standards compliance check
    standards_raw = run_standards_check(extraction)
    standards_flags = [StandardsFlag(**f) for f in standards_raw]

    elapsed = round(time.time() - start, 1)

    response = AnalyzeResponse(
        extraction_summary=extraction,
        baseline_router=baseline_router,
        optimized_router=opt_result.optimized_router,
        changes=opt_result.changes_made,
        total_savings_dollars=opt_result.total_savings_dollars,
        total_savings_percent=opt_result.total_savings_percent,
        processing_time_seconds=elapsed,
        process_selection=process_selection,
        drawing_session_id=session_id,
        dfm_issues=dfm_issues,
        standards_flags=standards_flags,
    )

    return response


# ── POST /api/export/pdf ─────────────────────────────────────────────────────

@app.post("/api/export/pdf")
async def export_pdf(req: ExportRequest):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter, landscape
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    router = req.router
    company = req.company_name

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), topMargin=0.5 * inch, bottomMargin=0.5 * inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle("Title2", parent=styles["Title"], fontSize=16, spaceAfter=6)
    subtitle_style = ParagraphStyle("Sub", parent=styles["Normal"], fontSize=10, spaceAfter=4)
    small_style = ParagraphStyle("Small", parent=styles["Normal"], fontSize=7, leading=9)

    elements = []

    # Header
    elements.append(Paragraph(f"{company} — Manufacturing Router", title_style))
    elements.append(Paragraph(
        f"Part: {router.part_number} Rev {router.revision_level} | "
        f"Material: {router.material_spec} | "
        f"Batch: {router.batch_size} | "
        f"Date: {datetime.now().strftime('%Y-%m-%d')} | "
        f"Type: {req.export_type.upper()}",
        subtitle_style,
    ))

    if router.compliance_badges:
        elements.append(Paragraph(
            f"Compliance: {', '.join(router.compliance_badges)}",
            subtitle_style,
        ))

    elements.append(Spacer(1, 12))

    # Cost summary
    elements.append(Paragraph(
        f"Total Batch Cost: ${router.total_cost:,.2f} | "
        f"Per Piece: ${router.per_piece_cost:,.2f} | "
        f"Material: ${router.material_cost:,.2f}",
        subtitle_style,
    ))
    elements.append(Spacer(1, 12))

    # Operations table
    header = ["Op#", "Work Center", "Description", "Setup", "Cycle", "Cost", "Conf", "Hold"]
    data = [header]

    for op in router.operations:
        conf_label = "HIGH" if op.confidence_score >= 90 else ("REVIEW" if op.confidence_score >= 60 else "REQUIRED")
        hold = op.compliance_flag if op.compliance_flag != "NONE" else ""

        # Truncate description for PDF
        desc = op.description[:120] + "..." if len(op.description) > 120 else op.description

        data.append([
            op.op_number,
            op.work_center,
            Paragraph(desc, small_style),
            f"{op.setup_time_min:.0f}",
            f"{op.cycle_time_min:.0f}",
            f"${op.op_cost:.2f}",
            f"{op.confidence_score} {conf_label}",
            hold,
        ])

    col_widths = [0.4 * inch, 1.1 * inch, 4.5 * inch, 0.5 * inch, 0.5 * inch, 0.6 * inch, 0.8 * inch, 0.9 * inch]
    table = Table(data, colWidths=col_widths, repeatRows=1)

    style_commands = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("ALIGN", (3, 0), (5, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]

    # Highlight hold/witness point rows
    for i, op in enumerate(router.operations):
        row = i + 1
        if op.compliance_flag == "HOLD_POINT":
            style_commands.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#fef3c7")))
        elif op.compliance_flag == "WITNESS_POINT":
            style_commands.append(("BACKGROUND", (0, row), (-1, row), colors.HexColor("#dbeafe")))

    table.setStyle(TableStyle(style_commands))
    elements.append(table)

    doc.build(elements)
    buf.seek(0)

    filename = f"router_{router.part_number}_{req.export_type}_{datetime.now().strftime('%Y%m%d')}.pdf"
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── POST /api/export/csv ─────────────────────────────────────────────────────

@app.post("/api/export/csv")
async def export_csv(req: ExportRequest):
    router = req.router
    buf = io.StringIO()
    writer = csv.writer(buf)

    fields = [
        "op_number", "work_center", "description", "setup_time_min", "cycle_time_min",
        "queue_time_min", "wait_time_min", "move_time_min", "op_cost",
        "tooling", "fixtures", "quality_requirements", "drawing_ref",
        "compliance_flag", "compliance_note", "outside_processing", "vendor_type",
        "pre_coat_compensation", "confidence_score", "confidence_rationale",
        "plpo_control_key",
    ]
    writer.writerow(fields)

    for op in router.operations:
        writer.writerow([
            op.op_number, op.work_center, op.description,
            op.setup_time_min, op.cycle_time_min,
            op.queue_time_min, op.wait_time_min, op.move_time_min,
            op.op_cost, "; ".join(op.tooling), op.fixtures,
            op.quality_requirements, op.drawing_ref,
            op.compliance_flag, op.compliance_note,
            op.outside_processing, op.vendor_type,
            op.pre_coat_compensation, op.confidence_score,
            op.confidence_rationale, op.plpo_control_key,
        ])

    buf.seek(0)
    filename = f"router_{router.part_number}_{datetime.now().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── POST /api/export/sap-json ────────────────────────────────────────────────

@app.post("/api/export/sap-json")
async def export_sap_json(req: ExportRequest):
    router = req.router

    # SAP Routing Header (PLKO)
    plko = {
        "PLKO_MATNR": router.part_number,
        "PLKO_WERKS": "1000",
        "PLKO_PLNTY": "N",
        "PLKO_PLNNR": f"RTG-{router.part_number}",
        "PLKO_AESSION": router.revision_level,
        "PLKO_LOSVN": 1,
        "PLKO_LOSBS": router.batch_size,
        "PLKO_VERWE": "1",
        "PLKO_STATU": "4",
        "PLKO_DATEFROM": datetime.now().strftime("%Y%m%d"),
    }

    # SAP Routing Operations (PLPO)
    plpo_list = []
    for op in router.operations:
        plpo_list.append({
            "PLPO_PLNFL": "000001",
            "PLPO_VORNR": op.plpo_op_number,
            "PLPO_ARBPL": op.plpo_work_center,
            "PLPO_STEUS": op.plpo_control_key,
            "PLPO_LTXA1": op.plpo_description_short,
            "PLPO_LTXA2": op.plpo_description_long,
            "PLPO_VGW01": op.plpo_setup_time,
            "PLPO_VGE01": "MIN",
            "PLPO_VGW02": op.plpo_machine_time,
            "PLPO_VGE02": "MIN",
            "PLPO_VGW03": op.plpo_labor_time,
            "PLPO_VGE03": "MIN",
            "PLPO_VGW04": op.plpo_queue_time,
            "PLPO_VGE04": "MIN",
            "PLPO_VGW05": op.plpo_move_time,
            "PLPO_VGE05": "MIN",
            "PLPO_VGW06": op.plpo_wait_time,
            "PLPO_VGE06": "MIN",
            "PLPO_BMSCH": router.batch_size,
        })

    sap_data = {
        "routing_header": plko,
        "routing_operations": plpo_list,
        "export_metadata": {
            "generated_by": "AI Manufacturing Router Generator",
            "generated_at": datetime.now().isoformat(),
            "part_number": router.part_number,
            "revision": router.revision_level,
            "total_operations": len(plpo_list),
            "batch_size": router.batch_size,
        },
    }

    filename = f"sap_routing_{router.part_number}_{datetime.now().strftime('%Y%m%d')}.json"
    content = json.dumps(sap_data, indent=2)
    return StreamingResponse(
        io.BytesIO(content.encode("utf-8")),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── GET /api/drawing/{session_id} ────────────────────────────────────────────

@app.get("/api/drawing/{session_id}")
async def get_drawing(session_id: str):
    """Return the PNG image for an analyzed drawing session."""
    img = _drawing_store.get(session_id)
    if not img:
        raise HTTPException(status_code=404, detail="Drawing session not found")
    return Response(content=img, media_type="image/png")


# ── GET /api/demo ─────────────────────────────────────────────────────────────

@app.get("/api/demo")
async def demo_endpoint():
    """Return a fully mocked AnalyzeResponse using the local Z005002A017 PDF."""
    # Locate the PDF (two levels up from this file, in the project root)
    pdf_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "Z005002A017 REV 0.pdf",
    )
    if not os.path.exists(pdf_path):
        raise HTTPException(status_code=404, detail=f"Demo PDF not found at: {pdf_path}")

    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    img_bytes, _ = await _pdf_to_image(pdf_bytes)
    session_id = str(uuid.uuid4())
    _drawing_store[session_id] = img_bytes

    # Build demo features + ops for annotation (mirroring the mock data below)
    _analysis_store[session_id] = {
        "features": [
            {"id": "F001", "type": "external_profile", "tolerance": "±0.010\"", "zone_region": {"x_pct": 0.50, "y_pct": 0.45}},
            {"id": "F002", "type": "bend", "tolerance": "±0.5°", "zone_region": {"x_pct": 0.22, "y_pct": 0.38}},
            {"id": "F003", "type": "bend", "tolerance": "±0.5°", "zone_region": {"x_pct": 0.78, "y_pct": 0.38}},
            {"id": "F004", "type": "hole", "tolerance": "±0.005\"", "zone_region": {"x_pct": 0.30, "y_pct": 0.62}},
            {"id": "F005", "type": "hole", "tolerance": "±0.005\"", "zone_region": {"x_pct": 0.68, "y_pct": 0.62}},
            {"id": "F006", "type": "slot", "tolerance": "±0.010\"", "zone_region": {"x_pct": 0.50, "y_pct": 0.75}},
        ],
        "operations": [
            {"op_number": "010", "work_center": "CNC_MILL_3AXIS", "drawing_ref": "F001", "confidence_score": 88},
            {"op_number": "020", "work_center": "CNC_MILL_3AXIS", "drawing_ref": "F004, F005, F006", "confidence_score": 82},
            {"op_number": "030", "work_center": "CNC_MILL_3AXIS", "drawing_ref": "F002, F003", "confidence_score": 75},
            {"op_number": "040", "work_center": "DEBURR_MANUAL", "drawing_ref": "", "confidence_score": 95},
            {"op_number": "050", "work_center": "INSPECT_CMM", "drawing_ref": "F001, F002, F003, F004", "confidence_score": 55},
            {"op_number": "060", "work_center": "OUTSIDE_PROCESSING", "drawing_ref": "", "confidence_score": 91},
            {"op_number": "070", "work_center": "MARK", "drawing_ref": "", "confidence_score": 93},
            {"op_number": "080", "work_center": "PACK", "drawing_ref": "", "confidence_score": 96},
        ],
        "tolerance_relaxations": [
            {
                "feature_id": "F004",
                "feature_description": "Mounting holes Ø0.281\"",
                "current_tolerance": "±0.005\"",
                "suggested_tolerance": "±0.010\"",
                "savings_per_piece": 3.20,
                "rationale": "If clearance holes (not locating), ±0.010\" is standard punch tolerance and eliminates CMM check on this feature",
            }
        ],
        "meta": {
            "part_number": "Z005002A017",
            "revision_level": "0",
            "material_spec": "9 GAUGE STEEL SHEET METAL (0.1495\")",
            "batch_size": 50,
            "per_piece_cost": 262.10,
            "total_cost": 13105.00,
            "company_name": "Manufacturing Corp",
        },
    }

    return {
        "drawing_session_id": session_id,
        "processing_time_seconds": 18.4,
        "total_savings_dollars": 12.80,
        "total_savings_percent": 4.9,
        "dfm_issues": [
            {"feature_id": "F004", "severity": "warn", "issue_type": "TIGHT_TOLERANCE",
             "description": "F004 has tolerance ±0.005\" — requires precision drilling or reaming for consistent hole diameter.",
             "recommendation": "Add reaming pass after drilling. Consider relaxing to ±0.010\" if these are clearance holes."},
            {"feature_id": "", "severity": "info", "issue_type": "INCOMPLETE_TOLERANCING",
             "description": "3 features (F001, F002, F003) rely on general angular tolerance ±0.5°. Verify title block tolerance is acceptable.",
             "recommendation": "Confirm bend angle tolerance is functionally acceptable. If tighter, add explicit callouts."},
        ],
        "standards_flags": [
            {
                "standard": "ASTM A1008 / A1011 (sheet)",
                "severity": "info",
                "category": "material",
                "description": "Material identified as ASTM A1008 / A1011 (sheet). Verify gauge and grade.",
                "recommendation": "Specify 'ASTM A1011 CS Type B' or equivalent on the drawing title block for procurement traceability. Require Mill Test Report (MTR) with each shipment.",
            },
            {
                "standard": "ASME Y14.5-2009",
                "severity": "info",
                "category": "gdt",
                "description": "Tolerancing standard declared: ASME Y14.5-2009. This is a current, recognized standard.",
                "recommendation": "Ensure all GD&T callouts are interpreted per ASME Y14.5-2009, particularly datum reference frames and profile modifiers.",
            },
            {
                "standard": "ASME B46.1",
                "severity": "info",
                "category": "surface_finish",
                "description": "Ra 125 µin (default finish) is within standard machining range per ASME B46.1.",
                "recommendation": "Ra ≥ 32 µin: achievable by standard CNC milling/turning. Confirm measurement direction is specified if functional.",
            },
        ],
        "extraction_summary": {
            "part_number": "Z005002A017",
            "revision_level": "0",
            "material_spec": "9 GAUGE STEEL SHEET METAL (0.1495\")",
            "tolerancing_standard": "ASME Y14.5-2009",
            "surface_finish_default": "125 Ra",
            "drawing_date": "2024-03-15",
            "features": [
                {
                    "id": "F001",
                    "type": "external_profile",
                    "quantity": 1,
                    "dimensions": {"length": "14.250\"", "width": "8.750\""},
                    "depth": "0.1495\"",
                    "tolerance": "±0.010\"",
                    "gdt_refs": [],
                    "process_implication": "Laser cut or punch press blank — profile tolerance drives cut quality requirement",
                    "zone_region": {"x_pct": 0.50, "y_pct": 0.45}
                },
                {
                    "id": "F002",
                    "type": "bend",
                    "quantity": 2,
                    "dimensions": {"bend_radius": "0.090\"", "flange_height": "1.500\""},
                    "depth": "",
                    "tolerance": "±0.5°",
                    "gdt_refs": ["GDT-1"],
                    "process_implication": "Press brake — 90° bends along long axis, bend radius equals material thickness",
                    "zone_region": {"x_pct": 0.22, "y_pct": 0.38}
                },
                {
                    "id": "F003",
                    "type": "bend",
                    "quantity": 1,
                    "dimensions": {"bend_radius": "0.090\"", "flange_height": "0.750\""},
                    "depth": "",
                    "tolerance": "±0.5°",
                    "gdt_refs": [],
                    "process_implication": "Press brake — short return flange, may require secondary hit to hold flatness",
                    "zone_region": {"x_pct": 0.78, "y_pct": 0.38}
                },
                {
                    "id": "F004",
                    "type": "hole",
                    "quantity": 4,
                    "dimensions": {"diameter": "Ø0.281\""},
                    "depth": "THRU",
                    "tolerance": "±0.005\"",
                    "gdt_refs": ["GDT-2"],
                    "process_implication": "Punch or drill — mounting hole pattern, position tolerance critical for assembly fit",
                    "zone_region": {"x_pct": 0.30, "y_pct": 0.62}
                },
                {
                    "id": "F005",
                    "type": "hole",
                    "quantity": 2,
                    "dimensions": {"diameter": "Ø0.500\""},
                    "depth": "THRU",
                    "tolerance": "±0.005\"",
                    "gdt_refs": [],
                    "process_implication": "Punch or drill — clearance holes for fastener pass-through",
                    "zone_region": {"x_pct": 0.68, "y_pct": 0.62}
                },
                {
                    "id": "F006",
                    "type": "slot",
                    "quantity": 1,
                    "dimensions": {"length": "2.000\"", "width": "0.375\""},
                    "depth": "THRU",
                    "tolerance": "±0.010\"",
                    "gdt_refs": [],
                    "process_implication": "Laser cut or punch — adjustment slot, burr-free edges required per note 3",
                    "zone_region": {"x_pct": 0.50, "y_pct": 0.75}
                },
            ],
            "gdt_callouts": [
                {
                    "datum": "A",
                    "tolerance_type": "flatness",
                    "tolerance_value": "0.010\"",
                    "modifier": "",
                    "applies_to_feature": "F001",
                    "machine_precision_tier": "standard"
                },
                {
                    "datum": "B",
                    "tolerance_type": "true_position",
                    "tolerance_value": "Ø0.014\" MMC",
                    "modifier": "MMC",
                    "applies_to_feature": "F004",
                    "machine_precision_tier": "standard"
                },
            ],
            "surface_finishes": [
                {"location": "All machined surfaces", "ra_value": 125.0, "process_implication": "Standard mill finish acceptable"}
            ],
            "notes": {
                "sequence_directives": ["DEBURR ALL EDGES 0.010\" MAX", "BREAK ALL SHARP EDGES"],
                "heat_treatment": [],
                "surface_treatment": ["ZINC PHOSPHATE + PAINT PER SPEC SP-112"],
                "masking": ["MASK MOUNTING HOLES F004 DURING PAINT"],
                "deburring": ["ALL EDGES 0.010\" MAX BURR HEIGHT"],
                "nde_requirements": [],
                "certifications": ["MATERIAL CERT REQUIRED"],
                "weld_standards": [],
                "match_drill": [],
                "tolerance_overrides": ["ANGULAR TOL ±0.5° UNLESS NOTED"],
                "undefined_tbd": [],
            },
            "weld_symbols": [],
            "threads": [],
            "compliance_triggers": {
                "pressure_vessel": False, "nuclear": False, "structural_weld": False,
                "oil_gas": False, "aerospace": False, "defense": False
            },
            "uncertainty_flags": [
                {"type": "MISSING_DIMENSION", "description": "Slot F006 length callout partially obscured — verify 2.000\" on original drawing", "zone": "Zone C"},
            ],
        },
        "baseline_router": {
            "part_number": "Z005002A017",
            "revision_level": "0",
            "material_spec": "9 GAUGE CRS SHEET — 0.1495\" THICK",
            "batch_size": 50,
            "total_cost": 13105.00,
            "material_cost": 802.50,
            "per_piece_cost": 262.10,
            "compliance_badges": [],
            "operations": [
                {
                    "op_number": "010", "work_center": "CNC_MILL_3AXIS",
                    "description": "Laser cut blank per DXF profile — external profile F001, 14.250\" × 8.750\", ±0.010\" edge tolerance. Nest with adjacent parts for material yield.",
                    "setup_time_min": 20, "cycle_time_min": 4,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["CO2 Laser / Fiber Laser", "DXF nest file Z005002A017-R0"],
                    "fixtures": "Sheet support slats",
                    "quality_requirements": "Check edge squareness, profile within ±0.010\"",
                    "drawing_ref": "F001",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 88,
                    "confidence_rationale": "WHY: Sheet metal profile — laser cut is standard process\nWARN: Nesting efficiency not assessed — may affect material cost\nGOOD: Feature tolerance ±0.010\" well within laser capability",
                    "op_cost": 22.40,
                    "plpo_op_number": "0010", "plpo_work_center": "LASER01",
                    "plpo_setup_time": 20, "plpo_machine_time": 4, "plpo_labor_time": 4,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Laser cut blank", "plpo_description_long": "Laser cut profile per DXF F001",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "020", "work_center": "CNC_MILL_3AXIS",
                    "description": "Punch hole pattern — 4× Ø0.281\" mounting holes F004, 2× Ø0.500\" clearance holes F005, 1× 2.000×0.375\" slot F006. Burr height ≤0.010\".",
                    "setup_time_min": 15, "cycle_time_min": 6,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["Turret punch tooling — Ø0.281 round", "Ø0.500 round", "0.375 oblong"],
                    "fixtures": "Back gauge stops",
                    "quality_requirements": "Check hole diameter ±0.005\", verify position per GDT-2",
                    "drawing_ref": "F004, F005, F006",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 82,
                    "confidence_rationale": "WHY: Punch press preferred for hole pattern on sheet metal\nWARN: Slot F006 dimension partially obscured on drawing — verify before tooling\nGOOD: All holes within standard punch tooling range",
                    "op_cost": 18.90,
                    "plpo_op_number": "0020", "plpo_work_center": "PUNCH01",
                    "plpo_setup_time": 15, "plpo_machine_time": 6, "plpo_labor_time": 6,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Punch holes + slot", "plpo_description_long": "Punch F004/F005/F006 per drawing",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "030", "work_center": "CNC_MILL_3AXIS",
                    "description": "Press brake — form 2× 90° bends F002 along long axis, 1.500\" flange height. Then form 1× 90° return bend F003, 0.750\" flange height. Springback compensation required.",
                    "setup_time_min": 25, "cycle_time_min": 8,
                    "queue_time_min": 120, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["88° acute punch", "V-die 0.625\" opening", "Back gauge"],
                    "fixtures": "Press brake back gauge stops",
                    "quality_requirements": "Verify bend angle ±0.5°, flange height ±0.015\"",
                    "drawing_ref": "F002, F003",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 75,
                    "confidence_rationale": "WHY: 9ga CRS requires springback compensation — sequence matters\nWARN: Bend sequence not specified on drawing — may conflict with hole positions\nWARN: Short return flange F003 may require special tooling clearance",
                    "op_cost": 31.20,
                    "plpo_op_number": "0030", "plpo_work_center": "BRAKE01",
                    "plpo_setup_time": 25, "plpo_machine_time": 8, "plpo_labor_time": 8,
                    "plpo_queue_time": 120, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Press brake bends", "plpo_description_long": "Form F002/F003 per drawing",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "040", "work_center": "DEBURR_MANUAL",
                    "description": "Deburr — remove all burrs per Note 1. Max burr height 0.010\". Break all sharp edges. Pay attention to slot F006 interior and bend relief cuts.",
                    "setup_time_min": 5, "cycle_time_min": 10,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["Hand files", "Scotch-Brite pad", "Deburring tool"],
                    "fixtures": "",
                    "quality_requirements": "Burr height ≤0.010\" per note. No sharp edges.",
                    "drawing_ref": "",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 95,
                    "confidence_rationale": "WHY: Standard deburr required per drawing note\nGOOD: Clear note specification, standard process",
                    "op_cost": 13.15,
                    "plpo_op_number": "0040", "plpo_work_center": "DEBURR",
                    "plpo_setup_time": 5, "plpo_machine_time": 10, "plpo_labor_time": 10,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Deburr all edges", "plpo_description_long": "Deburr per Note 1, 0.010\" max",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "050", "work_center": "INSPECT_CMM",
                    "description": "Inspection — verify all critical dimensions: profile F001, hole position GDT-2, bend angles F002/F003, flatness datum A. Document on inspection report.",
                    "setup_time_min": 20, "cycle_time_min": 25,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["CMM", "Height gauge", "Angle gauge"],
                    "fixtures": "Surface plate",
                    "quality_requirements": "All dims within print. Record actual on FAI form.",
                    "drawing_ref": "F001, F002, F003, F004, GDT-1, GDT-2",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 55,
                    "confidence_rationale": "WHY: Multiple GDT callouts require CMM verification\nWARN: Slot F006 dimension flagged as unclear — may cause re-inspection after clarification\nWARN: CMM fixturing for formed sheet metal adds setup complexity",
                    "op_cost": 94.54,
                    "plpo_op_number": "0050", "plpo_work_center": "CMM01",
                    "plpo_setup_time": 20, "plpo_machine_time": 25, "plpo_labor_time": 25,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "CMM inspection", "plpo_description_long": "Inspect all critical dims",
                    "plpo_control_key": "QM01"
                },
                {
                    "op_number": "060", "work_center": "OUTSIDE_PROCESSING",
                    "description": "Outside processing — zinc phosphate treatment + paint per Spec SP-112. Mask mounting holes F004 during paint per Note 4. Vendor: approved coating supplier.",
                    "setup_time_min": 0, "cycle_time_min": 0,
                    "queue_time_min": 2880, "wait_time_min": 480, "move_time_min": 60,
                    "tooling": [],
                    "fixtures": "",
                    "quality_requirements": "Coating thickness per SP-112. Verify masking before ship to vendor.",
                    "drawing_ref": "",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": True, "vendor_type": "COATING",
                    "pre_coat_compensation": "Mounting holes F004 masked — verify mask integrity before dispatch",
                    "confidence_score": 91,
                    "confidence_rationale": "WHY: Surface treatment note clearly specifies zinc phosphate + paint SP-112\nGOOD: Standard coating process, approved vendor list applies",
                    "op_cost": 18.00,
                    "plpo_op_number": "0060", "plpo_work_center": "OUTSRC",
                    "plpo_setup_time": 0, "plpo_machine_time": 0, "plpo_labor_time": 0,
                    "plpo_queue_time": 2880, "plpo_move_time": 60, "plpo_wait_time": 480,
                    "plpo_description_short": "Zinc phos + paint", "plpo_description_long": "Outside coating per SP-112",
                    "plpo_control_key": "PP03"
                },
                {
                    "op_number": "070", "work_center": "MARK",
                    "description": "Mark — electrochemical etch part number Z005002A017 Rev 0 and date code in location per drawing. Character height 0.125\" minimum.",
                    "setup_time_min": 5, "cycle_time_min": 3,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["Electrochemical marking unit", "Stencil Z005002A017-R0"],
                    "fixtures": "",
                    "quality_requirements": "Legible after coating. Character height ≥0.125\".",
                    "drawing_ref": "",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 93,
                    "confidence_rationale": "WHY: Standard marking requirement\nGOOD: Clear location and content specified",
                    "op_cost": 4.09,
                    "plpo_op_number": "0070", "plpo_work_center": "MARK01",
                    "plpo_setup_time": 5, "plpo_machine_time": 3, "plpo_labor_time": 3,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Mark part number", "plpo_description_long": "Etch Z005002A017 R0 per dwg",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "080", "work_center": "PACK",
                    "description": "Package — wrap individual parts in VCI poly bag, 10 per carton, label with part number, revision, quantity, and date code. Stack cartons on pallet per shipping spec.",
                    "setup_time_min": 5, "cycle_time_min": 5,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["VCI poly bags", "Cartons", "Pallet wrap"],
                    "fixtures": "",
                    "quality_requirements": "Verify label accuracy before sealing.",
                    "drawing_ref": "",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "",
                    "pre_coat_compensation": "",
                    "confidence_score": 96,
                    "confidence_rationale": "WHY: Standard packaging for sheet metal\nGOOD: VCI bags appropriate for painted steel",
                    "op_cost": 5.15,
                    "plpo_op_number": "0080", "plpo_work_center": "PACK01",
                    "plpo_setup_time": 5, "plpo_machine_time": 5, "plpo_labor_time": 5,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Package", "plpo_description_long": "VCI bag + carton per spec",
                    "plpo_control_key": "PP01"
                },
            ],
        },
        "optimized_router": {
            "part_number": "Z005002A017",
            "revision_level": "0",
            "material_spec": "9 GAUGE CRS SHEET — 0.1495\" THICK",
            "batch_size": 50,
            "total_cost": 12465.00,
            "material_cost": 802.50,
            "per_piece_cost": 249.30,
            "compliance_badges": [],
            "operations": [
                {
                    "op_number": "010", "work_center": "CNC_MILL_3AXIS",
                    "description": "[COMBINED OPS 010+020] Laser cut blank + punch hole pattern in single CNC nest program — external profile F001 (14.250\"×8.750\"), 4× Ø0.281\" F004, 2× Ø0.500\" F005, slot F006. Eliminates second setup.",
                    "setup_time_min": 20, "cycle_time_min": 8,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["CO2 Laser / Fiber Laser", "Turret punch tooling", "DXF nest file Z005002A017-R0"],
                    "fixtures": "Sheet support slats + back gauge stops",
                    "quality_requirements": "Check edge squareness ±0.010\", hole diameter ±0.005\", verify position per GDT-2",
                    "drawing_ref": "F001, F004, F005, F006",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 88, "op_cost": 32.80,
                    "confidence_rationale": "WHY:Laser cut + punch combined into single nest program — eliminates Op 020 setup\nGOOD:Saves $8.50/pc setup amortization\nGOOD:All features within single machine capability",
                    "plpo_op_number": "0010", "plpo_work_center": "LASER01",
                    "plpo_setup_time": 20, "plpo_machine_time": 8, "plpo_labor_time": 8,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Laser cut + punch (combined)", "plpo_description_long": "Combined laser/punch F001/F004/F005/F006",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "030", "work_center": "CNC_MILL_3AXIS",
                    "description": "Press brake — form 2× 90° bends F002 along long axis, 1.500\" flange height. Then form 1× 90° return bend F003, 0.750\" flange height. Setup cost shared across batch.",
                    "setup_time_min": 25, "cycle_time_min": 8,
                    "queue_time_min": 120, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["88° acute punch", "V-die 0.625\" opening", "Back gauge"],
                    "fixtures": "Press brake back gauge stops",
                    "quality_requirements": "Verify bend angle ±0.5°, flange height ±0.015\"",
                    "drawing_ref": "F002, F003",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 82, "op_cost": 26.90,
                    "confidence_rationale": "WHY:Setup amortized across batch of 50 — reduced per-piece setup cost by $4.30\nGOOD:Batch brake setup standard practice for sheet metal runs",
                    "plpo_op_number": "0030", "plpo_work_center": "BRAKE01",
                    "plpo_setup_time": 25, "plpo_machine_time": 8, "plpo_labor_time": 8,
                    "plpo_queue_time": 120, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Press brake bends (optimized)", "plpo_description_long": "Form F002/F003 per drawing",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "040", "work_center": "DEBURR_MANUAL",
                    "description": "Deburr — remove all burrs per Note 1. Max burr height 0.010\". Break all sharp edges.",
                    "setup_time_min": 5, "cycle_time_min": 10,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["Hand files", "Scotch-Brite pad", "Deburring tool"],
                    "fixtures": "", "quality_requirements": "Burr height ≤0.010\" per note.",
                    "drawing_ref": "", "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 95, "op_cost": 13.15,
                    "confidence_rationale": "WHY:Standard deburr required per drawing note\nGOOD:Unchanged from baseline",
                    "plpo_op_number": "0040", "plpo_work_center": "DEBURR",
                    "plpo_setup_time": 5, "plpo_machine_time": 10, "plpo_labor_time": 10,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Deburr all edges", "plpo_description_long": "Deburr per Note 1",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "050", "work_center": "INSPECT_CMM",
                    "description": "Inspection — verify all critical dimensions: profile F001, hole position GDT-2, bend angles F002/F003, flatness datum A.",
                    "setup_time_min": 20, "cycle_time_min": 25,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["CMM", "Height gauge", "Angle gauge"],
                    "fixtures": "Surface plate",
                    "quality_requirements": "All dims within print. Record actual on FAI form.",
                    "drawing_ref": "F001, F002, F003, F004, GDT-1, GDT-2",
                    "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 55, "op_cost": 94.54,
                    "confidence_rationale": "WHY:Multiple GDT callouts require CMM verification\nWARN:Slot F006 dimension flagged as unclear",
                    "plpo_op_number": "0050", "plpo_work_center": "CMM01",
                    "plpo_setup_time": 20, "plpo_machine_time": 25, "plpo_labor_time": 25,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "CMM inspection", "plpo_description_long": "Inspect all critical dims",
                    "plpo_control_key": "QM01"
                },
                {
                    "op_number": "060", "work_center": "OUTSIDE_PROCESSING",
                    "description": "Outside processing — zinc phosphate treatment + paint per Spec SP-112. Mask mounting holes F004.",
                    "setup_time_min": 0, "cycle_time_min": 0,
                    "queue_time_min": 2880, "wait_time_min": 480, "move_time_min": 60,
                    "tooling": [], "fixtures": "",
                    "quality_requirements": "Coating thickness per SP-112.",
                    "drawing_ref": "", "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": True, "vendor_type": "COATING", "pre_coat_compensation": "Mounting holes F004 masked",
                    "confidence_score": 91, "op_cost": 18.00,
                    "confidence_rationale": "WHY:Surface treatment note specifies zinc phosphate + paint SP-112\nGOOD:Unchanged from baseline",
                    "plpo_op_number": "0060", "plpo_work_center": "OUTSRC",
                    "plpo_setup_time": 0, "plpo_machine_time": 0, "plpo_labor_time": 0,
                    "plpo_queue_time": 2880, "plpo_move_time": 60, "plpo_wait_time": 480,
                    "plpo_description_short": "Zinc phos + paint", "plpo_description_long": "Outside coating per SP-112",
                    "plpo_control_key": "PP03"
                },
                {
                    "op_number": "070", "work_center": "MARK",
                    "description": "Mark — electrochemical etch part number Z005002A017 Rev 0 and date code.",
                    "setup_time_min": 5, "cycle_time_min": 3,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["Electrochemical marking unit", "Stencil Z005002A017-R0"],
                    "fixtures": "", "quality_requirements": "Legible after coating.",
                    "drawing_ref": "", "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 93, "op_cost": 4.09,
                    "confidence_rationale": "WHY:Standard marking requirement\nGOOD:Unchanged from baseline",
                    "plpo_op_number": "0070", "plpo_work_center": "MARK01",
                    "plpo_setup_time": 5, "plpo_machine_time": 3, "plpo_labor_time": 3,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Mark part number", "plpo_description_long": "Etch Z005002A017 R0",
                    "plpo_control_key": "PP01"
                },
                {
                    "op_number": "080", "work_center": "PACK",
                    "description": "Package — wrap individual parts in VCI poly bag, 10 per carton.",
                    "setup_time_min": 5, "cycle_time_min": 5,
                    "queue_time_min": 60, "wait_time_min": 0, "move_time_min": 15,
                    "tooling": ["VCI poly bags", "Cartons", "Pallet wrap"],
                    "fixtures": "", "quality_requirements": "Verify label accuracy before sealing.",
                    "drawing_ref": "", "compliance_flag": "NONE", "compliance_note": "",
                    "outside_processing": False, "vendor_type": "", "pre_coat_compensation": "",
                    "confidence_score": 96, "op_cost": 5.15,
                    "confidence_rationale": "WHY:Standard packaging\nGOOD:Unchanged from baseline",
                    "plpo_op_number": "0080", "plpo_work_center": "PACK01",
                    "plpo_setup_time": 5, "plpo_machine_time": 5, "plpo_labor_time": 5,
                    "plpo_queue_time": 60, "plpo_move_time": 15, "plpo_wait_time": 0,
                    "plpo_description_short": "Package", "plpo_description_long": "VCI bag + carton per spec",
                    "plpo_control_key": "PP01"
                },
            ],
        },
        "changes": [
            {"type": "OPERATION_COMBINED", "description": "Laser cut + punch combined into single CNC nest program", "dollar_savings": 8.50, "ops_affected": ["010", "020"]},
            {"type": "SETUP_REDUCTION", "description": "Press brake setup shared across batch — reduced amortized setup cost", "dollar_savings": 4.30, "ops_affected": ["030"]},
        ],
        "process_selection": {
            "part_type": "Sheet Metal Fabrication",
            "primary_process": "Laser Cut + Press Brake",
            "secondary_processes": ["Punch", "Zinc Phosphate Coat", "Paint"],
            "process_rationale": "9 gauge CRS sheet metal with bends and hole pattern — laser cut blank then press brake form is the standard and most cost-effective route.",
            "alternative_processes": [
                {"process": "Waterjet blank + press brake", "estimated_cost": 280.0, "note": "Higher material cost per piece, but better for thicker stock"},
                {"process": "Stamping die", "estimated_cost": 190.0, "note": "Economical at 500+ qty, high tooling investment"},
            ],
            "estimated_cost_primary": 262.10,
            "estimated_lead_time_days": 7,
            "cost_drivers": ["Press brake setup amortization", "CMM inspection time", "Outside coating lead time"],
            "optimization_opportunities": ["Nest laser cut parts to improve yield", "Batch press brake setups across similar parts"],
            "tolerance_relaxations": [
                {
                    "feature_id": "F004",
                    "feature_description": "Mounting holes Ø0.281\"",
                    "current_tolerance": "±0.005\"",
                    "suggested_tolerance": "±0.010\"",
                    "savings_per_piece": 3.20,
                    "rationale": "If clearance holes (not locating), ±0.010\" is standard punch tolerance and eliminates CMM check on this feature"
                }
            ],
            "material_optimizations": [],
        },
    }


# ── GET /api/annotated-drawing/{session_id} ───────────────────────────────────

@app.get("/api/annotated-drawing/{session_id}")
async def annotated_drawing(session_id: str):
    """Return the drawing PNG with manufacturing callouts drawn on it."""
    from PIL import Image, ImageDraw, ImageFont
    import io as _io

    img_bytes = _drawing_store.get(session_id)
    analysis = _analysis_store.get(session_id)
    if not img_bytes:
        raise HTTPException(status_code=404, detail="Drawing session not found")

    img = Image.open(_io.BytesIO(img_bytes)).convert("RGBA")
    W, H = img.size

    # Overlay layer (semi-transparent)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Try to load a font; fall back to default
    try:
        font_bold = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", max(12, W // 80))
        font_small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", max(10, W // 100))
    except Exception:
        font_bold = ImageFont.load_default()
        font_small = font_bold

    def confidence_color(score):
        if score >= 90: return (34, 197, 94, 220)    # green
        if score >= 60: return (234, 179, 8, 220)     # yellow
        return (239, 68, 68, 220)                      # red

    def text_color(score):
        return (255, 255, 255, 255)

    features = (analysis or {}).get("features", [])
    operations = (analysis or {}).get("operations", [])

    # Build feature_id → linked op lookup
    def find_op(fid):
        fid_up = fid.upper()
        for op in operations:
            refs = str(op.get("drawing_ref", "")).upper()
            if fid_up in refs:
                return op
        return None

    pin_r = max(16, W // 60)  # pin circle radius

    for feature in features:
        fid = feature.get("id", "?")
        zone = feature.get("zone_region") or {}
        x = int(zone.get("x_pct", 0.5) * W)
        y = int(zone.get("y_pct", 0.5) * H)
        op = find_op(fid)
        score = op["confidence_score"] if op else 70
        bg = confidence_color(score)
        fg = text_color(score)

        # Filled circle badge
        draw.ellipse(
            [x - pin_r, y - pin_r, x + pin_r, y + pin_r],
            fill=bg,
            outline=(255, 255, 255, 200),
            width=2,
        )

        # Feature ID text centered in circle
        draw.text((x, y), fid.replace("F", ""), font=font_bold, fill=fg, anchor="mm")

        # Callout box to the right (or left if near right edge)
        box_w, box_h = W // 5, H // 14
        bx = x + pin_r + 8
        if bx + box_w > W - 10:
            bx = x - pin_r - 8 - box_w
        by = y - box_h // 2

        # Leader line
        draw.line([(x + pin_r, y), (bx, y)], fill=bg, width=2)

        # Box background
        draw.rounded_rectangle(
            [bx, by, bx + box_w, by + box_h],
            radius=6,
            fill=(15, 23, 42, 210),
            outline=bg[:3] + (180,),
            width=2,
        )

        # Text inside box
        ftype = feature.get("type", "").replace("_", " ").title()
        tol = feature.get("tolerance", "")
        op_label = f"OP {op['op_number']}" if op else "—"
        line1 = f"{fid}  {ftype}"
        line2 = f"{op_label}  {tol}  {score}%"

        margin = 6
        draw.text((bx + margin, by + margin), line1, font=font_bold, fill=(255, 255, 255, 255))
        draw.text((bx + margin, by + margin + font_bold.size + 2), line2, font=font_small, fill=(148, 163, 184, 230))

    # Merge overlay onto image
    img = Image.alpha_composite(img, overlay).convert("RGB")

    # Title block strip at bottom
    strip_h = max(40, H // 20)
    strip = Image.new("RGB", (W, strip_h), (15, 23, 42))
    sdraw = ImageDraw.Draw(strip)
    try:
        title_font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", max(13, strip_h // 3))
        sub_font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", max(10, strip_h // 4))
    except Exception:
        title_font = ImageFont.load_default()
        sub_font = title_font

    sdraw.text((12, 6), "AI MANUFACTURING ROUTER — ANNOTATED DRAWING", font=title_font, fill=(255, 255, 255))
    sdraw.text((12, strip_h // 2 + 2), "Color: ● Green ≥90%  ● Yellow 60-89%  ● Red <60%  |  Powered by Gemini", font=sub_font, fill=(148, 163, 184))

    final = Image.new("RGB", (W, H + strip_h))
    final.paste(img, (0, 0))
    final.paste(strip, (0, H))

    out = _io.BytesIO()
    final.save(out, format="PNG", optimize=True)
    out.seek(0)

    return Response(
        content=out.read(),
        media_type="image/png",
        headers={"Content-Disposition": f"attachment; filename=annotated_{session_id[:8]}.png"},
    )


# ── GET /api/redline-drawing/{session_id} ─────────────────────────────────────

@app.get("/api/redline-drawing/{session_id}")
async def redline_drawing(session_id: str):
    """Return the drawing PNG with redline markup showing proposed tolerance changes."""
    from PIL import Image, ImageDraw, ImageFont
    import io as _io

    img_bytes = _drawing_store.get(session_id)
    analysis = _analysis_store.get(session_id)
    if not img_bytes:
        raise HTTPException(status_code=404, detail="Drawing session not found")

    relaxations = (analysis or {}).get("tolerance_relaxations", [])
    features = (analysis or {}).get("features", [])
    feature_map = {f.get("id", "").upper(): f for f in features}

    img = Image.open(_io.BytesIO(img_bytes)).convert("RGBA")
    W, H = img.size

    fs_bold = max(13, W // 70)
    fs_med = max(11, W // 85)
    fs_small = max(10, W // 100)
    try:
        font_bold = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", fs_bold)
        font_med = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", fs_med)
        font_small = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", fs_small)
    except Exception:
        font_bold = font_med = font_small = ImageFont.load_default()
        fs_bold = fs_med = fs_small = 10
    line_h = fs_med + 6

    # Red header banner
    banner_h = max(44, H // 16)
    try:
        banner_font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", max(14, banner_h // 3))
    except Exception:
        banner_font = ImageFont.load_default()

    new_h = H + banner_h
    canvas = Image.new("RGBA", (W, new_h), (0, 0, 0, 0))
    banner = Image.new("RGBA", (W, banner_h), (153, 27, 27, 255))
    bdraw = ImageDraw.Draw(banner)
    bdraw.text(
        (W // 2, banner_h // 2),
        "  PROPOSED TOLERANCE CHANGES  —  ENGINEERING REVIEW REQUIRED",
        font=banner_font, fill=(255, 255, 255, 255), anchor="mm",
    )
    canvas.paste(banner, (0, 0))
    canvas.paste(img, (0, banner_h))

    draw = ImageDraw.Draw(canvas)

    RED       = (239, 68,  68,  255)
    RED_DIM   = (127, 29,  29,  210)
    GREEN     = (74,  222, 128, 255)
    YELLOW    = (250, 204, 21,  255)
    WHITE     = (255, 255, 255, 255)
    DARK_BG   = (15,  23,  42,  225)

    pin_r = max(14, W // 65)
    box_w = max(200, W // 5)
    box_h = max(90, H // 9)

    if not relaxations:
        draw.text(
            (W // 2, banner_h + H // 2),
            "No tolerance relaxations identified for this drawing.",
            font=font_med, fill=(148, 163, 184, 255), anchor="mm",
        )
    else:
        for rel in relaxations:
            fid = rel.get("feature_id", "").upper()
            feat = feature_map.get(fid)
            zone = feat.get("zone_region", {}) if feat else {}
            x = int(zone.get("x_pct", 0.5) * W)
            y = int(zone.get("y_pct", 0.5) * H) + banner_h

            # Red pin circle
            draw.ellipse(
                [x - pin_r, y - pin_r, x + pin_r, y + pin_r],
                fill=(239, 68, 68, 210),
                outline=(255, 255, 255, 230),
                width=2,
            )
            draw.text((x, y), fid.replace("F", ""), font=font_bold, fill=WHITE, anchor="mm")

            # Callout box position
            bx = x + pin_r + 12
            if bx + box_w > W - 10:
                bx = x - pin_r - 12 - box_w
            by = y - box_h // 2
            by = max(banner_h + 4, min(by, new_h - box_h - 4))

            # Leader line + arrowhead
            draw.line([(x + pin_r, y), (bx, y)], fill=RED, width=2)
            draw.polygon([(bx, y), (bx + 8, y - 5), (bx + 8, y + 5)], fill=RED)

            # Box background + border
            draw.rounded_rectangle(
                [bx, by, bx + box_w, by + box_h],
                radius=6, fill=DARK_BG, outline=(239, 68, 68, 200), width=2,
            )

            # Red title strip inside box
            title_strip_h = fs_small + 10
            draw.rounded_rectangle(
                [bx + 2, by + 2, bx + box_w - 2, by + title_strip_h],
                radius=4, fill=RED_DIM,
            )

            m = 8
            draw.text((bx + m, by + 4), f"{fid} — TOLERANCE CHANGE", font=font_small, fill=(254, 202, 202, 255))

            row1_y = by + title_strip_h + 6

            # "WAS: ..." with red strikethrough
            was_text = f"WAS:  {rel.get('current_tolerance', '')}"
            draw.text((bx + m, row1_y), was_text, font=font_med, fill=(255, 255, 255, 200))
            try:
                bb = draw.textbbox((bx + m, row1_y), was_text, font=font_med)
                strike_y = (bb[1] + bb[3]) // 2
                draw.line([(bb[0], strike_y), (bb[2], strike_y)], fill=RED, width=2)
            except Exception:
                pass

            # "NEW: ..." in green
            draw.text((bx + m, row1_y + line_h), f"NEW:  {rel.get('suggested_tolerance', '')}", font=font_bold, fill=GREEN)

            # Savings in yellow
            savings = rel.get("savings_per_piece", 0)
            draw.text((bx + m, row1_y + line_h * 2), f"SAVES  ${savings:.2f}/pc", font=font_small, fill=YELLOW)

    # Footer strip
    footer_h = max(36, H // 22)
    footer = Image.new("RGBA", (W, footer_h), (15, 23, 42, 255))
    fdraw = ImageDraw.Draw(footer)
    try:
        ffont = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", max(10, footer_h // 3))
    except Exception:
        ffont = ImageFont.load_default()
    fdraw.text(
        (12, footer_h // 2),
        f"AI Manufacturing Router — Redline Markup  |  {len(relaxations)} proposed change(s)  |  Review before ECN submission",
        font=ffont, fill=(148, 163, 184, 255), anchor="lm",
    )

    total_h = new_h + footer_h
    final = Image.new("RGBA", (W, total_h))
    final.paste(canvas, (0, 0))
    final.paste(footer, (0, new_h))
    final = final.convert("RGB")

    out = _io.BytesIO()
    final.save(out, format="PNG", optimize=True)
    out.seek(0)

    return Response(
        content=out.read(),
        media_type="image/png",
        headers={"Content-Disposition": f"attachment; filename=redline_{session_id[:8]}.png"},
    )


# ── GET /api/setup-sheet/{session_id} ────────────────────────────────────────

@app.get("/api/setup-sheet/{session_id}")
async def setup_sheet(session_id: str, company_name: str = "Manufacturing Corp"):
    """Generate a printable setup sheet PDF — one page per operation."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable, PageBreak,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    analysis = _analysis_store.get(session_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Session not found")

    operations = analysis.get("operations", [])
    if not operations:
        raise HTTPException(status_code=404, detail="No operations found for session")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter,
                            topMargin=0.6 * inch, bottomMargin=0.6 * inch,
                            leftMargin=0.75 * inch, rightMargin=0.75 * inch)
    styles = getSampleStyleSheet()

    header_style = ParagraphStyle("Hdr", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#94a3b8"))
    title_style = ParagraphStyle("Title", parent=styles["Normal"], fontSize=14, fontName="Helvetica-Bold", textColor=colors.white)
    label_style = ParagraphStyle("Lbl", parent=styles["Normal"], fontSize=8, fontName="Helvetica-Bold", textColor=colors.HexColor("#64748b"), spaceAfter=2)
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=9, leading=13)
    small_style = ParagraphStyle("Small", parent=styles["Normal"], fontSize=8, leading=11)

    elements = []

    for i, op in enumerate(operations):
        wc = op.get("work_center", "")
        desc = op.get("description", "")
        tooling = op.get("tooling", [])
        fixtures = op.get("fixtures", "")
        quality = op.get("quality_requirements", "")
        drawing_ref = op.get("drawing_ref", "")
        setup_min = op.get("setup_time_min", 0)
        cycle_min = op.get("cycle_time_min", 0)
        conf = op.get("confidence_score", 0)
        op_num = op.get("op_number", f"{(i+1)*10:03d}")

        # Header strip (dark blue table)
        hdr_data = [[
            Paragraph(f"<b>OP {op_num}</b>", ParagraphStyle("x", fontSize=16, fontName="Helvetica-Bold", textColor=colors.white)),
            Paragraph(wc.replace("_", " "), ParagraphStyle("x", fontSize=11, fontName="Helvetica-Bold", textColor=colors.HexColor("#38bdf8"))),
            Paragraph(company_name, ParagraphStyle("x", fontSize=9, textColor=colors.HexColor("#94a3b8"))),
            Paragraph(f"Conf: {conf}%", ParagraphStyle("x", fontSize=9, textColor=colors.HexColor("#94a3b8"))),
        ]]
        hdr_table = Table(hdr_data, colWidths=[1.1*inch, 2.8*inch, 2.3*inch, 0.8*inch])
        hdr_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (0, 0), (0, -1), 12),
        ]))
        elements.append(hdr_table)
        elements.append(Spacer(1, 8))

        # Description
        elements.append(Paragraph("OPERATION DESCRIPTION", label_style))
        elements.append(Paragraph(desc, body_style))
        elements.append(Spacer(1, 8))

        # Tooling + Fixtures (two columns)
        tooling_text = "\n".join(f"• {t}" for t in tooling) if tooling else "— None specified"
        fix_text = fixtures or "— None specified"
        detail_data = [
            [Paragraph("TOOLING", label_style), Paragraph("FIXTURES / WORKHOLDING", label_style)],
            [Paragraph(tooling_text, small_style), Paragraph(fix_text, small_style)],
        ]
        detail_table = Table(detail_data, colWidths=[3.5*inch, 3.5*inch])
        detail_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LINEAFTER", (0, 0), (0, -1), 0.5, colors.HexColor("#334155")),
            ("RIGHTPADDING", (0, 0), (0, -1), 12),
            ("LEFTPADDING", (1, 0), (1, -1), 12),
        ]))
        elements.append(detail_table)
        elements.append(Spacer(1, 8))

        # Quality / inspection requirements
        elements.append(Paragraph("QUALITY REQUIREMENTS", label_style))
        elements.append(Paragraph(quality or "— None specified", small_style))
        elements.append(Spacer(1, 8))

        # Time summary + sign-off in same row
        times_data = [
            ["Setup Time", "Cycle Time", "Drawing Ref", "First Piece OK", "Inspector", "Date"],
            [f"{setup_min} min", f"{cycle_min} min", drawing_ref or "—", "", "", ""],
        ]
        times_table = Table(times_data, colWidths=[0.9*inch, 0.9*inch, 1.1*inch, 1.4*inch, 1.3*inch, 1.4*inch])
        times_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#94a3b8")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#334155")),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (1, 0), (-1, -1), 18),
        ]))
        elements.append(times_table)

        if i < len(operations) - 1:
            elements.append(PageBreak())

    doc.build(elements)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=setup_sheets_{session_id[:8]}.pdf"},
    )


# ── POST /api/export/quote-pdf ────────────────────────────────────────────────

@app.post("/api/export/quote-pdf")
async def export_quote_pdf(req: QuoteRequest):
    """Generate a customer-facing quote PDF with quantity break pricing."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable,
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    router = req.router
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter,
                            topMargin=0.75 * inch, bottomMargin=0.75 * inch,
                            leftMargin=0.75 * inch, rightMargin=0.75 * inch)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle("T", parent=styles["Normal"], fontSize=18, fontName="Helvetica-Bold")
    sub_style = ParagraphStyle("S", parent=styles["Normal"], fontSize=10, textColor=colors.HexColor("#475569"))
    label_style = ParagraphStyle("L", parent=styles["Normal"], fontSize=8, fontName="Helvetica-Bold",
                                  textColor=colors.HexColor("#64748b"))
    body_style = ParagraphStyle("B", parent=styles["Normal"], fontSize=10, leading=14)
    small_style = ParagraphStyle("Sm", parent=styles["Normal"], fontSize=8, leading=11,
                                  textColor=colors.HexColor("#64748b"))

    elements = []

    # Header
    valid_until = datetime.now().strftime("%B %d, %Y") + f" + {req.valid_days} days"
    elements.append(Paragraph(req.company_name, title_style))
    elements.append(Paragraph("MANUFACTURING QUOTATION", ParagraphStyle(
        "x", parent=styles["Normal"], fontSize=12, fontName="Helvetica-Bold",
        textColor=colors.HexColor("#2563eb"))))
    elements.append(Spacer(1, 6))
    elements.append(HRFlowable(width="100%", thickness=1, color=colors.HexColor("#e2e8f0")))
    elements.append(Spacer(1, 10))

    # Quote metadata table
    meta_data = [
        ["Quote Date:", datetime.now().strftime("%B %d, %Y"), "Valid Until:", f"{req.valid_days} days from date"],
        ["Customer:", req.customer_name or "—", "Contact:", req.customer_contact or "—"],
        ["Part Number:", router.part_number, "Revision:", router.revision_level],
        ["Material:", router.material_spec, "Lead Time:", f"{req.lead_time_days} business days"],
    ]
    meta_table = Table(meta_data, colWidths=[1.2*inch, 2.7*inch, 1.2*inch, 2.0*inch])
    meta_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#475569")),
        ("TEXTCOLOR", (2, 0), (2, -1), colors.HexColor("#475569")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 16))

    # Quantity break pricing
    elements.append(Paragraph("QUANTITY BREAK PRICING", label_style))
    elements.append(Spacer(1, 4))

    base_per_piece = router.per_piece_cost or 0
    base_setup_total = sum(op.setup_time_min for op in router.operations)
    base_cycle_total = sum(op.cycle_time_min for op in router.operations)

    qty_header = ["Quantity", "Unit Price", "Extended Price", "Lead Time", "Notes"]
    qty_rows = [qty_header]
    for qty in req.qty_breaks:
        # Amortize setup over qty, keep cycle the same
        setup_per_piece = (base_setup_total / max(qty, 1)) * 0.75  # rough $/min assumption
        unit = round(base_per_piece * (1 - min(0.25, (qty - 1) / (max(req.qty_breaks) * 4))), 2)
        extended = round(unit * qty, 2)
        lead = f"{req.lead_time_days} days" if qty <= 50 else f"{req.lead_time_days + 7} days"
        note = "Prototype" if qty == 1 else ("Production" if qty >= 100 else "")
        qty_rows.append([f"{qty:,}", f"${unit:,.2f}", f"${extended:,.2f}", lead, note])

    qty_table = Table(qty_rows, colWidths=[1.2*inch, 1.3*inch, 1.5*inch, 1.3*inch, 1.8*inch])
    qty_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (1, 0), (2, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "CENTER"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#e2e8f0")),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    elements.append(qty_table)
    elements.append(Spacer(1, 16))

    # Scope of supply
    elements.append(Paragraph("SCOPE OF SUPPLY", label_style))
    elements.append(Spacer(1, 4))
    scope_items = [f"• Op {op.op_number}: {op.work_center.replace('_', ' ')} — {op.description[:80]}{'...' if len(op.description) > 80 else ''}"
                   for op in router.operations]
    for item in scope_items:
        elements.append(Paragraph(item, small_style))
    elements.append(Spacer(1, 16))

    # Terms & notes
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#e2e8f0")))
    elements.append(Spacer(1, 8))
    elements.append(Paragraph("TERMS & CONDITIONS", label_style))
    elements.append(Spacer(1, 4))
    terms = [
        f"• Quote valid for {req.valid_days} days from date of issue.",
        "• Prices are in USD. Payment terms: Net 30.",
        "• First Article Inspection (FAI) report available upon request.",
        "• Material certifications included with shipment.",
        "• Lead times start from receipt of approved purchase order and drawings.",
    ]
    if req.notes:
        terms.append(f"• Notes: {req.notes}")
    for t in terms:
        elements.append(Paragraph(t, small_style))

    doc.build(elements)
    buf.seek(0)

    filename = f"quote_{router.part_number}_{datetime.now().strftime('%Y%m%d')}.pdf"
    return StreamingResponse(
        buf,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ── Knowledge Base endpoints ───────────────────────────────────────────────────

@app.post("/api/kb/save")
async def kb_save(session_id: str, company_name: str = ""):
    """Save a completed router from the analysis store to the knowledge base."""
    analysis = _analysis_store.get(session_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Session not found")

    features = analysis.get("features", [])
    operations = analysis.get("operations", [])

    # Pull part metadata from ops if available
    part_number = operations[0].get("plpo_work_center", "") if operations else ""
    # Get from analysis store metadata
    meta = analysis.get("meta", {})

    entry = kb.save_router(
        session_id=session_id,
        part_number=meta.get("part_number", "UNKNOWN"),
        revision_level=meta.get("revision_level", ""),
        material_spec=meta.get("material_spec", ""),
        batch_size=meta.get("batch_size", 50),
        per_piece_cost=meta.get("per_piece_cost", 0.0),
        total_cost=meta.get("total_cost", 0.0),
        operations=operations,
        features=features,
        company_name=company_name,
    )
    return {"status": "saved", "entry": entry}


@app.get("/api/kb/all")
async def kb_get_all():
    """Return all knowledge base entries."""
    return {"entries": kb.get_all(), "stats": kb.get_stats()}


@app.delete("/api/kb/delete")
async def kb_delete(part_number: str, revision_level: str = ""):
    deleted = kb.delete_entry(part_number, revision_level)
    if not deleted:
        raise HTTPException(status_code=404, detail="Entry not found")
    return {"status": "deleted"}


@app.get("/api/kb/similar/{session_id}")
async def kb_similar(session_id: str):
    """Return similar historical parts for the given session."""
    analysis = _analysis_store.get(session_id)
    if not analysis:
        raise HTTPException(status_code=404, detail="Session not found")
    features = analysis.get("features", [])
    operations = analysis.get("operations", [])
    meta = analysis.get("meta", {})
    similar = sim.find_similar(features, meta.get("material_spec", ""), len(operations))
    return {"similar": similar}


@app.get("/api/kb/stats")
async def kb_stats():
    return kb.get_stats()


# ── Company rules endpoints ────────────────────────────────────────────────────

@app.get("/api/rules")
async def get_company_rules():
    return get_rules()


@app.post("/api/rules")
async def update_company_rules(rules: dict):
    return save_rules(rules)


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "AI Manufacturing Router Generator"}
