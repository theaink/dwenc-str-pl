"""[모듈 3] 타워크레인 PHC 말뚝기초 자동 최적 설계 · 타워 기종 DB · A4 의견서 · MIDAS GEN NX 연동."""

from __future__ import annotations

from datetime import datetime
import hashlib
from html import escape
import json
from pathlib import Path
from typing import Any, Dict, List, Literal

import pandas as pd
import streamlit as st

from core.auth import (
    is_admin_unlocked,
    lock_admin_mode,
    unlock_admin_mode,
    verify_admin_security_code,
)
from core.kds_store import render_kds_reference_viewer
from core.layout import ModuleLayout
from core.theme import (
    render_html_preview,
    render_input_panel_header,
    render_page_header,
    render_section_header,
    render_topbar,
)
from modules.common.mini_helper import render_mini_helper
from modules.tower_crane_pile.adapters.midas_gen_nx import (
    MidasGenNxAdapter,
    build_phase1_vs_midas_comparison,
    compute_phc_vertical_spring_kv,
)
from modules.tower_crane_pile.engine.analyzer import evaluate_single_design, format_combo_label_ko
from modules.tower_crane_pile.engine.constants import DesignConstants, TipBearingPreset, load_design_constants
from modules.tower_crane_pile.engine.crane_db import (
    CRANE_TYPE_LABELS,
    delete_custom_crane,
    format_crane_type_label,
    load_tower_crane_db,
    normalize_crane_type,
    toggle_crane_favorite,
    upsert_custom_crane,
)
from modules.tower_crane_pile.engine.optimizer import (
    PATTERN_ORDER,
    build_soil_profile_with_tip_bearing,
    generate_pattern_coordinates_from_half_spans,
    resolve_lateral_model_pile_length,
    run_auto_optimization,
)
from modules.tower_crane_pile.engine.units import DistUnitCode, ForceUnitCode, UnitSystem
from modules.tower_crane_pile.project_io import (
    apply_project_payload_to_session,
    build_project_filename,
    parse_tc_project_json,
    serialize_tc_project_json,
)
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    CandidatePile,
    DesignGeometry,
    ExtraColumnLoad,
    MidasBoundaryConfig,
    OptimizationResult,
    PileCoordinate,
    SingleDesignEvaluation,
    polygon_area_and_centroid,
)
from modules.tower_crane_pile.reports.excel_exporter import generate_excel_report
from modules.tower_crane_pile.reports.opinion_report import (
    build_tower_crane_opinion_report,
    default_tc_opinion_notes_text,
    default_tc_opinion_summary_text,
)
from modules.tower_crane_pile.engine.spread_footing import (
    SpreadFootingEvaluation,
    SpreadSoilConfig,
    run_spread_auto_optimization,
)
from modules.tower_crane_pile.spread_ui import (
    render_spread_expert_workspace,
    render_spread_opinion_report_tab,
    render_spread_step2_results,
)

_TOP_REBAR_MODE_OPTIONS: list[tuple[str, str]] = [
    ("slab_d13_300", "내수압슬래브 연동: D13@300 (부족 시 자동 보강)"),
    ("slab_d10_300", "내수압슬래브 연동: D10@300 (부족 시 자동 보강)"),
    ("auto_min", "자동 최소 배근 (표준 @300/@200 우선)"),
]
_TOP_REBAR_LABEL_BY_CODE: dict[str, str] = dict(_TOP_REBAR_MODE_OPTIONS)
_TOP_REBAR_CODE_BY_LABEL: dict[str, str] = {lbl: code for code, lbl in _TOP_REBAR_MODE_OPTIONS}
from modules.tower_crane_pile.visuals.cad_sketchpad import render_cad_polygon_sketchpad
from modules.tower_crane_pile.visuals.interactive_view import (
    build_cad_plan_svg,
    build_combined_plan_and_3d_html,
    build_interactive_3d_slew_html,
    build_lateral_fem_svg,
)


DEFAULT_JSON_PATH = Path(__file__).resolve().parent / "data" / "auto_design_input_18t_50m.json"


def _load_default_raw_dict() -> dict:
    with DEFAULT_JSON_PATH.open("r", encoding="utf-8") as fp:
        return json.load(fp)


def _init_tc_state_si(consts: DesignConstants) -> Dict[str, Any]:
    """SI(kN, m, kN·m) 정규 기준 상태 초기화 — 모듈 전환 및 단위 변경 시 수치 무손실 보존."""
    if "tc_state_si" in st.session_state and isinstance(st.session_state["tc_state_si"], dict):
        s_exist = st.session_state["tc_state_si"]
        s_exist.setdefault("foundation_mode", "pile")
        s_exist.setdefault("spread_soil_preset_key", "weathered_soil_300")
        s_exist.setdefault("spread_qa_kPa", 300.0)
        s_exist.setdefault("spread_mu", float(consts.spread_footing_design.default_friction_coeff_mu))
        s_exist.setdefault("spread_apply_buoyancy", False)
        s_exist.setdefault("spread_gw_depth_m", 0.0)
        s_exist.setdefault("spread_man_bx", 8.5)
        s_exist.setdefault("spread_man_by", 8.5)
        s_exist.setdefault("spread_man_hc", 1.6)
        s_exist.setdefault(
            "bottom_cover_mm",
            float(consts.spread_footing_design.default_bottom_cover_mm)
            if s_exist.get("foundation_mode") == "spread"
            else float(consts.pile_cap_design.default_bottom_cover_mm),
        )
        s_exist.setdefault("top_cover_mm", float(consts.pile_cap_design.default_top_cover_mm))
        s_exist.setdefault("fy_small", float(consts.pile_cap_design.default_fy_small_MPa))
        s_exist.setdefault("include_16_combo", False)
        return s_exist

    default_raw = _load_default_raw_dict()
    cl_def = default_raw["crane_loads"]
    dc_def = default_raw["design_constraints"]
    phc_cat = consts.phc_pile_catalog
    tip_presets = consts.tip_bearing_presets
    default_tip = next((tp.label for tp in tip_presets if tp.key == "weathered_rock_1m"), tip_presets[0].label)
    soil_presets = consts.soil_presets
    default_soil = next((p.label for p in soil_presets if p.key == "medium"), soil_presets[0].label)

    state_si: Dict[str, Any] = {
        "unit_force": consts.midas_options.default_force_unit,
        "unit_dist": consts.midas_options.default_dist_unit,
        "use_d500": True,
        "use_d600": True,
        "ra_500_kN": float(phc_cat.specs["PHC_D500"].default_allowable_compression_kN),
        "ra_600_kN": float(phc_cat.specs["PHC_D600"].default_allowable_compression_kN),
        "pile_length_m": float(consts.analysis_options.default_lateral_fem_length_m),
        "tip_preset_label": default_tip,
        "head_cond": consts.analysis_options.default_pile_head_condition,
        "input_mode": "제원표 직접 입력 (M, V, H, Mt)",
        "selected_crane_id": "builtin_luffing_18t_50m",
        "crane_model_label": "HKTC 18T-50L (표준 기본)",
        "proj_name": str(default_raw["project_info"]["name"]),
        "is_factored": bool(cl_def["is_factored"]),
        "mast_width_x_m": float(cl_def["mast_base_width_m"]),
        "mast_width_y_m": float(cl_def["mast_base_width_m"]),
        "mast_base_width_m": float(cl_def["mast_base_width_m"]),
        "in_service_cases_si": [
            {
                "label": "대표 가동",
                "M_overturning_kNm": float(cl_def["in_service"]["M_overturning_kNm"]),
                "P_vertical_kN": float(cl_def["in_service"]["P_vertical_kN"]),
                "H_horizontal_kN": float(cl_def["in_service"]["H_horizontal_kN"]),
                "T_torsion_kNm": float(cl_def["in_service"]["T_torsion_kNm"]),
            }
        ],
        "out_service_cases_si": [
            {
                "label": "태풍/비가동",
                "M_overturning_kNm": float(cl_def["out_of_service"]["M_overturning_kNm"]),
                "P_vertical_kN": float(cl_def["out_of_service"]["P_vertical_kN"]),
                "H_horizontal_kN": float(cl_def["out_of_service"]["H_horizontal_kN"]),
                "T_torsion_kNm": float(cl_def["out_of_service"]["T_torsion_kNm"]),
            }
        ],
        "out_service_si": {
            "label": "태풍/비가동",
            "M_overturning_kNm": float(cl_def["out_of_service"]["M_overturning_kNm"]),
            "P_vertical_kN": float(cl_def["out_of_service"]["P_vertical_kN"]),
            "H_horizontal_kN": float(cl_def["out_of_service"]["H_horizontal_kN"]),
            "T_torsion_kNm": float(cl_def["out_of_service"]["T_torsion_kNm"]),
        },
        "max_cap_w": float(dc_def["max_cap_width_m"]),
        "min_cap_h": float(dc_def["min_cap_thickness_m"]),
        "max_cap_h": float(dc_def["max_cap_thickness_m"]),
        "fck": float(dc_def["fck_MPa"]),
        "fy": float(dc_def["fy_MPa"]),
        "fy_small": float(consts.pile_cap_design.default_fy_small_MPa),
        "include_16_combo": False,
        "max_sp": float(dc_def["max_pile_spacing_m"]),
        "use_custom_disp": False,
        "allow_disp": 15.0,
        "apply_lambda_s": bool(consts.pile_cap_design.apply_shear_size_effect_lambda_s),
        "top_rebar_mode": "slab_d13_300",
        "soil_preset": default_soil,
        "custom_kh": 20000.0,
        "use_multilayer": False,
        "man_pile_idx": 0,
        "man_comp_kN": float(phc_cat.specs["PHC_D500"].default_allowable_compression_kN),
        "man_bx": 6.5,
        "man_by": 6.5,
        "man_hc": 1.8,
        "man_preset_pat": PATTERN_ORDER[0][0],
        # 지내력기초 (직접기초) 모드 상태
        "foundation_mode": "pile",
        "spread_soil_preset_key": "weathered_soil_300",
        "spread_qa_kPa": 300.0,
        "spread_mu": float(consts.spread_footing_design.default_friction_coeff_mu),
        "spread_apply_buoyancy": False,
        "spread_gw_depth_m": 0.0,
        "spread_man_bx": 8.5,
        "spread_man_by": 8.5,
        "spread_man_hc": 1.6,
        "bottom_cover_mm": float(consts.pile_cap_design.default_bottom_cover_mm),
        "top_cover_mm": float(consts.pile_cap_design.default_top_cover_mm),
        # 타워크레인 모듈 전용 독립 문서정보 (보 이어치기·장비하중과 자동 공유하지 않음)
        "project": {
            "site_name": "(현장명 입력)",
            "author": "㈜대우건설 건축기술팀",
            "reviewer": "㈜대우건설 건축기술팀",
            "contact": "T : 02-2288-2788",
            "review_date": datetime.now().strftime("%Y-%m-%d"),
        },
    }
    st.session_state["tc_state_si"] = state_si
    st.session_state["tc_last_unit"] = (state_si["unit_force"], state_si["unit_dist"])
    st.session_state["tc_multi_jib_ver"] = 0
    return state_si


def _push_si_to_unit_widgets(state_si: Dict[str, Any], us: UnitSystem, force_overwrite: bool = False) -> None:
    """SI 백업 상태를 현재 단위계(us) 위젯 키로 투영 (force_overwrite=True 시 단위 전환 즉시 환산)."""
    mw_x = float(state_si.get("mast_width_x_m", state_si.get("mast_base_width_m", 2.0)))
    mw_y = float(state_si.get("mast_width_y_m", mw_x))
    state_si.setdefault("mast_width_x_m", mw_x)
    state_si.setdefault("mast_width_y_m", mw_y)
    if "out_service_cases_si" not in state_si or not state_si["out_service_cases_si"]:
        state_si["out_service_cases_si"] = [dict(state_si["out_service_si"])]

    converted_map: Dict[str, Any] = {
        "tc_unit_force": us.force,
        "tc_unit_dist": us.dist,
        "tc_use_d500": bool(state_si["use_d500"]),
        "tc_use_d600": bool(state_si["use_d600"]),
        "tc_ra_500": round(us.kN_to_force(float(state_si["ra_500_kN"])), 2),
        "tc_ra_600": round(us.kN_to_force(float(state_si["ra_600_kN"])), 2),
        "tc_pile_len_m": float(state_si["pile_length_m"]),
        "tc_tip_preset_sel": state_si["tip_preset_label"],
        "tc_head_cond": state_si["head_cond"],
        "tc_input_mode": state_si["input_mode"],
        "tc_proj_name": state_si["proj_name"],
        "tc_is_factored": bool(state_si["is_factored"]),
        "tc_mast_wx": round(us.m_to_dist(mw_x), 3),
        "tc_mast_wy": round(us.m_to_dist(mw_y), 3),
        "tc_max_cap_w": float(state_si["max_cap_w"]),
        "tc_min_cap_h": float(state_si["min_cap_h"]),
        "tc_max_cap_h": float(state_si["max_cap_h"]),
        "tc_fck": float(state_si["fck"]),
        "tc_fy": float(state_si["fy"]),
        "tc_fy_small": float(state_si.get("fy_small", 500.0)),
        "tc_inc_16_combo": bool(state_si.get("include_16_combo", False)),
        "tc_max_sp": float(state_si["max_sp"]),
        "tc_use_custom_disp": bool(state_si["use_custom_disp"]),
        "tc_allow_disp": float(state_si["allow_disp"]),
        "tc_apply_lambda_s": bool(state_si.get("apply_lambda_s", False)),
        "tc_top_rebar_mode_lbl": _TOP_REBAR_LABEL_BY_CODE.get(
            str(state_si.get("top_rebar_mode", "slab_d13_300")),
            _TOP_REBAR_MODE_OPTIONS[0][1],
        ),
        "tc_soil_preset": state_si["soil_preset"],
        "tc_custom_kh": float(state_si["custom_kh"]),
        "tc_use_multilayer": bool(state_si["use_multilayer"]),
        "tc_man_comp_user": round(us.kN_to_force(float(state_si["man_comp_kN"])), 2),
        "tc_man_bx": float(state_si["man_bx"]),
        "tc_man_by": float(state_si["man_by"]),
        "tc_man_hc": float(state_si["man_hc"]),
        "tc_man_preset_pat": state_si["man_preset_pat"],
        "tc_sp_qa_user": round(us.kPa_to_bearing(float(state_si.get("spread_qa_kPa", 300.0))), 2),
        "tc_sp_mu": float(state_si.get("spread_mu", 0.50)),
        "tc_sp_buoy": bool(state_si.get("spread_apply_buoyancy", False)),
        "tc_sp_gw_m": float(state_si.get("spread_gw_depth_m", 0.0)),
        "tc_bot_cover_mm": float(state_si.get("bottom_cover_mm", 150.0)),
        "tc_top_cover_mm": float(state_si.get("top_cover_mm", 50.0)),
    }
    for wk, val in converted_map.items():
        if force_overwrite or (wk not in st.session_state):
            st.session_state[wk] = val


def _apply_crane_preset_to_state(rec: Dict[str, Any], state_si: Dict[str, Any], us: UnitSystem) -> None:
    """타워 기종 DB 레코드를 현재 SI 상태 및 입력 위젯에 1-클릭 즉시 반영."""
    in_cases = [dict(c) for c in rec.get("in_service_cases", [])]
    if not in_cases:
        in_cases = [{"label": "대표 가동", "M_overturning_kNm": 4200.0, "P_vertical_kN": 1250.0, "H_horizontal_kN": 110.0, "T_torsion_kNm": 350.0}]
    out_cases = [dict(c) for c in rec.get("out_of_service_cases", [])]
    if not out_cases:
        out_c = dict(rec.get("out_of_service") or {})
        out_cases = [{
            "label": str(out_c.get("label") or "태풍/비가동"),
            "M_overturning_kNm": float(out_c.get("M_overturning_kNm", 6200.0)),
            "P_vertical_kN": float(out_c.get("P_vertical_kN", 1100.0)),
            "H_horizontal_kN": float(out_c.get("H_horizontal_kN", 210.0)),
            "T_torsion_kNm": float(out_c.get("T_torsion_kNm", 0.0)),
        }]
    gov_out = max(out_cases, key=lambda c: abs(c["M_overturning_kNm"]))

    mw_x = float(rec.get("mast_width_x_m", rec.get("mast_base_width_m", 2.0)))
    mw_y = float(rec.get("mast_width_y_m", mw_x))
    state_si["selected_crane_id"] = rec["id"]
    state_si["crane_model_label"] = rec["model_name"]
    state_si["proj_name"] = rec["model_name"]
    state_si["is_factored"] = bool(rec.get("is_factored", False))
    state_si["mast_width_x_m"] = mw_x
    state_si["mast_width_y_m"] = mw_y
    state_si["mast_base_width_m"] = max(mw_x, mw_y)
    state_si["in_service_cases_si"] = in_cases
    state_si["out_service_cases_si"] = out_cases
    state_si["out_service_si"] = dict(gov_out)
    state_si["input_mode"] = "제원표 직접 입력 (M, V, H, Mt)"
    st.session_state["tc_multi_jib_ver"] = st.session_state.get("tc_multi_jib_ver", 0) + 1
    _push_si_to_unit_widgets(state_si, us, force_overwrite=True)


def _handle_unit_change_if_needed(state_si: Dict[str, Any]) -> UnitSystem:
    """단위계 변경 감지 시 이전 단위의 위젯 수치를 SI로 보존 후 새 단위로 정확 환산 (P0-3 해결)."""
    prev_f, prev_d = st.session_state.get("tc_last_unit", (state_si["unit_force"], state_si["unit_dist"]))
    cur_f: ForceUnitCode = st.session_state.get("tc_unit_force", state_si["unit_force"])
    cur_d: DistUnitCode = st.session_state.get("tc_unit_dist", state_si["unit_dist"])

    if (cur_f, cur_d) != (prev_f, prev_d):
        old_us = UnitSystem(force=prev_f, dist=prev_d)
        if "tc_ra_500" in st.session_state:
            state_si["ra_500_kN"] = old_us.force_to_kN(float(st.session_state["tc_ra_500"]))
        if "tc_ra_600" in st.session_state:
            state_si["ra_600_kN"] = old_us.force_to_kN(float(st.session_state["tc_ra_600"]))
        if "tc_mast_wx" in st.session_state:
            state_si["mast_width_x_m"] = old_us.dist_to_m(float(st.session_state["tc_mast_wx"]))
        if "tc_mast_wy" in st.session_state:
            state_si["mast_width_y_m"] = old_us.dist_to_m(float(st.session_state["tc_mast_wy"]))
        state_si["mast_base_width_m"] = max(
            float(state_si.get("mast_width_x_m", 2.0)),
            float(state_si.get("mast_width_y_m", 2.0)),
        )
        if "tc_man_comp_user" in st.session_state:
            state_si["man_comp_kN"] = old_us.force_to_kN(float(st.session_state["tc_man_comp_user"]))
        if "tc_sp_qa_user" in st.session_state and state_si.get("foundation_mode") == "spread":
            qa_conv = old_us.bearing_to_kPa(float(st.session_state["tc_sp_qa_user"]))
            if qa_conv > 1e-3:
                state_si["spread_qa_kPa"] = qa_conv

        new_us = UnitSystem(force=cur_f, dist=cur_d)
        state_si["unit_force"] = cur_f
        state_si["unit_dist"] = cur_d
        st.session_state["tc_last_unit"] = (cur_f, cur_d)
        st.session_state["tc_multi_jib_ver"] = st.session_state.get("tc_multi_jib_ver", 0) + 1
        _push_si_to_unit_widgets(state_si, new_us, force_overwrite=True)
        return new_us

    us = UnitSystem(force=cur_f, dist=cur_d)
    _push_si_to_unit_widgets(state_si, us, force_overwrite=False)
    return us


def _render_disclaimer_banner(text: str) -> None:
    st.markdown(
        f'<div style="background:var(--color-warning-bg); border:1px solid rgba(217, 119, 6, 0.28); border-left:4px solid var(--color-warning); '
        f'border-radius:var(--radius-lg); padding:0.62rem 1.0rem; margin:0.35rem 0 0.75rem 0; '
        f'color:var(--color-warning-text); font-size:0.82rem; font-weight:600; line-height:1.45;">'
        f'⚠️ <b>[엔지니어링 면책 고지]</b> {escape(text)}'
        f"</div>",
        unsafe_allow_html=True,
    )


def _convert_check_row(ck, us: UnitSystem) -> dict[str, object]:
    dem, cap, unit = ck.demand, ck.capacity, ck.unit
    if unit == "kN":
        dem = us.kN_to_force(dem)
        cap = us.kN_to_force(cap)
        unit = us.force_label
    elif unit == "kN·m":
        dem = us.kNm_to_moment(dem)
        cap = us.kNm_to_moment(cap)
        unit = us.moment_label
    return {
        "구분": "말뚝" if ck.category == "pile" else ("기하" if ck.category == "geometry" else "기초판(RC)"),
        "검토 항목": ck.name,
        "설계 작용값": dem,
        "허용/설계 강도": cap,
        "단위": unit,
        "D/C 비": ck.dc_ratio,
        "판정": "OK" if ck.is_ok else "NG",
        "지배 조합": format_combo_label_ko(ck.governing_combo),
        "비고": ck.note,
    }


