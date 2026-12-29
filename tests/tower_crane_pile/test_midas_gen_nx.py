"""Phase 2 tests: MIDAS GEN NX REST API Dry-Run builder, unit scaling, /db/CONS, /db/FRLS, /db/LCOM-GEN, /post/TABLE parser."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from modules.tower_crane_pile.adapters.midas_gen_nx import (
    MidasGenNxAdapter,
    SpreadMidasConfig,
    build_phase1_vs_midas_comparison,
    build_spread_midas_report_context,
    build_spread_phase1_vs_midas_comparison,
    compute_phc_vertical_spring_kv,
    default_spread_kv_kN_per_m3,
    evaluate_spread_fem_add_rebar,
    parse_post_table_response,
)
from modules.tower_crane_pile.engine.constants import load_design_constants
from modules.tower_crane_pile.engine.optimizer import run_auto_optimization
from modules.tower_crane_pile.engine.spread_footing import (
    SpreadFootingGeometry,
    SpreadSoilConfig,
    evaluate_spread_footing,
)
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput, MidasBoundaryConfig


DATA_PATH = Path(__file__).resolve().parents[2] / "modules" / "tower_crane_pile" / "data" / "auto_design_input_18t_50m.json"


@pytest.fixture(scope="module")
def default_input() -> AutoDesignInput:
    with DATA_PATH.open("r", encoding="utf-8") as fp:
        return AutoDesignInput.model_validate(json.load(fp))


def _step_map(bundle) -> dict[str, dict]:
    return {s.endpoint: s.payload for s in bundle.steps}


def test_dry_run_model_generation_units_and_core_endpoints(default_input: AutoDesignInput) -> None:
    """Verify selected UnitSystem propagates identically to /db/UNIT and all downstream endpoints."""
    opt = run_auto_optimization(default_input, pile_head_condition="fixed")
    best = opt.top_designs[0]
    adapter = MidasGenNxAdapter()

    # Test with TONF & MM to confirm non-default unit conversion across every payload
    us = UnitSystem(force="TONF", dist="MM")
    bc = MidasBoundaryConfig(
        tip_support_mode="spring",
        tip_vertical_spring_SDz_kN_per_m=50000.0,
        shaft_vertical_spring_SDz_kN_per_m=5000.0,
        restrain_tip_torsion_Rz=True,
    )
    bundle = adapter.build_model_bundle(default_input, best, unit_sys=us, boundary_config=bc)
    smap = _step_map(bundle)

    # 1. /db/UNIT matches official keys (FORCE, DIST, HEAT, TEMPER)
    assert smap["/db/UNIT"] == {
        "Assign": {"1": {"FORCE": "TONF", "DIST": "MM", "HEAT": "KJ", "TEMPER": "C"}}
    }

    # 2. /db/MATL uses P_TYPE=2 Isotropic user material converted to TONF/MM²
    mat1 = smap["/db/MATL"]["Assign"]["1"]
    assert mat1["TYPE"] == "USER"
    assert mat1["PARAM"][0]["P_TYPE"] == 2
    assert mat1["PARAM"][0]["ELAST"] == pytest.approx(us.MPa_to_stress(best.pile.Ep_MPa), rel=1e-4)

    # 3. /db/SECT uses DBUSER Pipe ("P") with vSIZE=[D, tw, 0, ...] in MM
    sect1 = smap["/db/SECT"]["Assign"]["1"]
    assert sect1["SECTTYPE"] == "DBUSER"
    assert sect1["SECT_BEFORE"]["SHAPE"] == "P"
    assert sect1["SECT_BEFORE"]["DATATYPE"] == 2
    assert sect1["SECT_BEFORE"]["SECT_I"]["vSIZE"][0] == pytest.approx(best.pile.diameter_m * 1000.0)
    assert sect1["SECT_BEFORE"]["SECT_I"]["vSIZE"][1] == pytest.approx(best.pile.thickness_m * 1000.0)

    # 4. /db/THIK uses VALUE with T_IN in MM
    thik1 = smap["/db/THIK"]["Assign"]["1"]
    assert thik1["TYPE"] == "VALUE"
    assert thik1["bINOUT"] is False
    assert thik1["T_IN"] == pytest.approx(best.geometry.cap_thickness_m * 1000.0)

    # 5. /db/BODF assigns -Z self-weight to DL
    assert smap["/db/BODF"]["Assign"]["1"] == {"LCNAME": "DL", "GROUP_NAME": "", "FV": [0, 0, -1]}

    # 6. Tip spring mode + Rz restraint -> tip NSPR has nonzero SDz, CONS has "0000010"
    tip_nid = str(bundle.pile_tip_node_ids[0])
    tip_sdr = smap["/db/NSPR"]["Assign"][tip_nid]["ITEMS"][0]["SDR"]
    assert tip_sdr[2] == pytest.approx(us.kN_per_m_to_spring(50000.0), rel=1e-4)
    assert smap["/db/CONS"]["Assign"][tip_nid]["ITEMS"][0]["CONSTRAINT"] == "0000010"

    # 7. Fixed head -> /db/FRLS must NOT be emitted
    assert "/db/FRLS" not in smap

    # 8. /db/LCOM-GEN generates all YAML service + ultimate combinations for 0° and 45°
    consts = load_design_constants()
    expected_lcom_count = 2 * (len(consts.service_load_factors) + len(consts.ultimate_load_factors))
    assert len(smap["/db/LCOM-GEN"]["Assign"]) == expected_lcom_count
    first_lcom = smap["/db/LCOM-GEN"]["Assign"]["1"]
    assert first_lcom["ACTIVE"] == "ACTIVE"
    assert first_lcom["iTYPE"] == 0
    assert first_lcom["vCOMB"][0]["ANAL"] == "ST"

    # 9. Dry-Run JSON serializes cleanly
    parsed_back = json.loads(bundle.to_dry_run_json())
    assert parsed_back["meta"]["unit_system"]["FORCE"] == "TONF"
    assert parsed_back["post_table_requests"]["DISPLACEMENTG"]["Argument"]["UNIT"] == {
        "FORCE": "TONF",
        "DIST": "mm",
    }


def test_pinned_head_emits_frls_and_cons_dz_mode_zeros_tip_spring(
    default_input: AutoDesignInput,
) -> None:
    """Requirement #6 & #7: Pinned head emits /db/FRLS FLAG_I='0000110'; CONS Dz mode emits '0010010'."""
    opt = run_auto_optimization(default_input, pile_head_condition="pinned")
    best = opt.top_designs[0]
    adapter = MidasGenNxAdapter()
    bc = MidasBoundaryConfig(
        tip_support_mode="cons",
        tip_vertical_spring_SDz_kN_per_m=50000.0,
        restrain_tip_torsion_Rz=True,
    )
    bundle = adapter.build_model_bundle(
        default_input,
        best,
        unit_sys=UnitSystem(force="KN", dist="M"),
        boundary_config=bc,
    )
    smap = _step_map(bundle)

    # /db/CONS must restrain Dz + Rz -> "0010010", and tip NSPR SDz must be 0
    for tip_nid in bundle.pile_tip_node_ids:
        assert smap["/db/CONS"]["Assign"][str(tip_nid)]["ITEMS"][0]["CONSTRAINT"] == "0010010"
        assert smap["/db/NSPR"]["Assign"][str(tip_nid)]["ITEMS"][0]["SDR"][2] == 0.0

    # /db/FRLS must release My, Mz on i-Node of topmost beam element of every pile
    assert "/db/FRLS" in smap
    frls_assign = smap["/db/FRLS"]["Assign"]
    assert len(frls_assign) == best.geometry.n_piles
    for top_eid in bundle.pile_top_beam_elem_ids:
        item = frls_assign[str(top_eid)]["ITEMS"][0]
        assert item["bVALUE"] is False
        assert item["FLAG_I"] == "0000110"
        assert item["VALUE_I"] == [0, 0, 0, 0, 0, 0, 0]
        assert item["FLAG_J"] == "0000000"
        assert item["VALUE_J"] == [0, 0, 0, 0, 0, 0, 0]


