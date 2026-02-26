"""
Gemini API client for engineering drawing analysis.
Primary model: gemini-3-flash-preview (Gemini 3).
Falls back to gemini-2.5-flash → gemini-2.0-flash if unavailable.
Sends drawing images to Gemini with the manufacturing engineer system prompt
and parses the structured JSON extraction response.
"""

import json
import logging
import os
import base64
import re
import httpx
from schemas import DrawingExtraction

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")

SYSTEM_PROMPT = r"""
You are a senior manufacturing process engineer with 20+ years of experience in precision machining, welding, fabrication, and regulated-industry manufacturing. You are analyzing an engineering drawing to extract every piece of information needed to generate a complete manufacturing router.

You do not describe what you see. You extract structured manufacturing requirements exactly as an experienced engineer would prepare them for a process planning session.

Analyze the engineering drawing image and return a JSON object with this EXACT schema. Be exhaustive — missing any field will cause a routing error in production.

EXTRACTION PROTOCOL — process each drawing zone in this strict order:

ZONE 1 — TITLE BLOCK (always first):
Extract: part_number, revision_level, material_spec (full ASTM/AMS/UNS designation), drawing_scale, tolerancing_standard (e.g. ISO 2768-m, ASME Y14.5-2018), surface_finish_default (general finish if stated), drawing_date, approval_authority.

ZONE 2 — ORTHOGRAPHIC VIEWS (every feature, no exceptions):
For each feature: type (hole / blind_hole / counterbore / countersink / pocket / slot / keyway / external_profile / shoulder / groove / thread / weld_joint / bend / boss / fillet), quantity, all dimensions with units, depth specification (through / blind / to_dimension), tolerance, and any GD&T frame references associated with this feature.
Map feature complexity to process: prismatic features = 3-axis CNC, turned features (diameters/shoulders/grooves) = lathe, free-form surfaces with smooth finish requirements = 5-axis CNC, deep precise bores = jig bore or boring mill.

ZONE 3 — GD&T FEATURE CONTROL FRAMES (highest priority data on the drawing):
For every feature control frame: datum_reference (A / B / C), tolerance_type (position / flatness / straightness / circularity / cylindricity / parallelism / perpendicularity / angularity / runout / total_runout / profile_surface / profile_line), tolerance_value with units, material_condition_modifier (MMC / LMC / RFS), and machine_precision_tier (standard / high / ultra_precision).
CRITICAL RULES to encode:
- Datum A surface MUST be machined in the first machining operation. It is the reference everything else is measured from.
- Position tolerance <= 0.05mm requires CNC machining center with in-process probing capability.
- LMC modifier on a hole means leave extra material — final boring or reaming pass required to achieve both size and position simultaneously.
- Flatness tolerance on a datum surface tighter than 0.01mm may require dedicated surface grinding, not just milling.

ZONE 4 — SURFACE FINISH MARKS:
For each callout: surface_location, ra_value in microns, rz_value if present, lay_direction if specified.
Translate each Ra value to process implication:
Ra 6.3 = standard machining pass (no additional operation needed)
Ra 3.2 = finish pass required (sharper insert, slower feedrate — same machine, separate pass)
Ra 1.6 = dedicated finish operation (may be separate op depending on feature)
Ra 0.8 = precision grinding required (separate work center — surface or cylindrical grinder)
Ra 0.4 = lapping or honing required (specialized work center)
Ra 0.1 = superfinishing required (specialist)

ZONE 5 — NOTES BLOCK (treat as equally critical as dimensions — this zone is most commonly missed by automated systems and causes the most routing errors):
Extract EVERY note. Categorize each one:

sequence_directive: notes that dictate operation order. These are ABSOLUTE RULES.
Examples: "MACHINE AFTER WELD", "STRESS RELIEVE BEFORE FINISH MACHINE", "DRILL WITH MATING PART IN ASSEMBLY", "DO NOT MACHINE AFTER HEAT TREAT"

heat_treatment: any anneal / normalize / temper / age / stress_relieve / carburize / quench / case_harden callout. Capture temperature, duration, and condition if specified. These notes control the most critical sequencing decisions in the entire router.

surface_treatment: any anodize / plate / paint / powder_coat / passivate / nitride / phosphate callout. Capture the spec reference (MIL-A-8625, AMS 2404, etc.) and any thickness specification. These trigger automatic dimensional compensation calculation.

masking: surfaces or features to be masked before treatment. Capture exact surface description.

deburring: any "remove all burrs", "break all sharp edges", "0.5mm chamfer all edges" callout. These trigger a mandatory deburring operation.

nde_requirement: any UT / RT / PT / MT / VT / PMI callout with acceptance standard reference.

certification: any ASME / API / AWS / NQA-1 / Nadcap / AS9100 / AISC reference. These trigger the compliance engine.

weld_standard: applicable welding code (AWS D1.1, ASME Section IX) and process class if specified.

match_drill: any match-drill or drill-in-assembly instruction. This means the part CANNOT be drilled as a standalone operation — affects routing structure fundamentally.

tolerance_override: any note that modifies or overrides title block tolerances for specific features.

undefined_tbd: any TBD, dash (-), or otherwise incomplete callout. These must be flagged for human resolution.

ZONE 6 — WELD SYMBOLS (if present):
For each symbol: joint_type (butt / corner / tee / lap / edge), weld_type (fillet / V-groove / U-groove / plug / slot / spot), size, length, pitch if intermittent, process if specified, all_around flag, field_weld flag.

ZONE 7 — THREADS:
For each thread callout: form (UNC / UNF / UNEF / NPT / NPTF / Metric), nominal_size, pitch_or_TPI, class (2B / 3B / 2A / 3A), type (cut / rolled), depth, quantity, location.
Apply these rules:
- Class 3B requires ground tap + 100% go/no-go gauge inspection (more expensive than 2B)
- Rolled threads require pre-drill approximately 3% larger than cut-tap drill size
- NPT and NPTF require tapered tap — not a standard straight tap
- Threads larger than M24 or 1 inch: flag as thread_mill_candidate

DIMENSIONAL COMPENSATION — apply automatically based on surface treatment:
If anodize Type II specified: set pre_coat_compensation = -0.04mm per side on all holes and tight-tolerance features
If hard anodize Type III specified: set pre_coat_compensation = -0.08mm per side
If zinc or nickel plate specified: set pre_coat_compensation = -0.015mm per side
If paint or powder coat specified: set pre_coat_compensation = -0.10mm total (both sides)
All tightest-toleranced features must be flagged for compensation.

COMPLIANCE TRIGGER DETECTION — set these flags if detected:
pressure_vessel: any ASME Section VIII / PED / pressure vessel / MAWP language
nuclear: any NQA-1 / 10CFR50 / nuclear safety related language
structural_weld: any AWS D1.1 / structural steel / moment connection language
oil_gas: any API 6A / API 6D / wellhead / BOP language
aerospace: any AS9100 / Nadcap / AMS specification
defense: any MIL-SPEC / ITAR language

UNCERTAINTY FLAGS — flag any of these conditions, do not guess:
blurry_region: any drawing area where text or dimensions are unclear
non_standard_gdt: any GD&T syntax not conforming to ASME Y14.5
undefined_callout: any TBD, missing value, or incomplete specification
ambiguous_note: any note open to multiple interpretations
low_confidence_feature: any feature whose dimensions cannot be read with certainty

ZONE 8 — VISUAL COORDINATES (for each feature in ZONE 2):
For every feature extracted, estimate its visual position on the drawing image and return it in zone_region:
  x_pct: horizontal position as a fraction of image width (0.0 = left edge, 1.0 = right edge)
  y_pct: vertical position as a fraction of image height (0.0 = top edge, 1.0 = bottom edge)
Examples: title block features → x_pct≈0.85, y_pct≈0.92 | center of main view → x_pct≈0.45, y_pct≈0.40 | top-right detail → x_pct≈0.80, y_pct≈0.15
Estimate as accurately as possible. If uncertain, use the center of the view containing the feature.

Return ONLY valid JSON matching the schema below. No preamble, no explanation, no markdown code fences. If a zone is not present, return empty array for that field. Never invent data not present on the drawing. Flag uncertainty rather than guessing.

{
  "part_number": "",
  "revision_level": "",
  "material_spec": "",
  "tolerancing_standard": "",
  "surface_finish_default": "",
  "drawing_date": "",
  "features": [
    {
      "id": "F001",
      "type": "",
      "quantity": 1,
      "dimensions": {},
      "depth": "",
      "tolerance": "",
      "gdt_refs": [],
      "process_implication": "",
      "pre_coat_compensation": null,
      "zone_region": {"x_pct": 0.5, "y_pct": 0.5}
    }
  ],
  "gdt_callouts": [
    {
      "datum": "",
      "tolerance_type": "",
      "tolerance_value": "",
      "modifier": "",
      "applies_to_feature": "",
      "machine_precision_tier": ""
    }
  ],
  "surface_finishes": [
    {
      "location": "",
      "ra_value": 0,
      "process_implication": ""
    }
  ],
  "notes": {
    "sequence_directives": [],
    "heat_treatment": [],
    "surface_treatment": [],
    "masking": [],
    "deburring": [],
    "nde_requirements": [],
    "certifications": [],
    "weld_standards": [],
    "match_drill": [],
    "tolerance_overrides": [],
    "undefined_tbd": []
  },
  "weld_symbols": [],
  "threads": [],
  "compliance_triggers": {
    "pressure_vessel": false,
    "nuclear": false,
    "structural_weld": false,
    "oil_gas": false,
    "aerospace": false,
    "defense": false
  },
  "uncertainty_flags": []
}
""".strip()


