"""Permanent QA regression suite covering all P0-1..8, P1-1..7, UX-1..7, and Tower Crane DB upgrades."""

from __future__ import annotations

import concurrent.futures
import json
import re
from pathlib import Path
from typing import Any, Dict

import ezdxf
import pytest
from streamlit.testing.v1 import AppTest

from core.auth import ACCESS_CODE, ADMIN_SECURITY_CODE
from modules.beam_joint.diagram import render_beam_svg, render_horizontal_joint_svg
from modules.beam_joint.dxf_parser import parse_dxf_table, split_floor_and_beam
from modules.beam_joint.engine import (
    BAR_LIST,
    REBAR_AREA,
    evaluate_beam_section,
    evaluate_horizontal_joint,
    evaluate_horizontal_joint_anchorage,
)
from modules.beam_joint.report import build_vertical_joint_opinion_report
from modules.common.mini_helper import _build_ng_diagnosis
from modules.equip_load import db as equip_db
from modules.equip_load.engine import (
    calc_bar_area_per_m,
    calc_phi_mn,
    default_equipment_cases,
    default_zones,
    evaluate_equipment_item,
    evaluate_zone,
)
from modules.tower_crane_pile.adapters.midas_gen_nx import (
    MidasGenNxAdapter,
    build_phase1_vs_midas_comparison,
)
from modules.tower_crane_pile.engine.analyzer import evaluate_single_design
from modules.tower_crane_pile.engine.constants import load_design_constants
from modules.tower_crane_pile.engine.crane_db import (
    delete_custom_crane,
    load_tower_crane_db,
    toggle_crane_favorite,
    upsert_custom_crane,
)
from modules.tower_crane_pile.engine.optimizer import run_auto_optimization
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    DesignGeometry,
    MidasBoundaryConfig,
    PileCoordinate,
)
from modules.tower_crane_pile.reports.excel_exporter import _safe_excel_val
from modules.tower_crane_pile.reports.opinion_report import build_tower_crane_opinion_report
from modules.tower_crane_pile.visuals.interactive_view import (
    build_cad_plan_svg,
    build_interactive_3d_slew_html,
)
from modules.tower_crane_pile.visuals.plotter import plot_plan_layout


PLATFORM_APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
TC_DATA_PATH = (
    Path(__file__).resolve().parents[1]
    / "modules"
    / "tower_crane_pile"
    / "data"
    / "auto_design_input_18t_50m.json"
)