def test_post_table_head_data_parser_and_phase1_vs_midas_comparison(
    default_input: AutoDesignInput,
) -> None:
    """Requirement #9: Parse official /post/TABLE HEAD/DATA string-array response and compare vs Phase 1."""
    opt = run_auto_optimization(default_input, pile_head_condition="fixed")
    best = opt.top_designs[0]

    # Simulated official MIDAS GEN NX /post/TABLE responses (string DATA arrays, HEAD with Index)
    mock_disp_resp = {
        "Pile_Head_Displacement": {
            "FORCE": "KN",
            "DIST": "mm",
            "HEAD": ["Index", "Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"],
            "DATA": [
                ["1", "10", "SVC_out_of_service_compression_45(CB)", "1.500", "1.500", "-4.200", "0.0001", "0.0001", "0.0"],
                ["2", "11", "SVC_out_of_service_compression_45(CB)", "1.450", "1.450", "0.600", "0.0001", "0.0001", "0.0"],
            ],
        }
    }
    mock_comp_val = round(best.governing_max_comp_kN * 0.99, 1)
    mock_bf_resp = {
        "Pile_Beam_Force": {
            "FORCE": "KN",
            "DIST": "m",
            "HEAD": ["Index", "Elem", "Load", "Part", "Axial", "Shear-y", "Shear-z", "Torsion", "Moment-y", "Moment-z"],
            "DATA": [
                ["1", "1", "SVC_out_of_service_compression_45(CB)", "I[10]", f"{-mock_comp_val:.1f}", "37.0", "37.0", "0.0", "62.0", "62.0"],
                ["2", "25", "SVC_out_of_service_uplift_check_45(CB)", "I[11]", "140.5", "35.0", "35.0", "0.0", "-55.0", "55.0"],
            ],
        }
    }

    df_disp, u_disp = parse_post_table_response(mock_disp_resp)
    assert u_disp == UnitSystem(force="KN", dist="MM")
    assert df_disp["DX"].dtype.kind == "f"
    assert df_disp["DX"].iloc[0] == pytest.approx(1.5)

    comp_df = build_phase1_vs_midas_comparison(
        evaluation=best,
        unit_sys=UnitSystem(force="KN", dist="M"),
        displacement_resp=mock_disp_resp,
        beamforce_resp=mock_bf_resp,
    )
    assert len(comp_df) == 5
    row_comp = comp_df.loc[comp_df["비교 항목"] == "말뚝 최대 압축력"].iloc[0]
    row_up = comp_df.loc[comp_df["비교 항목"] == "말뚝 최대 인발력 (Uplift)"].iloc[0]
    row_disp = comp_df.loc[comp_df["비교 항목"] == "말뚝 두부 최대 수평변위"].iloc[0]

    assert row_comp["Phase 2 (MIDAS GEN NX)"] == pytest.approx(mock_comp_val)
    assert row_up["Phase 2 (MIDAS GEN NX)"] == pytest.approx(140.5)
    assert row_disp["Phase 2 (MIDAS GEN NX)"] == pytest.approx(1.5 * (2.0**0.5), rel=1e-3)
    assert row_comp["검토 상태"] == "정합 (≤10%)"