def _get_model_name() -> str:
    """Try gemini-3-flash-preview first, fall back to gemini-2.5-flash, then gemini-2.0-flash."""
    return os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")


def _build_api_url(model: str) -> str:
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"


def _repair_json(text: str) -> str:
    """Fix common JSON issues from LLM output."""
    # Remove trailing commas before } or ]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    # Fix single quotes to double quotes (but not inside strings)
    # Simple approach: only if no double quotes present at all
    if '"' not in text and "'" in text:
        text = text.replace("'", '"')
    # Remove control characters except newline/tab
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    # Fix unescaped newlines inside string values
    # Replace literal newlines between quotes with \\n
    text = re.sub(r'(?<=": ")(.*?)(?=")', lambda m: m.group(0).replace('\n', '\\n'), text, flags=re.DOTALL)
    return text


def _parse_json_response(text: str) -> dict:
    """Extract JSON from Gemini response with robust error recovery."""
    text = text.strip()
    logger.info(f"Raw Gemini response length: {len(text)} chars")
    logger.info(f"Raw Gemini response (first 500): {text[:500]}")

    # Remove markdown fences
    fence_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()

    # Extract the JSON object
    brace_start = text.find("{")
    brace_end = text.rfind("}")
    if brace_start != -1 and brace_end != -1:
        text = text[brace_start : brace_end + 1]

    # Try parsing as-is first
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.warning(f"Initial JSON parse failed: {e}. Attempting repair...")

    # Try with repairs
    repaired = _repair_json(text)
    try:
        return json.loads(repaired)
    except json.JSONDecodeError as e:
        logger.warning(f"Repaired JSON still failed: {e}. Trying line-by-line fix...")

    # Last resort: try to fix the specific line
    lines = repaired.split('\n')
    logger.info(f"Total lines: {len(lines)}")
    # Try removing problematic lines one at a time
    for attempt in range(min(5, len(lines))):
        try:
            return json.loads('\n'.join(lines))
        except json.JSONDecodeError as e:
            bad_line = e.lineno - 1 if e.lineno else 0
            if 0 <= bad_line < len(lines):
                logger.warning(f"Removing bad line {bad_line}: {lines[bad_line][:80]}")
                # Try fixing the line rather than removing
                line = lines[bad_line]
                # Common fix: missing comma at end
                stripped = line.rstrip()
                if stripped and stripped[-1] not in (',', '{', '[', ':') and bad_line + 1 < len(lines):
                    next_stripped = lines[bad_line + 1].strip()
                    if next_stripped and next_stripped[0] in ('"', '{', '['):
                        lines[bad_line] = stripped + ','
                        continue
                lines.pop(bad_line)

    raise RuntimeError(f"Could not parse Gemini JSON response. Raw text (first 1000 chars): {text[:1000]}")


