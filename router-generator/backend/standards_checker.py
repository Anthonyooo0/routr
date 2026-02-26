"""
standards_checker.py — Rule-based drawing standards compliance checker.

Checks extracted drawing data against ASTM, ASME, AWS, ISO, and AMS industry
standards. Returns a list of dicts that map to StandardsFlag schema items.

Severity levels:
  critical — drawing likely non-conformant with a cited or required standard
  warn     — potential non-conformance worth engineering review
  info     — advisory: relevant standard identified or note for buyer/engineer
"""

from __future__ import annotations
import re


# ── Material Standards Database ───────────────────────────────────────────────
# Key = lowercase search strings found in material_spec text
# Value = {family, standard, weldable, machinable, notes}

MATERIAL_DB = [
    # Each entry: (search_key, family, standard, weldable, notes)
    # Steel — structural
    ("a36",             "steel",        "ASTM A36",                  True,  ""),
    ("a572 gr50",       "steel",        "ASTM A572 Gr.50",           True,  ""),
    ("a572",            "steel",        "ASTM A572",                 True,  ""),
    ("a516-70",         "steel",        "ASTM A516 Gr.70",           True,  "pressure vessel plate"),
    ("a516 gr70",       "steel",        "ASTM A516 Gr.70",           True,  "pressure vessel plate"),
    ("a516",            "steel",        "ASTM A516",                 True,  ""),
    ("a514",            "steel",        "ASTM A514",                 True,  "quenched & tempered HY-80"),
    ("a500",            "steel",        "ASTM A500",                 True,  "hollow structural sections"),
    # Steel — bar/rod
    ("1018",            "steel",        "SAE 1018 / ASTM A108",      True,  ""),
    ("1020",            "steel",        "SAE 1020",                  True,  ""),
    ("1045",            "steel",        "SAE 1045",                  True,  ""),
    ("12l14",           "steel",        "SAE 12L14 (free machining)", False, "contains lead — not weldable"),
    ("1144",            "steel",        "SAE 1144 Stressproof",      False, "stress-relieved, limited weldability"),
    # Alloy steels
    ("4130",            "alloy_steel",  "SAE 4130 / AMS 6370",       True,  ""),
    ("4140",            "alloy_steel",  "SAE 4140 / AMS 6382",       True,  "requires preheat when welding"),
    ("4340",            "alloy_steel",  "SAE 4340 / AMS 6415",       True,  "requires preheat & PWHT"),
    ("8620",            "alloy_steel",  "SAE 8620",                  True,  "case-hardening grade"),
    # Tool steels
    ("d2",              "tool_steel",   "AISI D2",                   False, "high-carbon — not weldable"),
    ("h13",             "tool_steel",   "AISI H13",                  False, "hot-work die steel"),
    ("a2",              "tool_steel",   "AISI A2",                   False, "air-hardening tool steel"),
    ("o1",              "tool_steel",   "AISI O1",                   False, "oil-hardening tool steel"),
    ("m2",              "tool_steel",   "AISI M2 HSS",               False, "high-speed steel"),
    # Stainless steel
    ("303",             "stainless",    "303 SS / ASTM A582",        False, "sulfur-added — not weldable"),
    ("304l",            "stainless",    "304L SS / ASTM A240",       True,  "low carbon — weld-grade"),
    ("304",             "stainless",    "304 SS / ASTM A240",        True,  ""),
    ("316l",            "stainless",    "316L SS / ASTM A240",       True,  "low carbon — preferred for welds"),
    ("316",             "stainless",    "316 SS / ASTM A240",        True,  ""),
    ("17-4ph",          "stainless",    "17-4PH / AMS 5643",         True,  "precip-hardening"),
    ("17-4",            "stainless",    "17-4PH / AMS 5643",         True,  "precip-hardening"),
    ("410",             "stainless",    "410 SS / ASTM A276",        True,  "martensitic — preheat for welding"),
    ("440c",            "stainless",    "440C SS / ASTM A276",       False, "not recommended for welding"),
    ("15-5ph",          "stainless",    "15-5PH / AMS 5659",         True,  "precip-hardening"),
    # Aluminum
    ("6061-t651",       "aluminum",     "ASTM B209 / 6061-T651",     True,  ""),
    ("6061-t6",         "aluminum",     "ASTM B209 / 6061-T6",       True,  ""),
    ("6061",            "aluminum",     "ASTM B209 / 6061",          True,  ""),
    ("7075-t651",       "aluminum",     "ASTM B209 / 7075-T651",     False, "high-strength — not weldable without strength loss"),
    ("7075-t6",         "aluminum",     "ASTM B209 / 7075-T6",       False, "high-strength — not weldable"),
    ("7075",            "aluminum",     "ASTM B209 / 7075",          False, "not weldable"),
    ("2024-t4",         "aluminum",     "ASTM B209 / 2024-T4",       False, "aircraft grade — not weldable"),
    ("2024",            "aluminum",     "ASTM B209 / 2024",          False, "not weldable"),
    ("5052-h32",        "aluminum",     "ASTM B209 / 5052-H32",      True,  "marine grade"),
    ("5052",            "aluminum",     "ASTM B209 / 5052",          True,  ""),
    ("6063-t5",         "aluminum",     "ASTM B221 / 6063-T5",       True,  "extrusion alloy"),
    ("6063",            "aluminum",     "ASTM B221 / 6063",          True,  ""),
    ("mic-6",           "aluminum",     "Alcoa MIC-6 Cast Tool Plate", False, "cast plate — not weldable"),
    ("mic6",            "aluminum",     "Alcoa MIC-6 Cast Tool Plate", False, "cast plate — not weldable"),
    # Titanium
    ("ti-6al-4v",       "titanium",     "AMS 4928 / ASTM B265 Gr.5", True,  "Grade 5, most common aerospace Ti"),
    ("grade 5",         "titanium",     "AMS 4928 / ASTM B265 Gr.5", True,  "Ti-6Al-4V"),
    ("grade 2",         "titanium",     "ASTM B265 Gr.2 CP Ti",      True,  "commercially pure"),
    # Copper / Brass
    ("c360",            "brass",        "ASTM B16 / C36000",         False, "free machining brass — not weldable"),
    ("c110",            "copper",       "ASTM B152 / C11000 ETP",    True,  ""),
    ("beryllium copper","copper_alloy", "ASTM B196 / C17200",        True,  "HAZMAT — beryllium dust hazard"),
    # Sheet metal generic
    ("sheet metal",     "steel",        "ASTM A1008 / A1011 (sheet)", True, "verify gauge and grade"),
    ("galvanized",      "steel",        "ASTM A653 (galvanized sheet)", True, "zinc coating burns off during welding"),
    ("galvanneal",      "steel",        "ASTM A653 GA (galvannealed)", True, ""),
]