def test_default_midas_tip_mode_is_cons_and_spring_mode_uses_kds_kv_formula(
    default_input: AutoDesignInput,
) -> None:
    """Verify default tip mode is 'cons' (Dz+Rz) and spring mode auto-computes Kv = a*(Ep*Ap/L)."""
    opt = run_auto_optimization(default_input, pile_head_condition="fixed")
    best = opt.top_designs[0]
    adapter = MidasGenNxAdapter()

    # 1. Default boundary_config -> tip_support_mode == 'cons', all vertical springs 0, CONS == '0010010'
    bundle_default = adapter.build_model_bundle(default_input, best)
    assert bundle_default.boundary_config.tip_support_mode == "cons"
    smap_def = _step_map(bundle_default)
    for tip_nid in bundle_default.pile_tip_node_ids:
        assert smap_def["/db/CONS"]["Assign"][str(tip_nid)]["ITEMS"][0]["CONSTRAINT"] == "0010010"
        assert smap_def["/db/NSPR"]["Assign"][str(tip_nid)]["ITEMS"][0]["SDR"][2] == 0.0

    # 2. Spring mode with tip_vertical_spring_SDz=None -> auto-computes KDS Kv = (0.014*(L/D)+0.72)*Ep*Ap/L
    a_exp = 0.014 * (best.geometry.pile_length_m / best.pile.diameter_m) + 0.72
    kv_exp = a_exp * (best.pile.Ep_MPa * 1000.0 * best.pile.area_m2 / best.geometry.pile_length_m)
    a_calc, kv_calc = compute_phc_vertical_spring_kv(best.pile, best.geometry.pile_length_m)
    assert a_calc == pytest.approx(a_exp, abs=1e-4)
    assert kv_calc == pytest.approx(kv_exp, rel=1e-4)

    bundle_spring = adapter.build_model_bundle(
        default_input,
        best,
        unit_sys=UnitSystem(force="KN", dist="M"),
        boundary_config=MidasBoundaryConfig(tip_support_mode="spring", restrain_tip_torsion_Rz=True),
    )
    smap_sp = _step_map(bundle_spring)
    tip_nid = str(bundle_spring.pile_tip_node_ids[0])
    assert smap_sp["/db/NSPR"]["Assign"][tip_nid]["ITEMS"][0]["SDR"][2] == pytest.approx(kv_exp, rel=1e-4)
    assert smap_sp["/db/CONS"]["Assign"][tip_nid]["ITEMS"][0]["CONSTRAINT"] == "0000010"


