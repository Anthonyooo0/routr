"""
Compliance engine — injects ASME, AWS, NQA-1 hold points and witness points
into the manufacturing router based on compliance triggers detected in the drawing.
"""

from schemas import (
    DrawingExtraction,
    RouterOperation,
    ComplianceTriggers,
)


def get_compliance_badges(triggers: ComplianceTriggers) -> list[str]:
    """Return list of compliance badge labels for UI display."""
    badges = []
    if triggers.pressure_vessel:
        badges.append("ASME SEC VIII")
    if triggers.nuclear:
        badges.append("NQA-1")
    if triggers.structural_weld:
        badges.append("AWS D1.1")
    if triggers.oil_gas:
        badges.append("API 6A/6D")
    if triggers.aerospace:
        badges.append("AS9100")
    if triggers.defense:
        badges.append("MIL-SPEC")
    return badges


def build_asme_pressure_vessel_sequence(
    extraction: DrawingExtraction, drawing_ref: str
) -> list[RouterOperation]:
    """
    Build the mandatory ASME Section VIII operation sequence.
    This overrides the normal sequencing when pressure_vessel trigger is detected.
    Returns the compliance-mandated operations that bookend the machining operations.
    """
    ops: list[RouterOperation] = []

    # 010 — Receiving Inspection / MTR Verification
    ops.append(RouterOperation(
        op_number="010",
        work_center="INSPECT_MANUAL",
        description="Receiving Inspection — verify Material Test Report (MTR) against drawing material spec, "
                    "confirm heat number, check dimensional conformance of raw stock. "
                    "Do not release material until MTR is verified and accepted.",
        setup_time_min=5.0,
        cycle_time_min=20.0,
        queue_time_min=0.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["Calipers", "Tape measure", "MTR documentation"],
        fixtures="Receiving inspection bench",
        quality_requirements="Verify MTR matches drawing material spec. Check heat number. Measure raw stock dimensions ±1mm.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note="ASME SEC VIII — No work may proceed until MTR is verified, accepted, and signed off by QC.",
        plpo_op_number="010",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=5.0,
        plpo_machine_time=20.0,
        plpo_labor_time=20.0,
        plpo_queue_time=0.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="Receiving Insp / MTR Verification",
        plpo_description_long="Receiving Inspection — verify MTR, heat number, raw stock dims",
        plpo_control_key="QM01",
    ))

    # 020 — PMI Verification
    ops.append(RouterOperation(
        op_number="020",
        work_center="INSPECT_MANUAL",
        description="PMI Verification — use XRF analyzer to physically verify alloy chemistry matches MTR and drawing spec. "
                    "Record PMI results on traveler.",
        setup_time_min=5.0,
        cycle_time_min=10.0,
        queue_time_min=30.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["XRF Analyzer", "PMI test record form"],
        fixtures="PMI test station",
        quality_requirements="XRF alloy chemistry must match drawing material spec within instrument tolerance.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note="ASME SEC VIII — PMI verification required before any processing. Record results.",
        plpo_op_number="020",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=5.0,
        plpo_machine_time=10.0,
        plpo_labor_time=10.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="PMI Verification (XRF)",
        plpo_description_long="PMI Verification — XRF analyzer to verify alloy chemistry",
        plpo_control_key="QM01",
    ))

    # 030 — Material Marking / Heat Number Transfer
    ops.append(RouterOperation(
        op_number="030",
        work_center="MARK",
        description="Material Marking — transfer heat number from raw stock to all cut pieces using low-stress stencil method. "
                    "Maintain traceability per ASME SEC VIII requirements.",
        setup_time_min=5.0,
        cycle_time_min=10.0,
        queue_time_min=30.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["Low-stress stamps", "Vibro-peen marker", "Paint marker"],
        fixtures="Marking bench",
        quality_requirements="Heat number legible on all pieces. Traceability maintained.",
        drawing_ref=drawing_ref,
        compliance_flag="NONE",
        compliance_note="",
        plpo_op_number="030",
        plpo_work_center="MARK",
        plpo_setup_time=5.0,
        plpo_machine_time=10.0,
        plpo_labor_time=10.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="Material Marking / Heat # Transfer",
        plpo_description_long="Transfer heat number to all cut pieces per ASME traceability",
        plpo_control_key="PP01",
    ))

    return ops