# ── GD&T Standard Versions ─────────────────────────────────────────────────────

KNOWN_GDT_STANDARDS = {
    "asme y14.5-2018":  {"current": True},
    "asme y14.5-2009":  {"current": True},
    "asme y14.5m-1994": {"current": False},
    "asme y14.5m-1982": {"current": False},
    "asme y14.5-1994":  {"current": False},
    "iso 1101":         {"current": True},
    "iso 2768":         {"current": True},
    "ansi y14.5":       {"current": False},
    "mil-std-8":        {"current": False},
    "mil-std-8c":       {"current": False},
}


# ── Compliance → Required Standards Map ──────────────────────────────────────

COMPLIANCE_MAP = {
    "pressure_vessel": {
        "standards": "ASME BPVC Section VIII Div.1, ASME B31.3",
        "note": "Pressure vessel parts require ASME BPVC Code compliance, Mill Test Reports (MTRs), and NDE documentation.",
    },
    "nuclear": {
        "standards": "ASME NQA-1, ASME BPVC Section III, 10 CFR 50 App. B",
        "note": "Nuclear parts require an NQA-1 quality program, ASME Section III compliance, and full material traceability chain.",
    },
    "structural_weld": {
        "standards": "AWS D1.1 Structural Welding Code, ASME Section IX",
        "note": "Structural welds require AWS D1.1 qualified procedures, certified welders, and CWI inspection.",
    },
    "oil_gas": {
        "standards": "API 6A / 6D, ASME B31.3, NACE MR0175/ISO 15156",
        "note": "Oil & gas parts may require API product spec compliance, NACE corrosion-resistance, and documented certifications.",
    },
    "aerospace": {
        "standards": "AS9100D, NADCAP, AMS 2750F (pyrometry)",
        "note": "Aerospace parts require AS9100D quality system, NADCAP-approved special processes (heat treat, NDI, plating), and First Article Inspection.",
    },
    "defense": {
        "standards": "MIL-STD-1916, AS9100D, ITAR regulations",
        "note": "Defense parts require ITAR compliance, documented material traceability, and MIL-spec certifications.",
    },
}