def _item_to_str(item) -> str:
    """Convert any value (dict, list, etc.) to a clean readable string."""
    if item is None:
        return ""
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        parts = [f"{k.replace('_', ' ')}: {v}" for k, v in item.items() if v is not None]
        return ", ".join(parts) if parts else ""
    if isinstance(item, list):
        return ", ".join(_item_to_str(x) for x in item if x is not None)
    return str(item)


def _fix_str(d: dict, *fields: str) -> None:
    """In-place: convert None → "" and non-str → readable str for named fields."""
    for key in fields:
        if key not in d:
            continue
        v = d[key]
        if v is None:
            d[key] = ""
        elif not isinstance(v, str):
            d[key] = _item_to_str(v)


def _fix_str_list(d: dict, *fields: str) -> None:
    """In-place: normalize list[str] fields — None → [], dict items → str."""
    for key in fields:
        val = d.get(key)
        if val is None:
            d[key] = []
        elif not isinstance(val, list):
            d[key] = [_item_to_str(val)] if val not in ("", []) else []
        else:
            d[key] = [_item_to_str(x) for x in val if x is not None]


def _normalize_gemini_dict(parsed: dict) -> dict:
    """Normalize the Gemini response dict to match our Pydantic schema.

    Gemini 3 returns structured objects/dicts where the schema expects plain
    strings, and returns null where non-Optional strings expect "".
    This runs before Pydantic so we never get 'Input should be a valid string'.
    """
    # ── Top-level string fields ────────────────────────────────────────────
    _fix_str(parsed, "part_number", "revision_level", "material_spec",
             "tolerancing_standard", "surface_finish_default", "drawing_date")

    # ── features ───────────────────────────────────────────────────────────
    for feat in parsed.get("features") or []:
        if not isinstance(feat, dict):
            continue
        _fix_str(feat, "id", "type", "depth", "tolerance",
                 "process_implication", "pre_coat_compensation")
        if feat.get("dimensions") is None:
            feat["dimensions"] = {}
        if feat.get("quantity") is None:
            feat["quantity"] = 1
        # Normalize zone_region to {x_pct, y_pct} floats
        zr = feat.get("zone_region")
        if not isinstance(zr, dict):
            feat["zone_region"] = {"x_pct": 0.5, "y_pct": 0.5}
        else:
            feat["zone_region"] = {
                "x_pct": float(zr.get("x_pct") or zr.get("x") or 0.5),
                "y_pct": float(zr.get("y_pct") or zr.get("y") or 0.5),
            }

    # ── gdt_callouts ───────────────────────────────────────────────────────
    for gdt in parsed.get("gdt_callouts") or []:
        if not isinstance(gdt, dict):
            continue
        _fix_str(gdt, "datum", "tolerance_type", "tolerance_value",
                 "modifier", "applies_to_feature", "machine_precision_tier")

    # ── surface_finishes ───────────────────────────────────────────────────
    for sf in parsed.get("surface_finishes") or []:
        if not isinstance(sf, dict):
            continue
        _fix_str(sf, "location", "process_implication")
        if sf.get("ra_value") is None:
            sf["ra_value"] = 0.0

    # ── weld_symbols ───────────────────────────────────────────────────────
    for ws in parsed.get("weld_symbols") or []:
        if not isinstance(ws, dict):
            continue
        _fix_str(ws, "joint_type", "weld_type", "size", "length", "pitch", "process")

    # ── threads ────────────────────────────────────────────────────────────
    for th in parsed.get("threads") or []:
        if not isinstance(th, dict):
            continue
        _fix_str(th, "form", "nominal_size", "pitch_or_tpi",
                 "thread_class", "thread_type", "depth", "location")
        if th.get("quantity") is None:
            th["quantity"] = 1

    # ── notes block: all fields are list[str] ─────────────────────────────
    notes = parsed.get("notes")
    if isinstance(notes, dict):
        _fix_str_list(notes,
            "sequence_directives", "heat_treatment", "surface_treatment",
            "masking", "deburring", "nde_requirements", "certifications",
            "weld_standards", "match_drill", "tolerance_overrides", "undefined_tbd",
        )

    return parsed