def _render_kpi_card(label: str, val_html: str, foot_text: str, foot_color: str = "var(--color-text-secondary)") -> None:
    st.markdown(
        f'<div class="dw-kpi-card">'
        f'<div class="dw-kpi-top">'
        f'<div class="dw-kpi-label">{escape(label)}</div>'
        f'<div class="dw-kpi-val">{val_html}</div>'
        f"</div>"
        f'<div class="dw-kpi-foot" style="color:{foot_color};"><span>{escape(foot_text)}</span></div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def _render_design_detail(
    design: SingleDesignEvaluation,
    design_input: AutoDesignInput,
    opt_result: OptimizationResult | None,
    unit_sys: UnitSystem,
    key_prefix: str,
) -> None:
    consts = load_design_constants()
    geom = design.geometry
    f_lbl = unit_sys.force_label
    m_lbl = unit_sys.moment_label

    cap = design.cap_result

    def _short_rebar_spec(spec: str) -> str:
        return spec.split(" (")[0].strip() if " (" in spec else spec.strip()

    bot_x_s = _short_rebar_spec(cap.rebar_spec_bot_x)
    bot_y_s = _short_rebar_spec(cap.rebar_spec_bot_y)
    top_x_s = _short_rebar_spec(cap.rebar_spec_top_x)
    top_y_s = _short_rebar_spec(cap.rebar_spec_top_y)
    bot_req_pm = max(cap.As_req_bot_x_mm2 / max(geom.cap_width_y_m, 1e-6), cap.As_req_bot_y_mm2 / max(geom.cap_width_x_m, 1e-6))
    bot_min_pm = max(cap.As_min_face_x_mm2 / max(geom.cap_width_y_m, 1e-6), cap.As_min_face_y_mm2 / max(geom.cap_width_x_m, 1e-6))
    top_req_pm = max(cap.As_req_top_x_mm2 / max(geom.cap_width_y_m, 1e-6), cap.As_req_top_y_mm2 / max(geom.cap_width_x_m, 1e-6))

    c1, c2, c3, c4, c5 = st.columns(5, gap="small")
    with c1:
        status_col = "var(--color-success-text)" if design.is_all_ok else "var(--color-danger)"
        status_txt = "OK (적합)" if design.is_all_ok else "NG (부적합)"
        _render_kpi_card(
            "종합 판정",
            f'<span style="color:{status_col};">{status_txt}</span>',
            f"최대 D/C = {design.max_dc_ratio:.3f}",
            foot_color=status_col,
        )
    with c2:
        _render_kpi_card(
            "말뚝 규격 / 본수",
            f'{geom.n_piles}본 <span style="font-size:0.92rem; font-weight:700; color:var(--color-text-muted);">({escape(geom.pile_head_condition)})</span>',
            f"{design.pile.name} | L={geom.pile_length_m:.1f}m",
            foot_color="var(--color-brand-primary)",
        )
    with c3:
        _render_kpi_card(
            "기초판 치수 (m)",
            f'<span style="font-size:1.22rem;">{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f}</span>',
            f"콘크리트 체적 {design.concrete_volume_m3:.1f} m³",
        )
    with c4:
        bot_val_html = (
            f'<span style="font-size:1.22rem;">{escape(bot_x_s)}</span> '
            f'<span style="font-size:0.78rem; font-weight:700; color:var(--color-text-muted);">(X·Y 동일)</span>'
            if bot_x_s == bot_y_s
            else f'<span style="font-size:1.0rem;">X {escape(bot_x_s)} / Y {escape(bot_y_s)}</span>'
        )
        bot_foot_txt = (
            f"휨지배 {bot_req_pm:,.0f} mm²/m"
            if bot_req_pm >= bot_min_pm - 1e-6
            else f"최소 {bot_min_pm:,.0f} mm²/m (수축·온도)"
        )
        _render_kpi_card(
            "기초판 하부 배근 (X/Y)",
            bot_val_html,
            bot_foot_txt,
            foot_color="var(--color-brand-primary)",
        )
    with c5:
        top_val_html = (
            f'<span style="font-size:1.22rem;">{escape(top_x_s)}</span> '
            f'<span style="font-size:0.78rem; font-weight:700; color:var(--color-text-muted);">(X·Y 동일)</span>'
            if top_x_s == top_y_s
            else f'<span style="font-size:1.0rem;">X {escape(top_x_s)} / Y {escape(top_y_s)}</span>'
        )
        top_foot_txt = (
            f"상부 필요 {top_req_pm:,.0f} mm²/m"
            if top_req_pm > 1e-6
            else "상부 인장 미발생"
        )
        _render_kpi_card(
            "기초판 상부 배근 (X/Y)",
            top_val_html,
            top_foot_txt,
            foot_color="var(--color-text-secondary)",
        )

    combo_badge_html = (
        '<span style="display:inline-block; margin-left:8px; padding:1px 8px; border-radius:999px; '
        'background:#FEF3C7; color:#92400E; border:1px solid #F59E0B; font-size:0.72rem; font-weight:800;">'
        '⚡ 1.2D+1.6TC 비교조합 포함</span>'
        if design_input.design_constraints.include_conservative_16_combo
        else '<span style="display:inline-block; margin-left:8px; padding:1px 8px; border-radius:999px; '
        'background:var(--color-bg-subtle); color:var(--color-text-muted); border:1px solid var(--color-border-default); '
        'font-size:0.72rem; font-weight:700;">KDS 기본 조합 (1.2D+1.3W)</span>'
    )

    if design.is_all_ok:
        st.markdown(
            f'<div class="dw-conclusion-ok">'
            f"<div>"
            f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-brand-primary); letter-spacing:0.02em;">검토결과 요약{combo_badge_html}</div>'
            f'<div style="font-size:0.94rem; font-weight:800; color:var(--color-text-primary); margin-top:4px;">'
            f"{escape(design.pile.name)} {geom.n_piles}본 ({escape(geom.pattern_name)}) 및 기초판 "
            f"{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m 구성으로 "
            f"360° 선회 말뚝 지지력·수평변위 및 기초판 1·2방향 전단·휨 강도를 모두 만족합니다 (최대 D/C = {design.max_dc_ratio:.3f})."
            f"</div></div>"
            f'<div class="dw-decision-pill-ok">구조 안전성 적합 (OK)</div>'
            f"</div>",
            unsafe_allow_html=True,
        )
    else:
        reasons_txt = escape(" / ".join(design.failed_reasons))
        st.markdown(
            f'<div class="dw-conclusion-ng">'
            f"<div>"
            f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text); letter-spacing:0.02em;">부적합(NG) 항목 감지{combo_badge_html}</div>'
            f'<div style="font-size:0.94rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">'
            f"{reasons_txt} (최대 D/C = {design.max_dc_ratio:.3f})"
            f"</div></div>"
            f'<div class="dw-decision-pill-ng">설계 보강 필요 (NG)</div>'
            f"</div>",
            unsafe_allow_html=True,
        )

    for w_msg in design.warnings:
        st.warning(f"⚠️ {w_msg}")

    render_section_header(
        "CAD 평면 배치도 (mm 치수) 및 인터랙티브 3D 타워 선회 · 360° 포락도",
        right_badge=f"중심 1본 필수 · 외곽 연단 {design_input.design_constraints.min_edge_distance_ratio_D:.2f}D · 선회각 실시간 컨투어 연동",
    )
    combined_html = build_combined_plan_and_3d_html(
        design,
        design_input,
        consts,
        unit_sys,
        widget_id=f"tc_pair_{key_prefix}",
        panel_height_px=600,
    )
    render_html_preview(combined_html, height=612)

    with st.expander(
        "📊 상세 검토 결과 (KDS 구조·지반 체크리스트 · 기초판 상·하부 배근)",
        expanded=False,
    ):
        pile_checks = [ck for ck in design.checks if ck.category == "pile"]
        cap_checks = [ck for ck in design.checks if ck.category != "pile"]
        pile_all_ok = all(ck.is_ok for ck in pile_checks)
        cap_all_ok = all(ck.is_ok for ck in cap_checks)

        sc1, sc2 = st.columns(2, gap="medium")
        with sc1:
            p_badge = '<span class="badge-pass">OK (적합)</span>' if pile_all_ok else '<span class="badge-ng">NG (초과)</span>'
            p_items = "".join(
                f"<li><b>{escape(ck.name)}:</b> D/C = <b>{ck.dc_ratio:.3f}</b> "
                f"({'OK' if ck.is_ok else 'NG'} · {escape(format_combo_label_ko(ck.governing_combo))})</li>"
                for ck in pile_checks
            )
            st.markdown(
                f'<div class="status-card"><h4><span>말뚝 지지력 · 수평거동 검토 (KDS 11 50)</span>{p_badge}</h4>'
                f"<ul>{p_items}</ul></div>",
                unsafe_allow_html=True,
            )
        with sc2:
            c_badge = '<span class="badge-pass">OK (적합)</span>' if cap_all_ok else '<span class="badge-ng">NG (부족)</span>'
            c_items = "".join(
                f"<li><b>{escape(ck.name)}:</b> D/C = <b>{ck.dc_ratio:.3f}</b> "
                f"({'OK' if ck.is_ok else 'NG'} · {escape(format_combo_label_ko(ck.governing_combo))})</li>"
                for ck in cap_checks
            )
            st.markdown(
                f'<div class="status-card"><h4><span>기초판 전단 · 펀칭 · 휨 · 기하 검토 (KDS 14 20)</span>{c_badge}</h4>'
                f"<ul>{c_items}</ul></div>",
                unsafe_allow_html=True,
            )

        st.markdown("##### ① 항목별 상세 검토 결과표")
        ck_df = pd.DataFrame([_convert_check_row(ck, unit_sys) for ck in design.checks])

        def _style_status(val: object) -> str:
            if val == "OK":
                return "background-color: #DCFCE7; color: #166534; font-weight: bold;"
            if val == "NG":
                return "background-color: #FEE2E2; color: #991B1B; font-weight: bold;"
            return ""

        st.dataframe(
            ck_df.style.map(_style_status, subset=["판정"]).format(
                {"설계 작용값": "{:,.2f}", "허용/설계 강도": "{:,.2f}", "D/C 비": "{:.3f}"}
            ),
            width="stretch",
            hide_index=True,
        )

        cap = design.cap_result
        st.markdown("##### ② 기초판 상·하부 휨철근 산정 요약 (인발·들뜸 시 상부 인장철근 포함)")
        rb_df = pd.DataFrame(
            [
                {
                    "배근 위치": "하부 주철근 (X방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_bot_x_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_bot_x_kNm),
                    "유효깊이 d (m)": cap.d_bot_m,
                    "필요 As,req (mm²)": cap.As_req_bot_x_mm2,
                    "최소 As,min (mm²)": cap.As_min_face_x_mm2,
                    "설계 As (mm²)": cap.As_design_bot_x_mm2,
                    "추천 배근": cap.rebar_spec_bot_x,
                },
                {
                    "배근 위치": "하부 주철근 (Y방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_bot_y_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_bot_y_kNm),
                    "유효깊이 d (m)": cap.d_bot_m,
                    "필요 As,req (mm²)": cap.As_req_bot_y_mm2,
                    "최소 As,min (mm²)": cap.As_min_face_y_mm2,
                    "설계 As (mm²)": cap.As_design_bot_y_mm2,
                    "추천 배근": cap.rebar_spec_bot_y,
                },
                {
                    "배근 위치": "상부 인장철근 (X방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_top_x_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_top_x_kNm),
                    "유효깊이 d (m)": cap.d_top_m,
                    "필요 As,req (mm²)": cap.As_req_top_x_mm2,
                    "최소 As,min (mm²)": cap.As_min_face_x_mm2 if cap.As_min_top_x_mm2 is None else cap.As_min_top_x_mm2,
                    "설계 As (mm²)": cap.As_design_top_x_mm2,
                    "추천 배근": cap.rebar_spec_top_x,
                },
                {
                    "배근 위치": "상부 인장철근 (Y방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_top_y_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_top_y_kNm),
                    "유효깊이 d (m)": cap.d_top_m,
                    "필요 As,req (mm²)": cap.As_req_top_y_mm2,
                    "최소 As,min (mm²)": cap.As_min_face_y_mm2 if cap.As_min_top_y_mm2 is None else cap.As_min_top_y_mm2,
                    "설계 As (mm²)": cap.As_design_top_y_mm2,
                    "추천 배근": cap.rebar_spec_top_y,
                },
            ]
        )
        st.dataframe(
            rb_df.style.format(
                {
                    f"Mu ({m_lbl})": "{:,.1f}",
                    f"φMn,max ({m_lbl})": "{:,.1f}",
                    "유효깊이 d (m)": "{:.2f}",
                    "필요 As,req (mm²)": "{:,.0f}",
                    "최소 As,min (mm²)": "{:,.0f}",
                    "설계 As (mm²)": "{:,.0f}",
                }
            ),
            width="stretch",
            hide_index=True,
        )
        muf_disp = unit_sys.kNm_to_moment(cap.unbal_Muf_kNm)
        phi_eff_disp = unit_sys.kNm_to_moment(cap.unbal_phi_Mn_eff_kNm)
        cs_mu_disp = unit_sys.kNm_to_moment(cap.col_strip_Mu_per_m_kNm)
        cs_phi_disp = unit_sys.kNm_to_moment(cap.col_strip_phi_Mn_per_m_kNm)
        fem_badge = (
            " · ⚠️ **중앙부 ADD 보강 및 MIDAS 2차 판요소 검증 권장**"
            if cap.fem_2nd_check_reasons
            else " · ✅ 일반 전폭 배근 충분 (D/C ≤ 1.0)"
        )
        st.caption(
            f"📌 **중앙 주열대 휨집중 (KDS 14 20 70 4.1.3.4 표 4.1-2, 75% 분배):** "
            f"주열대 폭 `B/2 = {cap.col_strip_width_m:.2f} m` · "
            f"`Mu,cs = {cs_mu_disp:,.1f} / φMn = {cs_phi_disp:,.1f} {m_lbl}/m` (`D/C = {cap.col_strip_dc:.3f}`){fem_badge}  \n"
            f"📐 **불균형모멘트 휨 전달 (KDS 14 20 22 4.11.7):** "
            f"유효폭 `b_eff = {cap.unbal_b_eff_m:.2f} m` (`γf = {cap.unbal_gamma_f:.2f}`) · "
            f"`Muf = {muf_disp:,.1f} / φMn,eff = {phi_eff_disp:,.1f} {m_lbl}` (`D/C = {cap.unbal_transfer_dc:.3f}`)"
        )

    with st.expander(
        "📈 [참고] 말뚝 수평거동 1D Winkler FEM 그래프 (수평변위 · 휨모멘트 · 전단력)",
        expanded=False,
    ):
        fem_svg = build_lateral_fem_svg(design, design_input, unit_sys)
        fem_html = (
            '<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
            '<style>'
            'html,body{margin:0;padding:0;width:100%;height:100%;background:transparent;overflow:hidden;}'
            '.fem-wrap{width:100%;height:485px;display:flex;align-items:center;justify-content:center;padding:4px 0;box-sizing:border-box;}'
            '.fem-wrap svg{width:100%;height:100%;max-height:475px;display:block;}'
            '</style>'
            f'</head><body><div class="fem-wrap">{fem_svg}</div></body></html>'
        )
        render_html_preview(fem_html, height=495)


def _cases_to_table_df(cases_si: List[Dict[str, Any]], unit_sys: UnitSystem) -> pd.DataFrame:
    """SI 하중 리스트를 현재 단위계 엑셀표 DataFrame으로 변환."""
    f_lbl = unit_sys.force_label
    m_lbl = unit_sys.moment_label
    return pd.DataFrame([
        {
            "구분/지브각": str(c.get("label") or ""),
            f"M ({m_lbl})": round(unit_sys.kNm_to_moment(float(c["M_overturning_kNm"])), 2),
            f"V ({f_lbl})": round(unit_sys.kN_to_force(float(c["P_vertical_kN"])), 2),
            f"H ({f_lbl})": round(unit_sys.kN_to_force(float(c["H_horizontal_kN"])), 2),
            f"Mt ({m_lbl})": round(unit_sys.kNm_to_moment(float(c["T_torsion_kNm"])), 2),
        }
        for c in cases_si
    ])


def _table_df_to_cases_si(
    df: pd.DataFrame,
    unit_sys: UnitSystem,
    default_prefix: str = "케이스",
) -> List[Dict[str, Any]]:
    """사용자 편집 엑셀표 DataFrame을 내부 SI(kN, kN·m) 하중 리스트로 변환."""
    f_lbl = unit_sys.force_label
    m_lbl = unit_sys.moment_label
    col_m = f"M ({m_lbl})"
    col_v = f"V ({f_lbl})"
    col_h = f"H ({f_lbl})"
    col_mt = f"Mt ({m_lbl})"
    if df is None or df.empty or col_m not in df.columns or col_v not in df.columns:
        return []
    clean = df.dropna(subset=[col_m, col_v])
    out: List[Dict[str, Any]] = []
    for idx, (_, row) in enumerate(clean.iterrows()):
        v_raw = float(row[col_v])
        if v_raw <= 0.0:
            continue
        out.append({
            "label": str(row.get("구분/지브각") or f"{default_prefix} {idx + 1}").strip(),
            "M_overturning_kNm": unit_sys.moment_to_kNm(float(row[col_m])),
            "P_vertical_kN": unit_sys.force_to_kN(v_raw),
            "H_horizontal_kN": unit_sys.force_to_kN(max(float(row.get(col_h, 0.0) or 0.0), 0.0)),
            "T_torsion_kNm": unit_sys.moment_to_kNm(float(row.get(col_mt, 0.0) or 0.0)),
        })
    return out