def build_asme_post_weld_sequence(
    extraction: DrawingExtraction, drawing_ref: str, start_op: int
) -> list[RouterOperation]:
    """
    Build the mandatory post-weld ASME sequence:
    PWHT → NDE (VT first, then PT/MT, then UT/RT) → dimensional → hydro test → final → nameplate → MDR.
    CRITICAL: NDE must come AFTER PWHT, never before.
    """
    ops: list[RouterOperation] = []
    op_num = start_op

    has_nde = bool(extraction.notes.nde_requirements)

    # PWHT
    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="HEAT_TREAT_FURNACE",
        description="Post-Weld Heat Treatment (PWHT) — per code requirements. Record time/temperature chart. "
                    "CRITICAL: All NDE must be performed AFTER PWHT, not before. "
                    "PWHT can cause delayed hydrogen cracking — NDE before PWHT gives false clean result.",
        setup_time_min=30.0,
        cycle_time_min=240.0,
        queue_time_min=60.0,
        wait_time_min=120.0,
        move_time_min=30.0,
        tooling=["Furnace chart recorder", "Thermocouples"],
        fixtures="Heat treat furnace",
        quality_requirements="Time/temperature chart must be reviewed and accepted before proceeding.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note="ASME SEC VIII — PWHT chart review required. No further processing until chart accepted.",
        outside_processing=True,
        vendor_type="HEAT_TREAT",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="HEAT_TREAT_FURNACE",
        plpo_setup_time=30.0,
        plpo_machine_time=240.0,
        plpo_labor_time=0.0,
        plpo_queue_time=60.0,
        plpo_move_time=30.0,
        plpo_wait_time=120.0,
        plpo_description_short="PWHT — Post-Weld Heat Treatment",
        plpo_description_long="PWHT per code. Record chart. NDE must follow, not precede.",
        plpo_control_key="PP02",
    ))
    op_num += 10

    # NDE sequence — always VT first, then PT/MT, then UT/RT
    # Visual inspection
    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="INSPECT_MANUAL",
        description="Post-Weld Visual Inspection (VT) — inspect all welds per ASME Section V. "
                    "Check for surface defects, undercut, overlap, porosity, incomplete fusion.",
        setup_time_min=5.0,
        cycle_time_min=30.0,
        queue_time_min=30.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["Weld gauges", "Flashlight", "Mirror", "Magnifying glass"],
        fixtures="Inspection table",
        quality_requirements="VT per ASME Section V. All welds must meet acceptance criteria.",
        drawing_ref=drawing_ref,
        compliance_flag="WITNESS_POINT",
        compliance_note="ASME SEC VIII — Post-weld VT. Inspector may witness.",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=5.0,
        plpo_machine_time=30.0,
        plpo_labor_time=30.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="Post-Weld VT Inspection",
        plpo_description_long="Visual Inspection of all welds per ASME Section V",
        plpo_control_key="QM01",
    ))
    op_num += 10

    # PT or MT (PT for non-ferrous, MT for ferrous)
    material = extraction.material_spec.upper()
    is_ferrous = any(kw in material for kw in ["STEEL", "IRON", "4140", "4340", "1018", "A36", "A516", "SA-"])
    nde_method = "MT (Magnetic Particle)" if is_ferrous else "PT (Liquid Penetrant)"

    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="INSPECT_MANUAL",
        description=f"NDE — {nde_method} inspection of all welds per ASME Section V. "
                    f"{'MT selected because material is ferrous.' if is_ferrous else 'PT selected because material is non-ferrous.'} "
                    "Performed AFTER PWHT to detect delayed hydrogen cracking.",
        setup_time_min=15.0,
        cycle_time_min=45.0,
        queue_time_min=30.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["MT yoke and particles" if is_ferrous else "PT kit (cleaner, penetrant, developer)"],
        fixtures="NDE station",
        quality_requirements=f"{nde_method} per ASME Section V. Acceptance per ASME Section VIII Div 1.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note=f"ASME SEC VIII — {nde_method} results must be accepted before proceeding.",
        outside_processing=True,
        vendor_type="NDT",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=15.0,
        plpo_machine_time=45.0,
        plpo_labor_time=45.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short=f"NDE — {nde_method.split('(')[0].strip()}",
        plpo_description_long=f"{nde_method} of all welds per ASME Section V, after PWHT",
        plpo_control_key="QM01",
    ))
    op_num += 10

    # Dimensional final inspection
    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="INSPECT_CMM",
        description="Dimensional Final Inspection — CMM or manual measurement of all critical dimensions per drawing. "
                    "Verify post-PWHT distortion is within tolerance.",
        setup_time_min=15.0,
        cycle_time_min=45.0,
        queue_time_min=60.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["CMM", "Micrometers", "Calipers", "Height gauge"],
        fixtures="CMM table / granite surface plate",
        quality_requirements="All dimensions per drawing. Record actuals on inspection report.",
        drawing_ref=drawing_ref,
        compliance_flag="NONE",
        compliance_note="",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="INSPECT_CMM",
        plpo_setup_time=15.0,
        plpo_machine_time=45.0,
        plpo_labor_time=45.0,
        plpo_queue_time=60.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="Dimensional Final Inspection",
        plpo_description_long="CMM dimensional inspection of all critical features post-PWHT",
        plpo_control_key="QM01",
    ))
    op_num += 10

    # Hydrostatic test
    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="INSPECT_MANUAL",
        description="Hydrostatic Test — pressurize to 1.3× MAWP (or per code) and hold for minimum 30 minutes. "
                    "Witness required. Record test pressure, hold time, and result.",
        setup_time_min=30.0,
        cycle_time_min=60.0,
        queue_time_min=60.0,
        wait_time_min=0.0,
        move_time_min=30.0,
        tooling=["Hydrostatic test pump", "Calibrated pressure gauge", "Safety barriers"],
        fixtures="Hydrostatic test cell",
        quality_requirements="Pressure hold at 1.3× MAWP for 30 min minimum. No leaks. No visible distortion.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note="ASME SEC VIII — Hydrostatic test. Authorized Inspector witness REQUIRED.",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=30.0,
        plpo_machine_time=60.0,
        plpo_labor_time=60.0,
        plpo_queue_time=60.0,
        plpo_move_time=30.0,
        plpo_wait_time=0.0,
        plpo_description_short="Hydrostatic Test",
        plpo_description_long="Hydrostatic test at 1.3× MAWP, 30 min hold, witness required",
        plpo_control_key="QM01",
    ))
    op_num += 10

    # Final inspection and nameplate
    ops.append(RouterOperation(
        op_number=f"{op_num:03d}",
        work_center="INSPECT_MANUAL",
        description="Final Inspection and Nameplate Stamping — complete final visual, verify all hold points signed off, "
                    "stamp ASME nameplate with MAWP, serial number, and manufacturer data.",
        setup_time_min=10.0,
        cycle_time_min=30.0,
        queue_time_min=30.0,
        wait_time_min=0.0,
        move_time_min=15.0,
        tooling=["Nameplate stamps", "Vibro-peen marker"],
        fixtures="Final inspection bench",
        quality_requirements="All hold points signed. Nameplate data correct. MDR complete.",
        drawing_ref=drawing_ref,
        compliance_flag="HOLD_POINT",
        compliance_note="ASME SEC VIII — Final inspection. AI witness. MDR must be complete.",
        plpo_op_number=f"{op_num:03d}",
        plpo_work_center="INSPECT_MANUAL",
        plpo_setup_time=10.0,
        plpo_machine_time=30.0,
        plpo_labor_time=30.0,
        plpo_queue_time=30.0,
        plpo_move_time=15.0,
        plpo_wait_time=0.0,
        plpo_description_short="Final Insp / Nameplate Stamping",
        plpo_description_long="Final inspection, nameplate stamping, MDR completion",
        plpo_control_key="QM01",
    ))
    op_num += 10

    return ops