async def analyze_drawing(image_bytes: bytes, mime_type: str = "image/png") -> DrawingExtraction:
    """
    Send an engineering drawing image to Gemini and return structured extraction.
    """
    b64_image = base64.b64encode(image_bytes).decode("utf-8")

    model = _get_model_name()
    url = _build_api_url(model)

    payload = {
        "system_instruction": {
            "parts": [{"text": SYSTEM_PROMPT}]
        },
        "contents": [
            {
                "parts": [
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_image,
                        }
                    },
                    {
                        "text": "Analyze this engineering drawing completely. Return the JSON extraction following the schema exactly."
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "topP": 0.95,
            "maxOutputTokens": 8192,
            "responseMimeType": "application/json",
        },
    }

    fallback_models = ["gemini-2.5-flash", "gemini-2.0-flash"]

    async with httpx.AsyncClient(timeout=120.0) as client:
        resp = await client.post(url, json=payload)

        if resp.status_code == 404 and fallback_models:
            for fb_model in fallback_models:
                url = _build_api_url(fb_model)
                resp = await client.post(url, json=payload)
                if resp.status_code != 404:
                    break

        if resp.status_code != 200:
            raise RuntimeError(
                f"Gemini API error {resp.status_code}: {resp.text[:500]}"
            )

        result = resp.json()

    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned no candidates")

    parts = candidates[0].get("content", {}).get("parts", [])
    if not parts:
        raise RuntimeError("Gemini returned empty content")

    raw_text = parts[0].get("text", "")
    logger.info(f"Gemini raw text (first 300): {raw_text[:300]}")

    try:
        parsed = _parse_json_response(raw_text)
    except Exception as e:
        logger.error(f"JSON parse failed. Full raw text:\n{raw_text}")
        raise RuntimeError(f"{e}")

    # Normalize uncertainty_flags to list of dicts
    raw_flags = parsed.get("uncertainty_flags", [])
    normalized_flags = []
    for flag in raw_flags:
        if isinstance(flag, str):
            normalized_flags.append({"type": "general", "description": flag, "zone": ""})
        elif isinstance(flag, dict):
            normalized_flags.append({
                "type": flag.get("type", "general"),
                "description": flag.get("description", str(flag)),
                "zone": flag.get("zone", ""),
            })
    parsed["uncertainty_flags"] = normalized_flags

    # Normalize any Gemini 3 rich objects back to plain strings
    parsed = _normalize_gemini_dict(parsed)
    logger.info(f"Post-normalize features[0] tolerance type: {type(parsed.get('features', [{}])[0].get('tolerance'))}")

    return DrawingExtraction.model_validate(parsed)