def _render_crane_db_tab(state_si: Dict[str, Any], unit_sys: UnitSystem) -> None:
    """TAB 3: 타워크레인 고유 기종별 제원 DB 조회 · 즐겨찾기 · 신규 등록 · 수정/삭제 · 1-클릭 불러오기."""
    render_section_header(
        "타워크레인 고유 기종별 제원 DB 관리 (기종명 · 형식(T/L) · 용량 · JIB · 마스트 가로×세로 · 하중표)",
        right_badge="영구 JSON 저장 · 가동/비가동 엑셀표 통일 입력",
    )
    cranes = load_tower_crane_db()
    f_lbl = unit_sys.force_label
    m_lbl = unit_sys.moment_label
    d_lbl = unit_sys.dist_label

    c_f1, c_f2, c_f3 = st.columns([2.0, 1.0, 1.0], gap="small")
    with c_f1:
        q_txt = st.text_input(
            "🔍 고유 기종명 / 용량 / JIB / 비고 검색",
            placeholder="예: POTAIN, MCR 295, COMANSA, HKTC, 18t, 60m",
            key="tc_db_search",
        ).strip().lower()
    with c_f2:
        sel_type = st.selectbox(
            "형식 (T / L)",
            options=["전체", "L", "T"],
            format_func=lambda v: "전체 형식" if v == "전체" else format_crane_type_label(v),
            key="tc_db_type_filter",
        )
    with c_f3:
        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
        only_fav = st.checkbox("★ 즐겨찾기만 보기", value=False, key="tc_db_fav_only")

    filtered = [
        c
        for c in cranes
        if (sel_type == "전체" or normalize_crane_type(c["crane_type"]) == sel_type)
        and (not only_fav or c.get("is_favorite"))
        and (
            not q_txt
            or q_txt in c["model_name"].lower()
            or q_txt in f"{c['capacity_ton']:.0f}t"
            or q_txt in f"{c['jib_length_m']:.0f}m"
            or q_txt in c.get("note", "").lower()
        )
    ]

    if filtered:
        rows_disp = []
        for c in filtered:
            gov_in = max(c["in_service_cases"], key=lambda x: abs(x["M_overturning_kNm"]))
            out_cases = c.get("out_of_service_cases") or [c["out_of_service"]]
            gov_out = max(out_cases, key=lambda x: abs(x["M_overturning_kNm"]))
            mw_x = float(c.get("mast_width_x_m", c.get("mast_base_width_m", 2.0)))
            mw_y = float(c.get("mast_width_y_m", mw_x))
            rows_disp.append({
                "★": "★" if c.get("is_favorite") else "",
                "고유 기종명": c["model_name"],
                "형식": normalize_crane_type(c["crane_type"]),
                "용량 (ton)": c["capacity_ton"],
                "JIB (m)": c["jib_length_m"],
                f"마스트 가로×세로 ({d_lbl})": f"{unit_sys.m_to_dist(mw_x):.2f} × {unit_sys.m_to_dist(mw_y):.2f}",
                f"가동 최대M ({m_lbl})": round(unit_sys.kNm_to_moment(gov_in["M_overturning_kNm"]), 1),
                f"비가동 최대M ({m_lbl})": round(unit_sys.kNm_to_moment(gov_out["M_overturning_kNm"]), 1),
                f"비가동 V ({f_lbl})": round(unit_sys.kN_to_force(gov_out["P_vertical_kN"]), 1),
                "하중 행수": f"가동 {len(c['in_service_cases'])} / 비가동 {len(out_cases)}",
                "출처": c["source"],
            })
        st.dataframe(pd.DataFrame(rows_disp), width="stretch", hide_index=True, height=270)

        sel_idx = st.selectbox(
            "대상 기종 선택 (불러오기 · 즐겨찾기 · 삭제)",
            options=list(range(len(filtered))),
            format_func=lambda i: (
                f"{'★ ' if filtered[i].get('is_favorite') else ''}"
                f"[{normalize_crane_type(filtered[i]['crane_type'])}] {filtered[i]['model_name']} "
                f"({filtered[i]['capacity_ton']:.0f}t / JIB {filtered[i]['jib_length_m']:.0f}m) [{filtered[i]['source']}]"
            ),
            key="tc_db_action_sel",
        )
        picked = filtered[sel_idx]
        b1, b2, b3 = st.columns([1.8, 1.1, 1.1], gap="small")
        with b1:
            if st.button("📂 선택한 기종을 검토 화면으로 불러오기", type="primary", width="stretch", key="tc_db_load_btn"):
                _apply_crane_preset_to_state(picked, state_si, unit_sys)
                st.toast(f"✅ '{picked['model_name']}' 제원을 검토 입력 화면에 불러왔습니다!", icon="🏗️")
                st.rerun()
        with b2:
            fav_lbl = "☆ 즐겨찾기 해제" if picked.get("is_favorite") else "★ 즐겨찾기 등록"
            if st.button(fav_lbl, width="stretch", key="tc_db_fav_btn"):
                toggle_crane_favorite(picked["id"])
                st.rerun()
        with b3:
            is_user_rec = picked["source"] == "사용자추가"
            if st.button("🗑️ 사용자 기종 삭제", width="stretch", disabled=not is_user_rec, key="tc_db_del_btn"):
                if delete_custom_crane(picked["id"]):
                    st.toast(f"'{picked['model_name']}' 기종을 삭제했습니다.", icon="🗑️")
                    st.rerun()
    else:
        st.info("검색 조건에 해당하는 타워크레인 기종이 없습니다.")

    st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
    with st.expander("➕ 신규 타워크레인 기종 등록 / 현재 입력값 DB 저장", expanded=False):
        st.caption(
            f"현재 단위계(`{unit_sys.force} / {unit_sys.dist}`, 모멘트 `{m_lbl}`) 기준으로 입력하면 내부 SI 단위로 자동 변환되어 영구 저장됩니다. "
            "가동시·비가동시 모두 엑셀표식으로 붙여넣기 및 다중 행 입력이 가능합니다."
        )
        if st.button("📋 현재 검토 화면의 하중표·마스트 치수를 아래 폼에 채우기", key="tc_db_prefill_btn"):
            st.session_state["tc_new_crane_seed"] = {
                "model_name": f"{state_si['proj_name']}",
                "mast_width_x_m": state_si.get("mast_width_x_m", state_si["mast_base_width_m"]),
                "mast_width_y_m": state_si.get("mast_width_y_m", state_si["mast_base_width_m"]),
                "in_cases": state_si["in_service_cases_si"],
                "out_cases": state_si.get("out_service_cases_si") or [state_si["out_service_si"]],
            }
            st.session_state["tc_new_crane_ver"] = st.session_state.get("tc_new_crane_ver", 0) + 1
            st.rerun()

        seed = st.session_state.get("tc_new_crane_seed") or {}
        seed_ver = st.session_state.get("tc_new_crane_ver", 0)
        seed_in_cases = seed.get("in_cases") or [
            {"label": "대표 가동", "M_overturning_kNm": 4200.0, "P_vertical_kN": 1250.0, "H_horizontal_kN": 110.0, "T_torsion_kNm": 350.0}
        ]
        seed_out_cases = seed.get("out_cases") or [
            {"label": "태풍/비가동", "M_overturning_kNm": 6200.0, "P_vertical_kN": 1100.0, "H_horizontal_kN": 210.0, "T_torsion_kNm": 0.0}
        ]

        r1, r2, r3, r4 = st.columns(4, gap="small")
        with r1:
            new_name = st.text_input("고유 기종명 (예: POTAIN MCR 295)", value=seed.get("model_name", ""), key=f"tc_new_name_{seed_ver}")
        with r2:
            new_type = st.selectbox(
                "형식 (T/L)",
                options=["L", "T"],
                format_func=format_crane_type_label,
                key="tc_new_type",
            )
        with r3:
            new_cap = st.number_input("용량 (ton)", min_value=1.0, value=18.0, step=1.0, key="tc_new_cap")
        with r4:
            new_jib = st.number_input("JIB 길이 (m)", min_value=15.0, value=55.0, step=5.0, key="tc_new_jib")

        r5, r6, r7, r8 = st.columns(4, gap="small", vertical_alignment="bottom")
        with r5:
            new_mwx = st.number_input(
                f"마스트 가로 ({d_lbl})",
                min_value=0.5,
                value=round(unit_sys.m_to_dist(float(seed.get("mast_width_x_m", 2.0))), 3),
                key=f"tc_new_mwx_{seed_ver}_{unit_sys.dist}",
            )
        with r6:
            new_mwy = st.number_input(
                f"마스트 세로 ({d_lbl})",
                min_value=0.5,
                value=round(unit_sys.m_to_dist(float(seed.get("mast_width_y_m", 2.0))), 3),
                key=f"tc_new_mwy_{seed_ver}_{unit_sys.dist}",
            )
        with r7:
            new_note = st.text_input("비고 / 참고사항", value="", placeholder="예: 2026 OO현장 타워사 제원표", key="tc_new_note")
        with r8:
            new_is_factored = st.checkbox("이 제원표 하중은 계수하중임", value=False, key="tc_new_is_factored")

        tbl_c1, tbl_c2 = st.columns(2, gap="medium")
        with tbl_c1:
            st.markdown(f"**① 가동시 하중표 (엑셀표식 · {m_lbl}, {f_lbl})**")
            ed_in_df = st.data_editor(
                _cases_to_table_df(seed_in_cases, unit_sys),
                num_rows="dynamic",
                width="stretch",
                key=f"tc_new_in_df_{seed_ver}_{unit_sys.force}_{unit_sys.dist}",
            )
        with tbl_c2:
            st.markdown(f"**② 비가동시 하중표 (엑셀표식 · {m_lbl}, {f_lbl})**")
            ed_out_df = st.data_editor(
                _cases_to_table_df(seed_out_cases, unit_sys),
                num_rows="dynamic",
                width="stretch",
                key=f"tc_new_out_df_{seed_ver}_{unit_sys.force}_{unit_sys.dist}",
            )

        if st.button("💾 타워 기종 DB에 영구 저장", type="primary", key="tc_new_save_btn"):
            if not new_name.strip():
                st.error("고유 기종명을 입력해 주세요.")
            else:
                in_cases_si = _table_df_to_cases_si(ed_in_df, unit_sys, default_prefix="가동")
                out_cases_si = _table_df_to_cases_si(ed_out_df, unit_sys, default_prefix="비가동")
                if not in_cases_si:
                    st.error("가동시 하중표에 최소 1개 이상의 유효한 행(V > 0)을 입력해 주세요.")
                elif not out_cases_si:
                    st.error("비가동시 하중표에 최소 1개 이상의 유효한 행(V > 0)을 입력해 주세요.")
                else:
                    saved = upsert_custom_crane({
                        "model_name": new_name.strip(),
                        "crane_type": new_type,
                        "capacity_ton": float(new_cap),
                        "jib_length_m": float(new_jib),
                        "mast_width_x_m": unit_sys.dist_to_m(float(new_mwx)),
                        "mast_width_y_m": unit_sys.dist_to_m(float(new_mwy)),
                        "is_factored": bool(new_is_factored),
                        "in_service_cases": in_cases_si,
                        "out_of_service_cases": out_cases_si,
                        "note": new_note.strip(),
                    })
                    st.toast(f"✅ '{saved['model_name']}' 기종이 타워 DB에 저장되었습니다!", icon="💾")
                    st.rerun()

    # 사용자 추가 기종 수정 패널 (엑셀표식 통일)
    user_cranes = [c for c in cranes if c["source"] == "사용자추가"]
    if user_cranes:
        with st.expander(f"✏️ 사용자 등록 기종 수정 ({len(user_cranes)}건)", expanded=False):
            edit_idx = st.selectbox(
                "수정할 사용자 기종 선택",
                options=list(range(len(user_cranes))),
                format_func=lambda i: f"[{normalize_crane_type(user_cranes[i]['crane_type'])}] {user_cranes[i]['model_name']}",
                key="tc_edit_crane_sel",
            )
            e_rec = user_cranes[edit_idx]
            ec1, ec2, ec3, ec4 = st.columns(4, gap="small")
            with ec1:
                ed_name = st.text_input("고유 기종명", value=e_rec["model_name"], key=f"tc_ed_name_{e_rec['id']}")
            with ec2:
                e_type_code = normalize_crane_type(e_rec["crane_type"])
                ed_type = st.selectbox(
                    "형식 (T/L)",
                    options=["L", "T"],
                    index=0 if e_type_code == "L" else 1,
                    format_func=format_crane_type_label,
                    key=f"tc_ed_type_{e_rec['id']}",
                )
            with ec3:
                ed_cap = st.number_input("용량 (ton)", min_value=1.0, value=float(e_rec["capacity_ton"]), key=f"tc_ed_cap_{e_rec['id']}")
            with ec4:
                ed_jib = st.number_input("JIB 길이 (m)", min_value=10.0, value=float(e_rec["jib_length_m"]), key=f"tc_ed_jib_{e_rec['id']}")

            ec5, ec6, ec7 = st.columns([1, 1, 2], gap="small")
            with ec5:
                ed_mwx = st.number_input(
                    f"마스트 가로 ({d_lbl})",
                    min_value=0.5,
                    value=round(unit_sys.m_to_dist(float(e_rec.get("mast_width_x_m", e_rec["mast_base_width_m"]))), 3),
                    key=f"tc_ed_mwx_{e_rec['id']}_{unit_sys.dist}",
                )
            with ec6:
                ed_mwy = st.number_input(
                    f"마스트 세로 ({d_lbl})",
                    min_value=0.5,
                    value=round(unit_sys.m_to_dist(float(e_rec.get("mast_width_y_m", e_rec["mast_base_width_m"]))), 3),
                    key=f"tc_ed_mwy_{e_rec['id']}_{unit_sys.dist}",
                )
            with ec7:
                ed_note = st.text_input("비고", value=e_rec.get("note", ""), key=f"tc_ed_note_{e_rec['id']}")

            et1, et2 = st.columns(2, gap="medium")
            with et1:
                st.markdown(f"**가동시 하중표 ({m_lbl}, {f_lbl})**")
                ed_edit_in = st.data_editor(
                    _cases_to_table_df(e_rec["in_service_cases"], unit_sys),
                    num_rows="dynamic",
                    width="stretch",
                    key=f"tc_ed_in_{e_rec['id']}_{unit_sys.force}_{unit_sys.dist}",
                )
            with et2:
                st.markdown(f"**비가동시 하중표 ({m_lbl}, {f_lbl})**")
                ed_edit_out = st.data_editor(
                    _cases_to_table_df(e_rec.get("out_of_service_cases") or [e_rec["out_of_service"]], unit_sys),
                    num_rows="dynamic",
                    width="stretch",
                    key=f"tc_ed_out_{e_rec['id']}_{unit_sys.force}_{unit_sys.dist}",
                )

            if st.button("💾 수정 내용 반영", width="stretch", key=f"tc_ed_save_{e_rec['id']}"):
                upd_in = _table_df_to_cases_si(ed_edit_in, unit_sys, default_prefix="가동")
                upd_out = _table_df_to_cases_si(ed_edit_out, unit_sys, default_prefix="비가동")
                if not upd_in or not upd_out:
                    st.error("가동시·비가동시 하중표 모두 최소 1개 이상의 유효한 행(V > 0)이 필요합니다.")
                else:
                    updated = dict(e_rec)
                    updated["model_name"] = ed_name.strip() or e_rec["model_name"]
                    updated["crane_type"] = ed_type
                    updated["capacity_ton"] = float(ed_cap)
                    updated["jib_length_m"] = float(ed_jib)
                    updated["mast_width_x_m"] = unit_sys.dist_to_m(float(ed_mwx))
                    updated["mast_width_y_m"] = unit_sys.dist_to_m(float(ed_mwy))
                    updated["in_service_cases"] = upd_in
                    updated["out_of_service_cases"] = upd_out
                    updated["note"] = ed_note.strip()
                    upsert_custom_crane(updated, original_id=e_rec["id"])
                    st.toast("기종 정보를 수정했습니다.", icon="✅")
                    st.rerun()


def _render_opinion_report_tab(
    active_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, UnitSystem]],
    state_si: Dict[str, Any],
    selected_tip_preset: TipBearingPreset,
    consts: DesignConstants,
) -> None:
    """TAB 4: 타워크레인 PHC 말뚝기초 A4 HTML 구조검토의견서(갑지 + 별첨 도식) 미리보기 · 다운로드."""
    render_section_header(
        "타워크레인 기초 A4 구조검토의견서(갑지 · 별첨 도식)",
        right_badge=(
            "전문가 모드 활성 · 의견 문구 직접 편집 가능"
            if is_admin_unlocked()
            else "A4 세로 인쇄 · PDF 저장 지원"
        ),
    )

    # 타워크레인 모듈 전용 독립 문서정보 (보 이어치기/장비하중과 분리!)
    tc_proj: Dict[str, Any] = state_si["project"]
    with st.expander("📋 의견서 문서정보 입력 (타워크레인 검토 전용 — 타 모듈과 독립 관리)", expanded=False):
        p1, p2, p3, p4 = st.columns([1.6, 1.1, 1.1, 1.0], gap="small")
        with p1:
            tc_proj["site_name"] = st.text_input("사업명 (현장명)", value=tc_proj.get("site_name", "(현장명 입력)"), key="tc_rep_site")
        with p2:
            tc_proj["author"] = st.text_input("작성자", value=tc_proj.get("author", "㈜대우건설 건축기술팀"), key="tc_rep_author")
        with p3:
            tc_proj["reviewer"] = st.text_input("검토자", value=tc_proj.get("reviewer", "㈜대우건설 건축기술팀"), key="tc_rep_reviewer")
        with p4:
            tc_proj["contact"] = st.text_input("연락처", value=tc_proj.get("contact", "T : 02-2288-2788"), key="tc_rep_contact")

    if not active_candidates:
        st.info("📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 설계 계산 실행]** 버튼을 눌러 검토 대상 설계안을 생성해 주세요.")
        return

    c_sel, c_opt = st.columns([2.2, 1.2], gap="small")
    with c_sel:
        rep_idx = st.selectbox(
            "의견서에 수록할 검토안 선택",
            options=list(range(len(active_candidates))),
            format_func=lambda i: active_candidates[i][0],
            key="tc_rep_target_sel",
        )
    with c_opt:
        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
        inc_plots = st.checkbox("별첨 도식(배치도·360° 극좌표·좌표표) 포함", value=True, key="tc_rep_inc_plots")

    _, design, design_input, unit_sys = active_candidates[rep_idx]
    is_adm = is_admin_unlocked()
    crane_lbl_cur = state_si.get("crane_model_label", design_input.project_info.name)
    def_notes = default_tc_opinion_notes_text(design_input, design)
    def_opinion = default_tc_opinion_summary_text(design_input, design, crane_label=crane_lbl_cur)

    # 선택한 검토안이 바뀌면 담당자 편집 기본값도 해당 검토안 기준으로 자동 갱신
    cand_sig = (
        f"{rep_idx}|{design.pile.name}|{design.geometry.n_piles}|"
        f"{design.geometry.cap_width_x_m:.2f}x{design.geometry.cap_width_y_m:.2f}x{design.geometry.cap_thickness_m:.2f}|"
        f"{design.cap_result.rebar_spec_bot_x}|{design.cap_result.rebar_spec_top_x}|{design.max_dc_ratio:.4f}"
    )
    if "tc_rep_ver" not in st.session_state:
        st.session_state["tc_rep_ver"] = 0
    if st.session_state.get("tc_rep_cand_sig") != cand_sig:
        st.session_state["tc_rep_cand_sig"] = cand_sig
        st.session_state["tc_rep_notes_txt"] = def_notes
        st.session_state["tc_rep_opinion_txt"] = def_opinion
        st.session_state["tc_rep_ver"] += 1

    if not is_adm:
        with st.expander("🔐 담당자(전문가) 모드 전환 — 유의사항 · 구조검토 의견 직접 수정", expanded=False):
            u1, u2 = st.columns([2.2, 1.0], gap="small", vertical_alignment="bottom")
            with u1:
                rep_adm_code = st.text_input(
                    "담당자 보안코드 입력",
                    type="password",
                    placeholder="보안코드 입력 후 해제 버튼 클릭",
                    key="tc_rep_adm_code_input",
                )
            with u2:
                if st.button("🔓 담당자 모드 해제", width="stretch", key="tc_rep_adm_unlock_btn"):
                    if verify_admin_security_code(rep_adm_code):
                        unlock_admin_mode()
                        st.toast("담당자 모드가 활성화되었습니다. 유의사항·검토의견을 직접 수정할 수 있습니다.", icon="✅")
                        st.rerun()
                    else:
                        st.error("보안코드가 일치하지 않습니다.")
    else:
        with st.expander("✏️ 담당자 모드: 유의사항 · 종합 구조검토 의견 직접 편집", expanded=True):
            e1, e2 = st.columns([1.35, 1.05], gap="medium")
            with e1:
                st.session_state["tc_rep_notes_txt"] = st.text_area(
                    "시공 및 품질관리 필수 유의사항 (한 줄당 1개 항목)",
                    value=st.session_state["tc_rep_notes_txt"],
                    height=155,
                    key=f"tc_rep_notes_ed_{st.session_state['tc_rep_ver']}",
                )
            with e2:
                st.session_state["tc_rep_opinion_txt"] = st.text_area(
                    "종합 구조검토 의견 직접 수정",
                    value=st.session_state["tc_rep_opinion_txt"],
                    height=155,
                    key=f"tc_rep_op_ed_{st.session_state['tc_rep_ver']}",
                )
            eb1, eb2 = st.columns([1.2, 1.0], gap="small")
            with eb1:
                if st.button("↩️ 기본 유의사항·의견으로 복원", key="tc_rep_reset_notes_btn"):
                    st.session_state["tc_rep_notes_txt"] = def_notes
                    st.session_state["tc_rep_opinion_txt"] = def_opinion
                    st.session_state["tc_rep_ver"] += 1
                    st.rerun()
            with eb2:
                if st.button("🔒 담당자 모드 잠그기", key="tc_rep_adm_lock_btn"):
                    lock_admin_mode()
                    st.rerun()

    custom_op_arg = (
        st.session_state["tc_rep_opinion_txt"]
        if (is_adm and st.session_state.get("tc_rep_opinion_txt", "").strip() != def_opinion.strip())
        else None
    )
    html_doc = build_tower_crane_opinion_report(
        project={**tc_proj, "review_date": datetime.now().strftime("%Y-%m-%d")},
        design_input=design_input,
        evaluation=design,
        unit_sys=unit_sys,
        crane_label=crane_lbl_cur,
        tip_bearing_label=selected_tip_preset.layer_name or "상부 지반 동일",
        constants=consts,
        include_appendix_plots=inc_plots,
        custom_opinion=custom_op_arg,
        custom_notes=st.session_state["tc_rep_notes_txt"] if is_adm else None,
    )

    today_tag = datetime.now().strftime("%Y%m%d")
    g = design.geometry
    d1, d2 = st.columns([1.8, 2.2], gap="small")
    with d1:
        st.download_button(
            label="🖨️ 구조검토의견서 (A4 HTML) 다운로드",
            data=html_doc.encode("utf-8"),
            file_name=f"타워크레인기초_구조검토의견서_{g.n_piles}P_{today_tag}.html",
            mime="text/html",
            type="primary",
            width="stretch",
            key="tc_rep_html_dl",
        )
    with d2:
        st.caption("💡 다운로드한 HTML 파일을 브라우저에서 열고 **[A4 세로 인쇄 / PDF 저장]** 버튼을 누르면 공식 제출용 PDF가 생성됩니다.")

    n_extra_rows = len(design.geometry.coordinates) + len(design.checks)
    preview_h = (3250 + n_extra_rows * 26) if inc_plots else 1240
    with st.expander("👁️ 구조검토의견서(갑지 + 별첨) 실시간 미리보기", expanded=True):
        render_html_preview(html_doc, height=preview_h, scrolling=True)