# ── Surface Finish Achievability (ASME B46.1) ─────────────────────────────────
# Min Ra µin achievable by process without special operations

PROCESS_FINISH_MIN_RA = {
    "CNC_MILL_3AXIS":       32,
    "CNC_MILL_5AXIS":       16,
    "CNC_LATHE":            16,
    "CNC_MILL_TURN":        16,
    "MANUAL_LATHE":         32,
    "MANUAL_MILL":          63,
    "SURFACE_GRINDER":       8,
    "CYLINDRICAL_GRINDER":   8,
    "JIG_BORE":             16,
    "EDM_WIRE":             32,
    "EDM_SINKER":           16,
}


# ── Thread Validation Tables ──────────────────────────────────────────────────
# ASME B1.1 UNC/UNF standard TPI for common sizes

ASME_B1_1 = {
    "#0":   {"unc": None, "unf": 80},
    "#1":   {"unc": 64,   "unf": 72},
    "#2":   {"unc": 56,   "unf": 64},
    "#3":   {"unc": 48,   "unf": 56},
    "#4":   {"unc": 40,   "unf": 48},
    "#5":   {"unc": 40,   "unf": 44},
    "#6":   {"unc": 32,   "unf": 40},
    "#8":   {"unc": 32,   "unf": 36},
    "#10":  {"unc": 24,   "unf": 32},
    "#12":  {"unc": 24,   "unf": 28},
    "1/4":  {"unc": 20,   "unf": 28},
    "5/16": {"unc": 18,   "unf": 24},
    "3/8":  {"unc": 16,   "unf": 24},
    "7/16": {"unc": 14,   "unf": 20},
    "1/2":  {"unc": 13,   "unf": 20},
    "9/16": {"unc": 12,   "unf": 18},
    "5/8":  {"unc": 11,   "unf": 18},
    "3/4":  {"unc": 10,   "unf": 16},
    "7/8":  {"unc":  9,   "unf": 14},
    "1":    {"unc":  8,   "unf": 12},
    "1-1/4":{"unc":  7,   "unf": 12},
    "1-1/2":{"unc":  6,   "unf": 12},
    "2":    {"unc":  4.5, "unf": None},
}

# ASME B1.13M / ISO 261 preferred metric pitches: diameter_mm → [pitches]
ASME_B1_13M = {
    1:    [0.25],  1.2: [0.25],  1.4: [0.3],  1.6: [0.35],
    2:    [0.4],   2.5: [0.45],  3:   [0.5],   3.5: [0.6],
    4:    [0.7],   5:   [0.8],   6:   [1.0],   7:   [1.0],
    8:    [1.25, 1.0],           10:  [1.5, 1.25, 1.0],
    12:   [1.75, 1.5, 1.25],     14:  [2.0, 1.5],
    16:   [2.0, 1.5],            18:  [2.5, 2.0, 1.5],
    20:   [2.5, 2.0, 1.5],       22:  [2.5, 2.0, 1.5],
    24:   [3.0, 2.0],            27:  [3.0, 2.0],
    30:   [3.5, 2.0],            33:  [3.5, 2.0],
    36:   [4.0, 3.0],            39:  [4.0, 3.0],
    42:   [4.5, 3.0],            48:  [5.0, 3.0],
}


# ── Helper Functions ──────────────────────────────────────────────────────────

def _identify_material(spec: str):
    """Match material spec string against MATERIAL_DB. Returns entry tuple or None."""
    if not spec:
        return None
    spec_low = spec.lower()
    for entry in MATERIAL_DB:
        if entry[0] in spec_low:
            return entry
    return None