def inject_nqa1_flags(ops: list[RouterOperation]) -> list[RouterOperation]:
    """Add NQA-1 requirement flags to all operations."""
    for op in ops:
        nqa_note = (
            "NQA-1 Requirements: Req 5 (documented instructions), "
            "Req 9 (qualified personnel for special processes), "
            "Req 10 (hold points in work documents), "
            "Req 17 (records retained minimum 3 years)."
        )
        if op.compliance_note:
            op.compliance_note += " | " + nqa_note
        else:
            op.compliance_note = nqa_note
        if op.compliance_flag == "NONE":
            op.compliance_flag = "WITNESS_POINT"
    return ops


def inject_structural_weld_points(
    ops: list[RouterOperation], drawing_ref: str
) -> list[RouterOperation]:
    """
    For structural weld compliance (AWS D1.1): inject pre-weld joint inspection
    witness point and ensure WPS reference on all weld operations.
    """
    updated = []
    for op in ops:
        wc = op.work_center.upper()
        if wc.startswith("WELDER"):
            if not any(
                u.work_center == "INSPECT_MANUAL"
                and "pre-weld" in u.description.lower()
                and u.op_number < op.op_number
                for u in updated
            ):
                pre_weld = RouterOperation(
                    op_number=op.op_number,
                    work_center="INSPECT_MANUAL",
                    description="Pre-Weld Joint Inspection — verify fit-up, joint prep, cleanliness per AWS D1.1.",
                    setup_time_min=5.0,
                    cycle_time_min=15.0,
                    queue_time_min=30.0,
                    move_time_min=15.0,
                    tooling=["Weld gauges", "Flashlight"],
                    fixtures="Welding station",
                    quality_requirements="Joint prep per WPS. Fit-up within AWS D1.1 tolerances.",
                    drawing_ref=drawing_ref,
                    compliance_flag="WITNESS_POINT",
                    compliance_note="AWS D1.1 — Pre-weld joint inspection. Inspector may witness.",
                    plpo_op_number=op.op_number,
                    plpo_work_center="INSPECT_MANUAL",
                    plpo_setup_time=5.0,
                    plpo_machine_time=15.0,
                    plpo_labor_time=15.0,
                    plpo_queue_time=30.0,
                    plpo_move_time=15.0,
                    plpo_description_short="Pre-Weld Joint Inspection",
                    plpo_description_long="Pre-weld joint inspection per AWS D1.1",
                    plpo_control_key="QM01",
                )
                updated.append(pre_weld)
            if "WPS" not in op.description:
                op.description += " — Record WPS number and welder qualification stamp."
            updated.append(op)
        else:
            updated.append(op)
    return updated