def _render_midas_workspace(
    active_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, UnitSystem]],
    selected_tip_preset: TipBearingPreset,
    consts: DesignConstants,
) -> None:
    """전문가 모드 내부: MIDAS GEN NX 연동 · Dry-Run · 결과 비교 워크스페이스."""
    if not active_candidates:
        st.info(
            "📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 설계 계산 실행]** "
            "또는 위 **`📐 수동 배치 검증`** 탭에서 검토 대상 설계안을 생성해 주세요."
        )
        return

    render_section_header(
        "연동 대상 설계안 및 말뚝 선단 경계조건 설정",
        right_badge="풍화암 1m 근입 기본: 선단 연직 구속(/db/CONS Dz) · 비암반 시 연직 스프링 Kv 선택",
        step_label="STEP 1",
    )
    with st.container(border=False, key="dw_step_box_tc_midas_1"):
        cand_labels = [item[0] for item in active_candidates]
        sel_cand_idx = st.selectbox(
            "MIDAS GEN NX로 변환할 설계안 선택",
            options=list(range(len(cand_labels))),
            format_func=lambda i: cand_labels[i],
            key="tc_midas_target_sel",
        )
        _, design, design_input, unit_sys = active_candidates[sel_cand_idx]
        geom = design.geometry

        bc_c1, bc_c2 = st.columns([1.4, 1.6], gap="medium")
        with bc_c1:
            default_tip_mode = selected_tip_preset.recommended_tip_support_mode
            tip_mode: Literal["cons", "spring"] = st.radio(
                "말뚝 선단 연직 지지 방식 (선단 지지층 조건 연동)",
                options=["cons", "spring"],
                index=0 if default_tip_mode == "cons" else 1,
                format_func=lambda m: (
                    "선단 연직 구속 (/db/CONS Dz) — 암반 근입 권장"
                    if m == "cons"
                    else "선단 연직 스프링 (SDz — KDS 약산식 Kv)"
                ),
                key=f"tc_midas_tip_mode_{selected_tip_preset.key}",
            )
            restrain_rz = st.checkbox(
                "선단 Rz 구속 (비틀림 강체 불안정 방지)",
                value=consts.midas_options.default_restrain_tip_torsion_Rz,
                key="tc_midas_restrain_rz",
            )
        with bc_c2:
            tip_sdz_kN_per_m: float | None = None
            if tip_mode == "spring":
                a_coeff, default_kv_kN_m = compute_phc_vertical_spring_kv(
                    design.pile, geom.pile_length_m, consts
                )
                default_kv_user = round(unit_sys.kN_per_m_to_spring(default_kv_kN_m), 2)
                tip_sdz_user = st.number_input(
                    f"선단 연직 스프링 SDz ({unit_sys.spring_trans_label})",
                    min_value=0.0,
                    value=default_kv_user,
                    key=f"tc_midas_tip_sdz_{design.pile.name}_{geom.pile_length_m:.1f}_{unit_sys.force}_{unit_sys.dist}",
                )
                st.caption(
                    f"KDS/도로교 PHC 타격말뚝 약산식 ({design.pile.name}, L={geom.pile_length_m:.1f}m): "
                    f"$K_v = a \\cdot E_p A_p / L$, $a = 0.014(L/D)+0.72 = {a_coeff:.3f}$ → "
                    f"**{default_kv_user:,.1f} {unit_sys.spring_trans_label}**"
                )
                tip_sdz_kN_per_m = unit_sys.spring_to_kN_per_m(tip_sdz_user)
            else:
                st.info(
                    f"📌 **{selected_tip_preset.layer_name or '암반 근입'}** 기준: 말뚝 선단 절점에 `/db/CONS` `Dz` 연직 구속을 적용합니다."
                )

        midas_bc = MidasBoundaryConfig(
            tip_support_mode=tip_mode,
            tip_vertical_spring_SDz_kN_per_m=tip_sdz_kN_per_m,
            shaft_vertical_spring_SDz_kN_per_m=0.0,
            restrain_tip_torsion_Rz=restrain_rz,
        )

    render_section_header(
        "MIDAS GEN NX API 연결 및 모델 전송 / Dry-Run",
        right_badge=".env 자동 로드 및 화면 직접 키 입력 지원",
        step_label="STEP 2",
    )
    with st.container(border=False, key="dw_step_box_tc_midas_2"):
        env_adapter = MidasGenNxAdapter(constants=consts)
        default_url = env_adapter.base_url or "https://moa-engineers.midasit.com:443/gen"
        default_key = env_adapter.api_key if env_adapter.is_live_configured else ""

        col_api1, col_api2 = st.columns([1.2, 1.8], gap="small")
        with col_api1:
            ui_base_url = st.text_input(
                "MIDAS Base URL",
                value=st.session_state.get("tc_midas_ui_base_url", default_url),
                key="tc_midas_base_url_in",
            )
            st.session_state["tc_midas_ui_base_url"] = ui_base_url.strip()
        with col_api2:
            ui_api_key = st.text_input(
                "MAPI-Key (MIDAS GEN NX → Apps → API Settings에서 복사)",
                value=st.session_state.get("tc_midas_ui_api_key", default_key),
                type="password",
                placeholder="여기에 영문/숫자 MAPI-Key를 붙여넣으세요",
                key="tc_midas_api_key_in",
            )
            st.session_state["tc_midas_ui_api_key"] = ui_api_key.strip()

        adapter = MidasGenNxAdapter(
            base_url=st.session_state["tc_midas_ui_base_url"],
            api_key=st.session_state["tc_midas_ui_api_key"],
            constants=consts,
        )
        bundle = adapter.build_model_bundle(
            design_input=design_input,
            evaluation=design,
            unit_sys=unit_sys,
            boundary_config=midas_bc,
        )

        mc1, mc2, mc3, mc4 = st.columns(4, gap="small")
        with mc1:
            _render_kpi_card("MIDAS 단위계 (/db/UNIT)", f"{unit_sys.force} / {unit_sys.dist}", "자동 단위 매핑")
        with mc2:
            _render_kpi_card(
                "생성 요소 (Beam / Plate)",
                f"{len(bundle.pile_beam_elem_ids)} / {len(bundle.cap_plate_elem_ids)}",
                f"말뚝 모델링 길이 L={geom.pile_length_m:.1f} m",
                foot_color="var(--color-admin-primary)",
            )
        with mc3:
            _render_kpi_card(
                "선단 경계 / 두부 조건",
                f"{midas_bc.tip_support_mode.upper()}",
                f"Rz={'ON' if midas_bc.restrain_tip_torsion_Rz else 'OFF'} | 두부: {geom.pile_head_condition}",
            )
        with mc4:
            _render_kpi_card(
                "API 요청 스텝 / 하중조합",
                f"{len(bundle.steps)} 스텝",
                f"/db/LCOM-GEN {len(bundle.load_combo_names)}건",
            )

        col_test, col_live, col_dl = st.columns(3, gap="small")
        with col_test:
            if st.button(
                "🔌 GEN NX 연결 테스트",
                width="stretch",
                disabled=not adapter.is_live_configured,
                key="tc_midas_ping_btn",
            ):
                ok_ping, msg_ping = adapter.test_connection()
                if ok_ping:
                    st.success(msg_ping)
                else:
                    st.error(msg_ping)

        live_tables_key = f"tc_midas_live_tables_{sel_cand_idx}"
        with col_live:
            if st.button(
                "🚀 MIDAS 모델 생성 및 해석 실행",
                type="primary",
                width="stretch",
                disabled=not adapter.is_live_configured,
                key="tc_midas_live_btn",
            ):
                try:
                    with st.spinner("MIDAS GEN NX REST API 모델 생성(.mgbx 저장) 및 해석 실행 중..."):
                        live_out = adapter.execute_live_workflow(bundle)
                    st.session_state[live_tables_key] = live_out["table_responses"]
                    st.success(f"MIDAS GEN NX 해석 완료 ({len(live_out['step_logs'])}개 API 호출 성공)")
                except Exception as exc:
                    st.error(f"MIDAS GEN NX API 통신 오류: {exc}")

        with col_dl:
            dry_run_json = bundle.to_dry_run_json(indent=2)
            st.download_button(
                label="📦 JSON Dry-Run 다운로드",
                data=dry_run_json.encode("utf-8"),
                file_name=f"MIDAS_GEN_NX_DryRun_{geom.n_piles}P_{unit_sys.force}_{unit_sys.dist}.json",
                mime="application/json",
                width="stretch",
                key="tc_midas_dryrun_dl",
            )

        with st.expander("📋 생성된 REST API 단계별 요청 페이로드 미리보기 (Dry-Run)", expanded=False):
            step_df = pd.DataFrame([
                {"순서": s.step_no, "Method": s.method, "Endpoint": s.endpoint, "설명": s.description}
                for s in bundle.steps
            ])
            st.dataframe(step_df, width="stretch", hide_index=True)

    render_section_header(
        "Phase 1 (Python 1D FEM) vs Phase 2 (MIDAS GEN NX) 해석 결과 비교",
        right_badge="/post/TABLE (SVC 사용하중 조합 필터링 · 절대차·허용치 비율 병기)",
        step_label="STEP 3",
    )
    with st.container(border=False, key="dw_step_box_tc_midas_3"):
        live_tables = st.session_state.get(live_tables_key, {})
        disp_resp = live_tables.get("DISPLACEMENTG")
        bf_resp = live_tables.get("BEAMFORCE")

        with st.expander("🔍 오프라인 /post/TABLE 응답 JSON 업로드로 비교 테이블 검증 (선택)", expanded=False):
            up_c1, up_c2 = st.columns(2, gap="small")
            with up_c1:
                up_disp = st.file_uploader("DISPLACEMENTG 응답 JSON", type=["json"], key="tc_up_disp")
                if up_disp is not None:
                    try:
                        disp_resp = json.loads(up_disp.getvalue().decode("utf-8"))
                    except Exception as exc:
                        st.error(f"DISPLACEMENTG JSON 파싱 오류: {exc}")
            with up_c2:
                up_bf = st.file_uploader("BEAMFORCE 응답 JSON", type=["json"], key="tc_up_bf")
                if up_bf is not None:
                    try:
                        bf_resp = json.loads(up_bf.getvalue().decode("utf-8"))
                    except Exception as exc:
                        st.error(f"BEAMFORCE JSON 파싱 오류: {exc}")

        comp_df = build_phase1_vs_midas_comparison(
            evaluation=design,
            unit_sys=unit_sys,
            displacement_resp=disp_resp,
            beamforce_resp=bf_resp,
        )
        st.dataframe(comp_df, width="stretch", hide_index=True)


def _render_kds_criteria_tab(consts: DesignConstants) -> None:
    """TAB 5: 타워크레인 PHC 말뚝기초 KDS 구조·지반 설계기준 및 산정식 안내."""
    render_section_header(
        f"타워크레인 PHC 말뚝기초 KDS 구조·지반 설계기준 안내 ({consts.design_code})",
        right_badge="KDS 11 50 15 · KDS 14 20 20 · KDS 14 20 22 · KDS 41 12 00",
    )

    criteria_rows = [
        {
            "검토 구분": "360° 선회 말뚝 축력 · 수평력",
            "적용 산정식 / 원리": "강체 기초판 가정: N_i(θ) = P_tot/n + M_y(θ)·x_i/Σx² + M_x(θ)·y_i/Σy² (M_base = M + H·H_cap), 수평력 벡터합 H_i = H/n + T×r_i/Σr²",
            "설계기준 / 기본값": "5° 간격(0°/45°/90° 필수 포함) 전 방향 포락",
            "비고": "사용하중 기준 압축(Ra) 및 인발(0.10·Ra) 판정",
        },
        {
            "검토 구분": "다층 지반 1D 말뚝 수평거동",
            "적용 산정식 / 원리": "0.5m 간격 1D Euler-Bernoulli Beam + 지층별 수평지반반력계수(kh) 및 군말뚝 저감계수(S/D 보간) Winkler Spring FEM",
            "설계기준 / 기본값": "KDS 11 50 15 보수적 상시 허용변위 min(0.01·D, 15mm)",
            "비고": "PHC D500=5.0mm, D600=6.0mm 기본 적용",
        },
        {
            "검토 구분": "말뚝 배치 · 기하 및 형상비 기준",
            "적용 산정식 / 원리": "중심 1본 필수 + 외곽 연단 1.25D 기준(최소 간격 2.5D), 자동 최적화 5본→9본 우선(과소 시 7본), 최소 5% 안전여유(D/C < 0.95)",
            "설계기준 / 기본값": "표준규격표 우선 (7.0~8.0×1.5 / 8.5×1.6 / 9.0×1.7 / 9.5×1.9 / 10.0×2.1m) · 폭 최대 10m · 4.0 ≤ 폭/두께 ≤ 6.0",
            "비고": "강체 기초판 거동 확보 및 시공성 반영",
        },
        {
            "검토 구분": "말뚝 길이 L 및 선단 지지 조건",
            "적용 산정식 / 원리": "현장 위치별 예상길이 L 입력 (기본 12.0m), 하부 1m 풍화암(kh=120,000 kN/m³) 근입 기본 구성",
            "설계기준 / 기본값": "풍화암/연암 근입 시 선단 연직 구속 · 비암반 시 Kv = a·Ep·Ap/L (a=0.014(L/D)+0.72)",
            "비고": "풍화암/연암/풍화토/단일지반 4종 선택 가능",
        },
        {
            "검토 구분": "기초판 1·2방향 전단 및 휨 배근",
            "적용 산정식 / 원리": (
                "KDS 14 20 22(4.11.2) 2방향 뚫림전단(ks·kbo·cu 반영, φ=0.75) · (4.2-1) 1방향 전단 · (4.11.7) 불균형모멘트 휨 전달 · "
                "KDS 14 20 20(표 4.1-2, 4.1.2) 휨설계 · KDS 14 20 50(4.6.2) 수축·온도철근 100%(상한 1,800 mm²/m) 하부 배치 및 상부 실소요 최소배근"
            ),
            "설계기준 / 기본값": "KDS 14 20 20 · KDS 14 20 22 · KDS 14 20 50 (KS D 3504 공칭단면적)",
            "비고": "인발·들뜸 시 상부 인장철근 및 마스트 외곽 최소 폭 자동 검토",
        },
        {
            "검토 구분": "지내력기초(직접기초) 안정성",
            "적용 산정식 / 원리": (
                "KDS 11 50 05 얕은기초 설계기준: 360° 24×24 무인장 평형해 최대 접지압 q_max ≤ 1.0×qa(할증 없음), "
                "가동시 전도 FS≥2.0(e≤B/4, 접지율≥75%), 비가동시 전도 FS≥1.5(e≤B/3, 접지율≥50%), 활동 FS=μ·V/H≥1.5 (수동토압 미고려)"
            ),
            "설계기준 / 기본값": "KDS 11 50 05 · 피복 기본값(지내력 하부 80mm / 말뚝 하부 150mm / 상부 50mm, 수정 가능)",
            "비고": "지반프리셋: 풍화토 200·300 / 풍화암 500 / 연암 1,000 kN/m² · 직접입력",
        },
    ]
    st.dataframe(pd.DataFrame(criteria_rows), width="stretch", hide_index=True)

    st.markdown('<div style="height:0.4rem;"></div>', unsafe_allow_html=True)
    k_c1, k_c2 = st.columns(2, gap="medium")
    with k_c1:
        st.markdown("##### ① 적용 하중조합 (KDS 41 12 00)")
        lc_rows = []
        for lc_name, lf in consts.service_load_factors.items():
            st_lbl = "가동시" if lf.resolved_load_state(lc_name) == "in_service" else "비가동시"
            lc_rows.append({
                "구분": "사용하중 (말뚝 지지력·변위)",
                "조합명": lc_name,
                "기초판 자중": f"{lf.dead_cap:.2f} D",
                "타워 하중": f"{st_lbl} (P×{lf.crane_P:.2f}, M×{lf.crane_M:.2f}, H×{lf.crane_H:.2f})",
            })
        for lc_name, lf in consts.ultimate_load_factors.items():
            st_lbl = "가동시" if lf.resolved_load_state(lc_name) == "in_service" else "비가동시"
            lc_rows.append({
                "구분": "계수하중 (기초판 전단·휨)",
                "조합명": lc_name,
                "기초판 자중": f"{lf.dead_cap:.2f} D",
                "타워 하중": f"{st_lbl} (P×{lf.crane_P:.2f}, M×{lf.crane_M:.2f}, H×{lf.crane_H:.2f})",
            })
        st.dataframe(pd.DataFrame(lc_rows), width="stretch", hide_index=True)

    with k_c2:
        st.markdown("##### ② 강도감소계수(φ) 및 PHC 표준 단면 제원")
        phi = consts.strength_reduction_factors
        phi_rows = [
            {"항목": "기초판 휨모멘트 (인장지배)", "적용값": f"φ = {phi.flexure_tension_controlled:.2f}", "비고": "KDS 14 20 20"},
            {"항목": "기초판 1·2방향 전단 (펀칭)", "적용값": f"φ = {phi.shear_and_punching:.2f}", "비고": "KDS 14 20 22"},
            {"항목": "허용 인발지지력 비율", "적용값": f"{consts.phc_pile_catalog.uplift_to_compression_ratio * 100:.0f}% × Ra", "비고": "입력 허용압축지지력 연동"},
        ]
        for sz in consts.phc_pile_catalog.specs.values():
            phi_rows.append({
                "항목": sz.name,
                "적용값": f"D={int(sz.diameter_m*1000)}mm, t={int(sz.thickness_m*1000)}mm",
                "비고": f"기본 Ra={sz.default_allowable_compression_kN:,.0f} kN · Ma={sz.allowable_moment_kNm:,.0f} kN·m · Va={sz.allowable_shear_kN:,.0f} kN",
            })
        st.dataframe(pd.DataFrame(phi_rows), width="stretch", hide_index=True)

    render_kds_reference_viewer(
        default_codes=["115005", "115015", "142020", "142022", "142050", "142070", "411200"],
        key_prefix="tc_kds_viewer",
    )