def test_spread_footing_midas_bundle_comp_springs_polygon_and_comparison(
    default_input: AutoDesignInput,
) -> None:
    """Verify spread footing MIDAS bundle: exact tributary area, COMP Dz- springs, concurrent BODF/CNLD, polygon mesh & parser."""
    soil = SpreadSoilConfig(allowable_bearing_kPa=300.0, friction_coeff_mu=0.45)
    geom = SpreadFootingGeometry(cap_width_x_m=8.0, cap_width_y_m=8.0, cap_thickness_m=1.6)
    inp_16 = default_input.model_copy(
        update={
            "design_constraints": default_input.design_constraints.model_copy(
                update={"include_conservative_16_combo": True}
            )
        }
    )
    ev = evaluate_spread_footing(inp_16, soil, geom)
    adapter = MidasGenNxAdapter()
    kv_def = default_spread_kv_kN_per_m3(300.0)
    assert kv_def == pytest.approx(36000.0)

    cfg = SpreadMidasConfig(kv_kN_per_m3=kv_def, kh_ratio_of_kv=0.25, spring_type="COMP", mesh_size_m=0.80)
    us = UnitSystem(force="KN", dist="M")
    bundle = adapter.build_spread_model_bundle(inp_16, ev, unit_sys=us, spread_config=cfg)
    smap = _step_map(bundle)

    # 1. Exact tributary area conservation: sum(A_i) == 8.0 * 8.0 = 64.0 m²
    assert bundle.total_area_m2 == pytest.approx(64.0, rel=1e-6)
    assert sum(bundle.node_tributary_areas_m2.values()) == pytest.approx(64.0, rel=1e-5)

    # 2. COMP mode emits 2 spring items per node: LINEAR horizontal + COMP Dz(-) (DIR=5)
    sample_nid = str(bundle.footing_node_ids[0])
    items = smap["/db/NSPR"]["Assign"][sample_nid]["ITEMS"]
    assert len(items) == 2
    assert items[0]["TYPE"] == "LINEAR"
    assert items[0]["SDR"][2] == 0.0
    assert items[1]["TYPE"] == "COMP"
    assert items[1]["DIR"] == 5
    assert items[1]["STIFF"] == pytest.approx(kv_def * bundle.node_tributary_areas_m2[int(sample_nid)], rel=1e-4)

    # 3. Concurrent STLD + BODF + CNLD include service (4) + ultimate (3+2)*2 = 10 cases (with 1.2D+1.6TC)
    assert len(bundle.service_lc_names) == 4
    assert len(bundle.ultimate_lc_names) == 10
    assert len(smap["/db/STLD"]["Assign"]) == 14
    assert len(smap["/db/BODF"]["Assign"]) == 14
    assert len(smap["/db/LCOM-GEN"]["Assign"]) == 2  # ENV_SVC, ENV_ULT

    # 4. Dry-Run JSON serializes cleanly
    parsed = json.loads(bundle.to_dry_run_json())
    assert parsed["meta"]["foundation_type"] == "spread_footing"
    assert parsed["post_table_requests"]["DISPLACEMENTG"]["Argument"]["LOAD_CASE_NAMES"][0].endswith("(ST)")

    # 5. Irregular L-shaped polygon footing masks out cutout elements cleanly
    l_poly = [(-4.0, -4.0), (4.0, -4.0), (4.0, 1.0), (1.0, 1.0), (1.0, 4.0), (-4.0, 4.0)]
    geom_poly = SpreadFootingGeometry(
        cap_width_x_m=8.0,
        cap_width_y_m=8.0,
        cap_thickness_m=1.6,
        cap_polygon_xy_m=l_poly,
    )
    ev_poly = evaluate_spread_footing(default_input, soil, geom_poly)
    bundle_poly = adapter.build_spread_model_bundle(default_input, ev_poly, unit_sys=us, spread_config=cfg)
    # L-shape area = 8*8 - 3*3 = 55.0 m²
    assert bundle_poly.total_area_m2 == pytest.approx(55.0, abs=0.5)
    assert sum(bundle_poly.node_tributary_areas_m2.values()) == pytest.approx(bundle_poly.total_area_m2, rel=1e-5)

    # 6. /post/TABLE comparison parser converts DZ settlement into bearing pressure q = kv * dz and contact ratio
    n0, n1 = bundle.footing_node_ids[0], bundle.footing_node_ids[1]
    mock_disp = {
        "Spread_Footing_Displacement": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"],
            "DATA": [
                [str(n0), "SVC_OUT_45(ST)", "0.0", "0.0", "-0.005", "0", "0", "0"],  # q = 36000*0.005 = 180 kPa
                [str(n1), "SVC_OUT_45(ST)", "0.0", "0.0", "0.001", "0", "0", "0"],   # uplift (non-contact)
            ],
        }
    }
    mock_pf = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Elem", "Load", "Mxx", "Myy"],
            "DATA": [["1", "ULT1_45(ST)", "420.5", "380.0"]],
        }
    }
    comp_df = build_spread_phase1_vs_midas_comparison(
        evaluation=ev,
        kv_kN_per_m3=kv_def,
        node_tributary_areas_m2={n0: 1.0, n1: 1.0},
        unit_sys=us,
        displacement_resp=mock_disp,
        plateforce_resp=mock_pf,
    )
    row_q = comp_df.loc[comp_df["비교 항목"] == "최대 지반 접지압 (q_max)"].iloc[0]
    row_ct = comp_df.loc[comp_df["비교 항목"] == "최소 유효 접지율 (비가동 포함)"].iloc[0]
    row_m = comp_df.loc[comp_df["비교 항목"] == "기초판 단위폭 최대 휨모멘트 (Mu/m)"].iloc[0]
    assert row_q["Phase 2 (MIDAS Plate+Spring)"] == pytest.approx(180.0, rel=1e-3)
    assert row_ct["Phase 2 (MIDAS Plate+Spring)"] == pytest.approx(50.0, rel=1e-3)
    assert row_m["Phase 2 (MIDAS Plate+Spring)"] == pytest.approx(420.5, rel=1e-3)

    # 7. 8-direction load mode generates 8 angles (0..315 deg) for every service & ultimate combo
    cfg_8dir = SpreadMidasConfig(
        kv_kN_per_m3=kv_def,
        kh_ratio_of_kv=0.25,
        spring_type="COMP",
        mesh_size_m=0.80,
        load_angle_mode="8dir",
    )
    bundle_8 = adapter.build_spread_model_bundle(default_input, ev_poly, unit_sys=us, spread_config=cfg_8dir)
    assert len(bundle_8.service_lc_names) == 16  # 2 service states × 8 directions
    assert len(bundle_8.ultimate_lc_names) == 24  # 3 KDS ultimate combos × 8 directions
    assert "SVC_OUT_225" in bundle_8.service_lc_names
    assert "ULT1_315" in bundle_8.ultimate_lc_names

    # 8. PLATEFORCEUL 2nd-stage FEM ADD rebar design (Wood-Armer + central zone detection)
    center_eid = min(
        bundle.elem_centers_xy_m.keys(),
        key=lambda e: bundle.elem_centers_xy_m[e][0] ** 2 + bundle.elem_centers_xy_m[e][1] ** 2,
    )
    mock_pf_high = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Elem", "Load", "Mxx", "Myy", "Mxy"],
            "DATA": [
                # High local bottom Mxx (+2500 kN·m/m + |200| Mxy = 2700) -> exceeds base D22@200, triggers ADD rebar!
                [str(center_eid), "ULT2_45(ST)", "2500.0", "400.0", "200.0"],
                # Mild top tension (-200 kN·m/m)
                [str(center_eid), "ULT3_45(ST)", "-200.0", "-100.0", "0.0"],
            ],
        }
    }
    add_df, add_sum = evaluate_spread_fem_add_rebar(
        design_input=inp_16,
        evaluation=ev,
        plateforce_resp=mock_pf_high,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        use_wood_armer=True,
    )
    assert add_sum["has_results"] is True
    assert add_sum["any_add_needed"] is True
    row_bx = add_df.loc[add_df["검토 면 (방향)"] == "하부 X방향 (Mxx+)"].iloc[0]
    row_by = add_df.loc[add_df["검토 면 (방향)"] == "하부 Y방향 (Myy+)"].iloc[0]
    assert row_bx["FEM Mu* (kN·m/m)"] == pytest.approx(2700.0, rel=1e-3)
    assert "중앙 주열대" in str(row_bx["지배 요소 / 영역"])
    assert row_bx["판정"] == "ADD 보강"
    assert "+D" in str(row_bx["2차 FEM 보강근 (ADD)"])
    assert row_by["판정"] == "OK"

    # 9. Duplicate HEAD column names in PLATEFORCEUL must not raise pandas to_numeric TypeError
    dup_pf = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Node", "Mxx", "Myy", "Mxy", "Mxx", ""],
            "DATA": [
                ["1", str(center_eid), "ULT2_45(ST)", "Center", "450.0", "320.0", "40.0", "450.0", ""],
            ],
        }
    }
    df_dup, _ = parse_post_table_response(dup_pf)
    assert list(df_dup.columns).count("Mxx") == 1
    assert "Mxx_2" in df_dup.columns
    add_df_dup, _ = evaluate_spread_fem_add_rebar(
        design_input=inp_16,
        evaluation=ev,
        plateforce_resp=dup_pf,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
    )
    assert add_df_dup.loc[add_df_dup["검토 면 (방향)"] == "하부 X방향 (Mxx+)"].iloc[0]["FEM Mu* (kN·m/m)"] == pytest.approx(490.0, rel=1e-3)

    # 10. Mast 4-corner leg load distribution: zero concentrated nodal moments (MX=MY=MZ=0) & exact 6-DOF equilibrium
    assert len(bundle.mast_leg_node_ids) == 4
    node_map = smap["/db/NODE"]["Assign"]
    cnld_map = smap["/db/CNLD"]["Assign"]
    mx_w, my_w = inp_16.crane_loads.effective_mast_dims_m()
    for leg_nid in bundle.mast_leg_node_ids:
        nd = node_map[str(leg_nid)]
        assert abs(abs(float(nd["X"])) - 0.5 * mx_w) < 1e-6
        assert abs(abs(float(nd["Y"])) - 0.5 * my_w) < 1e-6

    # Check static equilibrium of distributed CNLD forces for SVC_OUT_0 and SVC_OUT_45
    out_case = inp_16.crane_loads.active_out_of_service_cases()[0]
    m_eff_svc = abs(out_case.M_overturning_kNm) + abs(out_case.H_horizontal_kN) * geom.cap_thickness_m
    for ang_deg, lc_check in ((0.0, "SVC_OUT_0"), (45.0, "SVC_OUT_45")):
        import math as _math

        rad_c = _math.radians(ang_deg)
        sum_fx = sum_fy = sum_fz = sum_mx = sum_my = sum_mz = 0.0
        for nid_str, entry in cnld_map.items():
            x_n = float(node_map[nid_str]["X"])
            y_n = float(node_map[nid_str]["Y"])
            for it in entry["ITEMS"]:
                if it["LCNAME"] != lc_check:
                    continue
                assert it["MX"] == 0.0 and it["MY"] == 0.0 and it["MZ"] == 0.0
                fx_i, fy_i, fz_i = float(it["FX"]), float(it["FY"]), float(it["FZ"])
                sum_fx += fx_i
                sum_fy += fy_i
                sum_fz += fz_i
                sum_mx += y_n * fz_i
                sum_my += -x_n * fz_i
                sum_mz += x_n * fy_i - y_n * fx_i
        assert sum_fx == pytest.approx(abs(out_case.H_horizontal_kN) * _math.cos(rad_c), abs=1e-3)
        assert sum_fy == pytest.approx(abs(out_case.H_horizontal_kN) * _math.sin(rad_c), abs=1e-3)
        assert sum_fz == pytest.approx(-out_case.P_vertical_kN, abs=1e-3)
        assert sum_mx == pytest.approx(-m_eff_svc * _math.sin(rad_c), rel=1e-5, abs=1e-3)
        assert sum_my == pytest.approx(m_eff_svc * _math.cos(rad_c), rel=1e-5, abs=1e-3)
        assert sum_mz == pytest.approx(out_case.T_torsion_kNm, abs=1e-3)

    # 11. PLATEFORCEUL Center-row filtering ignores nodal corner singularity spikes & matches KDS column-strip Mu/m
    pf_with_nodal_spike = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Node", "Mxx", "Myy", "Mxy"],
            "DATA": [
                ["1", str(center_eid), "ULT2_0(ST)", "Center", "745.0", "520.0", "30.0"],
                ["2", str(center_eid), "ULT2_0(ST)", "45", "9399.33", "6100.0", "800.0"],
            ],
        }
    }
    comp_spike_df = build_spread_phase1_vs_midas_comparison(
        evaluation=ev,
        kv_kN_per_m3=kv_def,
        node_tributary_areas_m2=bundle.node_tributary_areas_m2,
        unit_sys=us,
        displacement_resp=mock_disp,
        plateforce_resp=pf_with_nodal_spike,
    )
    row_m_sp = comp_spike_df.loc[comp_spike_df["비교 항목"] == "기초판 단위폭 최대 휨모멘트 (Mu/m)"].iloc[0]
    assert row_m_sp["Phase 2 (MIDAS Plate+Spring)"] == pytest.approx(745.0, rel=1e-3)
    expected_kds_band_mu = max(
        ev.cap_result.Mu_bot_x_kNm / ev.geometry.cap_width_y_m,
        ev.cap_result.Mu_bot_y_kNm / ev.geometry.cap_width_x_m,
    )
    assert row_m_sp["Phase 1 (강체 2D 무인장)"] == pytest.approx(expected_kds_band_mu, abs=1e-2)

    add_spike_df, _ = evaluate_spread_fem_add_rebar(
        design_input=inp_16,
        evaluation=ev,
        plateforce_resp=pf_with_nodal_spike,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        use_wood_armer=True,
    )
    assert add_spike_df.loc[add_spike_df["검토 면 (방향)"] == "하부 X방향 (Mxx+)"].iloc[0]["FEM Mu* (kN·m/m)"] == pytest.approx(775.0, rel=1e-3)

    # 12. Offset + rotated mast (dx=0.6m, dy=-0.4m, angle=35 deg): exact rotated leg nodes & global 6-DOF equilibrium
    geom_rot = SpreadFootingGeometry(
        cap_width_x_m=8.0,
        cap_width_y_m=8.0,
        cap_thickness_m=1.6,
        mast_offset_x_m=0.6,
        mast_offset_y_m=-0.4,
        mast_angle_deg=35.0,
    )
    assert geom_rot.has_mast_ecc_or_rotation is True
    ev_rot = evaluate_spread_footing(default_input, soil, geom_rot)
    assert ev_rot.governing_q_max_kPa > ev.governing_q_max_kPa  # Mast eccentricity increases peak bearing pressure
    cfg_rot = SpreadMidasConfig(kv_kN_per_m3=kv_def, kh_ratio_of_kv=0.25, spring_type="COMP", mesh_size_m=0.50, load_angle_mode="8dir")
    bundle_rot = adapter.build_spread_model_bundle(default_input, ev_rot, unit_sys=us, spread_config=cfg_rot)
    smap_rot = _step_map(bundle_rot)
    assert len(bundle_rot.mast_leg_node_ids) == 4
    n_map_rot = smap_rot["/db/NODE"]["Assign"]
    c_map_rot = smap_rot["/db/CNLD"]["Assign"]
    out_rot = default_input.crane_loads.active_out_of_service_cases()[0]
    m_eff_rot = abs(out_rot.M_overturning_kNm) + abs(out_rot.H_horizontal_kN) * geom_rot.cap_thickness_m
    sum_fx = sum_fy = sum_fz = sum_mx = sum_my = sum_mz = 0.0
    for nid_str, entry in c_map_rot.items():
        x_n = float(n_map_rot[nid_str]["X"])
        y_n = float(n_map_rot[nid_str]["Y"])
        for it in entry["ITEMS"]:
            if it["LCNAME"] != "SVC_OUT_0":
                continue
            assert it["MX"] == 0.0 and it["MY"] == 0.0 and it["MZ"] == 0.0
            fx_i, fy_i, fz_i = float(it["FX"]), float(it["FY"]), float(it["FZ"])
            sum_fx += fx_i
            sum_fy += fy_i
            sum_fz += fz_i
            sum_mx += (y_n - geom_rot.mast_offset_y_m) * fz_i
            sum_my += -(x_n - geom_rot.mast_offset_x_m) * fz_i
            sum_mz += (x_n - geom_rot.mast_offset_x_m) * fy_i - (y_n - geom_rot.mast_offset_y_m) * fx_i
    assert sum_fx == pytest.approx(abs(out_rot.H_horizontal_kN), abs=1e-3)
    assert sum_fy == pytest.approx(0.0, abs=1e-3)
    assert sum_fz == pytest.approx(-out_rot.P_vertical_kN, abs=1e-3)
    assert sum_mx == pytest.approx(0.0, abs=1e-3)
    assert sum_my == pytest.approx(m_eff_rot, rel=1e-5, abs=1e-3)
    assert sum_mz == pytest.approx(out_rot.T_torsion_kNm, abs=1e-3)

    # 13. Fixing-angle patch distribution spreads each leg load onto adjacent nodes while conserving 6-DOF equilibrium
    assert len(c_map_rot) > 4

    # 14. PLATEFORCEUL center-row detection handles Node="0", blank "", and nodal-only element-average fallback
    pf_zero_center = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Node", "Mxx", "Myy", "Mxy"],
            "DATA": [
                ["1", str(center_eid), "ULT2_0(ST)", "0", "710.0", "500.0", "25.0"],
                ["2", str(center_eid), "ULT2_0(ST)", "45", "1600.0", "1400.0", "200.0"],
            ],
        }
    }
    add_zero_df, add_zero_sum = evaluate_spread_fem_add_rebar(
        design_input=inp_16,
        evaluation=ev,
        plateforce_resp=pf_zero_center,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        use_wood_armer=True,
    )
    assert add_zero_df.loc[add_zero_df["검토 면 (방향)"] == "하부 X방향 (Mxx+)"].iloc[0]["FEM Mu* (kN·m/m)"] == pytest.approx(735.0, rel=1e-3)
    assert "중심" in add_zero_sum["pf_filter_mode"]

    pf_nodal_only = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Node", "Mxx", "Myy", "Mxy"],
            "DATA": [
                ["1", str(center_eid), "ULT2_45(ST)", "101", "1400.0", "1400.0", "200.0"],
                ["2", str(center_eid), "ULT2_45(ST)", "102", "600.0", "600.0", "200.0"],
                ["3", str(center_eid), "ULT2_45(ST)", "118", "600.0", "600.0", "200.0"],
                ["4", str(center_eid), "ULT2_45(ST)", "117", "600.0", "600.0", "200.0"],
            ],
        }
    }
    add_avg_df, add_avg_sum = evaluate_spread_fem_add_rebar(
        design_input=inp_16,
        evaluation=ev,
        plateforce_resp=pf_nodal_only,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        use_wood_armer=True,
    )
    # Average of [1400, 600, 600, 600] = 800 + |200| Mxy = 1000.0 kN·m/m
    assert add_avg_df.loc[add_avg_df["검토 면 (방향)"] == "하부 X방향 (Mxx+)"].iloc[0]["FEM Mu* (kN·m/m)"] == pytest.approx(1000.0, rel=1e-3)
    assert "평균" in add_avg_sum["pf_filter_mode"]

    # 15. Multi-element 2D mesh Design-Strip averaging (KDS 14 20 70 4.2.2.1):
    # A narrow single-element top spike (445 kN·m/m on 1 element, 150 kN·m/m on remaining elements in same x-cut)
    # averages across the KDS effective band (< D13@300 capacity ~304 kN·m/m) -> no false ADD rebar triggered!
    first_xc = next(iter(bundle.elem_centers_xy_m.values()))[0]
    same_cut_eids = [eid for eid, (xc, _) in bundle.elem_centers_xy_m.items() if abs(xc - first_xc) < 1e-4]
    assert len(same_cut_eids) >= 6
    strip_rows = []
    for idx_e, eid_s in enumerate(same_cut_eids):
        mxx_v = "-445.0" if idx_e == len(same_cut_eids) // 2 else "-150.0"
        strip_rows.append([str(idx_e + 1), str(eid_s), "ULT3_45(ST)", "Center", mxx_v, "0.0", "0.0"])
    pf_multi_strip = {
        "Spread_Footing_Plate_Force_UL": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Node", "Mxx", "Myy", "Mxy"],
            "DATA": strip_rows,
        }
    }
    add_strip_df, add_strip_sum = evaluate_spread_fem_add_rebar(
        design_input=default_input,
        evaluation=ev,
        plateforce_resp=pf_multi_strip,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        use_wood_armer=True,
    )
    row_tx = add_strip_df.loc[add_strip_df["검토 면 (방향)"] == "상부 X방향 (Mxx-)"].iloc[0]
    assert float(row_tx["FEM Mu* (kN·m/m)"]) < 260.0
    assert row_tx["판정"] == "OK"
    assert add_strip_sum["any_add_needed"] is False

    # 16. MIDAS GEN NX contour extraction + report context + A4 opinion report Appendix 3 integration
    from modules.tower_crane_pile.reports.spread_opinion_report import build_spread_opinion_report
    from modules.tower_crane_pile.visuals.spread_view import build_spread_midas_contour_pack_svgs

    midas_ctx = build_spread_midas_report_context(
        design_input=default_input,
        evaluation=ev,
        bundle=bundle,
        displacement_resp=mock_disp,
        plateforce_resp=pf_multi_strip,
        unit_sys=us,
        use_wood_armer=True,
    )
    assert midas_ctx["has_results"] is True
    assert midas_ctx["contour_data"]["has_bearing"] is True
    assert midas_ctx["contour_data"]["has_moments"] is True
    assert 45 in midas_ctx["contour_data"]["available_angles_deg"]
    assert "45" in midas_ctx["contour_data"]["by_angle"]
    assert midas_ctx["final_rebar"]["any_add_needed"] is False

    svgs_pack = build_spread_midas_contour_pack_svgs(
        evaluation=ev,
        design_input=default_input,
        contour_data=midas_ctx["contour_data"],
        unit_sys=us,
        mode="envelope",
    )
    assert svgs_pack["bearing_svg"] and "<svg" in svgs_pack["bearing_svg"]
    assert svgs_pack["bot_moment_svg"] and "<svg" in svgs_pack["bot_moment_svg"]
    assert svgs_pack["top_moment_svg"] and "<svg" in svgs_pack["top_moment_svg"]
    assert "포락" in (svgs_pack.get("mode_note") or "")

    svgs_ang45 = build_spread_midas_contour_pack_svgs(
        evaluation=ev,
        design_input=default_input,
        contour_data=midas_ctx["contour_data"],
        unit_sys=us,
        mode="angle",
        angle_deg=45,
    )
    assert svgs_ang45["top_moment_svg"] and "θ=45°" in svgs_ang45["top_moment_svg"]

    html_rep = build_spread_opinion_report(
        project={"site_name": "테스트 현장"},
        design_input=default_input,
        evaluation=ev,
        unit_sys=us,
        midas_context=midas_ctx,
        adopt_midas_rebar=True,
        include_midas_appendix=True,
    )
    assert "[별첨 3]" in html_rep
    assert "MIDAS GEN NX 2차 FEM 검증 반영" in html_rep
    assert "그림 3. 지반 접지압" in html_rep
    assert "그림 4. 하부 휨모멘트" in html_rep
    assert "setFemCtMode" in html_rep
    assert "width:calc(100% * 40 / 144);" in html_rep
    assert "width:calc(100% * 28 / 144);" in html_rep