def _parse_ra(val) -> float | None:
    """Parse Ra value from float or string like '63 Ra', 'Ra 32', '125'."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        return float(val)
    m = re.search(r'(\d+(?:\.\d+)?)', str(val))
    return float(m.group(1)) if m else None


def _parse_tpi(tpi_str: str) -> float | None:
    m = re.search(r'(\d+(?:\.\d+)?)', tpi_str or "")
    return float(m.group(1)) if m else None


# ── Main Checker ──────────────────────────────────────────────────────────────

def run_standards_check(extraction) -> list[dict]:
    """
    Run all standards checks on a DrawingExtraction.
    Returns list of dicts matching StandardsFlag schema.
    """
    flags: list[dict] = []

    _check_material(extraction, flags)
    _check_gdt_standard(extraction, flags)
    _check_threads(extraction, flags)
    _check_surface_finish(extraction, flags)
    _check_compliance_triggers(extraction, flags)
    _check_weld_material_compatibility(extraction, flags)

    return flags


def _flag(flags, standard, severity, category, description, recommendation):
    flags.append({
        "standard": standard,
        "severity": severity,
        "category": category,
        "description": description,
        "recommendation": recommendation,
    })


# ── Individual Checks ─────────────────────────────────────────────────────────

def _check_material(extraction, flags):
    spec = extraction.material_spec or ""
    entry = _identify_material(spec)

    if not spec:
        _flag(flags,
              "ASTM / AMS",
              "warn", "material",
              "No material specification found on drawing.",
              "Add a material callout to the title block referencing the applicable ASTM, AMS, or SAE standard (e.g., ASTM A36, 6061-T6 per ASTM B209).")
        return

    if entry is None:
        _flag(flags,
              "ASTM / AMS / SAE",
              "warn", "material",
              f"Material '{spec}' is not a recognized standard designation. Could not map to an ASTM, AMS, or SAE specification.",
              "Verify the material spec matches a standard designation. Add the governing ASTM/AMS/SAE standard number to the drawing notes for traceability.")
    else:
        search_key, family, standard, weldable, notes = entry
        # Recognized — emit info with standard reference
        note_text = f" Note: {notes}." if notes else ""
        _flag(flags,
              standard,
              "info", "material",
              f"Material identified as {standard}.{note_text}",
              f"Specify '{standard}' on the drawing title block for procurement traceability. Require Mill Test Report (MTR) with each shipment.")

        # Flag non-weldable material if weld operations exist
        if not weldable and (extraction.weld_symbols or any(
            kw in spec.lower() for kw in ("12l14", "303", "7075", "2024", "d2", "h13", "a2", "o1", "440c", "c360")
        )):
            # Only flag if weld is actually on this drawing
            pass  # handled in _check_weld_material_compatibility


def _check_gdt_standard(extraction, flags):
    std_raw = (extraction.tolerancing_standard or "").strip()
    if not std_raw:
        if extraction.gdt_callouts:
            _flag(flags,
                  "ASME Y14.5",
                  "warn", "gdt",
                  f"Drawing has {len(extraction.gdt_callouts)} GD&T callout(s) but no tolerancing standard declared in the title block.",
                  "Add ASME Y14.5-2009 or ASME Y14.5-2018 to the drawing title block. Without it, GD&T callouts are ambiguous (modifier meanings changed between revisions).")
        else:
            _flag(flags,
                  "ASME Y14.5",
                  "info", "gdt",
                  "No tolerancing standard declared. General tolerances apply per title block.",
                  "Best practice: add the governing tolerancing standard (ASME Y14.5-2018 or ISO 2768) to the title block even if no GD&T callouts are used.")
        return

    std_lower = std_raw.lower()
    match = next((k for k in KNOWN_GDT_STANDARDS if k in std_lower), None)

    if match is None:
        _flag(flags,
              "ASME Y14.5 / ISO 1101",
              "warn", "gdt",
              f"Tolerancing standard '{std_raw}' is not a recognized GD&T standard.",
              "Verify the standard designation. Common options: ASME Y14.5-2018, ASME Y14.5-2009, ISO 1101, ISO 2768.")
    elif not KNOWN_GDT_STANDARDS[match]["current"]:
        _flag(flags,
              std_raw,
              "warn", "gdt",
              f"Tolerancing standard '{std_raw}' is a superseded revision.",
              f"Consider updating to ASME Y14.5-2018 (latest). If maintaining legacy design intent, document the reason for using {std_raw}.")
    else:
        _flag(flags,
              std_raw,
              "info", "gdt",
              f"Tolerancing standard declared: {std_raw}. This is a current, recognized standard.",
              "Ensure all GD&T callouts on the drawing are interpreted per this revision, particularly datum reference frames and profile modifiers.")


def _check_threads(extraction, flags):
    if not extraction.threads:
        return

    for t in extraction.threads:
        form = (t.form or "").upper().strip()
        size = (t.nominal_size or "").strip()
        pitch_tpi = (t.pitch_or_tpi or "").strip()

        if not form or not size:
            continue

        # ── Metric threads ────────────────────────────────────────────────────
        if form in ("M", "METRIC") or re.match(r'^M\d', size, re.I):
            m = re.match(r'M(\d+(?:\.\d+)?)', size, re.I)
            if not m:
                continue
            dia = float(m.group(1))
            dia_int = int(dia) if dia == int(dia) else dia

            if dia not in ASME_B1_13M:
                _flag(flags,
                      "ASME B1.13M / ISO 261",
                      "warn", "thread",
                      f"Thread M{dia_int} is outside the standard preferred diameter series (ASME B1.13M / ISO 261).",
                      f"Verify this is an intentional non-preferred size. Standard preferred metric diameters nearby: M{max(d for d in ASME_B1_13M if d <= dia+2)} and M{min(d for d in ASME_B1_13M if d >= dia-2)}.")
            else:
                valid_pitches = ASME_B1_13M[dia]
                tpi_val = _parse_tpi(pitch_tpi)
                if tpi_val is not None and not any(abs(tpi_val - p) < 0.05 for p in valid_pitches):
                    _flag(flags,
                          "ASME B1.13M / ISO 261",
                          "warn", "thread",
                          f"Thread M{dia_int}×{tpi_val} — pitch {tpi_val}mm is not a standard pitch for M{dia_int}. Standard pitches: {', '.join(str(p) for p in valid_pitches)}mm.",
                          f"Correct to M{dia_int}×{valid_pitches[0]} (coarse) or M{dia_int}×{valid_pitches[-1] if len(valid_pitches) > 1 else valid_pitches[0]} (fine) per ASME B1.13M.")
                else:
                    _flag(flags,
                          "ASME B1.13M / ISO 261",
                          "info", "thread",
                          f"Thread M{dia_int}×{pitch_tpi or valid_pitches[0]} is a standard pitch per ASME B1.13M / ISO 261.",
                          "Specify thread class (e.g., 6H internal, 6g external) on the drawing per ASME B1.13M.")

        # ── Inch threads (UNC/UNF) ─────────────────────────────────────────
        elif form in ("UNC", "UNF", "UN", "UNJC", "UNJF", "UNRC", "UNRF"):
            size_clean = re.sub(r'[-–]\s*\d.*$', '', size).strip()
            if size_clean not in ASME_B1_1:
                _flag(flags,
                      "ASME B1.1",
                      "info", "thread",
                      f"Thread size '{size}' {form} — could not validate TPI against ASME B1.1 table. Verify against standard.",
                      "Confirm thread designation matches ASME B1.1 (inch) thread tables.")
            else:
                row = ASME_B1_1[size_clean]
                tpi_val = _parse_tpi(pitch_tpi)
                series = "unc" if form in ("UNC", "UNJC", "UNRC") else "unf"
                std_tpi = row.get(series)
                if std_tpi and tpi_val is not None and abs(tpi_val - std_tpi) > 0.5:
                    _flag(flags,
                          "ASME B1.1",
                          "warn", "thread",
                          f"Thread {size}-{int(tpi_val)} {form}: TPI {tpi_val} does not match ASME B1.1. Standard {form} TPI for {size_clean} is {std_tpi}.",
                          f"Correct to {size_clean}-{int(std_tpi)} {form} per ASME B1.1, or designate as special UN thread.")
                else:
                    _flag(flags,
                          "ASME B1.1",
                          "info", "thread",
                          f"Thread {size} {form} matches ASME B1.1 standard designation.",
                          f"Specify thread class on drawing (e.g., {size}-{int(std_tpi) if std_tpi else '?'} {form}-2B for internal).")

        elif form == "NPT":
            _flag(flags,
                  "ASME B1.20.1",
                  "info", "thread",
                  f"Pipe thread {size} NPT — governed by ASME B1.20.1.",
                  "Confirm taper (1/16 in/in) and engagement length per ASME B1.20.1. Require thread gauge verification on inspection.")
        elif form == "NPTF":
            _flag(flags,
                  "ASME B1.20.3",
                  "info", "thread",
                  f"Dryseal pipe thread {size} NPTF — governed by ASME B1.20.3.",
                  "NPTF requires tighter tolerances than NPT. Specify L1 thread engagement length on drawing.")


def _check_surface_finish(extraction, flags):
    if not extraction.surface_finishes:
        return

    # Get all work centers from the operations in this check context
    # (We don't have the router here, so we flag extreme values using absolute limits)
    for sf in extraction.surface_finishes:
        ra = _parse_ra(sf.ra_value)
        if ra is None or ra <= 0:
            continue

        location = sf.location or "unspecified location"

        if ra < 4:
            _flag(flags,
                  "ASME B46.1",
                  "critical", "surface_finish",
                  f"Ra {ra} µin at {location} is below the practical limit for machining. Requires lapping, superfinishing, or honing.",
                  "Verify Ra callout is intentional. Ra < 4 µin requires specialized operations (lapping, superfinishing). Add specific process callout to drawing.")
        elif ra < 16:
            _flag(flags,
                  "ASME B46.1",
                  "warn", "surface_finish",
                  f"Ra {ra} µin at {location} requires precision grinding or honing. Not achievable by standard CNC milling.",
                  "Only surface/cylindrical grinding, honing, or lapping can achieve Ra < 16 µin. Ensure router includes these operations.")
        elif ra < 32:
            _flag(flags,
                  "ASME B46.1",
                  "info", "surface_finish",
                  f"Ra {ra} µin at {location} requires grinding or finish CNC turning/milling with controlled parameters.",
                  "Ra 16–32 µin: achievable by finish grinding or CNC with fine feed rates. Specify measurement direction per ASME B46.1 if critical.")
        else:
            _flag(flags,
                  "ASME B46.1",
                  "info", "surface_finish",
                  f"Ra {ra} µin at {location} is within standard machining range per ASME B46.1.",
                  "Ra ≥ 32 µin: achievable by standard CNC milling/turning. Confirm measurement direction is specified if functional.")


def _check_compliance_triggers(extraction, flags):
    ct = extraction.compliance_triggers
    triggers = {
        "pressure_vessel": ct.pressure_vessel,
        "nuclear":         ct.nuclear,
        "structural_weld": ct.structural_weld,
        "oil_gas":         ct.oil_gas,
        "aerospace":       ct.aerospace,
        "defense":         ct.defense,
    }
    active = [(k, v) for k, v in triggers.items() if v]
    if not active:
        return

    for key, _ in active:
        info = COMPLIANCE_MAP.get(key)
        if not info:
            continue
        _flag(flags,
              info["standards"],
              "warn", "compliance",
              f"{key.replace('_', ' ').title()} compliance triggered. Applicable standards: {info['standards']}.",
              info["note"])


def _check_weld_material_compatibility(extraction, flags):
    """Flag if weld symbols present but material is not weldable."""
    if not extraction.weld_symbols:
        return

    entry = _identify_material(extraction.material_spec or "")
    if entry is None:
        return

    search_key, family, standard, weldable, notes = entry
    if not weldable:
        _flag(flags,
              "AWS D1.1 / Material Spec",
              "critical", "material",
              f"Weld symbols are present, but {standard} has limited or no weldability. {notes}",
              "Consult material supplier or welding engineer before specifying welds on this material. Consider material substitution or mechanical joining alternatives.")

    # Flag galvanized material with welding — zinc fumes are serious
    spec_low = (extraction.material_spec or "").lower()
    if ("galvanized" in spec_low or "galvanneal" in spec_low) and extraction.weld_symbols:
        _flag(flags,
              "AWS D1.1 / OSHA 1910.1200",
              "warn", "material",
              "Welding on galvanized/galvannealed material produces zinc oxide fumes — serious health hazard.",
              "Require grind-off of zinc coating in weld zones per AWS D19.0. Ensure adequate ventilation and respiratory protection per OSHA requirements.")