def _render_step_inputs_top_down(consts: DesignConstants, state_si: Dict[str, Any]) -> tuple[
    AutoDesignInput | None,
    Literal["fixed", "pinned"],
    UnitSystem,
    TipBearingPreset,
    Literal["pile", "spread"],
    SpreadSoilConfig,
]:
    """장비하중 모듈과 동일한 위→아래 전폭 STEP 0 · STEP 1 입력 영역 (PHC 말뚝기초 / 지내력기초 공용)."""
    default_raw = _load_default_raw_dict()
    phc_cat = consts.phc_pile_catalog
    uplift_ratio = phc_cat.uplift_to_compression_ratio

    # 단위 전환 발생 시 이전 단위 수치를 SI로 보존 후 새 단위로 정확 환산 (P0-3)
    unit_sys = _handle_unit_change_if_needed(state_si)
    f_lbl = unit_sys.force_label
    m_lbl = unit_sys.moment_label
    d_lbl = unit_sys.dist_label
    s_lbl = unit_sys.bearing_label

    # =========================================================================
    # STEP 0: 기초 형식 선택 · 타워 기종 불러오기 · 단위계 · 말뚝/지내력 조건
    # =========================================================================
    cur_fmode: Literal["pile", "spread"] = (
        "spread" if state_si.get("foundation_mode") == "spread" else "pile"
    )
    render_section_header(
        "기초 형식 선택 · 타워 기종 불러오기 · 단위계 및 지반/말뚝 조건",
        right_badge="",
        step_label="STEP 0",
    )
    with st.container(border=False, key="dw_step_box_tc_0"):
        fm_c1, fm_c2 = st.columns([1.8, 2.2], gap="small", vertical_alignment="center")
        with fm_c1:
            foundation_mode: Literal["pile", "spread"] = st.radio(
                "검토 기초 형식 선택",
                options=["pile", "spread"],
                index=0 if cur_fmode == "pile" else 1,
                format_func=lambda m: "🔩 PHC 말뚝기초" if m == "pile" else "🧱 지내력기초 (직접기초)",
                horizontal=True,
                key="tc_foundation_mode_radio",
            )
            if foundation_mode != cur_fmode:
                auto_bot_cov = (
                    float(consts.spread_footing_design.default_bottom_cover_mm)
                    if foundation_mode == "spread"
                    else float(consts.pile_cap_design.default_bottom_cover_mm)
                )
                auto_top_cov = (
                    float(consts.spread_footing_design.default_top_cover_mm)
                    if foundation_mode == "spread"
                    else float(consts.pile_cap_design.default_top_cover_mm)
                )
                state_si["bottom_cover_mm"] = auto_bot_cov
                state_si["top_cover_mm"] = auto_top_cov
                st.session_state["tc_bot_cover_mm"] = auto_bot_cov
                st.session_state["tc_top_cover_mm"] = auto_top_cov
            state_si["foundation_mode"] = foundation_mode
        with fm_c2:
            if foundation_mode == "spread":
                st.caption(
                    "📌 **지내력기초 (KDS 11 50 05 · KDS 14 20 70):** 할증 없음(`1.0×qa`) · "
                    "가동 `e≤B/4(FS≥2.0)` · 비가동 `e≤B/3(FS≥1.5)` · 활동 `FS≥1.5` · 기본 피복 `하부 80 / 상부 50mm`"
                )
            else:
                st.caption(
                    "📌 **PHC 말뚝기초 (KDS 11 50 15 · KDS 14 20):** 중심 1본 + 외곽 `1.25D` · "
                    "360° 선회 축력·1D Winkler FEM 수평거동 · 기본 피복 `하부 150 / 상부 50mm`"
                )

        crane_db_list = load_tower_crane_db()
        tip_presets = consts.tip_bearing_presets
        selected_tip_preset = next(
            (tp for tp in tip_presets if tp.label == state_si.get("tip_preset_label")),
            tip_presets[0],
        )

        # 1행 (균등 4열 격자 기준: 2칸 기종불러오기 | 1칸 힘·길이 단위 | 1칸 선단 지지층 또는 지반 프리셋)
        r0_crane, r0_unit, r0_tip = st.columns([2, 1, 1], gap="small", vertical_alignment="bottom")
        with r0_crane:
            cq1, cq2 = st.columns([3.1, 0.9], gap="small", vertical_alignment="bottom")
            with cq1:
                if crane_db_list:
                    id_list = [c["id"] for c in crane_db_list]
                    cur_cid = state_si.get("selected_crane_id")
                    def_c_idx = id_list.index(cur_cid) if cur_cid in id_list else 0
                    q_sel_idx = st.selectbox(
                        "저장된 타워크레인 기종 선택",
                        options=list(range(len(crane_db_list))),
                        index=def_c_idx,
                        format_func=lambda i: (
                            f"{'★ ' if crane_db_list[i].get('is_favorite') else ''}"
                            f"[{normalize_crane_type(crane_db_list[i]['crane_type'])}] "
                            f"{crane_db_list[i]['model_name']} ({crane_db_list[i]['capacity_ton']:.0f}t / JIB {crane_db_list[i]['jib_length_m']:.0f}m)"
                        ),
                        key="tc_quick_crane_sel",
                    )
            with cq2:
                if crane_db_list and st.button("📥 불러오기", width="stretch", key="tc_quick_crane_load_btn"):
                    _apply_crane_preset_to_state(crane_db_list[q_sel_idx], state_si, unit_sys)
                    st.toast(f"'{crane_db_list[q_sel_idx]['model_name']}' 제원이 적용되었습니다!", icon="🏗️")
                    st.rerun()

        force_options: list[ForceUnitCode] = ["KN", "TONF", "KGF", "N"]
        dist_options: list[DistUnitCode] = ["M", "MM", "CM"]
        with r0_unit:
            cu1, cu2 = st.columns(2, gap="small")
            with cu1:
                sel_force: ForceUnitCode = st.selectbox(
                    "힘 (FORCE)",
                    options=force_options,
                    format_func=lambda u: {"KN": "kN", "TONF": "tonf", "KGF": "kgf", "N": "N"}[u],
                    key="tc_unit_force",
                )
            with cu2:
                sel_dist: DistUnitCode = st.selectbox(
                    "길이 (DIST)",
                    options=dist_options,
                    format_func=lambda u: {"M": "m", "MM": "mm", "CM": "cm"}[u],
                    key="tc_unit_dist",
                )
        if (sel_force, sel_dist) != st.session_state.get("tc_last_unit"):
            unit_sys = _handle_unit_change_if_needed(state_si)
            f_lbl = unit_sys.force_label
            m_lbl = unit_sys.moment_label
            d_lbl = unit_sys.dist_label
            s_lbl = unit_sys.bearing_label

        # 지내력기초 지반 프리셋 목록
        sp_presets = consts.spread_footing_design.soil_presets
        sp_preset_keys = [p.key for p in sp_presets] + ["custom"]
        sp_preset_map = {p.key: p for p in sp_presets}

        with r0_tip:
            if foundation_mode == "pile":
                tip_labels = [tp.label for tp in tip_presets]
                sel_tip_label = st.selectbox(
                    "선단 지지층 조건",
                    options=tip_labels,
                    key="tc_tip_preset_sel",
                )
                selected_tip_preset = next((tp for tp in tip_presets if tp.label == sel_tip_label), tip_presets[0])
                state_si["tip_preset_label"] = sel_tip_label
            else:
                cur_sp_key = state_si.get("spread_soil_preset_key", "weathered_soil_300")
                if cur_sp_key not in sp_preset_keys:
                    cur_sp_key = "weathered_soil_300"
                sel_sp_key = st.selectbox(
                    "지반 허용지내력 프리셋",
                    options=sp_preset_keys,
                    index=sp_preset_keys.index(cur_sp_key),
                    format_func=lambda k: sp_preset_map[k].label if k in sp_preset_map else "직접 입력 (사용자 지정)",
                    key="tc_sp_soil_preset_sel",
                )
                if sel_sp_key != state_si.get("spread_soil_preset_key"):
                    state_si["spread_soil_preset_key"] = sel_sp_key
                    if sel_sp_key in sp_preset_map:
                        p_obj = sp_preset_map[sel_sp_key]
                        state_si["spread_qa_kPa"] = float(p_obj.qa_kPa)
                        state_si["spread_mu"] = float(p_obj.default_mu)
                        st.session_state["tc_sp_qa_user"] = round(unit_sys.kPa_to_bearing(float(p_obj.qa_kPa)), 2)
                        st.session_state["tc_sp_mu"] = float(p_obj.default_mu)

        # 2행: 모드별 분기 (PHC 말뚝기초 vs 지내력기초)
        spec_500 = phc_cat.specs["PHC_D500"]
        spec_600 = phc_cat.specs["PHC_D600"]
        if foundation_mode == "pile":
            p1, p2, p3, p4 = st.columns(4, gap="small")
            with p1:
                ra_500_user = st.number_input(
                    f"PHC D500 허용압축 ({f_lbl})",
                    min_value=1.0,
                    step=round(unit_sys.kN_to_force(50.0), 2) or 1.0,
                    key="tc_ra_500",
                )
                use_d500 = st.checkbox(
                    f"D500 검토 포함 (인발 10%: {ra_500_user * uplift_ratio:,.1f} {f_lbl})",
                    key="tc_use_d500",
                )
            with p2:
                ra_600_user = st.number_input(
                    f"PHC D600 허용압축 ({f_lbl})",
                    min_value=1.0,
                    step=round(unit_sys.kN_to_force(50.0), 2) or 1.0,
                    key="tc_ra_600",
                )
                use_d600 = st.checkbox(
                    f"D600 검토 포함 (인발 10%: {ra_600_user * uplift_ratio:,.1f} {f_lbl})",
                    key="tc_use_d600",
                )
            with p3:
                pile_length_m = st.number_input(
                    "모델링 말뚝 길이 L (m)",
                    min_value=3.0,
                    max_value=50.0,
                    step=0.5,
                    help="1D 수평거동 FEM 및 MIDAS GEN NX 말뚝 Beam 분할 길이 (예: 7.0m, 12.0m)",
                    key="tc_pile_len_m",
                )
                st.caption("현장 위치별 예상길이로 입력")
            with p4:
                head_cond: Literal["fixed", "pinned"] = st.selectbox(
                    "말뚝 두부 결합 조건",
                    options=["fixed", "pinned"],
                    format_func=lambda v: "두부 고정 (Fixed)" if v == "fixed" else "두부 힌지 (Pinned — FRLS)",
                    key="tc_head_cond",
                )
                st.caption("말뚝 선단 지지불가인 경우 힌지 조건")

            state_si["use_d500"] = bool(use_d500)
            state_si["use_d600"] = bool(use_d600)
            state_si["ra_500_kN"] = unit_sys.force_to_kN(float(ra_500_user))
            state_si["ra_600_kN"] = unit_sys.force_to_kN(float(ra_600_user))
            state_si["pile_length_m"] = float(pile_length_m)
            state_si["head_cond"] = head_cond

            soil_cfg = SpreadSoilConfig(
                soil_label=sp_preset_map[state_si.get("spread_soil_preset_key", "weathered_soil_300")].label
                if state_si.get("spread_soil_preset_key") in sp_preset_map
                else f"직접 입력 ({state_si.get('spread_qa_kPa', 300.0):,.0f} kN/m²)",
                allowable_bearing_kPa=float(state_si.get("spread_qa_kPa", 300.0)),
                friction_coeff_mu=float(state_si.get("spread_mu", 0.50)),
                apply_buoyancy=bool(state_si.get("spread_apply_buoyancy", False)),
                groundwater_depth_from_cap_top_m=float(state_si.get("spread_gw_depth_m", 0.0)),
            )
        else:
            use_d500 = True
            use_d600 = False
            pile_length_m = float(state_si.get("pile_length_m", 12.0))
            head_cond = "fixed"
            is_custom_soil = state_si.get("spread_soil_preset_key") == "custom"

            sp1, sp2, sp3, sp4 = st.columns(4, gap="small")
            with sp1:
                qa_user_val = st.number_input(
                    f"설계 허용지내력 qa ({s_lbl})",
                    min_value=0.1,
                    step=round(unit_sys.kPa_to_bearing(10.0), 2) or 1.0,
                    disabled=not is_custom_soil,
                    help="가동시·비가동시 모두 단기 할증 없이 1.0×qa 보수 적용. 직접 변경하려면 프리셋을 '직접 입력'으로 선택하세요.",
                    key="tc_sp_qa_user",
                )
                st.caption("할증 미적용 (가동·비가동 동일 1.0×qa)")
            with sp2:
                sp_mu_val = st.number_input(
                    "기초 저면 마찰계수 μ",
                    min_value=0.10,
                    max_value=1.00,
                    step=0.05,
                    help=(
                        "📌 기초 저면-지반 활동 마찰계수 μ (KDS 11 50 05 · 도로교설계기준 참고):\n"
                        "• 점성토 (보수 적용): 0.30 ~ 0.40\n"
                        "• 사질토 · 풍화토 (200~300 kN/m²): 0.45 ~ 0.50\n"
                        "• 조밀 자갈 · 풍화암 (500 kN/m²): 0.55 ~ 0.60\n"
                        "• 연암 · 경암 (1,000 kN/m² 이상): 0.60 ~ 0.70\n"
                        "• 원칙: μ = tan δ (현장타설 콘크리트 δ ≈ (2/3~3/4)φ)\n"
                        "⚠️ 주의: 기초 저면에 방수시트·PE필름이 끼는 경우 마찰이 크게 저하(0.30~0.35 이하)되므로 저감 입력 필요.\n"
                        "※ 활동 안전율 FS = μ·(V+W-U)/H ≥ 1.5 (전면 수동토압 미고려 보수 기준)"
                    ),
                    key="tc_sp_mu",
                )
                st.caption("활동 안전율 FS ≥ 1.5 (수동토압 미고려)")
            with sp3:
                sp_buoy = st.checkbox(
                    "지하수위 부력 고려 (U)",
                    key="tc_sp_buoy",
                    help="지하수위가 기초판 하단보다 높은 경우 부력(9.81 kN/m³)을 연직력에서 차감합니다.",
                )
                sp_gw_m = 0.0
                if sp_buoy:
                    sp_gw_m = st.number_input(
                        "기초판 상단~지하수위 깊이 (m)",
                        min_value=0.0,
                        max_value=10.0,
                        step=0.1,
                        key="tc_sp_gw_m",
                    )
                else:
                    st.caption("미체크 시 부력 U = 0")
            with sp4:
                st.markdown(
                    '<div style="background:var(--color-bg-subtle); border:1px solid var(--color-border-default); '
                    'border-radius:8px; padding:7px 10px; font-size:0.76rem; color:var(--color-text-secondary); line-height:1.45;">'
                    '<b>안정성 판정 기준 (KDS 11 50 05)</b><br>'
                    '• 가동: e ≤ B/4 (FS≥2.0) · 접지≥75%<br>'
                    '• 비가동: e ≤ B/3 (FS≥1.5) · 접지≥50%'
                    '</div>',
                    unsafe_allow_html=True,
                )

            qa_kPa_cur = (
                max(0.1, unit_sys.bearing_to_kPa(float(qa_user_val)))
                if is_custom_soil
                else float(sp_preset_map[state_si["spread_soil_preset_key"]].qa_kPa)
            )
            state_si["spread_qa_kPa"] = qa_kPa_cur
            state_si["spread_mu"] = float(sp_mu_val)
            state_si["spread_apply_buoyancy"] = bool(sp_buoy)
            state_si["spread_gw_depth_m"] = float(sp_gw_m)
            soil_lbl_str = (
                f"직접 입력 ({qa_user_val:,.1f} {s_lbl})"
                if is_custom_soil
                else sp_preset_map[state_si["spread_soil_preset_key"]].label
            )
            soil_cfg = SpreadSoilConfig(
                soil_label=soil_lbl_str,
                allowable_bearing_kPa=qa_kPa_cur,
                friction_coeff_mu=float(sp_mu_val),
                apply_buoyancy=bool(sp_buoy),
                groundwater_depth_from_cap_top_m=float(sp_gw_m),
            )

    selected_piles: list[CandidatePile] = []
    if use_d500:
        ra500_kN = state_si["ra_500_kN"]
        selected_piles.append(
            CandidatePile(
                name=spec_500.name,
                diameter_m=spec_500.diameter_m,
                thickness_m=spec_500.thickness_m,
                Ep_MPa=spec_500.Ep_MPa,
                Ip_m4=spec_500.Ip_m4,
                allowable_compression_kN=ra500_kN,
                allowable_uplift_kN=round(ra500_kN * uplift_ratio, 4),
                allowable_moment_kNm=spec_500.allowable_moment_kNm,
                allowable_shear_kN=spec_500.allowable_shear_kN,
            )
        )
    if use_d600:
        ra600_kN = state_si["ra_600_kN"]
        selected_piles.append(
            CandidatePile(
                name=spec_600.name,
                diameter_m=spec_600.diameter_m,
                thickness_m=spec_600.thickness_m,
                Ep_MPa=spec_600.Ep_MPa,
                Ip_m4=spec_600.Ip_m4,
                allowable_compression_kN=ra600_kN,
                allowable_uplift_kN=round(ra600_kN * uplift_ratio, 4),
                allowable_moment_kNm=spec_600.allowable_moment_kNm,
                allowable_shear_kN=spec_600.allowable_shear_kN,
            )
        )

    # =========================================================================
    # STEP 1: 타워크레인 제원표 하중 (엑셀표식 통일) · 마스트 치수 · 기초판·지반 조건
    # =========================================================================
    st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
    render_section_header(
        "타워크레인 제원표 하중 (가동시 · 비가동시 엑셀표식) 및 기초판·지반 조건",
        right_badge="",
        step_label="STEP 1",
    )
    parsed_result: AutoDesignInput | None = None
    with st.container(border=False, key="dw_step_box_tc_1"):
        # 1행 (균등 4열 [1, 1, 1, 1]: 기종명 | 마스트 가로 | 마스트 세로 | 입력 방식 + 계수하중 체크)
        top_i1, top_i2, top_i3, top_i4 = st.columns(4, gap="small")
        with top_i1:
            proj_name = st.text_input("기종명 / 검토명", key="tc_proj_name")
        with top_i2:
            mast_wx_user = st.number_input(f"마스트 가로 ({d_lbl})", min_value=0.1, key="tc_mast_wx")
        with top_i3:
            mast_wy_user = st.number_input(f"마스트 세로 ({d_lbl})", min_value=0.1, key="tc_mast_wy")
        with top_i4:
            input_mode = st.selectbox(
                "하중 입력 방식",
                options=["제원표 직접 입력 (M, V, H, Mt)", "JSON 파일 로드"],
                key="tc_input_mode",
            )
            is_factored = st.checkbox(
                "입력 하중이 이미 계수하중임",
                key="tc_is_factored",
                help=(
                    "• 체크 해제(기본 — 국내 일반 타워사 제원표): 입력값을 '사용하중(비계수)'으로 간주해 말뚝은 1.0배, 기초판 RC 검토 시 가동 1.4배·비가동 1.3배를 자동 곱합니다.\n"
                    "• 체크 시(유럽 EN/FEM 등 계수하중 제원표): 기초판 RC는 1.0배 그대로 쓰고, 말뚝 사용하중 검토 시 가동 ÷1.4 · 비가동 ÷1.3으로 자동 역환산합니다."
                ),
            )

        state_si["proj_name"] = proj_name
        state_si["mast_width_x_m"] = unit_sys.dist_to_m(float(mast_wx_user))
        state_si["mast_width_y_m"] = unit_sys.dist_to_m(float(mast_wy_user))
        state_si["mast_base_width_m"] = max(state_si["mast_width_x_m"], state_si["mast_width_y_m"])
        state_si["is_factored"] = bool(is_factored)
        state_si["input_mode"] = input_mode

        if not selected_piles:
            st.error("PHC D500 또는 D600 중 최소 1개 이상 선택해 주세요.")
        elif input_mode == "JSON 파일 로드":
            uploaded = st.file_uploader("설계 입력 JSON (.json)", type=["json"], key="tc_json_uploader")
            if uploaded is not None:
                try:
                    raw_data = json.loads(uploaded.getvalue().decode("utf-8"))
                    parsed = AutoDesignInput.model_validate(raw_data)
                    upd_dc = parsed.design_constraints.model_copy(
                        update={"lateral_fem_pile_length_m": float(pile_length_m)}
                    )
                    parsed_result = parsed.model_copy(
                        update={"candidate_piles": selected_piles, "design_constraints": upd_dc}
                    )
                except Exception as exc:
                    st.error(f"JSON 입력 검증 오류: {exc}")
            else:
                parsed_def = AutoDesignInput.model_validate(default_raw)
                upd_dc_def = parsed_def.design_constraints.model_copy(
                    update={"lateral_fem_pile_length_m": float(pile_length_m)}
                )
                parsed_result = parsed_def.model_copy(
                    update={"candidate_piles": selected_piles, "design_constraints": upd_dc_def}
                )
        else:
            dc_def = default_raw["design_constraints"]
            tbl_ver = st.session_state.get("tc_multi_jib_ver", 0)
            seed_token = (tbl_ver, unit_sys.force, unit_sys.dist)
            if st.session_state.get("tc_in_seed_token") != seed_token:
                st.session_state["tc_in_seed_df"] = _cases_to_table_df(state_si["in_service_cases_si"], unit_sys)
                st.session_state["tc_in_seed_token"] = seed_token
            out_seed_list = state_si.get("out_service_cases_si") or [state_si["out_service_si"]]
            if st.session_state.get("tc_out_seed_token") != seed_token:
                st.session_state["tc_out_seed_df"] = _cases_to_table_df(out_seed_list, unit_sys)
                st.session_state["tc_out_seed_token"] = seed_token

            lc1, lc2 = st.columns(2, gap="medium")
            with lc1:
                h_in1, h_in2 = st.columns([2.3, 1.3], gap="small", vertical_alignment="bottom")
                with h_in1:
                    st.markdown(f"**① 가동시 (In-Service) 하중표** (`{m_lbl}`, `{f_lbl}`)")
                with h_in2:
                    b_in_add, b_in_del = st.columns(2, gap="small")
                    with b_in_add:
                        add_in_clicked = st.button("➕ 행 추가", width="stretch", key="tc_in_add_row_btn")
                    with b_in_del:
                        del_in_clicked = st.button(
                            "🗑️ 행 삭제",
                            width="stretch",
                            disabled=len(state_si["in_service_cases_si"]) <= 1,
                            key="tc_in_del_row_btn",
                        )

                ed_in_df = st.data_editor(
                    st.session_state["tc_in_seed_df"],
                    num_rows="dynamic",
                    width="stretch",
                    key=f"tc_in_table_editor_{tbl_ver}_{unit_sys.force}_{unit_sys.dist}",
                )
                in_cases_payload = _table_df_to_cases_si(ed_in_df, unit_sys, default_prefix="가동")
                if in_cases_payload:
                    state_si["in_service_cases_si"] = in_cases_payload
                else:
                    in_cases_payload = list(state_si["in_service_cases_si"])

                if add_in_clicked:
                    last_c = dict(state_si["in_service_cases_si"][-1])
                    last_c["label"] = f"가동 {len(state_si['in_service_cases_si']) + 1}"
                    state_si["in_service_cases_si"].append(last_c)
                    st.session_state["tc_multi_jib_ver"] = tbl_ver + 1
                    st.rerun()
                if del_in_clicked and len(state_si["in_service_cases_si"]) > 1:
                    state_si["in_service_cases_si"].pop()
                    st.session_state["tc_multi_jib_ver"] = tbl_ver + 1
                    st.rerun()

            with lc2:
                h_out1, h_out2 = st.columns([2.3, 1.3], gap="small", vertical_alignment="bottom")
                with h_out1:
                    st.markdown(f"**② 비가동시 (Out-of-Service) 하중표** (`{m_lbl}`, `{f_lbl}`)")
                with h_out2:
                    b_out_add, b_out_del = st.columns(2, gap="small")
                    with b_out_add:
                        add_out_clicked = st.button("➕ 행 추가", width="stretch", key="tc_out_add_row_btn")
                    with b_out_del:
                        del_out_clicked = st.button(
                            "🗑️ 행 삭제",
                            width="stretch",
                            disabled=len(out_seed_list) <= 1,
                            key="tc_out_del_row_btn",
                        )

                ed_out_df = st.data_editor(
                    st.session_state["tc_out_seed_df"],
                    num_rows="dynamic",
                    width="stretch",
                    key=f"tc_out_table_editor_{tbl_ver}_{unit_sys.force}_{unit_sys.dist}",
                )
                out_cases_payload = _table_df_to_cases_si(ed_out_df, unit_sys, default_prefix="비가동")
                if out_cases_payload:
                    state_si["out_service_cases_si"] = out_cases_payload
                    state_si["out_service_si"] = dict(max(out_cases_payload, key=lambda c: abs(c["M_overturning_kNm"])))
                else:
                    out_cases_payload = list(out_seed_list)

                if add_out_clicked:
                    last_o = dict(state_si["out_service_cases_si"][-1])
                    last_o["label"] = f"비가동 {len(state_si['out_service_cases_si']) + 1}"
                    state_si["out_service_cases_si"].append(last_o)
                    st.session_state["tc_multi_jib_ver"] = tbl_ver + 1
                    st.rerun()
                if del_out_clicked and len(state_si["out_service_cases_si"]) > 1:
                    state_si["out_service_cases_si"].pop()
                    state_si["out_service_si"] = dict(
                        max(state_si["out_service_cases_si"], key=lambda c: abs(c["M_overturning_kNm"]))
                    )
                    st.session_state["tc_multi_jib_ver"] = tbl_ver + 1
                    st.rerun()

            # 기초판 제약 · 재료강도 · 지반 조건 (기본값 세팅 완료 — 필요 시 펼쳐서 수정)
            presets = consts.soil_presets
            preset_labels = [p.label for p in presets] + ["직접 입력 (단일 지반 kh)"]

            with st.expander(
                "⚙️ 기초판 제약 · 재료 강도 · 상부 배근 기준 (기본값 설정 완료 — 필요 시 펼쳐서 조정)"
                if foundation_mode == "spread"
                else "⚙️ 기초판 제약 · 재료 강도 · 지반 조건 (기본값 설정 완료 — 필요 시 펼쳐서 조정)",
                expanded=False,
            ):
                # 1행 (균등 4열): 기초판 치수·간격 제약
                g1, g2, g3, g4 = st.columns(4, gap="small")
                with g1:
                    max_cap_w = st.number_input("최대 기초판 폭 (m)", min_value=2.0, step=0.2, key="tc_max_cap_w")
                with g2:
                    min_cap_h = st.number_input("최소 기초판 두께 (m)", min_value=0.5, step=0.1, key="tc_min_cap_h")
                with g3:
                    max_cap_h = st.number_input("최대 기초판 두께 (m)", min_value=0.5, step=0.1, key="tc_max_cap_h")
                with g4:
                    if foundation_mode == "pile":
                        max_sp = st.number_input("최대 말뚝 간격 (m)", min_value=1.0, step=0.25, key="tc_max_sp")
                    else:
                        max_sp = float(state_si.get("max_sp", 6.0))
                        sel_top_rb_lbl = st.selectbox(
                            "기초판 상부 배근 기준",
                            options=[lbl for _, lbl in _TOP_REBAR_MODE_OPTIONS],
                            key="tc_top_rebar_mode_lbl",
                            help="내수압슬래브 배근(D13@300 또는 D10@300)을 기본으로 적용하며, 들뜸 자중 휨 소요량이 이를 초과하면 자동 보강합니다.",
                        )

                # 2행 (균등 4열): 재료강도 · 상부 지반 · 상세 옵션
                s1, s2, s3, s4 = st.columns(4, gap="small")
                with s1:
                    fck = st.number_input("콘크리트 fck (MPa)", min_value=18.0, step=3.0, key="tc_fck")
                with s2:
                    fy = st.number_input("철근 fy (D16↑, MPa)", min_value=300.0, step=50.0, key="tc_fy")
                    fy_small = st.number_input(
                        "철근 fy (D10·D13, MPa)",
                        min_value=300.0,
                        step=50.0,
                        help="D10·D13 이하 철근 항복강도 (기본 500 MPa / D16 이상은 상단 fy=600 MPa 적용)",
                        key="tc_fy_small",
                    )
                if foundation_mode == "pile":
                    with s3:
                        sel_soil_label = st.selectbox("상부 지반 상태 (간편 모드)", options=preset_labels, key="tc_soil_preset")
                        state_si["soil_preset"] = sel_soil_label
                        if sel_soil_label == "직접 입력 (단일 지반 kh)":
                            simple_kh = st.number_input("상부 지반 kh (kN/m³)", min_value=1000.0, step=1000.0, key="tc_custom_kh")
                            state_si["custom_kh"] = float(simple_kh)
                            simple_layer_name = "사용자 단일 지반"
                        else:
                            matched_preset = next((p for p in presets if p.label == sel_soil_label), presets[0])
                            simple_kh = matched_preset.kh_kN_m3
                            simple_layer_name = matched_preset.label.split("(")[0].strip()
                    with s4:
                        sel_top_rb_lbl = st.selectbox(
                            "기초판 상부 배근 기준",
                            options=[lbl for _, lbl in _TOP_REBAR_MODE_OPTIONS],
                            key="tc_top_rebar_mode_lbl",
                            help="내수압슬래브 배근(D13@300 또는 D10@300)을 기본으로 적용하며, 인발 소요량이 이를 초과하면 자동으로 보강합니다.",
                        )
                        top_rebar_mode_code = _TOP_REBAR_CODE_BY_LABEL.get(sel_top_rb_lbl, "slab_d13_300")
                        apply_lambda_s = st.checkbox(
                            "후판 전단 크기효과(λs) 적용",
                            key="tc_apply_lambda_s",
                            help="체크 시 KDS 14 20 22 크기효과계수(λs)를 보수적으로 반영합니다.",
                        )
                        include_16_combo = st.checkbox(
                            "비교용 1.2D + 1.6TC 조합 추가",
                            key="tc_inc_16_combo",
                            help="외부 검토서에서 1.6 계수(1.2D+1.6TC)를 적용한 경우와 비교할 때 체크하세요. 기초판 RC 단면 포락에 가동·비가동 1.2D+1.6TC 조합을 추가합니다.",
                        )
                        use_custom_disp = st.checkbox("허용 수평변위 직접 입력", key="tc_use_custom_disp")
                        allow_disp_val: float | None = None
                        if use_custom_disp:
                            allow_disp_val = st.number_input("허용 수평변위 (mm)", min_value=1.0, step=1.0, key="tc_allow_disp")
                            state_si["allow_disp"] = float(allow_disp_val)
                        else:
                            st.caption("허용변위(자동): D500=5mm · D600=6mm")
                else:
                    top_rebar_mode_code = _TOP_REBAR_CODE_BY_LABEL.get(sel_top_rb_lbl, "slab_d13_300")
                    use_custom_disp = False
                    allow_disp_val = None
                    simple_kh = 20000.0
                    simple_layer_name = "보통 지반"
                    with s3:
                        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                        apply_lambda_s = st.checkbox(
                            "후판 전단 크기효과(λs) 적용",
                            key="tc_apply_lambda_s",
                            help="체크 시 KDS 14 20 22 크기효과계수(λs)를 보수적으로 반영합니다.",
                        )
                        include_16_combo = st.checkbox(
                            "비교용 1.2D + 1.6TC 조합 추가",
                            key="tc_inc_16_combo",
                            help="외부 검토서에서 1.6 계수(1.2D+1.6TC)를 적용한 경우와 비교할 때 체크하세요. 기초판 RC 단면 포락에 가동·비가동 1.2D+1.6TC 조합을 추가합니다.",
                        )
                    with s4:
                        st.markdown('<div style="height:22px;"></div>', unsafe_allow_html=True)
                        st.caption("피복두께는 아래 행에서 직접 수정 가능 (유효깊이 d = H - 피복)")

                # 3행 (피복두께 설정 — 기초 형식 전환 시 말뚝 150/50 · 지내력 80/50 자동 세팅)
                cv1, cv2, cv3 = st.columns([1.0, 1.0, 2.0], gap="small", vertical_alignment="bottom")
                with cv1:
                    bot_cover_mm = st.number_input(
                        "하부 피복두께 (mm)",
                        min_value=20.0,
                        max_value=300.0,
                        step=10.0,
                        help="기본값 자동 세팅: PHC 말뚝기초 150mm / 지내력기초 80mm (유효깊이 d_bot = H - 하부피복)",
                        key="tc_bot_cover_mm",
                    )
                with cv2:
                    top_cover_mm = st.number_input(
                        "상부 피복두께 (mm)",
                        min_value=20.0,
                        max_value=300.0,
                        step=10.0,
                        help="기본값 자동 세팅: 50mm (유효깊이 d_top = H - 상부피복)",
                        key="tc_top_cover_mm",
                    )
                with cv3:
                    st.caption(
                        f"📏 적용 유효깊이 산정: `d_bot = H - {bot_cover_mm:.0f} mm` · `d_top = H - {top_cover_mm:.0f} mm` "
                        f"(기본값: {'지내력 하부 80' if foundation_mode == 'spread' else '말뚝 하부 150'} / 상부 50 mm)"
                    )

                state_si["max_cap_w"] = float(max_cap_w)
                state_si["min_cap_h"] = float(min_cap_h)
                state_si["max_cap_h"] = float(max_cap_h)
                state_si["fck"] = float(fck)
                state_si["fy"] = float(fy)
                state_si["fy_small"] = float(fy_small)
                state_si["max_sp"] = float(max_sp)
                state_si["use_custom_disp"] = bool(use_custom_disp)
                state_si["apply_lambda_s"] = bool(apply_lambda_s)
                state_si["include_16_combo"] = bool(include_16_combo)
                state_si["top_rebar_mode"] = top_rebar_mode_code
                state_si["bottom_cover_mm"] = float(bot_cover_mm)
                state_si["top_cover_mm"] = float(top_cover_mm)

                simple_profile = build_soil_profile_with_tip_bearing(
                    pile_length_m=float(pile_length_m),
                    upper_layer_name=simple_layer_name,
                    upper_kh_kN_m3=float(simple_kh),
                    tip_preset=selected_tip_preset,
                )
                soil_layers_payload: list[dict[str, object]] = [ly.model_dump() for ly in simple_profile.layers]
                if foundation_mode == "pile":
                    if len(simple_profile.layers) == 2:
                        st.caption(
                            f"↳ 자동 지층 (L={pile_length_m:.1f}m): "
                            f"`0~{simple_profile.layers[0].z_bottom_m:.1f}m` {simple_profile.layers[0].name} + "
                            f"`{simple_profile.layers[1].z_top_m:.1f}~{pile_length_m:.1f}m` {simple_profile.layers[1].name}"
                        )
                    else:
                        st.caption(f"↳ 자동 지층 (L={pile_length_m:.1f}m): 단일 {simple_profile.layers[0].name}")

                    use_multilayer = st.checkbox("고급: 다층 지반 주상도 직접 입력 사용", key="tc_use_multilayer")
                    state_si["use_multilayer"] = bool(use_multilayer)
                    if use_multilayer:
                        st.caption("0.0m부터 심도가 연속되도록 입력하십시오.")
                        default_layer_df = pd.DataFrame([
                            {
                                "name": ly["name"],
                                "z_top_m": float(ly["z_top_m"]),
                                "z_bottom_m": float(ly["z_bottom_m"]),
                                "kh_kN_m3": float(ly["kh_kN_m3"]),
                            }
                            for ly in default_raw["soil_profile"]["layers"]
                        ])
                        edited_layers_df = st.data_editor(
                            default_layer_df,
                            num_rows="dynamic",
                            width="stretch",
                            key="tc_advanced_soil_layers_editor",
                        )
                        clean_layers = edited_layers_df.dropna(subset=["name", "z_top_m", "z_bottom_m", "kh_kN_m3"])
                        if len(clean_layers) >= 1:
                            soil_layers_payload = [
                                {
                                    "name": str(row["name"]),
                                    "z_top_m": float(row["z_top_m"]),
                                    "z_bottom_m": float(row["z_bottom_m"]),
                                    "N_value": 0.0,
                                    "kh_kN_m3": float(row["kh_kN_m3"]),
                                }
                                for _, row in clean_layers.iterrows()
                            ]

            assembled = {
                "project_info": {"name": proj_name or "타워크레인 PHC 말뚝기초"},
                "crane_loads": {
                    "is_factored": is_factored,
                    "mast_base_width_m": state_si["mast_base_width_m"],
                    "mast_width_x_m": state_si["mast_width_x_m"],
                    "mast_width_y_m": state_si["mast_width_y_m"],
                    "in_service": in_cases_payload[0],
                    "in_service_cases": in_cases_payload if len(in_cases_payload) > 1 else None,
                    "out_of_service": out_cases_payload[0],
                    "out_of_service_cases": out_cases_payload if len(out_cases_payload) > 1 else None,
                },
                "design_constraints": {
                    "max_cap_width_m": max_cap_w,
                    "min_cap_thickness_m": min_cap_h,
                    "max_cap_thickness_m": max_cap_h,
                    "cap_thickness_step_m": float(dc_def["cap_thickness_step_m"]),
                    "fck_MPa": fck,
                    "fy_MPa": fy,
                    "fy_small_MPa": fy_small,
                    "min_pile_spacing_ratio_D": float(dc_def["min_pile_spacing_ratio_D"]),
                    "max_pile_spacing_m": max_sp,
                    "min_edge_distance_ratio_D": float(dc_def["min_edge_distance_ratio_D"]),
                    "allowable_lateral_disp_mm": allow_disp_val,
                    "lateral_fem_pile_length_m": float(pile_length_m),
                    "apply_shear_size_effect_lambda_s": bool(apply_lambda_s),
                    "top_rebar_mode": top_rebar_mode_code,
                    "bottom_cover_mm": float(bot_cover_mm),
                    "top_cover_mm": float(top_cover_mm),
                    "include_conservative_16_combo": bool(include_16_combo),
                },
                "candidate_piles": [p.model_dump() for p in selected_piles],
                "soil_profile": {"layers": soil_layers_payload},
            }
            try:
                parsed_result = AutoDesignInput.model_validate(assembled)
            except Exception as exc:
                st.error(f"입력 파라미터 검증 오류: {exc}")

    return parsed_result, head_cond, unit_sys, selected_tip_preset, foundation_mode, soil_cfg