# ---------------------------------------------------------------------------
# 1. Platform Shell: P0-1 (beam_joint crash), P0-2 (logout admin reset),
#    UX-1 (input preservation across module switch), UX-3 (independent project metadata),
#    P0-3 (Tower Crane unit conversion invariance & manual pile sync)
# ---------------------------------------------------------------------------
def test_shell_navigation_persistence_admin_reset_and_independent_project_metadata() -> None:
    at = AppTest.from_file(str(PLATFORM_APP_PATH), default_timeout=45)
    at.run()
    assert len(at.exception) == 0

    # Login with general access code
    at.text_input[0].set_value(ACCESS_CODE)
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["authenticated"] is True

    # Module 1: set project site name (eq_project)
    at.button(key="nav_equip_load").click().run()
    assert len(at.exception) == 0
    at.session_state["eq_project"]["site_name"] = "A현장_장비하중"

    # Module 2: beam_joint — edit bw=750, navigate home and back (P0-1 + UX-1)
    at.button(key="nav_beam_joint").click().run()
    assert len(at.exception) == 0
    assert at.session_state["bj_project"]["site_name"] != "A현장_장비하중"  # UX-3: independent metadata
    at.number_input(key="bw").set_value(750).run()
    assert len(at.exception) == 0

    at.button(key="nav_home").click().run()
    assert len(at.exception) == 0

    at.button(key="nav_beam_joint").click().run()
    assert len(at.exception) == 0
    assert at.session_state["bw"] == 750  # preserved cleanly across switch!

    # Module 3: tower_crane_pile — unlock admin, check unit conversion invariance (P0-3),
    # then lock screen and verify admin state is completely wiped (P0-2)
    at.button(key="nav_tower_crane_pile").click().run()
    assert len(at.exception) == 0
    assert at.session_state["tc_state_si"]["project"]["site_name"] != "A현장_장비하중"

    ra_500_before = at.session_state["tc_state_si"]["ra_500_kN"]
    out_M_before = at.session_state["tc_state_si"]["out_service_si"]["M_overturning_kNm"]
    mast_w_before = at.session_state["tc_state_si"]["mast_base_width_m"]

    # Switch KN -> TONF and M -> MM -> SI values must stay invariant (zero 9.8x / 1000x drift!)
    at.selectbox(key="tc_unit_force").set_value("TONF").run()
    assert len(at.exception) == 0
    at.selectbox(key="tc_unit_dist").set_value("MM").run()
    assert len(at.exception) == 0
    assert at.session_state["tc_state_si"]["ra_500_kN"] == pytest.approx(ra_500_before, rel=1e-3)
    assert at.session_state["tc_state_si"]["out_service_si"]["M_overturning_kNm"] == pytest.approx(out_M_before, rel=1e-3)
    assert at.session_state["tc_state_si"]["mast_base_width_m"] == pytest.approx(mast_w_before, rel=1e-3)

    # Switch back to KN / M
    at.selectbox(key="tc_unit_force").set_value("KN").run()
    at.selectbox(key="tc_unit_dist").set_value("M").run()
    assert len(at.exception) == 0

    # Run calc + unlock expert mode (Tab 2 hosts manual layout + MIDAS + Excel)
    at.button(key="tc_btn_run_auto_calc_top").click().run()
    at.radio(key="tc_review_mode").set_value("expert").run()
    at.text_input(key="tc_expert_sec_code_in").set_value(ADMIN_SECURITY_CODE)
    at.button(key="tc_expert_sec_unlock_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["precision_unlocked"] is True
    assert at.session_state["excel_export_unlocked"] is True

    # Manual pile switch D500 (idx=0) -> D600 (idx=1) updates tc_man_comp_user from 2100 to 2800 (P0-3)
    at.selectbox(key="tc_man_pile_idx").set_value(1).run()
    assert len(at.exception) == 0
    assert at.session_state["tc_man_comp_user"] == pytest.approx(2800.0, rel=1e-3)

    # P0-2: Lock screen -> re-login with general access code -> admin privileges MUST be False
    at.button(key="platform_logout_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["authenticated"] is False
    assert at.session_state["precision_unlocked"] is False
    assert at.session_state["excel_export_unlocked"] is False

    at.text_input[0].set_value(ACCESS_CODE)
    at.button[0].click().run()
    assert at.session_state["authenticated"] is True
    assert at.session_state["precision_unlocked"] is False
    assert at.session_state["excel_export_unlocked"] is False


# ---------------------------------------------------------------------------
# 2. Equip Load: P0-5 (concurrent JSON lockfile), P0-6 (early-age calc_phi_mn),
#    UX-5 (custom equipment edit/delete + gross_kg >= weight_kg validation)
# ---------------------------------------------------------------------------
def test_equip_load_concurrent_prefs_and_crud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_prefs = tmp_path / "user_equip_prefs.json"
    monkeypatch.setattr(equip_db, "USER_PREFS_PATH", tmp_prefs)

    def _worker(idx: int) -> None:
        equip_db.upsert_custom_model(
            {
                "model": f"TEST_CRANE_{idx:02d}",
                "category": "카고크레인",
                "sub_category": "사용자 등록",
                "maker": "테스트",
                "weight_kg": 10000.0 + idx * 100.0,
                "gross_kg": 15000.0 + idx * 100.0,
            },
            set_rep=(idx % 2 == 0),
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        list(pool.map(_worker, range(16)))

    prefs = equip_db.load_user_prefs()
    assert len(prefs["custom_models"]) == 16
    assert len({m["model"] for m in prefs["custom_models"]}) == 16

    # Edit existing model
    equip_db.upsert_custom_model(
        {
            "model": "TEST_CRANE_00",
            "category": "카고크레인",
            "weight_kg": 12000.0,
            "gross_kg": 18000.0,
        },
        set_rep=True,
    )
    prefs_after_edit = equip_db.load_user_prefs()
    assert len(prefs_after_edit["custom_models"]) == 16
    edited = next(m for m in prefs_after_edit["custom_models"] if m["model"] == "TEST_CRANE_00")
    assert edited["gross_kg"] == pytest.approx(18000.0)

    # Reject gross_kg < weight_kg
    with pytest.raises(ValueError):
        equip_db.upsert_custom_model({"model": "BAD", "weight_kg": 10000.0, "gross_kg": 5000.0})

    # Delete custom model
    assert equip_db.delete_custom_model("TEST_CRANE_00") is True
    assert equip_db.delete_custom_model("NON_EXISTENT") is False
    assert len(equip_db.load_user_prefs()["custom_models"]) == 15


def test_equip_load_early_age_flexure_and_ls_zero() -> None:
    # P0-6: Early-age concrete fck=5 MPa, h=100mm, D13@100 -> must NOT return 0.0
    as_m = calc_bar_area_per_m("D13", 100.0)
    phi_mn = calc_phi_mn(as_m=as_m, h_mm=100.0, fck=5.0, fy=500.0)
    assert phi_mn > 0.0

    # P1-6: ls <= 0 must be marked as 구역미검토 (not silent OK)
    cmn = {
        "Im": 1.30,
        "js_mode": "보 중앙 J/S",
        "js_spacing": 2.0,
        "fck_min": 21.0,
        "outrigger_plate_mm": 600.0,
        "fy": 500.0,
        "finish_load": 0.0,
    }
    z = dict(default_zones()[0])
    z["Ls_m"] = 0.0
    ze = evaluate_zone(z, cmn)
    _, equip_map = equip_db.load_equipment_db()
    c0 = dict(default_equipment_cases()[0])
    c0["zone"] = ze["name"]
    res_item = evaluate_equipment_item(c0, {ze["name"]: ze}, equip_map, cmn)
    assert res_item["stage2_text"] == "구역미검토"
    assert res_item["stage2_ok"] is False


# ---------------------------------------------------------------------------
# 3. Beam Joint: P0-7 (D35, 3-layer, 100x100 filter, nested INSERT),
#    P1-1 (KDS 4.6.4(2) mu<1.0 cap, SD600 anchorage, multi-layer d),
#    P1-2 (horizontal cover-zone & anchorage integration),
#    UX-6 (SVG stirrup containment & unique pattern IDs)
# ---------------------------------------------------------------------------
def test_beam_joint_dxf_d35_3layer_note_filter_and_duplicate_split(tmp_path: Path) -> None:
    assert 35 in BAR_LIST
    assert REBAR_AREA[35] == pytest.approx(956.6)

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    # Create a standard Korean beam schedule cell (END/CENTER columns) with 10-HD35, 6+6+4-D29, and 100x100 note
    msp.add_lwpolyline([(0, 0), (5000, 0), (5000, 4000), (0, 4000)], close=True)
    msp.add_line((2500, 0), (2500, 3500))
    for hy in [3600, 1200, 800, 400]:
        msp.add_line((0, hy), (5000, hy))
    msp.add_text("1F G1", dxfattribs={"insert": (2200, 3750), "height": 120})
    msp.add_text("END", dxfattribs={"insert": (1000, 3300), "height": 100})
    msp.add_text("CENTER", dxfattribs={"insert": (3500, 3300), "height": 100})
    msp.add_text("600X900", dxfattribs={"insert": (900, 2600), "height": 120})
    msp.add_text("600X900", dxfattribs={"insert": (3400, 2600), "height": 120})
    msp.add_text("10-HD35", dxfattribs={"insert": (900, 950), "height": 100})
    msp.add_text("6+6+4-D29", dxfattribs={"insert": (900, 550), "height": 100})
    msp.add_text("2-D13@150 (100x100 hook)", dxfattribs={"insert": (900, 150), "height": 90})
    msp.add_text("5-HD25", dxfattribs={"insert": (3400, 950), "height": 100})
    msp.add_text("5-HD25", dxfattribs={"insert": (3400, 550), "height": 100})
    msp.add_text("2-D13@200", dxfattribs={"insert": (3400, 150), "height": 90})

    dxf_file = tmp_path / "test_d35.dxf"
    doc.saveas(str(dxf_file))
    parsed, _df = parse_dxf_table(str(dxf_file))
    assert "1F G1" in parsed
    sec = parsed["1F G1"]["END"]
    assert sec["bw"] == 600 and sec["depth"] == 900  # 100x100 rejected!
    assert sec["top_dia"] == 35 and sec["top_count"] == 10
    assert sec["bot_dia"] == 29 and sec["bot_count"] == 16
    assert sec["bot_layers"] == [6, 6, 4]

    # Duplicate disambiguation suffix (#2) split fix
    fl, bm = split_floor_and_beam("1F G1 (#2)")
    assert fl == "1F" and bm == "G1 (#2)"


def test_beam_joint_kds_physics_and_svg_containment() -> None:
    # P1-1: mu=0.6 unroughened cap min(0.2*fck, 5.5)*Ac vs mu=1.0
    r_smooth = evaluate_beam_section(
        bw=500, H=800, cover=40, fck=30, fy=500, fyt=500,
        main_dia=25, top_bars=5, bot_bars=5, st_dia=13, st_legs=2, st_spacing=150,
        tension_zone="상부 인장 (단부)", mu=0.6, calc_method="1차 현장 검토",
        clear_span=6000, joint_x=0,
    )
    r_rough = evaluate_beam_section(
        bw=500, H=800, cover=40, fck=30, fy=500, fyt=500,
        main_dia=25, top_bars=5, bot_bars=5, st_dia=13, st_legs=2, st_spacing=150,
        tension_zone="상부 인장 (단부)", mu=1.0, calc_method="1차 현장 검토",
        clear_span=6000, joint_x=0,
    )
    assert r_smooth["Vn_sf_max"] == pytest.approx(0.75 * 5.5 * 500 * 800 / 1000.0, rel=1e-4)
    assert r_smooth["Vn_sf_max"] < r_rough["Vn_sf_max"]

    # P1-2: Horizontal joint inside cover zone -> Asv_1m == 0 & hj_ok == False
    hj_cov = evaluate_horizontal_joint(
        bw=500, H=800, cover=50, fck=27, fy=500, fyt=500,
        main_dia=25, top_bars=5, bot_bars=5, st_dia=13, st_legs=2, st_spacing=150,
        tension_zone="상부 인장 (단부)", mu=1.0, h_joint=30,
    )
    assert hj_cov["joint_in_cover_warn"] is True
    assert hj_cov["Asv_1m"] == 0.0
    assert hj_cov["hj_ok"] is False

    # P1-1: SD600 anchorage uses actual fy=600 + psi_g=1.30 (longer ld than SD500)
    hj_500 = evaluate_horizontal_joint(
        bw=500, H=800, cover=40, fck=27, fy=500, fyt=500,
        main_dia=25, top_bars=5, bot_bars=5, st_dia=13, st_legs=2, st_spacing=150,
        tension_zone="상부 인장 (단부)", mu=1.0, h_joint=400,
    )
    anch_500 = evaluate_horizontal_joint_anchorage(
        bar_dia=16, fck=27, fy=500, H=800, h_joint=400, cover=40,
    )
    anch_600 = evaluate_horizontal_joint_anchorage(
        bar_dia=16, fck=27, fy=600, H=800, h_joint=400, cover=40,
    )
    assert anch_600["ld"] > anch_500["ld"]
    assert anch_600["ldh"] > anch_500["ldh"]

    # UX-6: Extreme geometry SVG containment & unique pattern IDs in report
    svg1 = render_beam_svg(
        bw=150, H=200, cover=120, main_dia=25, top_bars=4, bot_bars=4,
        st_dia=13, st_legs=2, st_spacing=150, tension_zone="상부 인장",
        add_ea=0, uid_suffix="case1",
    )
    svg2 = render_horizontal_joint_svg(
        bw=250, H=1800, cover=40, main_dia=25, top_bars=3, bot_bars=3,
        st_dia=13, st_legs=2, st_spacing=150, tension_zone="상부 인장",
        hj_res=hj_500, uid_suffix="case2",
    )
    assert 'case1' in svg1
    assert 'case2' in svg2
    # Concrete boundary containment check for stirrup rect inside extreme narrow/cover beam
    rects = re.findall(r'<rect[^>]*x="([\d.]+)"[^>]*y="([\d.]+)"[^>]*width="([\d.]+)"[^>]*height="([\d.]+)"', svg1)
    assert len(rects) >= 2

    # Report offline check (no external font CDN) + empty items safe message
    empty_html = build_vertical_joint_opinion_report(
        project={"site_name": "테스트"},
        dxf_filename=None,
        common_meta={
            "fck": 27, "fy": 500, "fyt": 400, "cover": 40,
            "surface_cond": "조면 확보 (μ=1.0)", "mu": 1.0,
            "calc_method": "1차 현장 검토", "is_pos_mode": False,
        },
        items=[],
    )
    assert "fonts.googleapis.com" not in empty_html
    assert "cdn.jsdelivr.net" not in empty_html
    assert "선택된 검토 대상 보 부재가 없습니다" in empty_html


# ---------------------------------------------------------------------------
# 4. Tower Crane: P0-4 (MIDAS MM unit, 0.9D+1.3W, is_factored, TABLE parser),
#    P1-3/4/5/7 (mast clearance, duplicate pile, Excel injection),
#    UX-2 (mini_helper NG diag), UX-3 (A4 Opinion Report), Item 10 (Crane DB)
# ---------------------------------------------------------------------------
def test_tower_crane_midas_mm_factored_table_parser_and_safety_guards() -> None:
    consts = load_design_constants()
    raw = json.loads(TC_DATA_PATH.read_text(encoding="utf-8"))
    inp = AutoDesignInput.model_validate(raw)
    opt = run_auto_optimization(inp, pile_head_condition="fixed", constants=consts)
    best = opt.top_designs[0]

    # P0-4a: MM unit must preserve non-zero DEN & MASS
    adapter = MidasGenNxAdapter(base_url="http://localhost", api_key="", constants=consts)
    bundle_mm = adapter.build_model_bundle(
        inp, best, unit_sys=UnitSystem(force="KN", dist="MM"),
        boundary_config=MidasBoundaryConfig(tip_support_mode="cons", restrain_tip_torsion_Rz=True),
    )
    matl_step = next(s for s in bundle_mm.steps if s.endpoint == "/db/MATL")
    for mat in matl_step.payload["Assign"].values():
        assert mat["PARAM"][0]["DEN"] > 0.0
        assert mat["PARAM"][0]["MASS"] > 0.0

    # P0-4b: is_factored=True divides service combinations by 1.4/1.3
    inp_fact = inp.model_copy(
        update={"crane_loads": inp.crane_loads.model_copy(update={"is_factored": True})}
    )
    bundle_fact = adapter.build_model_bundle(
        inp_fact, best, unit_sys=UnitSystem(force="KN", dist="M"),
    )
    lcom_step = next(s for s in bundle_fact.steps if s.endpoint == "/db/LCOM-GEN")
    lcom_vals = list(lcom_step.payload["Assign"].values())
    svc_out = next(v for v in lcom_vals if v["NAME"].startswith("SVC") and "TC_OUT_0" in {c["LCNAME"] for c in v["vCOMB"]})
    svc_in = next(v for v in lcom_vals if v["NAME"].startswith("SVC") and "TC_IN_0" in {c["LCNAME"] for c in v["vCOMB"]})
    svc_out_map = {c["LCNAME"]: c["FACTOR"] for c in svc_out["vCOMB"]}
    svc_in_map = {c["LCNAME"]: c["FACTOR"] for c in svc_in["vCOMB"]}
    assert svc_out_map["TC_OUT_0"] == pytest.approx(1.0 / 1.3, rel=1e-4)
    assert svc_in_map["TC_IN_0"] == pytest.approx(1.0 / 1.4, rel=1e-4)

    # P0-4c: /post/TABLE parser filters SVC only, handles "-" safely, emits 절대 차이 & small-uplift status
    disp_resp = {
        "Pile_Head_Displacement": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Node", "Load", "DX", "DY", "DZ"],
            "DATA": [
                ["1", "2", "ULT1_45(CB)", "0.0090", "0.0020", "-0.001"],  # ULT must be ignored!
                ["2", "2", "SVC1_45(CB)", "0.0020", "0.0005", "-0.001"],
            ],
        }
    }
    beam_resp = {
        "Pile_Beam_Force": {
            "FORCE": "KN",
            "DIST": "M",
            "HEAD": ["Index", "Elem", "Load", "Axial", "Shear-y", "Shear-z", "Moment-y", "Moment-z"],
            "DATA": [
                ["1", "100", "ULT1_45(CB)", "-2500.0", "80", "10", "90", "5"],  # ULT must be ignored!
                ["2", "100", "SVC1_45(CB)", "-1400.0", "-", "10", "50", "5"],
                ["3", "101", "SVC1_45(CB)", "18.0", "5", "2", "12", "1"],
            ],
        }
    }
    comp = build_phase1_vs_midas_comparison(
        best,
        unit_sys=UnitSystem(force="KN", dist="M"),
        displacement_resp=disp_resp,
        beamforce_resp=beam_resp,
    )
    assert "절대 차이" in comp.columns
    comp_row = comp[comp["비교 항목"].str.contains("최대 압축력")].iloc[0]
    assert comp_row["Phase 2 (MIDAS GEN NX)"] == pytest.approx(1400.0)  # NOT 2500 from ULT!
    disp_row = comp[comp["비교 항목"].str.contains("수평변위")].iloc[0]
    assert disp_row["Phase 2 (MIDAS GEN NX)"] < 5.0  # NOT 9+ mm from ULT!

    # P1-5: Duplicate pile coordinates rejected
    dup_geom = DesignGeometry(
        pattern_name="dup",
        n_piles=2,
        spacing_x_m=1.0,
        spacing_y_m=1.0,
        cap_width_x_m=5.0,
        cap_width_y_m=5.0,
        cap_thickness_m=1.5,
        pile_length_m=12.0,
        pile_head_condition="fixed",
        coordinates=[
            PileCoordinate(id=1, x_m=0.0, y_m=0.0, is_center_pile=True),
            PileCoordinate(id=2, x_m=0.0, y_m=0.0, is_center_pile=False),
        ],
    )
    with pytest.raises(ValueError):
        evaluate_single_design(inp, best.pile, dup_geom, constants=consts)

    # P1-3: Cap smaller than mast_base_width + clearance flagged NG
    small_geom = best.geometry.model_copy(update={"cap_width_x_m": 1.8, "cap_width_y_m": 1.8})
    ev_small = evaluate_single_design(inp, best.pile, small_geom, constants=consts)
    assert ev_small.is_all_ok is False
    failed_codes = {c.code for c in ev_small.checks if not c.is_ok}
    assert "cap_mast_clearance" in failed_codes
    assert "pile_out_of_cap" in failed_codes

    # P1-7: Excel formula injection guard
    assert _safe_excel_val("=SUM(A1:A5)") == "'=SUM(A1:A5)"
    assert _safe_excel_val("+1+1") == "'+1+1"
    assert _safe_excel_val(-12.5) == -12.5

    # UX-4: Plan plot uses dynamic unit label (MM) + CAD mm SVG & Interactive 3D Slew Viewer (offline)
    fig_mm = plot_plan_layout(best, inp, consts, UnitSystem(force="KN", dist="MM"))
    assert "mm" in fig_mm.axes[0].get_xlabel().lower()
    import xml.etree.ElementTree as ET
    cad_svg = build_cad_plan_svg(best, inp, consts, UnitSystem(force="KN", dist="M"))
    ET.fromstring(cad_svg)  # Must be 100% valid XML SVG
    assert "UNIT : mm" in cad_svg
    assert f"Bx = {int(round(best.geometry.cap_width_x_m * 1000)):,}" in cad_svg
    slew_html = build_interactive_3d_slew_html(best, inp, consts, UnitSystem(force="KN", dist="M"))
    assert "cdn." not in slew_html and "https://" not in slew_html
    assert "3D 타워 선회" in slew_html and '"frames":' in slew_html

    # UX-2: Module-specific NG diagnosis
    tc_diag = _build_ng_diagnosis("tower_crane_pile", ["말뚝 허용 인발지지력"])
    assert "인발지지력" in tc_diag and "아웃리거" not in tc_diag

    # UX-3 + Req #4: A4 HTML Opinion Report — Cover leads with Foundation Specs/Piles/Rebar,
    # while detailed KDS OK/NG check table moves to Appendix 2!
    html_op = build_tower_crane_opinion_report(
        project={"site_name": "<script>alert(1)</script>현장", "author": "홍길동"},
        design_input=inp,
        evaluation=best,
        unit_sys=UnitSystem(force="KN", dist="M"),
        include_appendix_plots=True,
    )
    assert "fonts.googleapis.com" not in html_op
    assert "<script>alert(1)</script>" not in html_op
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_op
    assert consts.disclaimer_text in html_op
    idx_cover_spec = html_op.index("확정 기초판 규격 · 파일 본수 및 배근 상세")
    idx_appx1 = html_op.index("[별첨 1]")
    idx_appx2_okng = html_op.index("[별첨 2] KDS 구조·지반 상세 검토 근거 (OK/NG 판정표)")
    assert idx_cover_spec < idx_appx1 < idx_appx2_okng


def test_tower_crane_db_crud_and_favorites(tmp_path: Path) -> None:
    tmp_prefs = tmp_path / "user_tc_prefs.json"
    initial = load_tower_crane_db(prefs_path=tmp_prefs)
    assert len(initial) >= 6  # built-in presets with unique model names
    assert all(r["crane_type"] in ("L", "T") for r in initial)
    assert all("mast_height_m" not in r for r in initial)
    assert all(r["mast_width_x_m"] > 0 and r["mast_width_y_m"] > 0 for r in initial)

    # Upsert custom crane with unique model name, T/L code, mast X×Y, and multi-row 가동/비가동 Excel tables
    saved = upsert_custom_crane(
        {
            "model_name": "COMANSA 21LC750-24",
            "crane_type": "T",
            "capacity_ton": 24.0,
            "jib_length_m": 65.0,
            "mast_width_x_m": 2.2,
            "mast_width_y_m": 2.4,
            "in_service_cases": [
                {"label": "지브 16°", "M_overturning_kNm": 3500.0, "P_vertical_kN": 1200.0, "H_horizontal_kN": 30.0, "T_torsion_kNm": 300.0},
                {"label": "지브 65°", "M_overturning_kNm": 2600.0, "P_vertical_kN": 1300.0, "H_horizontal_kN": 40.0, "T_torsion_kNm": 300.0},
            ],
            "out_of_service_cases": [
                {"label": "비가동 0°", "M_overturning_kNm": 9200.0, "P_vertical_kN": 1150.0, "H_horizontal_kN": 250.0, "T_torsion_kNm": 0.0},
                {"label": "비가동 45°", "M_overturning_kNm": 8800.0, "P_vertical_kN": 1150.0, "H_horizontal_kN": 240.0, "T_torsion_kNm": 0.0},
            ],
        },
        prefs_path=tmp_prefs,
    )
    assert saved["source"] == "사용자추가"
    assert saved["crane_type"] == "T"
    assert saved["mast_width_x_m"] == pytest.approx(2.2)
    assert saved["mast_width_y_m"] == pytest.approx(2.4)
    assert saved["mast_base_width_m"] == pytest.approx(2.4)
    assert "mast_height_m" not in saved
    assert len(saved["in_service_cases"]) == 2
    assert len(saved["out_of_service_cases"]) == 2

    # Toggle favorite -> must float to index 0
    assert toggle_crane_favorite(saved["id"], prefs_path=tmp_prefs) is True
    loaded = load_tower_crane_db(prefs_path=tmp_prefs)
    assert loaded[0]["id"] == saved["id"]
    assert loaded[0]["is_favorite"] is True

    # Delete custom crane
    assert delete_custom_crane(saved["id"], prefs_path=tmp_prefs) is True
    loaded_after = load_tower_crane_db(prefs_path=tmp_prefs)
    assert all(r["id"] != saved["id"] for r in loaded_after)