def _compute_spread_input_signature(
    design_input: AutoDesignInput,
    soil_cfg: SpreadSoilConfig,
    unit_sys: UnitSystem,
) -> str:
    payload = {
        "input": design_input.model_dump(),
        "soil": soil_cfg.model_dump(),
        "unit_sys": unit_sys.model_dump(),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _compute_input_signature(
    design_input: AutoDesignInput,
    head_cond: str,
    unit_sys: UnitSystem,
) -> str:
    payload = {
        "input": design_input.model_dump(),
        "head_cond": head_cond,
        "unit_sys": unit_sys.model_dump(),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def render() -> None:
    """`dwenc-str-pl` 플랫폼 표준 진입 함수 (장비하중 모듈과 동일한 전폭 위→아래 STEP 구성)."""
    consts = load_design_constants()
    state_si = _init_tc_state_si(consts)

    # 대기 중인 검토 프로젝트 파일(.json) 복원 — 위젯 생성 전에 적용하여 키 충돌 완전 차단
    pending_proj = st.session_state.pop("_tc_pending_project_payload", None)
    if isinstance(pending_proj, dict):
        restored_us = apply_project_payload_to_session(pending_proj, state_si, st.session_state)
        _push_si_to_unit_widgets(state_si, restored_us, force_overwrite=True)
        loaded_name = str(
            (state_si.get("project") or {}).get("site_name")
            or state_si.get("proj_name")
            or "검토 파일"
        )
        st.toast(f"📂 '{loaded_name}' 검토 조건을 복원했습니다. 계산 실행 버튼을 눌러 결과를 확인하세요.", icon="✅")

    crane_cnt = len(load_tower_crane_db())

    with st.container():
        header_slot = st.container()

        tab_main, tab_crane_db, tab_opinion, tab_kds = ModuleLayout.tabs([
            "1. 검토 입력 · 판정",
            f"2. 타워 기종 DB 관리 ({crane_cnt}종)",
            "3. 검토의견서 작성",
            "4. 참고기준 · 자재규격",
        ])

        # 탭 바로 아래에서 아코디언 중첩 없이 STEP 0 → STEP 1 카드 즉시 노출
        with tab_main:
            (
                design_input,
                head_cond,
                unit_sys,
                selected_tip_preset,
                foundation_mode,
                soil_cfg,
            ) = _render_step_inputs_top_down(consts, state_si)
            st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)

            render_section_header(
                "구조검토 및 설계 모드 선택",
                right_badge="위 STEP 0·1 입력 수정 시 탭 이동 없이 즉시 반영",
                step_label="STEP 2",
            )
            with st.container(border=False, key="dw_step_box_tc_mode"):
                mode_c1, mode_c2 = st.columns([2.35, 1.65], gap="small", vertical_alignment="center")
                with mode_c1:
                    review_mode: Literal["auto", "expert"] = st.radio(
                        "검토 모드 선택",
                        options=["auto", "expert"],
                        format_func=lambda m: (
                            "⚡ 자동 최적 설계 · 판정"
                            if m == "auto"
                            else "🛠️ 전문가 모드 (수동배치 · 엑셀 · MIDAS)"
                        ),
                        horizontal=True,
                        label_visibility="collapsed",
                        key="tc_review_mode",
                    )
                with mode_c2:
                    st.caption(
                        "💡 **자동 최적 설계** 실행 후 **전문가 모드**로 전환하면 추천안이 수동 편집기에 자동 연동됩니다."
                    )

        with header_slot:
            def _format_tc_proj_preview(parsed_proj: dict[str, Any]) -> str:
                p_si = parsed_proj["state_si"]
                p_mode = "지내력기초" if p_si.get("foundation_mode") == "spread" else "PHC 말뚝기초"
                p_name = str(
                    (p_si.get("project") or {}).get("site_name")
                    or p_si.get("proj_name")
                    or "-"
                )
                saved_at = str(parsed_proj.get("saved_at") or "-")
                return f"**{p_mode}** · {p_name}  \n저장 시각: `{saved_at}`"

            ModuleLayout.header(
                title="타워크레인 기초 구조검토",
                kds_caption=(
                    "KDS 11 50 05 · KDS 14 20"
                    if foundation_mode == "spread"
                    else f"{consts.design_code}"
                ),
                right_actions=lambda: ModuleLayout.project_io_actions(
                    key_prefix="tc",
                    save_json_str=serialize_tc_project_json(state_si, st.session_state),
                    save_filename=build_project_filename(state_si),
                    save_help="현재 입력 조건(하중·지반·말뚝·피복·1.6TC·비정형 CAD·수동 좌표·MIDAS 설정)을 .json 파일로 저장합니다. (MAPI-Key 제외)",
                    parse_fn=parse_tc_project_json,
                    preview_fn=_format_tc_proj_preview,
                    pending_session_key="_tc_pending_project_payload",
                ),
                key="tower_crane_pile",
            )

        ng_statuses_for_helper: list[str] = []
        midas_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, UnitSystem]] = []
        excel_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, OptimizationResult | None, UnitSystem]] = []
        spread_candidates: list[tuple[str, SpreadFootingEvaluation, AutoDesignInput, UnitSystem]] = []
        chosen_auto: SingleDesignEvaluation | None = None
        chosen_spread: SpreadFootingEvaluation | None = None

        def _coords_to_man_df(coords_list: list[PileCoordinate]) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "선택": False,
                        "x_m": round(float(c.x_m), 4),
                        "y_m": round(float(c.y_m), 4),
                        "is_center_pile": bool(c.is_center_pile),
                    }
                    for c in coords_list
                ]
            )

        def _rect_poly_df(bx_val: float, by_val: float) -> pd.DataFrame:
            hx = round(0.5 * bx_val, 3)
            hy = round(0.5 * by_val, 3)
            return pd.DataFrame(
                [
                    {"선택": False, "x_m": -hx, "y_m": -hy},
                    {"선택": False, "x_m": hx, "y_m": -hy},
                    {"선택": False, "x_m": hx, "y_m": hy},
                    {"선택": False, "x_m": -hx, "y_m": hy},
                ]
            )

        def _sync_manual_from_auto(target_design: SingleDesignEvaluation) -> None:
            """기본모드 추천안의 말뚝 규격·지지력·기초판 치수·배치 좌표를 전문가 모드 수동 편집기에 반영."""
            if design_input is None:
                return
            p_names = [p.name for p in design_input.candidate_piles]
            p_idx = p_names.index(target_design.pile.name) if target_design.pile.name in p_names else 0
            g_t = target_design.geometry
            st.session_state["tc_man_pile_idx"] = p_idx
            st.session_state["tc_man_last_pile_name"] = design_input.candidate_piles[p_idx].name
            state_si["man_pile_idx"] = p_idx
            state_si["man_comp_kN"] = float(target_design.pile.allowable_compression_kN)
            st.session_state["tc_man_comp_user"] = round(
                unit_sys.kN_to_force(float(target_design.pile.allowable_compression_kN)), 2
            )
            state_si["man_bx"] = float(g_t.cap_width_x_m)
            state_si["man_by"] = float(g_t.cap_width_y_m)
            state_si["man_hc"] = float(g_t.cap_thickness_m)
            st.session_state["tc_man_bx"] = float(g_t.cap_width_x_m)
            st.session_state["tc_man_by"] = float(g_t.cap_width_y_m)
            st.session_state["tc_man_hc"] = float(g_t.cap_thickness_m)
            st.session_state["tc_man_cap_shape"] = "직사각형 (Bx × By)"
            st.session_state["tc_man_poly_df"] = _rect_poly_df(g_t.cap_width_x_m, g_t.cap_width_y_m)
            st.session_state["tc_man_poly_ver"] = st.session_state.get("tc_man_poly_ver", 0) + 1
            valid_pats = [p[0] for p in PATTERN_ORDER]
            if g_t.pattern_name in valid_pats:
                state_si["man_preset_pat"] = g_t.pattern_name
                st.session_state["tc_man_preset_pat"] = g_t.pattern_name
            st.session_state["tc_man_coords_df"] = _coords_to_man_df(g_t.coordinates)
            st.session_state["tc_man_coords_ver"] = st.session_state.get("tc_man_coords_ver", 0) + 1

        # =====================================================================
        # STEP 2 본문: 자동 최적 설계 ↔ 전문가 모드 (공통 STEP 0·1 유지 전환)
        # =====================================================================
        with tab_main:
            if review_mode == "auto":
                with st.container(border=True, key="dw_auto_calc_bar"):
                    act_c1, act_c2 = st.columns([2.6, 1.4], gap="small", vertical_alignment="center")
                    with act_c1:
                        if foundation_mode == "spread":
                            st.caption(
                                "💡 지내력기초 자동 최적화 추천 기준: **할증 없음 (`1.0×qa`)** · "
                                "**최소 5% 안전여유 (`D/C < 0.95`)**  \n"
                                "**표준규격 우선 (`7.0~8.0×1.5 / 8.5×1.6 / 9.0×1.7 / 9.5×1.9 / 10.0×2.1m`)** · "
                                "**강체 형상비 (`4.0 ≤ 폭/두께 ≤ 6.0`)**"
                            )
                        else:
                            st.caption(
                                "💡 자동 최적화 추천 기준: **5본 → 9본 우선** (5본 과소 시 7본 보완) · "
                                "**최소 5% 안전여유 (`D/C < 0.95`)**  \n"
                                "**표준규격 우선 (`7.0~8.0×1.5 / 8.5×1.6 / 9.0×1.7 / 9.5×1.9 / 10.0×2.1m`)** · "
                                "**강체 형상비 (`4.0 ≤ 폭/두께 ≤ 6.0`)**"
                            )
                    with act_c2:
                        trigger_calc = st.button(
                            "🧮 지내력기초 설계 계산 실행" if foundation_mode == "spread" else "🧮 설계 계산 실행",
                            type="primary",
                            width="stretch",
                            key="tc_btn_run_auto_calc_top",
                        )

                if foundation_mode == "spread":
                    if design_input is not None:
                        sp_sig = _compute_spread_input_signature(design_input, soil_cfg, unit_sys)
                        if trigger_calc:
                            try:
                                with st.spinner("지내력기초 360° 무인장 접지압 자동 최적화 및 KDS 구조검토 계산 중..."):
                                    sp_opt = run_spread_auto_optimization(
                                        design_input=design_input,
                                        soil=soil_cfg,
                                        constants=consts,
                                    )
                                st.session_state["tc_sp_auto_snapshot"] = {
                                    "sig": sp_sig,
                                    "design_input": design_input,
                                    "soil": soil_cfg,
                                    "unit_sys": unit_sys,
                                    "opt_result": sp_opt,
                                }
                            except Exception as exc:
                                st.error(f"지내력기초 자동 최적화 실행 오류: {exc}")

                        sp_snapshot = st.session_state.get("tc_sp_auto_snapshot")
                        if sp_snapshot is not None and sp_snapshot["sig"] != sp_sig:
                            st.info(
                                "ℹ️ 입력 조건이 변경되었습니다. 변경된 조건을 결과에 반영하려면 위 **[🧮 지내력기초 설계 계산 실행]** 버튼을 눌러주세요."
                            )
                    else:
                        st.warning("⚠️ STEP 0~1 입력의 검증 오류를 먼저 수정해 주세요.")
                        sp_snapshot = st.session_state.get("tc_sp_auto_snapshot")

                    st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
                    chosen_spread, spread_candidates = render_spread_step2_results(
                        snapshot=sp_snapshot,
                        consts=consts,
                        ng_statuses_for_helper=ng_statuses_for_helper,
                    )
                    # 기존 수동 검증안이 있으면 의견서 탭에서도 선택 가능하도록 후보 유지
                    sp_man_snap = st.session_state.get("tc_sp_manual_snapshot")
                    if sp_man_snap is not None:
                        sp_man_ev = sp_man_snap["eval"]
                        g_sm = sp_man_ev.geometry
                        sp_man_title = (
                            f"[수동 검증안] 지내력기초 "
                            f"({'비정형 ' if g_sm.is_irregular_cap else ''}{g_sm.cap_width_x_m:.2f}×{g_sm.cap_width_y_m:.2f}×{g_sm.cap_thickness_m:.2f}m)"
                        )
                        spread_candidates.append(
                            (sp_man_title, sp_man_ev, sp_man_snap["design_input"], sp_man_snap["unit_sys"])
                        )
                else:
                    if design_input is not None:
                        current_sig = _compute_input_signature(design_input, head_cond, unit_sys)
                        if trigger_calc:
                            try:
                                with st.spinner("PHC 말뚝기초 자동 최적화 및 KDS 구조검토 계산 중..."):
                                    computed_opt = run_auto_optimization(
                                        design_input=design_input,
                                        pile_head_condition=head_cond,
                                        constants=consts,
                                    )
                                st.session_state["tc_auto_calc_snapshot"] = {
                                    "sig": current_sig,
                                    "design_input": design_input,
                                    "head_cond": head_cond,
                                    "unit_sys": unit_sys,
                                    "opt_result": computed_opt,
                                }
                            except Exception as exc:
                                st.error(f"자동 최적화 실행 오류: {exc}")

                        snapshot = st.session_state.get("tc_auto_calc_snapshot")
                        if snapshot is not None and snapshot["sig"] != current_sig:
                            st.info(
                                "ℹ️ 입력 조건이 변경되었습니다. 변경된 조건을 결과에 반영하려면 위 **[🧮 설계 계산 실행]** 버튼을 눌러주세요."
                            )
                    else:
                        st.warning("⚠️ STEP 0~1 입력의 검증 오류를 먼저 수정해 주세요. (`2. 타워 기종 DB 관리` 탭은 그대로 이용할 수 있습니다.)")
                        snapshot = st.session_state.get("tc_auto_calc_snapshot")

                    st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
                    if snapshot is None:
                        st.info(
                            "👆 위 STEP 0~1에서 타워 기종을 불러오거나 가동·비가동 하중표(`M, V, H, Mt`), PHC D500/D600 지지력, 말뚝 길이 L을 확인한 뒤 "
                            "**[🧮 설계 계산 실행]** 버튼을 눌러주세요."
                        )
                    else:
                        opt_result: OptimizationResult = snapshot["opt_result"]
                        snap_input: AutoDesignInput = snapshot["design_input"]
                        snap_unit: UnitSystem = snapshot["unit_sys"]
                        f_lbl = snap_unit.force_label

                        render_section_header(
                            f"자동 최적화 탐색 결과 — {snap_input.project_info.name}",
                            right_badge="",
                        )
                        ok_col = "var(--color-success-text)" if opt_result.passed_count > 0 else "var(--color-danger-text)"
                        ok_bg = "var(--color-success-bg)" if opt_result.passed_count > 0 else "var(--color-danger-soft)"
                        cand_names = escape(" / ".join(p.name for p in snap_input.candidate_piles))
                        combo_pill_html = (
                            '<span style="background:#FEF3C7; color:#92400E; border:1px solid #F59E0B; font-weight:800; '
                            'padding:2px 9px; border-radius:var(--radius-pill); font-size:0.75rem; white-space:nowrap;">'
                            '⚡ 1.2D+1.6TC 비교조합 포함</span>'
                            if snap_input.design_constraints.include_conservative_16_combo
                            else '<span style="background:var(--color-bg-subtle); color:var(--color-text-muted); '
                            'border:1px solid var(--color-border-default); font-weight:700; padding:2px 9px; '
                            'border-radius:var(--radius-pill); font-size:0.75rem; white-space:nowrap;">'
                            'KDS 기본 조합 (1.2D+1.3W)</span>'
                        )
                        st.markdown(
                            f"""
                            <div style="
                                display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:10px;
                                background:var(--color-bg-surface); border:1px solid var(--color-border-default); border-radius:var(--radius-xl);
                                padding:8px 14px; margin:0.1rem 0 0.55rem 0; font-size:0.78rem; color:var(--color-text-secondary);
                                box-shadow:var(--shadow-xs);
                            ">
                              <div style="display:flex; flex-wrap:wrap; align-items:center; gap:14px;">
                                <span>후보 규격 <b style="color:var(--color-text-primary);">{len(snap_input.candidate_piles)}종</b> <span style="color:var(--color-text-muted);">({cand_names})</span></span>
                                <span style="color:var(--color-border-strong);">|</span>
                                <span>총 탐색 <b style="color:var(--color-text-primary);">{opt_result.total_candidates_explored:,}개</b> <span style="color:var(--color-text-muted);">(구조검토 {opt_result.structural_evaluated_count:,}개)</span></span>
                                <span style="color:var(--color-border-strong);">|</span>
                                <span>기초판 폭 제약 제외 <b style="color:var(--color-text-primary);">{opt_result.geometry_filtered_count:,}개</b> <span style="color:var(--color-text-muted);">(최대 {snap_input.design_constraints.max_cap_width_m:.1f}m)</span></span>
                              </div>
                              <div style="display:flex; flex-wrap:wrap; align-items:center; gap:6px;">
                                {combo_pill_html}
                                <span style="
                                    background:{ok_bg}; color:{ok_col}; font-weight:800;
                                    padding:2px 10px; border-radius:var(--radius-pill); font-size:0.77rem; white-space:nowrap;
                                ">전 항목 통과(OK) {opt_result.passed_count:,}개</span>
                              </div>
                            </div>
                            """,
                            unsafe_allow_html=True,
                        )

                        if opt_result.passed_count == 0:
                            ng_statuses_for_helper.append(opt_result.bottleneck_summary)
                            st.markdown(
                                f'<div class="dw-conclusion-ng">'
                                f"<div>"
                                f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text);">자동 설계 탐색 결과</div>'
                                f'<div style="font-size:0.94rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">{escape(opt_result.bottleneck_summary)}</div>'
                                f"</div>"
                                f'<div class="dw-decision-pill-ng">유효 설계안 없음 (NG)</div>'
                                f"</div>",
                                unsafe_allow_html=True,
                            )
                            st.markdown("##### 💡 설계 제약 완화 권장 방안")
                            for rec in opt_result.relaxation_recommendations:
                                st.markdown(f"- {rec}")
                        else:
                            render_section_header(
                                "구조·기하 최적 Top 3 추천 설계안 비교",
                                right_badge="5본→9본 우선 (과소 시 7본) · 최소 기초판 체적 → 최소 직경 → 최소 D/C 순",
                            )
                            top_df = pd.DataFrame([
                                {
                                    "순위": f"Top {d.rank}",
                                    "PHC 규격": d.pile.name,
                                    "배치 패턴": d.geometry.pattern_name,
                                    "말뚝 간격 S (m)": d.geometry.characteristic_spacing_m,
                                    "기초판 Bx×By×H (m)": (
                                        f"{d.geometry.cap_width_x_m:.2f} × {d.geometry.cap_width_y_m:.2f} × {d.geometry.cap_thickness_m:.2f}"
                                    ),
                                    "기초판 체적 (m³)": d.concrete_volume_m3,
                                    f"최대 압축력 ({f_lbl})": snap_unit.kN_to_force(d.governing_max_comp_kN),
                                    f"최대 인발력 ({f_lbl})": snap_unit.kN_to_force(d.governing_max_uplift_kN),
                                    "두부 변위 (mm)": d.fem_result.max_disp_mm,
                                    "최대 D/C": d.max_dc_ratio,
                                }
                                for d in opt_result.top_designs
                            ])
                            st.dataframe(
                                top_df.style.format({
                                    "말뚝 간격 S (m)": "{:.2f}",
                                    "기초판 체적 (m³)": "{:,.2f}",
                                    f"최대 압축력 ({f_lbl})": "{:,.1f}",
                                    f"최대 인발력 ({f_lbl})": "{:,.1f}",
                                    "두부 변위 (mm)": "{:.2f}",
                                    "최대 D/C": "{:.3f}",
                                }),
                                width="stretch",
                                hide_index=True,
                            )

                            choice_labels = [
                                f"Top {d.rank}: {d.pile.name} | {d.geometry.pattern_name} "
                                f"({d.geometry.cap_width_x_m:.2f}×{d.geometry.cap_width_y_m:.2f}×{d.geometry.cap_thickness_m:.2f}m, "
                                f"체적 {d.concrete_volume_m3:.1f}m³, 최대 D/C={d.max_dc_ratio:.3f})"
                                for d in opt_result.top_designs
                            ]
                            sel_idx = st.radio(
                                "상세 검토할 추천안을 선택하십시오:",
                                options=list(range(len(choice_labels))),
                                format_func=lambda i: choice_labels[i],
                                horizontal=False,
                                key="tc_auto_top_radio",
                            )
                            chosen_auto = opt_result.top_designs[sel_idx]
                            for d in opt_result.top_designs:
                                cand_title = (
                                    f"[자동 Top {d.rank}] {d.pile.name} | {d.geometry.pattern_name} "
                                    f"({d.geometry.cap_width_x_m:.1f}×{d.geometry.cap_width_y_m:.1f}×{d.geometry.cap_thickness_m:.1f}m)"
                                )
                                midas_candidates.append((cand_title, d, snap_input, snap_unit))
                                excel_candidates.append((cand_title, d, snap_input, opt_result, snap_unit))
                            _render_design_detail(
                                design=chosen_auto,
                                design_input=snap_input,
                                opt_result=opt_result,
                                unit_sys=snap_unit,
                                key_prefix="tc_auto_tab",
                            )
                    # 기존 수동 검증안이 있으면 의견서 탭에서도 선택 가능하도록 후보 유지
                    man_snap_auto = st.session_state.get("tc_manual_calc_snapshot")
                    if man_snap_auto is not None:
                        man_ev_a: SingleDesignEvaluation = man_snap_auto["eval"]
                        man_title_a = (
                            f"[수동 검증안] {man_ev_a.pile.name} | {man_ev_a.geometry.pattern_name} "
                            f"({man_ev_a.geometry.cap_width_x_m:.1f}×{man_ev_a.geometry.cap_width_y_m:.1f}×{man_ev_a.geometry.cap_thickness_m:.1f}m)"
                        )
                        midas_candidates.append(
                            (man_title_a, man_ev_a, man_snap_auto["design_input"], man_snap_auto["unit_sys"])
                        )
                        excel_candidates.append(
                            (man_title_a, man_ev_a, man_snap_auto["design_input"], None, man_snap_auto["unit_sys"])
                        )

            else:
                # 전문가 모드 전환 시 기존 자동 최적 설계 스냅샷 후보를 자동 연동
                if foundation_mode == "spread":
                    sp_snap_exp = st.session_state.get("tc_sp_auto_snapshot")
                    if sp_snap_exp is not None:
                        sp_opt_exp = sp_snap_exp["opt_result"]
                        if sp_opt_exp.passed_count > 0 and sp_opt_exp.top_designs:
                            sp_sel_idx = int(st.session_state.get("tc_sp_auto_top_radio", 0))
                            if sp_sel_idx < 0 or sp_sel_idx >= len(sp_opt_exp.top_designs):
                                sp_sel_idx = 0
                            chosen_spread = sp_opt_exp.top_designs[sp_sel_idx]
                            for d_sp in sp_opt_exp.top_designs:
                                g_sp = d_sp.geometry
                                sp_cand_lbl = (
                                    f"[자동 Top {d_sp.rank}] 지내력기초 "
                                    f"({g_sp.cap_width_x_m:.1f}×{g_sp.cap_width_y_m:.1f}×{g_sp.cap_thickness_m:.1f}m)"
                                )
                                spread_candidates.append(
                                    (sp_cand_lbl, d_sp, sp_snap_exp["design_input"], sp_snap_exp["unit_sys"])
                                )
                else:
                    auto_snap_exp = st.session_state.get("tc_auto_calc_snapshot")
                    if auto_snap_exp is not None:
                        opt_exp: OptimizationResult = auto_snap_exp["opt_result"]
                        if opt_exp.passed_count > 0 and opt_exp.top_designs:
                            sel_idx_exp = int(st.session_state.get("tc_auto_top_radio", 0))
                            if sel_idx_exp < 0 or sel_idx_exp >= len(opt_exp.top_designs):
                                sel_idx_exp = 0
                            chosen_auto = opt_exp.top_designs[sel_idx_exp]
                            for d_a in opt_exp.top_designs:
                                cand_title_e = (
                                    f"[자동 Top {d_a.rank}] {d_a.pile.name} | {d_a.geometry.pattern_name} "
                                    f"({d_a.geometry.cap_width_x_m:.1f}×{d_a.geometry.cap_width_y_m:.1f}×{d_a.geometry.cap_thickness_m:.1f}m)"
                                )
                                midas_candidates.append(
                                    (cand_title_e, d_a, auto_snap_exp["design_input"], auto_snap_exp["unit_sys"])
                                )
                                excel_candidates.append(
                                    (cand_title_e, d_a, auto_snap_exp["design_input"], opt_exp, auto_snap_exp["unit_sys"])
                                )

                if not is_admin_unlocked():
                    render_section_header(
                        "구조기술지원 전문가 모드 인증 (수동 배치 검증 · MIDAS GEN NX · 원본 엑셀)",
                        right_badge="구조기술지원 담당자 전용",
                    )
                    st.markdown(
                        '<div class="dw-lock-box">'
                        "🔒 <b>수동 배치 검증(임의 치수·좌표 편집) · MIDAS GEN NX REST API 자동 모델링/해석 · 원본 엑셀(.xlsx) 상세 계산서 다운로드</b>는 "
                        "구조기술지원 담당자(전문가 모드) 전용 기능입니다.<br/>"
                        "아래에 담당자 보안코드를 입력하면 전문가 워크스페이스가 열립니다."
                        "</div>",
                        unsafe_allow_html=True,
                    )
                    ec1, ec2, _ = st.columns([1.6, 1.0, 2.2], gap="small")
                    with ec1:
                        exp_code_in = st.text_input(
                            "담당자 보안코드",
                            type="password",
                            label_visibility="collapsed",
                            placeholder="🔒 담당자 보안코드 입력",
                            max_chars=24,
                            key="tc_expert_sec_code_in",
                        )
                    with ec2:
                        if st.button("🔓 전문가 모드 전환", type="primary", width="stretch", key="tc_expert_sec_unlock_btn"):
                            if verify_admin_security_code(exp_code_in):
                                unlock_admin_mode()
                                if chosen_auto is not None:
                                    _sync_manual_from_auto(chosen_auto)
                                    st.session_state["tc_man_synced_auto_sig"] = (
                                        f"{chosen_auto.rank}|{chosen_auto.pile.name}|{chosen_auto.geometry.pattern_name}|"
                                        f"{chosen_auto.geometry.cap_width_x_m:.2f}x{chosen_auto.geometry.cap_width_y_m:.2f}x{chosen_auto.geometry.cap_thickness_m:.2f}|"
                                        f"{chosen_auto.pile.allowable_compression_kN:.1f}"
                                    )
                                st.toast("🔓 전문가 모드 활성화 — 기본모드 추천안이 수동 편집기에 자동 세팅되었습니다.", icon="✅")
                                st.rerun()
                            else:
                                st.error("담당자 보안코드가 일치하지 않습니다.")
                else:
                    top_u1, top_u2 = st.columns([4.2, 1.0], gap="small")
                    with top_u1:
                        st.markdown(
                            '<div class="dw-unlock-box">'
                            "🔓 <b>전문가 모드 활성화됨:</b> 자유 치수·좌표 수동 배치 검증, MIDAS GEN NX 자동 모델링·해석 비교, 원본 엑셀(.xlsx) 상세 계산서 및 의견서 문구 편집을 사용할 수 있습니다."
                            "</div>",
                            unsafe_allow_html=True,
                        )
                    with top_u2:
                        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
                        if st.button("🔒 전문가 종료", width="stretch", key="tc_expert_sec_relock_btn"):
                            lock_admin_mode()
                            st.rerun()

                    if foundation_mode == "spread":
                        render_spread_expert_workspace(
                            design_input=design_input,
                            soil_cfg=soil_cfg,
                            unit_sys=unit_sys,
                            consts=consts,
                            state_si=state_si,
                            chosen_spread=chosen_spread,
                            spread_candidates=spread_candidates,
                            ng_statuses_for_helper=ng_statuses_for_helper,
                        )
                    else:
                        sub_manual, sub_midas, sub_excel = st.tabs([
                            "📐 수동 배치 검증",
                            "🏗️ MIDAS GEN NX 연동",
                            "📥 원본 엑셀(.xlsx) 상세 계산서",
                        ])

                        with sub_manual:
                            if design_input is None:
                                st.warning("`1. 자동 최적 설계 · 판정` 탭의 STEP 0~1 입력 조건을 먼저 유효하게 설정해 주세요.")
                            else:
                                # 기본모드에서 선택된 추천안이 새로 계산/변경되면 전문가 수동 편집기 초기값으로 1회 자동 반영
                                if chosen_auto is not None:
                                    auto_sig_for_man = (
                                        f"{chosen_auto.rank}|{chosen_auto.pile.name}|{chosen_auto.geometry.pattern_name}|"
                                        f"{chosen_auto.geometry.cap_width_x_m:.2f}x{chosen_auto.geometry.cap_width_y_m:.2f}x{chosen_auto.geometry.cap_thickness_m:.2f}|"
                                        f"{chosen_auto.pile.allowable_compression_kN:.1f}"
                                    )
                                    if st.session_state.get("tc_man_synced_auto_sig") != auto_sig_for_man:
                                        _sync_manual_from_auto(chosen_auto)
                                        st.session_state["tc_man_synced_auto_sig"] = auto_sig_for_man

                                render_section_header(
                                    "수동 PHC 말뚝 규격 · 기초판 치수 · 프리셋 설정 (자유 치수 입력)",
                                    right_badge="기초판 폭·두께 0.1m 자유 입력 · 중심 1본 + 외곽 1.25D 프리셋",
                                    step_label="STEP 1",
                                )
                                if chosen_auto is not None:
                                    ga = chosen_auto.geometry
                                    sync_c1, sync_c2 = st.columns([3.2, 1.3], gap="small", vertical_alignment="center")
                                    with sync_c1:
                                        st.caption(
                                            f"📌 현재 기본모드 선택 추천안: **Top {chosen_auto.rank} — {chosen_auto.pile.name} · "
                                            f"{ga.pattern_name} · {ga.cap_width_x_m:.2f}×{ga.cap_width_y_m:.2f}×{ga.cap_thickness_m:.2f} m** "
                                            "(전문가 모드 진입 시 자동 세팅됨)"
                                        )
                                    with sync_c2:
                                        if st.button(
                                            "📥 기본모드 추천안 다시 불러오기",
                                            width="stretch",
                                            key="tc_man_load_auto_btn",
                                        ):
                                            _sync_manual_from_auto(chosen_auto)
                                            st.toast("기본모드 선택 추천안 치수·말뚝으로 복원했습니다.", icon="✅")
                                            st.rerun()

                                f_lbl_man = unit_sys.force_label
                                default_lp = resolve_lateral_model_pile_length(design_input, consts)

                                with st.container(border=False, key="dw_step_box_tc_man_1"):
                                    cm1, cm2, cm3 = st.columns(3, gap="medium")
                                    with cm1:
                                        pile_names = [p.name for p in design_input.candidate_piles]
                                        if st.session_state.get("tc_man_pile_idx", 0) >= len(pile_names):
                                            st.session_state["tc_man_pile_idx"] = 0
                                        sel_pile_idx = st.selectbox(
                                            "PHC 말뚝 규격 선택",
                                            options=list(range(len(pile_names))),
                                            format_func=lambda i: pile_names[i],
                                            key="tc_man_pile_idx",
                                        )
                                        base_pile = design_input.candidate_piles[sel_pile_idx]
                                        if st.session_state.get("tc_man_last_pile_name") != base_pile.name:
                                            st.session_state["tc_man_last_pile_name"] = base_pile.name
                                            state_si["man_comp_kN"] = base_pile.allowable_compression_kN
                                            st.session_state["tc_man_comp_user"] = round(
                                                unit_sys.kN_to_force(base_pile.allowable_compression_kN), 2
                                            )
                                        man_comp_user = st.number_input(
                                            f"수동 허용압축지지력 ({f_lbl_man})",
                                            min_value=1.0,
                                            key="tc_man_comp_user",
                                        )
                                        state_si["man_comp_kN"] = unit_sys.force_to_kN(float(man_comp_user))
                                        man_up_user = round(man_comp_user * consts.phc_pile_catalog.uplift_to_compression_ratio, 2)
                                        st.caption(f"↳ 허용인발지지력 (10% 자동): **{man_up_user:,.2f} {f_lbl_man}**")

                                    with cm2:
                                        if "tc_man_cap_shape" not in st.session_state:
                                            st.session_state["tc_man_cap_shape"] = "직사각형 (Bx × By)"
                                        cap_shape_mode = st.selectbox(
                                            "기초판 형상",
                                            options=["직사각형 (Bx × By)", "비정형 다각형 (꼭짓점 좌표)"],
                                            key="tc_man_cap_shape",
                                        )
                                        is_poly_mode = cap_shape_mode == "비정형 다각형 (꼭짓점 좌표)"
                                        if not is_poly_mode:
                                            man_bx = st.number_input("기초판 가로 폭 Bx (m)", min_value=2.0, step=0.1, key="tc_man_bx")
                                            man_by = st.number_input("기초판 세로 폭 By (m)", min_value=2.0, step=0.1, key="tc_man_by")
                                            state_si["man_bx"] = float(man_bx)
                                            state_si["man_by"] = float(man_by)
                                        else:
                                            man_bx = float(state_si["man_bx"])
                                            man_by = float(state_si["man_by"])
                                        man_hc = st.number_input("기초판 두께 H_cap (m)", min_value=0.5, step=0.1, key="tc_man_hc")
                                        state_si["man_hc"] = float(man_hc)

                                    with cm3:
                                        preset_pat = st.selectbox(
                                            "배치 좌표 프리셋 (중심 1본 + 외곽 1.25D 이격)",
                                            options=[p[0] for p in PATTERN_ORDER],
                                            key="tc_man_preset_pat",
                                        )
                                        state_si["man_preset_pat"] = preset_pat
                                        edge_ratio_pref = max(
                                            design_input.design_constraints.min_edge_distance_ratio_D,
                                            consts.optimization_rules.preferred_edge_distance_ratio_D,
                                        )
                                        edge_offset_m = round(edge_ratio_pref * base_pile.diameter_m, 4)
                                        half_x_edge = round(max(0.5, 0.5 * man_bx - edge_offset_m), 4)
                                        half_y_edge = round(max(0.5, 0.5 * man_by - edge_offset_m), 4)
                                        preset_coords = generate_pattern_coordinates_from_half_spans(
                                            preset_pat, half_x=half_x_edge, half_y=half_y_edge
                                        )
                                        min_pair_sp = min(
                                            ((p1.x_m - p2.x_m) ** 2 + (p1.y_m - p2.y_m) ** 2) ** 0.5
                                            for i, p1 in enumerate(preset_coords)
                                            for p2 in preset_coords[i + 1 :]
                                        )
                                        min_sp_ratio = design_input.design_constraints.min_pile_spacing_ratio_D
                                        min_req_sp = min_sp_ratio * base_pile.diameter_m
                                        st.caption(
                                            f"외곽 연단: **{edge_offset_m:.3f} m ({edge_ratio_pref:.2f}D)** | "
                                            f"최소 말뚝간격 **{min_pair_sp:.2f} m**"
                                        )
                                        if st.button(
                                            "🔄 위 프리셋 좌표를 STEP 2에 적용",
                                            width="stretch",
                                            key="tc_man_apply_preset_coords_btn",
                                            help="STEP 1 치수 변경 시 STEP 2 말뚝 좌표는 자동 초기화되지 않습니다. 프리셋으로 덮어쓸 때만 클릭하세요.",
                                        ):
                                            st.session_state["tc_man_coords_df"] = _coords_to_man_df(preset_coords)
                                            st.session_state["tc_man_coords_ver"] = st.session_state.get("tc_man_coords_ver", 0) + 1
                                            st.toast(f"'{preset_pat}' 좌표를 STEP 2 표에 적용했습니다.", icon="✅")
                                            st.rerun()
                                        if min_pair_sp < min_req_sp - 1e-6:
                                            st.warning(
                                                f"프리셋 최소 말뚝간격({min_pair_sp:.2f}m)이 기준 {min_req_sp:.2f}m({min_sp_ratio:.1f}D) 미만입니다."
                                            )

                                    edited_poly_df: pd.DataFrame | None = None
                                    if is_poly_mode:
                                        if "tc_man_poly_df" not in st.session_state:
                                            st.session_state["tc_man_poly_df"] = _rect_poly_df(man_bx, man_by)
                                        if "tc_man_poly_ver" not in st.session_state:
                                            st.session_state["tc_man_poly_ver"] = 0

                                        st.markdown("---")
                                        # 배경 도면용 현재 STEP 2 말뚝 목록
                                        cur_piles_src_df = st.session_state.get("tc_man_coords_df")
                                        if cur_piles_src_df is None or cur_piles_src_df.empty:
                                            bg_piles = [
                                                {
                                                    "id": c.id,
                                                    "x": float(c.x_m),
                                                    "y": float(c.y_m),
                                                    "d": float(base_pile.diameter_m),
                                                    "edgeR": float(edge_offset_m),
                                                    "isCenter": bool(c.is_center_pile),
                                                }
                                                for c in preset_coords
                                            ]
                                        else:
                                            bg_piles = [
                                                {
                                                    "id": i + 1,
                                                    "x": float(r["x_m"]),
                                                    "y": float(r["y_m"]),
                                                    "d": float(base_pile.diameter_m),
                                                    "edgeR": float(edge_offset_m),
                                                    "isCenter": bool(r.get("is_center_pile", False)),
                                                }
                                                for i, (_, r) in enumerate(cur_piles_src_df.dropna(subset=["x_m", "y_m"]).iterrows())
                                            ]

                                        init_poly_pts = [
                                            (float(r["x_m"]), float(r["y_m"]))
                                            for _, r in st.session_state["tc_man_poly_df"].dropna(subset=["x_m", "y_m"]).iterrows()
                                        ]
                                        wmx_bg, wmy_bg = design_input.crane_loads.effective_mast_dims_m()
                                        drawn_cad = render_cad_polygon_sketchpad(
                                            init_polygon=init_poly_pts,
                                            piles_payload=bg_piles,
                                            mast_wx_m=wmx_bg,
                                            mast_wy_m=wmy_bg,
                                            bx_ref_m=man_bx,
                                            by_ref_m=man_by,
                                            h_cap_m=man_hc,
                                            pile_diameter_m=float(base_pile.diameter_m),
                                            edge_offset_m=float(edge_offset_m),
                                            min_spacing_m=float(min_req_sp),
                                            key="tc_cad_poly_sketch",
                                        )
                                        if drawn_cad is not None:
                                            drawn_pts, drawn_piles = drawn_cad
                                            st.session_state["tc_man_poly_df"] = pd.DataFrame(
                                                [{"선택": False, "x_m": x, "y_m": y} for x, y in drawn_pts]
                                            )
                                            st.session_state["tc_man_poly_ver"] += 1
                                            st.session_state["tc_man_coords_df"] = pd.DataFrame(
                                                [
                                                    {
                                                        "선택": False,
                                                        "x_m": float(pl["x"]),
                                                        "y_m": float(pl["y"]),
                                                        "is_center_pile": bool(pl.get("isCenter", False)),
                                                    }
                                                    for pl in drawn_piles
                                                ]
                                            )
                                            st.session_state["tc_man_coords_ver"] = st.session_state.get("tc_man_coords_ver", 0) + 1
                                            st.toast(
                                                f"CAD 스케치 반영 완료 — 기초판 {len(drawn_pts)}각 · 말뚝 {len(drawn_piles)}본 좌표표 이관됨",
                                                icon="✅",
                                            )
                                            st.rerun()

                                        ph1, pb1, pb4, pb5 = st.columns([2.8, 1.0, 1.0, 1.0], gap="small", vertical_alignment="center")
                                        with ph1:
                                            st.markdown("**📋 비정형 기초판 꼭짓점 좌표표 (위 CAD 스케치 자동 연동 · 소수점 미세 조정 가능)**")
                                        with pb1:
                                            poly_rect_clicked = st.button("⬜ 직사각형", width="stretch", key="tc_poly_preset_rect")
                                        with pb4:
                                            poly_add_clicked = st.button("➕ 꼭짓점 추가", width="stretch", key="tc_poly_add_btn")
                                        with pb5:
                                            poly_del_clicked = st.button("🗑️ 선택 삭제", width="stretch", key="tc_poly_del_btn")

                                        edited_poly_df = st.data_editor(
                                            st.session_state["tc_man_poly_df"],
                                            num_rows="dynamic",
                                            width="stretch",
                                            column_config={
                                                "선택": st.column_config.CheckboxColumn("삭제선택", width="small"),
                                                "x_m": st.column_config.NumberColumn("X 좌표 (m)", step=0.05, format="%.3f"),
                                                "y_m": st.column_config.NumberColumn("Y 좌표 (m)", step=0.05, format="%.3f"),
                                            },
                                            key=f"tc_man_poly_editor_{st.session_state['tc_man_poly_ver']}",
                                        )

                                        if poly_rect_clicked:
                                            st.session_state["tc_man_poly_df"] = _rect_poly_df(man_bx, man_by)
                                            st.session_state["tc_man_poly_ver"] += 1
                                            st.rerun()
                                        elif poly_add_clicked:
                                            cur_p = edited_poly_df.copy()
                                            if "선택" not in cur_p.columns:
                                                cur_p.insert(0, "선택", False)
                                            cur_p["선택"] = cur_p["선택"].fillna(False).astype(bool)
                                            new_row = pd.DataFrame([{"선택": False, "x_m": 0.0, "y_m": 0.0}])
                                            st.session_state["tc_man_poly_df"] = pd.concat([cur_p, new_row], ignore_index=True)
                                            st.session_state["tc_man_poly_ver"] += 1
                                            st.rerun()
                                        elif poly_del_clicked:
                                            cur_p = edited_poly_df.copy().reset_index(drop=True)
                                            sel_mask = cur_p["선택"].fillna(False).astype(bool) if "선택" in cur_p.columns else pd.Series([False] * len(cur_p))
                                            if sel_mask.any():
                                                kept = cur_p.loc[~sel_mask].reset_index(drop=True)
                                            else:
                                                kept = cur_p.iloc[:-1].reset_index(drop=True)
                                            if len(kept) < 3:
                                                st.warning("다각형 기초판은 최소 3개 이상의 꼭짓점이 필요합니다.")
                                            else:
                                                kept["선택"] = False
                                                st.session_state["tc_man_poly_df"] = kept
                                                st.session_state["tc_man_poly_ver"] += 1
                                                st.rerun()

                                        clean_p = edited_poly_df.dropna(subset=["x_m", "y_m"])
                                        if len(clean_p) >= 3:
                                            pts_live = [(float(r["x_m"]), float(r["y_m"])) for _, r in clean_p.iterrows()]
                                            p_area, p_cx, p_cy = polygon_area_and_centroid(pts_live)
                                            p_bx = max(p[0] for p in pts_live) - min(p[0] for p in pts_live)
                                            p_by = max(p[1] for p in pts_live) - min(p[1] for p in pts_live)
                                            st.caption(
                                                f"↳ 실시간 다각형 제원: 꼭짓점 **{len(pts_live)}개** · 면적 **{p_area:.2f} m²** · "
                                                f"체적 **{p_area * man_hc:.1f} m³** · 외접 **{p_bx:.2f} × {p_by:.2f} m** · "
                                                f"도심 `({p_cx:+.2f}, {p_cy:+.2f}) m`"
                                            )

                                render_section_header(
                                    "말뚝 좌표 편집 및 수동 배치 검증 실행",
                                    right_badge="STEP 1 수정 시 좌표 유지 · 추가/선택 삭제 버튼 지원",
                                    step_label="STEP 2",
                                )
                                with st.container(border=False, key="dw_step_box_tc_man_2"):
                                    if "tc_man_coords_df" not in st.session_state:
                                        st.session_state["tc_man_coords_df"] = _coords_to_man_df(preset_coords)
                                    if "tc_man_coords_ver" not in st.session_state:
                                        st.session_state["tc_man_coords_ver"] = 0

                                    mc_h1, mc_b1, mc_b2 = st.columns([2.8, 1.0, 1.1], gap="small", vertical_alignment="center")
                                    with mc_h1:
                                        st.caption("💡 삭제할 말뚝의 **삭제선택** 체크 후 `🗑️ 선택 말뚝 삭제`를 누르세요 (미체크 시 마지막 행 삭제).")
                                    with mc_b1:
                                        man_add_pile_btn = st.button("➕ 말뚝 추가", width="stretch", key="tc_man_add_pile_btn")
                                    with mc_b2:
                                        man_del_pile_btn = st.button("🗑️ 선택 말뚝 삭제", width="stretch", key="tc_man_del_pile_btn")

                                    edited_df = st.data_editor(
                                        st.session_state["tc_man_coords_df"],
                                        num_rows="dynamic",
                                        width="stretch",
                                        column_config={
                                            "선택": st.column_config.CheckboxColumn("삭제선택", width="small"),
                                            "x_m": st.column_config.NumberColumn("X 좌표 (m)", step=0.1, format="%.3f"),
                                            "y_m": st.column_config.NumberColumn("Y 좌표 (m)", step=0.1, format="%.3f"),
                                            "is_center_pile": st.column_config.CheckboxColumn("중심말뚝", width="small"),
                                        },
                                        key=f"tc_man_coords_editor_{st.session_state['tc_man_coords_ver']}",
                                    )

                                    if man_add_pile_btn:
                                        cur_c = edited_df.copy()
                                        if "선택" not in cur_c.columns:
                                            cur_c.insert(0, "선택", False)
                                        cur_c["선택"] = cur_c["선택"].fillna(False).astype(bool)
                                        cur_c["is_center_pile"] = cur_c["is_center_pile"].fillna(False).astype(bool)
                                        add_row = pd.DataFrame([{"선택": False, "x_m": 0.0, "y_m": 0.0, "is_center_pile": False}])
                                        st.session_state["tc_man_coords_df"] = pd.concat([cur_c, add_row], ignore_index=True)
                                        st.session_state["tc_man_coords_ver"] += 1
                                        st.rerun()

                                    if man_del_pile_btn:
                                        cur_c = edited_df.copy().reset_index(drop=True)
                                        sel_m = cur_c["선택"].fillna(False).astype(bool) if "선택" in cur_c.columns else pd.Series([False] * len(cur_c))
                                        if sel_m.any():
                                            kept_c = cur_c.loc[~sel_m].reset_index(drop=True)
                                        else:
                                            kept_c = cur_c.iloc[:-1].reset_index(drop=True)
                                        if len(kept_c) < 3:
                                            st.warning("강체 3차원 평형을 위해 최소 3본 이상의 말뚝이 필요합니다.")
                                        else:
                                            kept_c["선택"] = False
                                            st.session_state["tc_man_coords_df"] = kept_c
                                            st.session_state["tc_man_coords_ver"] += 1
                                            st.rerun()

                                    # 인접 건물 기둥 추가 축하중 (일체화 기초 선택 입력)
                                    if "tc_man_extra_cols_df" not in st.session_state:
                                        st.session_state["tc_man_extra_cols_df"] = pd.DataFrame(
                                            columns=["선택", "label", "x_m", "y_m", "P_user"]
                                        )
                                    if "tc_man_extra_cols_ver" not in st.session_state:
                                        st.session_state["tc_man_extra_cols_ver"] = 0

                                    has_extra_cols = len(st.session_state["tc_man_extra_cols_df"]) > 0
                                    with st.expander(
                                        f"🏢 인접 건물 기둥 추가 축하중 ({len(st.session_state['tc_man_extra_cols_df'])}개소 · 일체화 기초 검토 시 선택 입력)",
                                        expanded=has_extra_cols,
                                    ):
                                        ec_h1, ec_b1, ec_b2 = st.columns([2.8, 1.0, 1.1], gap="small", vertical_alignment="center")
                                        with ec_h1:
                                            st.caption(
                                                f"💡 압축·단면은 기둥하중 동시작용, 인발(0.9D)은 시공 초기 미작용으로 자동 포락됩니다 (단위: `{f_lbl_man}`)."
                                            )
                                        with ec_b1:
                                            add_col_btn = st.button("➕ 기둥 추가", width="stretch", key="tc_man_add_col_btn")
                                        with ec_b2:
                                            del_col_btn = st.button(
                                                "🗑️ 선택 삭제",
                                                width="stretch",
                                                disabled=not has_extra_cols,
                                                key="tc_man_del_col_btn",
                                            )
                                        edited_cols_df = st.data_editor(
                                            st.session_state["tc_man_extra_cols_df"],
                                            num_rows="dynamic",
                                            width="stretch",
                                            column_config={
                                                "선택": st.column_config.CheckboxColumn("삭제선택", width="small"),
                                                "label": st.column_config.TextColumn("기둥명", width="small"),
                                                "x_m": st.column_config.NumberColumn("X 좌표 (m)", step=0.1, format="%.3f"),
                                                "y_m": st.column_config.NumberColumn("Y 좌표 (m)", step=0.1, format="%.3f"),
                                                "P_user": st.column_config.NumberColumn(
                                                    f"사용 축하중 P ({f_lbl_man})", min_value=0.0, step=10.0, format="%.1f"
                                                ),
                                            },
                                            key=f"tc_man_extra_cols_editor_{st.session_state['tc_man_extra_cols_ver']}",
                                        )
                                        if add_col_btn:
                                            cur_ec = edited_cols_df.copy()
                                            if "선택" not in cur_ec.columns:
                                                cur_ec.insert(0, "선택", False)
                                            cur_ec["선택"] = cur_ec["선택"].fillna(False).astype(bool)
                                            next_idx = len(cur_ec) + 1
                                            new_ec = pd.DataFrame([{
                                                "선택": False,
                                                "label": f"C{next_idx}",
                                                "x_m": -2.5,
                                                "y_m": -2.0,
                                                "P_user": round(unit_sys.kN_to_force(500.0), 1),
                                            }])
                                            st.session_state["tc_man_extra_cols_df"] = pd.concat([cur_ec, new_ec], ignore_index=True)
                                            st.session_state["tc_man_extra_cols_ver"] += 1
                                            st.rerun()
                                        if del_col_btn:
                                            cur_ec = edited_cols_df.copy().reset_index(drop=True)
                                            sel_ec = cur_ec["선택"].fillna(False).astype(bool) if "선택" in cur_ec.columns else pd.Series([False] * len(cur_ec))
                                            kept_ec = cur_ec.loc[~sel_ec].reset_index(drop=True) if sel_ec.any() else cur_ec.iloc[:-1].reset_index(drop=True)
                                            if "선택" in kept_ec.columns:
                                                kept_ec["선택"] = False
                                            st.session_state["tc_man_extra_cols_df"] = kept_ec
                                            st.session_state["tc_man_extra_cols_ver"] += 1
                                            st.rerun()

                                    run_manual_calc = st.button(
                                        "🧮 수동 배치 검증 실행",
                                        type="primary",
                                        key="tc_btn_run_manual_calc",
                                    )

                                if run_manual_calc:
                                    clean_df = edited_df.dropna(subset=["x_m", "y_m"])
                                    poly_pts_arg: list[tuple[float, float]] | None = None
                                    eff_bx_man = float(man_bx)
                                    eff_by_man = float(man_by)
                                    poly_valid = True
                                    if is_poly_mode and edited_poly_df is not None:
                                        clean_poly = edited_poly_df.dropna(subset=["x_m", "y_m"])
                                        if len(clean_poly) < 3:
                                            st.error("비정형 다각형 기초판은 최소 3개 이상의 꼭짓점 좌표가 필요합니다.")
                                            poly_valid = False
                                        else:
                                            poly_pts_arg = [(float(r["x_m"]), float(r["y_m"])) for _, r in clean_poly.iterrows()]
                                            p_area_chk, _, _ = polygon_area_and_centroid(poly_pts_arg)
                                            if p_area_chk <= 0.5:
                                                st.error("입력된 다각형 기초판의 면적이 너무 작거나 꼭짓점 순서가 올바르지 않습니다.")
                                                poly_valid = False
                                            else:
                                                eff_bx_man = round(max(p[0] for p in poly_pts_arg) - min(p[0] for p in poly_pts_arg), 4)
                                                eff_by_man = round(max(p[1] for p in poly_pts_arg) - min(p[1] for p in poly_pts_arg), 4)
                                                state_si["man_bx"] = eff_bx_man
                                                state_si["man_by"] = eff_by_man

                                    if not poly_valid:
                                        pass
                                    elif len(clean_df) < 3:
                                        st.error("최소 3본 이상의 유효한 말뚝 좌표를 입력해야 합니다.")
                                    else:
                                        # 편집된 좌표를 세션에 보존
                                        preserved_c = clean_df.copy().reset_index(drop=True)
                                        preserved_c["선택"] = False
                                        st.session_state["tc_man_coords_df"] = preserved_c
                                        if is_poly_mode and edited_poly_df is not None:
                                            preserved_p = edited_poly_df.dropna(subset=["x_m", "y_m"]).copy().reset_index(drop=True)
                                            preserved_p["선택"] = False
                                            st.session_state["tc_man_poly_df"] = preserved_p

                                        extra_cols_list: list[ExtraColumnLoad] = []
                                        clean_ec = edited_cols_df.dropna(subset=["x_m", "y_m", "P_user"]) if edited_cols_df is not None and not edited_cols_df.empty else pd.DataFrame()
                                        if not clean_ec.empty:
                                            preserved_ec = clean_ec.copy().reset_index(drop=True)
                                            preserved_ec["선택"] = False
                                            st.session_state["tc_man_extra_cols_df"] = preserved_ec
                                            for idx_ec, (_, r_ec) in enumerate(clean_ec.iterrows(), start=1):
                                                p_kN = unit_sys.force_to_kN(max(0.0, float(r_ec["P_user"])))
                                                if p_kN > 1e-6:
                                                    extra_cols_list.append(
                                                        ExtraColumnLoad(
                                                            label=str(r_ec.get("label") or f"C{idx_ec}").strip(),
                                                            x_m=float(r_ec["x_m"]),
                                                            y_m=float(r_ec["y_m"]),
                                                            P_service_kN=p_kN,
                                                        )
                                                    )
                                        else:
                                            st.session_state["tc_man_extra_cols_df"] = pd.DataFrame(
                                                columns=["선택", "label", "x_m", "y_m", "P_user"]
                                            )

                                        manual_coords = [
                                            PileCoordinate(
                                                id=idx + 1,
                                                x_m=float(row["x_m"]),
                                                y_m=float(row["y_m"]),
                                                is_center_pile=bool(row.get("is_center_pile", False)),
                                            )
                                            for idx, (_, row) in enumerate(clean_df.iterrows())
                                        ]
                                        man_comp_kN = unit_sys.force_to_kN(man_comp_user)
                                        manual_pile = base_pile.model_copy(
                                            update={
                                                "allowable_compression_kN": man_comp_kN,
                                                "allowable_uplift_kN": round(
                                                    man_comp_kN * consts.phc_pile_catalog.uplift_to_compression_ratio, 4
                                                ),
                                            }
                                        )
                                        pat_lbl = (
                                            f"비정형 다각형 ({len(manual_coords)}본)"
                                            if poly_pts_arg is not None
                                            else f"수동 배치 ({len(manual_coords)}본)"
                                        )
                                        manual_geom = DesignGeometry(
                                            pattern_name=pat_lbl,
                                            n_piles=len(manual_coords),
                                            spacing_x_m=0.0,
                                            spacing_y_m=0.0,
                                            cap_width_x_m=eff_bx_man,
                                            cap_width_y_m=eff_by_man,
                                            cap_thickness_m=man_hc,
                                            pile_length_m=default_lp,
                                            coordinates=manual_coords,
                                            pile_head_condition=head_cond,
                                            cap_polygon_xy_m=poly_pts_arg,
                                            extra_column_loads=extra_cols_list,
                                        )
                                        try:
                                            with st.spinner("수동 배치 360° 선회 해석 및 KDS 구조검토 중..."):
                                                man_eval = evaluate_single_design(
                                                    design_input=design_input,
                                                    pile=manual_pile,
                                                    geometry=manual_geom,
                                                    constants=consts,
                                                )
                                            st.session_state["tc_manual_calc_snapshot"] = {
                                                "eval": man_eval,
                                                "design_input": design_input,
                                                "unit_sys": unit_sys,
                                            }
                                        except Exception as exc:
                                            st.error(f"수동 배치 해석 오류: {exc}")

                                man_snap = st.session_state.get("tc_manual_calc_snapshot")
                                if man_snap is not None:
                                    man_ev: SingleDesignEvaluation = man_snap["eval"]
                                    if not man_ev.is_all_ok:
                                        ng_statuses_for_helper.extend(man_ev.failed_reasons)
                                    man_title = (
                                        f"[수동 검증안] {man_ev.pile.name} | {man_ev.geometry.pattern_name} "
                                        f"({man_ev.geometry.cap_width_x_m:.1f}×{man_ev.geometry.cap_width_y_m:.1f}×{man_ev.geometry.cap_thickness_m:.1f}m)"
                                    )
                                    midas_candidates.append((man_title, man_ev, man_snap["design_input"], man_snap["unit_sys"]))
                                    excel_candidates.append((man_title, man_ev, man_snap["design_input"], None, man_snap["unit_sys"]))
                                    _render_design_detail(
                                        design=man_ev,
                                        design_input=man_snap["design_input"],
                                        opt_result=None,
                                        unit_sys=man_snap["unit_sys"],
                                        key_prefix="tc_manual_tab",
                                    )
                                else:
                                    st.info("말뚝 좌표와 기초판 치수를 확인한 뒤 **[🧮 수동 배치 검증 실행]** 버튼을 눌러주세요.")

                        with sub_midas:
                            _render_midas_workspace(
                                active_candidates=midas_candidates,
                                selected_tip_preset=selected_tip_preset,
                                consts=consts,
                            )

                        with sub_excel:
                            render_section_header(
                                "원본 엑셀(.xlsx) 상세 구조검토 리포트 다운로드",
                                right_badge="입력 요약 · Top 3 비교 · 360° 반력 · KDS OK/NG 조건부 서식 포함",
                            )
                            if not excel_candidates:
                                st.info("📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 설계 계산 실행]** (또는 `📐 수동 배치 검증`)을 실행해 주세요.")
                            else:
                                ex_idx = st.selectbox(
                                    "엑셀(.xlsx)로 내보낼 설계안 선택",
                                    options=list(range(len(excel_candidates))),
                                    format_func=lambda i: excel_candidates[i][0],
                                    key="tc_expert_excel_sel",
                                )
                                _, ex_design, ex_input, ex_opt, ex_unit = excel_candidates[ex_idx]
                                ex_geom = ex_design.geometry
                                excel_bytes = generate_excel_report(
                                    design_input=ex_input,
                                    selected_design=ex_design,
                                    opt_result=ex_opt,
                                    constants=consts,
                                    unit_sys=ex_unit,
                                )
                                st.download_button(
                                    label=f"📥 상세 구조검토 리포트 다운로드 (.xlsx | {ex_unit.force}/{ex_unit.dist})",
                                    data=excel_bytes,
                                    file_name=f"TC_PHC_Foundation_{ex_geom.n_piles}P_{ex_geom.cap_width_x_m:.1f}x{ex_geom.cap_thickness_m:.1f}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="tc_expert_excel_dl",
                                    type="primary",
                                )

        # =====================================================================
        # TAB 3: 타워 기종 DB 관리
        # =====================================================================
        with tab_crane_db:
            _render_crane_db_tab(state_si=state_si, unit_sys=unit_sys)

        # =====================================================================
        # TAB 4: 구조검토의견서(갑지)
        # =====================================================================
        with tab_opinion:
            if foundation_mode == "spread":
                render_spread_opinion_report_tab(
                    active_candidates=spread_candidates,
                    state_si=state_si,
                    consts=consts,
                )
            else:
                _render_opinion_report_tab(
                    active_candidates=midas_candidates,
                    state_si=state_si,
                    selected_tip_preset=selected_tip_preset,
                    consts=consts,
                )

        # =====================================================================
        # TAB 5: KDS 설계기준 안내 (순수 기준 설명 전용)
        # =====================================================================
        with tab_kds:
            _render_kds_criteria_tab(consts=consts)

        ModuleLayout.footer_disclaimer(consts.disclaimer_text)

    with st.sidebar:
        render_mini_helper(
            "tower_crane_pile",
            title="타워크레인 기초 도우미",
            current_ng_statuses=ng_statuses_for_helper,
        )
