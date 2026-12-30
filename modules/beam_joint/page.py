"""[모듈 2] RC 보 이어치기 보강 검토 — 모듈화 및 세션 보존 통합 UI."""

from __future__ import annotations

from datetime import datetime
from html import escape
import math
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from core.auth import (
    ADMIN_SECURITY_CODE as ADMIN_PRECISION_CODE,
    is_admin_unlocked,
    lock_admin_mode,
    unlock_admin_mode,
    verify_admin_security_code,
)
from core.kds_store import render_kds_reference_viewer
from core.layout import ModuleLayout
from core.theme import render_html_preview, render_input_panel_header, render_section_header
from modules.beam_joint.diagram import (
    render_beam_svg,
    render_dxf_cell_svg,
    render_horizontal_joint_svg,
    render_vertical_joint_elevation_svg,
)
from modules.beam_joint.dxf_parser import (
    cached_parse_dxf,
    parse_dxf_table,
    split_floor_and_beam,
)
from modules.beam_joint.engine import (
    BAR_LIST,
    REBAR_AREA,
    REBAR_DB,
    ROUGHNESS_FACTOR,
    _calc_row_open_cap,
    _plan_add_bars,
    _resolve_beam_layers,
    evaluate_beam_section,
    evaluate_horizontal_joint,
    evaluate_horizontal_joint_anchorage,
    get_vertical_joint_recommendation,
)
from modules.beam_joint.project_io import (
    apply_bj_project_payload_to_session,
    build_bj_project_filename,
    format_bj_project_preview,
    parse_bj_project_json,
    serialize_bj_project_json,
)
from modules.beam_joint.report import (
    build_horizontal_joint_opinion_report,
    build_vertical_joint_opinion_report,
    default_horizontal_notes_text,
    default_vertical_notes_text,
)
from modules.common.mini_helper import render_mini_helper

__all__ = [
    "ADMIN_PRECISION_CODE",
    "BAR_LIST",
    "REBAR_AREA",
    "REBAR_DB",
    "ROUGHNESS_FACTOR",
    "_calc_row_open_cap",
    "_plan_add_bars",
    "_resolve_beam_layers",
    "cached_parse_dxf",
    "evaluate_beam_section",
    "evaluate_horizontal_joint",
    "evaluate_horizontal_joint_anchorage",
    "get_vertical_joint_recommendation",
    "parse_dxf_table",
    "render",
    "render_beam_svg",
    "render_dxf_cell_svg",
    "render_horizontal_joint_svg",
    "render_vertical_joint_elevation_svg",
    "split_floor_and_beam",
]

STIRRUP_BAR_LIST: List[int] = [10, 13, 16, 19, 22]

_BEAM_SYNC_KEYS = (
    "bw",
    "beam_depth",
    "tension_zone",
    "main_bar",
    "bot_bar",
    "top_bars",
    "bot_bars",
    "st_dia",
    "st_legs",
    "st_spacing",
)

_DEFAULT_BACKUP: Dict[str, Any] = {
    "bj_fck": 27,
    "bj_joint_dir": "↔️ 수직 이어치기 검토",
    "bj_fy": 500,
    "bj_fyt": 500,
    "bj_cover": 50.0,
    "bj_surface_cond": "조면 확보 (μ=1.0, 표면 거칠기 6mm 이상)",
    "bw": 600.0,
    "beam_depth": 600.0,
    "tension_zone": "상부 인장 (부모멘트 -M)",
    "main_bar": 19,
    "bot_bar": 19,
    "top_bars": 6,
    "bot_bars": 5,
    "st_dia": 13,
    "st_legs": 3,
    "st_spacing": 200.0,
    "vj_calc_method_radio": "1차 현장 검토 (단면 설계전단강도를 작용 전단력으로 가정)",
    "vj_clear_span_input": 8000.0,
    "vj_joint_x_slider": 2000.0,
    "vj_actual_vu_input": 250.0,
    "vj_svg_view_mode": "보강근 반영 (배근 후)",
    "hj_mode_radio": "일반 검토 모드 (표준 보수적 검토 — 전단 흐름 최대치 기준)",
    "hj_is_isolated_rect_chk": False,
    "hj_p_perm_input": 0.0,
    "hj_use_actual_vu_chk": False,
    "hj_actual_vu_input": 250.0,
    "hj_anch_bar_dia": 13,
    "hj_anch_use_07": True,
    "hj_anch_use_excess": True,
}


def _normalize_tension_zone(val: Any) -> str:
    s = str(val or "")
    if s == "상부 (단부)":
        return "상부 인장 (부모멘트 -M)"
    if s == "하부 (중앙부)":
        return "하부 인장 (정모멘트 +M)"
    if s in ("상부 인장 (부모멘트 -M)", "하부 인장 (정모멘트 +M)"):
        return s
    return "상부 인장 (부모멘트 -M)"


def _restore_bj_session_state() -> None:
    """모듈 전환(home ↔ 타 모듈 ↔ beam_joint) 후 재진입 시 위젯 키 소실(KeyError) 방지 및 입력값 복원."""
    if "bj_state_backup" not in st.session_state or not isinstance(st.session_state.bj_state_backup, dict):
        st.session_state.bj_state_backup = dict(_DEFAULT_BACKUP)
    bkp: Dict[str, Any] = st.session_state.bj_state_backup
    for k_def, v_def in _DEFAULT_BACKUP.items():
        bkp.setdefault(k_def, v_def)

    st.session_state.setdefault("extracted_beams", {})
    st.session_state.setdefault("dxf_filename", None)
    st.session_state.setdefault("entity_count", 0)
    st.session_state.setdefault("selected_beam_label", "직접 입력")
    st.session_state.setdefault("precision_unlocked", False)

    for wk, default_val in _DEFAULT_BACKUP.items():
        if wk not in st.session_state:
            st.session_state[wk] = bkp.get(wk, default_val)

    st.session_state["tension_zone"] = _normalize_tension_zone(st.session_state.get("tension_zone"))
    if st.session_state.get("main_bar") not in BAR_LIST:
        st.session_state["main_bar"] = 19
    if st.session_state.get("bot_bar") not in BAR_LIST:
        st.session_state["bot_bar"] = st.session_state["main_bar"]
    if st.session_state.get("st_dia") not in STIRRUP_BAR_LIST:
        st.session_state["st_dia"] = 13

    st.session_state.setdefault("top_layers", [int(st.session_state.get("top_bars", 6))])
    st.session_state.setdefault("bot_layers", [int(st.session_state.get("bot_bars", 5))])

    for sk in _BEAM_SYNC_KEYS:
        hj_k = f"hj_{sk}"
        if hj_k not in st.session_state:
            st.session_state[hj_k] = st.session_state[sk]
    st.session_state["hj_tension_zone"] = _normalize_tension_zone(st.session_state.get("hj_tension_zone"))

    # 보 이어치기 모듈 전용 독립 문서정보 (타 모듈 현장명과 자동 공유하지 않음)
    if "bj_project" not in st.session_state or not isinstance(st.session_state.bj_project, dict):
        st.session_state.bj_project = {
            "site_name": "(현장명 입력)",
            "author": "㈜대우건설 건축기술팀",
            "reviewer": "㈜대우건설 건축기술팀",
            "contact": "T : 02-2288-2788",
            "review_date": datetime.now().strftime("%Y-%m-%d"),
        }


def _save_bj_backup() -> None:
    bkp = st.session_state.setdefault("bj_state_backup", dict(_DEFAULT_BACKUP))
    for wk in _DEFAULT_BACKUP:
        if wk in st.session_state:
            bkp[wk] = st.session_state[wk]


def _render_bj_kds_reference_tab() -> None:
    """TAB 4: RC 보 이어치기 적용 KDS 설계기준 · 산정식 · 자재규격(KS D 3504) 안내."""
    render_section_header(
        "보 이어치기 적용 KDS 설계기준 및 산정식 근거",
        right_badge="KDS 14 20 22 · KDS 14 20 52 · KDS 14 20 50",
    )
    criteria_rows = [
        {
            "검토 단계 / 항목": "단면 설계전단강도 (φVn)",
            "적용 산정식": "φVn = φ(Vc + Vs), φ = 0.75 | √fck ≤ 8.4 MPa, 전단철근 fyt ≤ 500 MPa 상한 적용",
            "설계기준": "KDS 14 20 22 (§4.1.2, §4.2, §4.3)",
            "비고": "1차 현장검토는 Vu = φVn 보수 가정, 2차 본사검토는 경간 위치별 선형 저감(최소 0.20·φVn)",
        },
        {
            "검토 단계 / 항목": "수직 이어치기 전단마찰 (Avf)",
            "적용 산정식": "Avf = Vu / (φ·fy·μ), φ = 0.75, fy ≤ 500 MPa | 추가 보강근 = max(0, Avf − Ast)",
            "설계기준": "KDS 14 20 22 (§4.6.3)",
            "비고": "인장측 기존 주근(Ast)을 전단마찰 저항철근으로 반영, 부족분만 추가 보강",
        },
        {
            "검토 단계 / 항목": "전단마찰 콘크리트 상한강도",
            "적용 산정식": "조면(μ≥1.0): φ·min(0.2fck, 3.3+0.08fck, 11.0)·Ac | 미조면(μ<1.0): φ·min(0.2fck, 5.5)·Ac",
            "설계기준": "KDS 14 20 22 (§4.6.4)",
            "비고": "콘크리트 압축파괴 상한 초과 시 보강근 추가 불가 (단면 증대 또는 조면 처리 필요)",
        },
        {
            "검토 단계 / 항목": "수평 이어치기 전단흐름 · 보강",
            "적용 산정식": "일반: Vnh,1m = Vn·(1000/d) | 정밀: αq·Vn·(1000/d) (압축대 Q/I 포물선 저감), Avf = Vnh / (fy·μ)",
            "설계기준": "KDS 14 20 22 (§4.6)",
            "비고": "기존 폐쇄형 스터럽 환산량(Asv,1m) 및 영구 압축력(P) 공제 후 스터럽 간격 축소 또는 다우얼바 산정",
        },
        {
            "검토 단계 / 항목": "보강근 · 다우얼 정착길이 (ld, ldh)",
            "적용 산정식": "직선 정착(ld) 및 90° 표준갈고리 정착(ldh ≥ max(8db, 150 mm)), 피복 0.7 · 초과배근 저감 선택",
            "설계기준": "KDS 14 20 52 (§4.1.2, §4.1.4)",
            "비고": "수평 이어치기면 상·하부 가용 깊이(h_joint − cc, H − h_joint − cc)와 1:1 정착 가능 여부 검증",
        },
        {
            "검토 단계 / 항목": "주근 최소 순간격 및 다단 배근",
            "적용 산정식": "s_min = max(25 mm, db, (4/3)·Gmax) (Gmax = 25 mm 기준 33.3 mm 이상)",
            "설계기준": "KDS 14 20 50 (§4.3.2)",
            "비고": "기존 1열 사이 삽입 시 순간격 미달(과밀)이면 안쪽 열(2단 이상) 분산 배근 자동 제안",
        },
    ]
    st.dataframe(pd.DataFrame(criteria_rows), width="stretch", hide_index=True)

    st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
    ref_c1, ref_c2 = st.columns([1.35, 1.0], gap="medium")
    with ref_c1:
        render_section_header(
            "KS 표준 이형철근 단면 제원표 (KS D 3504)",
            right_badge="D10 ~ D35 공칭지름 · 단면적",
        )
        rebar_rows = []
        for dia in BAR_LIST:
            ab = REBAR_AREA[dia]
            rebar_rows.append({
                "규격": f"D{dia}",
                "공칭지름 db (mm)": f"{REBAR_DB[dia]:.2f}",
                "1본 단면적 (mm²)": f"{ab:,.2f}",
                "2본 (mm²)": f"{ab * 2:,.1f}",
                "4본 (mm²)": f"{ab * 4:,.1f}",
                "6본 (mm²)": f"{ab * 6:,.1f}",
            })
        st.dataframe(pd.DataFrame(rebar_rows), width="stretch", hide_index=True)

    with ref_c2:
        render_section_header(
            "이어치기면 표면 상태별 마찰계수 (μ)",
            right_badge="KDS 14 20 22 표 4.6-1",
        )
        mu_rows = [
            {
                "표면 처리 상태": k,
                "마찰계수 μ": f"{v:.1f}",
                "상한강도 적용 구분": "일체/조면 상한 (최대 11.0 MPa)" if v >= 1.0 else "미조면 상한 (최대 5.5 MPa)",
            }
            for k, v in ROUGHNESS_FACTOR.items()
        ]
        st.dataframe(pd.DataFrame(mu_rows), width="stretch", hide_index=True)
        st.caption(
            "💡 **현장 적용 참고:** 수직·수평 이어치기면은 칩핑·와이어브러시·고압수 등으로 골재가 노출되도록 **표면 거칠기 6 mm 이상 조면 확보(μ = 1.0)** 시 보강근량 및 상한강도 여유가 크게 개선됩니다."
        )

    render_kds_reference_viewer(
        default_codes=["142022", "142052", "142050", "142020"],
        key_prefix="bj_kds_viewer",
    )


def render() -> None:
    _restore_bj_session_state()

    pending_bj_proj = st.session_state.pop("_bj_pending_project_payload", None)
    if isinstance(pending_bj_proj, dict):
        apply_bj_project_payload_to_session(pending_bj_proj, st.session_state)
        loaded_site = str(
            (st.session_state.get("bj_project") or {}).get("site_name")
            or st.session_state.get("selected_beam_label")
            or "검토 파일"
        )
        st.toast(f"📂 '{loaded_site}' 검토 조건을 복원했습니다.", icon="✅")

    def _sync_vj_to_hj(k: str) -> None:
        st.session_state[f"hj_{k}"] = st.session_state[k]
        _save_bj_backup()

    def _sync_hj_to_vj(k: str) -> None:
        st.session_state[k] = st.session_state[f"hj_{k}"]
        _save_bj_backup()

    with st.sidebar:
        render_mini_helper(
            "beam_joint",
            title="보 이어치기 도우미",
            current_ng_statuses=st.session_state.get("bj_ng_statuses", []),
        )

    with st.container():
        header_slot = st.container()

        tab_detail, tab_schedule, tab_report, tab_kds = ModuleLayout.tabs([
            "1. 부재별 검토",
            "2. 전체 보 일괄 구조검토표",
            "3. 검토의견서 작성",
            "4. 참고기준 · 자재규격",
        ])

        # STEP 0: 이어치기 방향 · 공통 재료·표면 조건 및 보 일람표(DXF) 업로드 (탭 바로 아래 평탄 배치)
        with tab_detail:
            render_section_header(
                "이어치기 방향 · 공통 재료 강도 · 표면 상태 및 보 일람표(DXF) 도면 로드",
                right_badge="위→아래 순차 입력 · DXF 업로드 또는 직접 입력",
                step_label="STEP 0",
            )
            with st.container(border=False, key="dw_step_box_bj_0"):
                dir_c1, dir_c2 = st.columns([2.2, 1.8], gap="small", vertical_alignment="center")
                with dir_c1:
                    joint_dir = st.radio(
                        "이어치기 검토 방향 선택",
                        options=["↔️ 수직 이어치기 검토", "↕️ 수평 이어치기 검토"],
                        horizontal=True,
                        key="bj_joint_dir",
                        on_change=_save_bj_backup,
                    )
                with dir_c2:
                    st.caption(
                        "💡 선택한 방향(수직/수평)이 아래 **STEP 1~3** 및 상단 **일괄 구조검토표 · 검토의견서** 탭에 일괄 연동됩니다."
                    )

                # 1행 (균등 4열 [1, 1, 1, 1]): 재료 강도 및 순피복
                m1, m2, m3, m4 = st.columns(4, gap="small")
                with m1:
                    fck = st.selectbox(
                        "콘크리트 fck (MPa)",
                        [21, 24, 27, 30, 35, 40, 50, 60, 70, 80],
                        key="bj_fck",
                        on_change=_save_bj_backup,
                    )
                with m2:
                    fy = st.selectbox(
                        "주철근 fy (MPa)",
                        [400, 500, 600],
                        key="bj_fy",
                        on_change=_save_bj_backup,
                    )
                with m3:
                    stirrup_fy = st.selectbox(
                        "스터럽 fyt (MPa)",
                        [400, 500, 600],
                        key="bj_fyt",
                        on_change=_save_bj_backup,
                    )
                with m4:
                    cover = st.number_input(
                        "순피복 cc (mm)",
                        min_value=20.0,
                        max_value=120.0,
                        step=5.0,
                        key="bj_cover",
                        on_change=_save_bj_backup,
                    )

                # 2행 (균등 2+2열): 표면상태 + DXF 도면 로드 (1행 세로선과 정확히 일치)
                d_surf_col, d_up_col = st.columns(2, gap="small")
                with d_surf_col:
                    surface_cond = st.selectbox(
                        "이어치기면 표면 상태 (마찰계수 μ)",
                        list(ROUGHNESS_FACTOR.keys()),
                        key="bj_surface_cond",
                        on_change=_save_bj_backup,
                    )
                    mu = ROUGHNESS_FACTOR[surface_cond]
                    if st.session_state.extracted_beams:
                        floors_found = list(dict.fromkeys(split_floor_and_beam(k)[0] for k in st.session_state.extracted_beams.keys()))
                        floors_str = escape(", ".join(floors_found))
                        dxf_fn_disp = escape(str(st.session_state.dxf_filename or ""))
                        st.markdown(
                            f'<div style="background:var(--color-success-bg); border:1px solid rgba(22, 163, 74, 0.28); border-radius:var(--radius-md); '
                            f'padding:0.45rem 0.7rem; margin-top:0.2rem; color:var(--color-success-text); font-size:0.75rem; line-height:1.4;">'
                            f'✅ <b>{dxf_fn_disp}</b> — 부재 <b>{len(st.session_state.extracted_beams)}개</b> · 층 <b>{floors_str}</b>'
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        st.caption("💡 도면(DXF)이 없으면 아래 STEP 1에서 보 단면·배근을 직접 입력해 검토합니다.")

                with d_up_col:
                    uploaded_file = st.file_uploader(
                        "보 일람표 CAD(DXF) 도면 업로드 (선택)",
                        type=["dxf"],
                    )
                    if uploaded_file is not None:
                        if st.session_state.dxf_filename != uploaded_file.name or st.session_state.get("schema_ver") != 14:
                            with st.spinner(f"🛠️ '{uploaded_file.name}' 도면 층별 보 일람표 정밀 분석 중..."):
                                try:
                                    beams, ent_cnt = cached_parse_dxf(uploaded_file.getvalue(), uploaded_file.name, schema_ver=14)
                                    st.session_state.extracted_beams = beams
                                    st.session_state.dxf_filename = uploaded_file.name
                                    st.session_state.entity_count = ent_cnt
                                    st.session_state.schema_ver = 14
                                    st.session_state.last_synced_beam_sec = None
                                    st.toast(f"✅ '{uploaded_file.name}' 분석 완료! ({len(beams)}개 층별 보 추출)", icon="🏗️")
                                except Exception as e:
                                    st.error(f"DXF 분석 오류: {e}")
                    elif st.session_state.extracted_beams:
                        if st.button("↩️ 도면 해제 (직접 입력 전환)", key="bj_clear_dxf_btn"):
                            st.session_state.extracted_beams = {}
                            st.session_state.dxf_filename = None
                            st.session_state.entity_count = 0
                            st.session_state.last_synced_beam_sec = None
                            st.session_state.selected_beam_label = "직접 입력"
                            st.session_state.top_layers = [int(st.session_state.get("top_bars", 6))]
                            st.session_state.bot_layers = [int(st.session_state.get("bot_bars", 5))]
                            st.rerun()

            # DXF 보/단면 선택 영역
            if st.session_state.extracted_beams:
                with st.container():
                    st.markdown(
                        '<div class="dw-section-card" style="margin-bottom:0.6rem;">'
                        '<div class="dw-section-header">'
                        '<div class="dw-section-title"><span class="dw-accent-bar"></span>보 부재 선택</div>'
                        "</div></div>",
                        unsafe_allow_html=True,
                    )
                    c_sel0, c_sel1, c_sel2, c_sel3 = st.columns([1.2, 1.8, 1.5, 1.6])

                    all_beam_keys = list(st.session_state.extracted_beams.keys())
                    floor_list = ["전체 층"] + list(dict.fromkeys(split_floor_and_beam(k)[0] for k in all_beam_keys))

                    with c_sel0:
                        selected_floor = st.selectbox("▶ 층(Floor) 선택", floor_list)
                        auto_sync = st.checkbox(
                            "선택 시 즉시 반영",
                            value=True,
                            help="부재 또는 단면 위치를 바꾸면 아래 구조검토 입력값에 즉시 자동 반영합니다.",
                        )

                    filtered_beam_list = (
                        all_beam_keys
                        if selected_floor == "전체 층"
                        else [k for k in all_beam_keys if split_floor_and_beam(k)[0] == selected_floor]
                    )

                    with c_sel1:
                        selected_beam = st.selectbox("▶ 층별 보 부호 (Floor + Mark)", filtered_beam_list)

                    sections = st.session_state.extracted_beams[selected_beam]
                    section_list = list(sections.keys())
                    with c_sel2:
                        selected_section = st.selectbox("▶ 단면 위치 (Zone)", section_list)

                    sec_data = sections[selected_section]

                    def _apply_sec_to_state(b_label: str, s_label: str, s_dict: Dict[str, Any]) -> None:
                        m_dia = BAR_LIST[min(int(s_dict["main_bar_idx"]), len(BAR_LIST) - 1)]
                        st.session_state.bw = min(max(float(s_dict["bw"]), 150.0), 5000.0)
                        st.session_state.beam_depth = min(max(float(s_dict["depth"]), 200.0), 5000.0)
                        if m_dia in BAR_LIST:
                            st.session_state.main_bar = m_dia
                        b_dia = int(s_dict.get("bot_dia", m_dia))
                        st.session_state.bot_bar = b_dia if b_dia in BAR_LIST else st.session_state.main_bar
                        st.session_state.top_bars = min(max(int(s_dict["top_count"]), 1), 120)
                        st.session_state.bot_bars = min(max(int(s_dict["bot_count"]), 1), 120)
                        st.session_state.top_layers = s_dict.get("top_layers", [int(s_dict["top_count"])])
                        st.session_state.bot_layers = s_dict.get("bot_layers", [int(s_dict["bot_count"])])
                        if any(k in s_label.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in s_label):
                            st.session_state.tension_zone = "하부 인장 (정모멘트 +M)"
                        else:
                            st.session_state.tension_zone = "상부 인장 (부모멘트 -M)"
                        if int(s_dict["st_dia"]) in STIRRUP_BAR_LIST:
                            st.session_state.st_dia = int(s_dict["st_dia"])
                        st.session_state.st_spacing = min(max(float(s_dict["st_spacing"]), 50.0), 1000.0)
                        st.session_state.st_legs = min(max(int(s_dict["st_legs"]), 1), 24)
                        st.session_state.selected_beam_label = f"{b_label} ({s_label})"
                        st.session_state.last_synced_beam_sec = (b_label, s_label)
                        for _sk in _BEAM_SYNC_KEYS:
                            st.session_state[f"hj_{_sk}"] = st.session_state[_sk]
                        _save_bj_backup()

                    was_clamped_to_one = (
                        (st.session_state.get("top_bars") == 1 and int(sec_data["top_count"]) > 1)
                        or (st.session_state.get("bot_bars") == 1 and int(sec_data["bot_count"]) > 1)
                        or st.session_state.get("top_layers") != sec_data.get("top_layers")
                        or st.session_state.get("bot_layers") != sec_data.get("bot_layers")
                    )
                    if auto_sync and (
                        st.session_state.get("last_synced_beam_sec") != (selected_beam, selected_section)
                        or was_clamped_to_one
                    ):
                        _apply_sec_to_state(selected_beam, selected_section, sec_data)

                    with c_sel3:
                        st.markdown('<div style="height:28px;"></div>', unsafe_allow_html=True)
                        if st.button(
                            "📥 제원표 강제 재반영",
                            type="primary",
                            width="stretch",
                            help=f"'{selected_beam} [{selected_section}]' CAD 추출 제원을 아래 입력표에 다시 반영합니다.",
                        ):
                            _apply_sec_to_state(selected_beam, selected_section, sec_data)
                            st.toast(f"'{selected_beam} - {selected_section}' 제원이 적용되었습니다!", icon="✅")
                            st.rerun()

                    with st.expander(f"[원본 근거 화면] '{selected_beam} — {selected_section}' (클릭하여 펼치기)", expanded=False):
                        ev_col_cad, ev_col_tbl = st.columns([1.25, 1])
                        with ev_col_cad:
                            cad_cell_svg = render_dxf_cell_svg(selected_beam, selected_section, sections)
                            st.markdown(cad_cell_svg, unsafe_allow_html=True)
                        with ev_col_tbl:
                            st.markdown(f"**📋 `{selected_beam} [{selected_section}]` DXF 원본 객체 ↔ 파싱 결과 1:1 대조표**")
                            ev_rows = sec_data.get("evidence_rows", [])
                            if ev_rows:
                                st.dataframe(pd.DataFrame(ev_rows), width="stretch", hide_index=True, height=310)
                            st.caption(
                                f"💡 **원본 검증 안내:** 좌측 화면은 업로드된 DXF 파일의 해당 보 셀 영역(CAD 좌표 "
                                f"`X={sec_data.get('cell_meta', {}).get('start_x', 0):.0f}~{sec_data.get('cell_meta', {}).get('end_x', 0):.0f}`, "
                                f"`Y={sec_data.get('cell_meta', {}).get('bottom_y', 0):.0f}~{sec_data.get('cell_meta', {}).get('top_y', 0):.0f}`)에 그려진 "
                                f"**실제 선분(LINE/LWPOLYLINE), 치수선(DIMENSION), 문자(TEXT)를 원본 좌표 그대로 투영한 화면**입니다."
                            )

        is_vertical = joint_dir == "↔️ 수직 이어치기 검토"
        res: Dict[str, Any] | None = None
        hj_res: Dict[str, Any] | None = None
        hj_can_render = True

        # =====================================================
        # [분기 1] 수직 이어치기 검토 (Vertical Joint)
        # =====================================================
        if is_vertical:

            with tab_detail:
                col_in_v, col_vis = st.columns([1.25, 1])

                with col_in_v:
                    st.markdown(
                        f'<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 1</span>단면 및 배근 제원 입력</div>'
                        f'<span class="dw-pill-blue">현재 부재: {escape(str(st.session_state.selected_beam_label))}</span>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    ic1, ic2, ic3 = st.columns(3)
                    with ic1:
                        bw = st.number_input("보 폭 bw (mm)", min_value=150.0, max_value=5000.0, step=10.0, key="bw", on_change=_sync_vj_to_hj, args=("bw",))
                        beam_depth = st.number_input("보 춤 H (mm)", min_value=200.0, max_value=5000.0, step=10.0, key="beam_depth", on_change=_sync_vj_to_hj, args=("beam_depth",))
                        tension_zone = st.selectbox("인장부 위치 (검토 기준)", ["상부 인장 (부모멘트 -M)", "하부 인장 (정모멘트 +M)"], key="tension_zone", on_change=_sync_vj_to_hj, args=("tension_zone",))
                    with ic2:
                        ic2_a, ic2_b = st.columns(2)
                        with ic2_a:
                            main_bar = st.selectbox("상부 직경 (mm)", BAR_LIST, key="main_bar", on_change=_sync_vj_to_hj, args=("main_bar",))
                        with ic2_b:
                            bot_bar = st.selectbox("하부 직경 (mm)", BAR_LIST, key="bot_bar", on_change=_sync_vj_to_hj, args=("bot_bar",))
                        top_bars = st.number_input("상부 주근수 (TOP)", min_value=1, max_value=120, step=1, key="top_bars", on_change=_sync_vj_to_hj, args=("top_bars",))
                        bot_bars = st.number_input("하부 주근수 (BOT)", min_value=1, max_value=120, step=1, key="bot_bars", on_change=_sync_vj_to_hj, args=("bot_bars",))
                    with ic3:
                        stirrup_bar = st.selectbox("스터럽 직경 (mm)", STIRRUP_BAR_LIST, key="st_dia", on_change=_sync_vj_to_hj, args=("st_dia",))
                        stirrup_legs = st.number_input("스터럽 가닥수 (Legs)", min_value=1, max_value=24, step=1, key="st_legs", on_change=_sync_vj_to_hj, args=("st_legs",))
                        stirrup_spacing = st.number_input("스터럽 간격 s (mm)", min_value=50.0, max_value=1000.0, step=10.0, key="st_spacing", on_change=_sync_vj_to_hj, args=("st_spacing",))

                    st.markdown(
                        '<div class="dw-section-card" style="margin-top:0.75rem; margin-bottom:0.5rem;">'
                        '<div class="dw-section-header">'
                        '<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 2</span>하중 및 요구 전단력(Vu) 산정 조건</div>'
                        '<span class="dw-pill-blue">전단마찰 조건</span>'
                        "</div></div>",
                        unsafe_allow_html=True,
                    )
                    calc_method = st.radio(
                        "전단력(Vu) 산정 방식 선택",
                        [
                            "1차 현장 검토 (단면 설계전단강도를 작용 전단력으로 가정)",
                            "2차 본사 검토 (최적화, 보 순경간 및 단부 거리에 따른 전단력 감소 적용 등)",
                            "구조계산서 기반 검토 (구조계산서 계수전단력 Vu 직접 입력)",
                        ],
                        key="vj_calc_method_radio",
                        on_change=_save_bj_backup,
                    )

                    if float(fy) > 500.0 or float(stirrup_fy) > 500.0:
                        st.warning("⚠️ **KDS 14 20 22 강도 상한 적용:** 수직 이어치기 전단철근 및 전단마찰 설계항복강도는 최대 **500 MPa**로 제한적용")
                    if float(fck) > 70.56:
                        st.warning("⚠️ **KDS 14 20 22 4.1.2(1) 상한 적용:** 전단강도(Vc, Vs,max) 산정 시 √fck는 최대 **8.4 MPa**로 제한적용")

                    is_vj_pos_mode = ("위치 기반" in calc_method) or ("2차 본사" in calc_method)
                    is_vj_vu_mode = ("실데이터" in calc_method) or ("구조계산서 기반" in calc_method)
                    clear_span, joint_x, actual_vu = 8000.0, 2000.0, 250.0
                    if is_vj_pos_mode:
                        clear_span = st.number_input(
                            "보 순경간 Ln (mm)",
                            min_value=1000.0,
                            max_value=30000.0,
                            step=100.0,
                            key="vj_clear_span_input",
                            on_change=_save_bj_backup,
                        )
                        max_jx = float(round(clear_span / 2.0, 0))
                        if "vj_joint_x_slider" not in st.session_state:
                            st.session_state["vj_joint_x_slider"] = min(2000.0, max_jx)
                        else:
                            st.session_state["vj_joint_x_slider"] = float(
                                min(max(float(st.session_state["vj_joint_x_slider"]), 0.0), max_jx)
                            )
                        joint_x = st.slider(
                            "단부면에서 이어치기면까지 거리 x (mm)",
                            min_value=0.0,
                            max_value=max_jx,
                            step=100.0,
                            key="vj_joint_x_slider",
                            on_change=_save_bj_backup,
                            help="0(단부면) ~ Ln/2(보 중앙) 범위에서 수직 이어치기 위치를 조절하면 아래 보 종단면과 전단력 분포도(SFD)가 실시간 연동됩니다.",
                        )
                        span_ratio = joint_x / max(clear_span, 1.0)
                        red_disp = max(0.20, min(1.0, 1.0 - 2.0 * span_ratio))
                        st.caption(
                            f"📏 현재 경간비 **x / Ln = {span_ratio:.3f}** (`{span_ratio * 100:.1f}%`) · "
                            f"전단력 감소계수 **max(0.20, 1 - 2x/Ln) = {red_disp:.3f}** (`{red_disp * 100:.1f}%`)"
                        )
                        if joint_x < beam_depth:
                            st.warning("⚠️ **[주의] 단부 최대모멘트·전단위험 구간(1D 이내)** — 사전 계획 시 1D 이상 이격 권장 / 부득이한 기시공 단면은 표면 치핑(6mm 조면) 철저 및 보강근 정착 확인 필수")
                    elif is_vj_vu_mode:
                        actual_vu = st.number_input(
                            "실제 계수전단력 Vu (kN)",
                            min_value=0.0,
                            max_value=10000.0,
                            step=10.0,
                            key="vj_actual_vu_input",
                            on_change=_save_bj_backup,
                        )

                res = evaluate_beam_section(
                    bw=bw,
                    H=beam_depth,
                    cover=cover,
                    fck=fck,
                    fy=fy,
                    fyt=stirrup_fy,
                    main_dia=main_bar,
                    top_bars=top_bars,
                    bot_bars=bot_bars,
                    st_dia=stirrup_bar,
                    st_legs=stirrup_legs,
                    st_spacing=stirrup_spacing,
                    tension_zone=tension_zone,
                    mu=mu,
                    calc_method=calc_method,
                    clear_span=clear_span,
                    joint_x=joint_x,
                    actual_vu=actual_vu,
                    top_layers=st.session_state.get("top_layers"),
                    bot_layers=st.session_state.get("bot_layers"),
                    bot_dia=bot_bar,
                )
                active_bar = res["active_dia"]

                if res.get("geom_warn"):
                    st.warning(
                        f"⚠️ **단면 기하·피복두께 주의:** 입력된 단면(`{bw:.0f}×{beam_depth:.0f} mm`) 대비 순피복두께(`{cover:.0f} mm`)가 과대하여 "
                        f"유효 배근폭(`{res['W_usable']:.1f} mm`) 또는 상·하부 주근 간격 확보가 물리적으로 곤란합니다. 피복두께와 단면 크기를 확인하세요."
                    )

                with col_vis:
                    cur_svg_mode = st.session_state.get("vj_svg_view_mode", "보강근 반영 (배근 후)")
                    if res["add_ea"] == 0:
                        vis_pill_html = '<span class="dw-pill-blue">원설계 단면 (보강 불필요)</span>'
                    elif cur_svg_mode == "보강근 반영 (배근 후)":
                        vis_pill_html = (
                            f'<span class="dw-pill-blue" style="background:var(--color-success-bg); color:var(--color-success-text); padding:2px 8px; border-radius:var(--radius-pill);">'
                            f'보강근 반영 (+{res["add_ea"]}-D{active_bar})</span>'
                        )
                    else:
                        vis_pill_html = (
                            f'<span class="dw-pill-blue">원설계 배근 (미배근 · 보강 +{res["add_ea"]}EA 대기)</span>'
                        )

                    st.markdown(
                        f'<div class="dw-section-card" style="margin-bottom:0.45rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span>실시간 보 단면 배근 예시도</div>'
                        f"{vis_pill_html}"
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    svg_view_mode = st.radio(
                        "단면도 표시 모드",
                        ["원설계 배근 (미배근)", "보강근 반영 (배근 후)"],
                        horizontal=True,
                        label_visibility="collapsed",
                        key="vj_svg_view_mode",
                        on_change=_save_bj_backup,
                    )
                    show_add_in_svg = (svg_view_mode == "보강근 반영 (배근 후)") and (res["add_ea"] > 0)
                    svg_html = render_beam_svg(
                        bw=bw,
                        H=beam_depth,
                        cover=cover,
                        main_dia=main_bar,
                        top_bars=top_bars,
                        bot_bars=bot_bars,
                        st_dia=stirrup_bar,
                        st_legs=stirrup_legs,
                        st_spacing=stirrup_spacing,
                        tension_zone=tension_zone,
                        add_ea=(res["add_ea"] if show_add_in_svg else 0),
                        top_layers=st.session_state.get("top_layers"),
                        bot_layers=st.session_state.get("bot_layers"),
                        can_fit_layer1=res["after_spacing_ok"],
                        bot_dia=bot_bar,
                    )
                    st.markdown(svg_html, unsafe_allow_html=True)
                    spacing_cap_tail = (
                        f"인장측 1열 {res['n1_tension']}EA 기준 (Gmax={res['G_max']:.0f}mm)"
                        if res["add_ea"] == 0
                        else f"현재 1열 {res['s_curr']:.1f} mm ({res['n1_tension']}EA)"
                    )
                    if res["add_ea"] == 0:
                        add_legend_txt = "🟢 초록색: 전단마찰 추가 보강근 불필요(0EA)"
                    elif not show_add_in_svg:
                        add_legend_txt = (
                            f"⚪ 원설계(미배근) 표시 중 — 상단에서 '보강근 반영(배근 후)' 선택 시 "
                            f"+{res['add_ea']}-D{active_bar} 표시"
                        )
                    else:
                        add_legend_txt = f"🟢 초록색: 전단마찰 추가 보강근 {res['add_ea']}EA {res['add_placement_desc']}"
                    spacing_cap_line = res["spacing_summary_txt"]
                    split_idx = spacing_cap_line.rfind(" (")
                    if split_idx != -1:
                        spacing_cap_line = f"{spacing_cap_line[:split_idx]}  \n{spacing_cap_line[split_idx + 1:]}"
                    st.caption(
                        f"🔴 빨간색: 인장측 주근({res['tension_bars']}-D{active_bar}) | "
                        f"🔵 파란색: 압축측 주근  \n"
                        f"{add_legend_txt}  \n"
                        f"📏 {spacing_cap_line} · {spacing_cap_tail}"
                    )

                elev_svg_html = ""
                if is_vj_pos_mode:
                    st.markdown(
                        f'<div class="dw-section-card" style="margin-top:0.85rem; margin-bottom:0.65rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span>보 종단면(입면도) & 전단력 분포도(SFD) — 수직 이어치기 위치 연동</div>'
                        f'<span class="dw-pill-blue">Ln={clear_span:.0f}mm · x={joint_x:.0f}mm ({joint_x / max(clear_span, 1) * 100:.1f}%)</span>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    elev_svg_html = render_vertical_joint_elevation_svg(
                        clear_span=clear_span,
                        joint_x=joint_x,
                        phiVn=res["phiVn"],
                        Vu=res["Vu"],
                        Vu_cap=res["Vu_cap"],
                        x_safe=res["x_safe"],
                        reduction_factor=res["reduction_factor"],
                        sf_ok=res["sf_ok"],
                        add_ea=res["add_ea"],
                        main_dia=active_bar,
                        tension_zone=tension_zone,
                        bw=bw,
                        H=beam_depth,
                    )
                    st.markdown(elev_svg_html, unsafe_allow_html=True)
                    vj_rec = get_vertical_joint_recommendation(
                        H=beam_depth, clear_span=clear_span, x_safe=res["x_safe"], joint_x=joint_x
                    )
                    rec_cap_txt = (
                        "🟡 노란 점선: 추천 중앙부($L_n/2$) 별도 검토"
                        if vj_rec["case"] == "deep_or_short"
                        else f"🟡 노란 음영: 추천 이어치기 구간 ({vj_rec['rec_start']:,.0f}~{vj_rec['rec_end']:,.0f} mm)"
                    )
                    st.caption(
                        f"🟢 초록 음영: 무보강 이어치기 가능 구간 ($x \\ge {res['x_safe']:.0f}$ mm, $V_{{\\text{{cap}}}} = {res['Vu_cap']:.1f}$ kN) | "
                        f"🔴 붉은 음영: 추가 보강 필요 구간 ($x < {res['x_safe']:.0f}$ mm)  \n"
                        f"{rec_cap_txt} | 현재 위치 $x = {joint_x:.0f}$ mm → $V_u(x) = {res['Vu']:.1f}$ kN"
                    )
                    if vj_rec["in_rec"] is True:
                        rec_badge_bg, rec_badge_fg = "var(--color-success-bg)", "var(--color-success-text)"
                    elif vj_rec["in_rec"] is False:
                        rec_badge_bg, rec_badge_fg = "var(--color-warning-bg)", "var(--color-warning-text)"
                    else:
                        rec_badge_bg, rec_badge_fg = "var(--color-bg-muted)", "var(--color-text-secondary)"
                    st.markdown(
                        f'<div style="background:var(--color-brand-primary-soft); border:1px solid rgba(10, 79, 77, 0.22); border-left:4px solid var(--color-brand-primary); '
                        f'border-radius:var(--radius-xl); padding:0.85rem 1.15rem; margin:0.45rem 0 0.75rem 0;">'
                        f'<div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:4px;">'
                        f'<div style="font-size:0.88rem; font-weight:800; color:var(--color-brand-primary);">📍 {escape(vj_rec["headline"])}</div>'
                        f'<span style="background:{rec_badge_bg}; color:{rec_badge_fg}; font-size:0.78rem; font-weight:800; '
                        f'padding:2px 10px; border-radius:var(--radius-pill); white-space:nowrap;">{escape(vj_rec["status_label"])}</span>'
                        f"</div>"
                        f'<div style="font-size:0.83rem; font-weight:500; color:var(--color-text-body); line-height:1.45;">'
                        f"단부 전단위험단면·부모멘트(-M)·지진 등 횡력 집중 구간(보춤 D 이내)을 회피하고, 휨모멘트 변곡점 부근에서 안정적으로 시공하기 위한 권장 위치입니다."
                        f"</div>"
                        f'<div style="font-size:0.78rem; color:var(--color-text-secondary); margin-top:3px;">'
                        f"※ 작은보 교차부(집중하중)나 횡력 지배 부재는 '구조계산서 기반 검토'로 실제 Vu를 확인하세요."
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )

                st.markdown(
                    '<div class="dw-section-card" style="margin-top:1rem; margin-bottom:0.75rem;">'
                    '<div class="dw-section-header">'
                    '<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 3</span>구조검토 결과요약</div>'
                    "</div></div>",
                    unsafe_allow_html=True,
                )

                phivc_val = 0.75 * res["Vc"]
                phivs_val = 0.75 * min(res["Vs"], res["Vs_max"])
                if ("보수적" in calc_method) or ("1차 현장" in calc_method):
                    vu_kpi_delta = "1차 현장 검토: 단면 ΦVn 100% 가정 적용"
                    vu_foot_col = "var(--color-brand-primary)"
                elif is_vj_pos_mode:
                    vu_kpi_delta = f"2차 본사 검토: x={joint_x:.0f}mm (감소계수 {res['reduction_factor']:.2f}, ΦVn의 {res['reduction_factor'] * 100:.0f}%)"
                    vu_foot_col = "var(--color-brand-primary)"
                else:
                    vu_kpi_delta = f"계산서 입력 Vu (전단 강도비 Vu/ΦVn = {res['dc_shear'] * 100:.0f}%)"
                    vu_foot_col = "var(--color-brand-primary)" if res["dc_shear"] <= 1.0 else "var(--color-danger)"

                diff_area = res["Ast"] - res["Avf"]
                sf_foot_col = "var(--color-success-text)" if res["sf_ok"] else "var(--color-danger)"
                if not res["sf_max_ok"]:
                    sf_val_str = "상한강도 초과 (NG)"
                    sf_delta_str = f"Vu({res['Vu']:.0f}) > ΦVn,sf,max({res['Vn_sf_max']:.0f} kN)"
                elif res["sf_ok"]:
                    sf_val_str = "보강 불필요"
                    sf_delta_str = "전단마찰 안전 (OK)"
                else:
                    sf_val_str = f"+{res['add_ea']} EA (D{active_bar})"
                    sf_delta_str = f"부족 철근량 {res['add_area']:.0f} mm²"

                k1, k2, k3, k4 = st.columns(4)
                with k1:
                    st.markdown(
                        f'<div class="dw-kpi-card">'
                        f'<div class="dw-kpi-top">'
                        f'<div class="dw-kpi-label">설계 전단강도 (ΦVn)</div>'
                        f'<div class="dw-kpi-val">{res["phiVn"]:.1f} <span style="font-size:1rem; font-weight:700; color:var(--color-text-muted);">kN</span></div>'
                        f"</div>"
                        f'<div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>ΦVc {phivc_val:.1f} + ΦVs {phivs_val:.1f} kN</span></div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with k2:
                    st.markdown(
                        f'<div class="dw-kpi-card">'
                        f'<div class="dw-kpi-top">'
                        f'<div class="dw-kpi-label">적용 전단력 (Vu)</div>'
                        f'<div class="dw-kpi-val">{res["Vu"]:.1f} <span style="font-size:1rem; font-weight:700; color:var(--color-text-muted);">kN</span></div>'
                        f"</div>"
                        f'<div class="dw-kpi-foot" style="color:{vu_foot_col};"><span>{escape(vu_kpi_delta)}</span></div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with k3:
                    st.markdown(
                        f'<div class="dw-kpi-card">'
                        f'<div class="dw-kpi-top">'
                        f'<div class="dw-kpi-label">보유 vs 요구 전단마찰 철근량</div>'
                        f'<div class="dw-kpi-val">{res["Ast"]:.0f} <span style="font-size:1.1rem; font-weight:700; color:var(--color-text-tertiary);">/ {res["Avf"]:.0f} mm²</span></div>'
                        f"</div>"
                        f'<div class="dw-kpi-foot" style="color:{sf_foot_col};"><span>차이: {diff_area:+.0f} mm² (D/C {res["dc_sf"]:.2f})</span></div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                with k4:
                    st.markdown(
                        f'<div class="dw-kpi-card">'
                        f'<div class="dw-kpi-top">'
                        f'<div class="dw-kpi-label">수직이어치기 추가 보강근</div>'
                        f'<div class="dw-kpi-val" style="color:{sf_foot_col};">{escape(sf_val_str)}</div>'
                        f"</div>"
                        f'<div class="dw-kpi-foot" style="color:{sf_foot_col};"><span>{escape(sf_delta_str)}</span></div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )

                if res["sf_ok"]:
                    st.markdown(
                        f'<div class="dw-conclusion-ok">'
                        f"<div>"
                        f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-brand-primary); letter-spacing:0.02em;">검토결과</div>'
                        f'<div style="font-size:0.95rem; font-weight:800; color:var(--color-text-primary); margin-top:4px;">'
                        f'현재 인장측 주근({res["tension_bars"]}-D{active_bar}, Ast={res["Ast"]:.0f} mm²)만으로 요구 전단마찰 철근량(Avf={res["Avf"]:.0f} mm²)을 만족하여 추가 보강근이 필요하지 않습니다.'
                        f"</div></div>"
                        f'<div class="dw-decision-pill-ok">보강 불필요 (OK)</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                elif not res["sf_max_ok"]:
                    sf_max_add_tail = (
                        f' (추가 보강 소요량: +{res["add_ea"]}-D{active_bar}, 부족 {res["add_area"]:.0f} mm²)'
                        if res["add_ea"] > 0
                        else " (철근량 충족 여부와 무관하게 콘크리트 압괴 상한 초과)"
                    )
                    st.markdown(
                        f'<div class="dw-conclusion-ng">'
                        f"<div>"
                        f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text); letter-spacing:0.02em;">검토결과</div>'
                        f'<div style="font-size:0.95rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">'
                        f'적용 전단력(Vu={res["Vu"]:.1f} kN)이 KDS 14 20 22 전단마찰 상한강도(ΦVn,sf,max={res["Vn_sf_max"]:.1f} kN)를 초과합니다. '
                        f"단면 확대, 콘크리트 강도 상향 또는 이어치기 위치 조정이 필요합니다.{sf_max_add_tail}"
                        f"</div></div>"
                        f'<div class="dw-decision-pill-ng">상한강도 초과 (NG)</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        f'<div class="dw-conclusion-ng">'
                        f"<div>"
                        f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text); letter-spacing:0.02em;">검토결과</div>'
                        f'<div style="font-size:0.95rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">'
                        f'요구 전단마찰 철근량(Avf={res["Avf"]:.0f} mm²) 대비 보유 주근량(Ast={res["Ast"]:.0f} mm²)이 {res["add_area"]:.0f} mm² 부족합니다. '
                        f"이어치기면에 D{active_bar} 철근 최소 {res['add_ea']}EA를 추가 배근하거나 구조 담당에게 문의하세요."
                        f"</div></div>"
                        f'<div class="dw-decision-pill-ng">+{res["add_ea"]}-D{active_bar} 보강 필요</div>'
                        f"</div>",
                        unsafe_allow_html=True,
                    )

                rc1, rc2 = st.columns(2)
                with rc1:
                    shear_ok = (res["Vu"] <= res["phiVn"] + 0.1) and res["stirrup_detail_ok"]
                    spacing_li_body = (
                        escape(res["spacing_summary_txt"])
                        if res["add_ea"] == 0
                        else f'현재 {res["s_curr"]:.1f} mm<br/>→ {escape(res["spacing_summary_txt"])}'
                    )
                    st.markdown(
                        f'<div class="status-card">'
                        f'<h4><span><span class="dw-accent-bar" style="height:15px; margin-right:8px; vertical-align:middle;"></span>단면 전단강도 및 배근 검토</span><span class="{"badge-ok" if shear_ok else "badge-warn"}">{"OK (적정)" if shear_ok else "간격/철근량 확인"}</span></h4>'
                        f"<ul>"
                        f'<li><b>콘크리트 / 스터럽 전단강도:</b> Vc = {res["Vc"]:.1f} kN | Vs = {res["Vs"]:.1f} kN (유효춤 d={res["d"]:.1f} mm)</li>'
                        f'<li><b>단면 설계 전단강도 (ΦVn):</b> <b>{res["phiVn"]:.1f} kN</b> (ΦVc {phivc_val:.1f} + ΦVs {phivs_val:.1f} kN)</li>'
                        f'<li><b>전단철근 단면적 (Asv):</b> {res["Asv"]:.1f} mm² vs 최소 요구 Av,min = {res["Av_min"]:.1f} mm² ({"만족" if res["Asv"] >= res["Av_min"] - 1e-6 else "미달"})</li>'
                        f'<li><b>스터럽 간격 (s):</b> {stirrup_spacing:.0f} mm vs 최대허용간격 s_max = {res["s_max"]:.0f} mm ({"만족" if stirrup_spacing <= res["s_max"] + 1e-6 else "간격 초과"})</li>'
                        f'<li><b>주근 순간격 (인장측 1열 {res["n1_tension"]}EA):</b> {spacing_li_body}</li>'
                        f"</ul></div>",
                        unsafe_allow_html=True,
                    )

                with rc2:
                    sf_card_ok = res["sf_ok"] and res["sf_max_ok"]
                    sf_badge_cls = "badge-ok" if sf_card_ok else "badge-ng"
                    sf_badge_txt = "OK (안전)" if sf_card_ok else ("상한강도 초과" if not res["sf_max_ok"] else f"+{res['add_ea']}-D{active_bar} 보강")
                    sf_max_txt = "만족 (OK)" if res["sf_max_ok"] else "초과 (NG — 단면 검토 필요)"
                    if res["x_safe"] <= 1e-6:
                        x_safe_txt = f"x_safe = 0 mm (전 구간 무보강 가능, 보유 내력 Vcap={res['Vu_cap']:.1f} kN ≥ ΦVn)"
                    elif res["x_safe"] >= clear_span / 2.0 - 1e-6:
                        x_safe_txt = f"전 구간 보강 필요 (보유 내력 Vcap={res['Vu_cap']:.1f} kN < 하한 0.20·ΦVn={0.20 * res['phiVn']:.1f} kN)"
                    else:
                        x_safe_txt = f"단부로부터 x ≥ <b>{res['x_safe']:.0f} mm</b> ({res['x_safe'] / 1000:.2f} m, Ln={clear_span:.0f}mm 기준, Vcap={res['Vu_cap']:.1f} kN)"
                    add_req_li_txt = (
                        f"추가 보강 불필요 (여유 {diff_area:+.0f} mm²)"
                        if (res["add_ea"] == 0 and res["sf_max_ok"])
                        else (
                            "철근 추가 소요 없음 — <b>상한강도 초과(단면·강도 검토 필요)</b>"
                            if res["add_ea"] == 0
                            else f"<b>+{res['add_ea']}-D{active_bar}</b> (부족 {res['add_area']:.0f} mm²)"
                        )
                    )
                    st.markdown(
                        f'<div class="status-card">'
                        f'<h4><span><span class="dw-accent-bar" style="height:15px; margin-right:8px; vertical-align:middle;"></span>수직이어치기 전단마찰 및 무보강 위치 검토</span><span class="{sf_badge_cls}">{sf_badge_txt}</span></h4>'
                        f"<ul>"
                        f'<li><b>적용 전단력 (Vu):</b> <b>{res["Vu"]:.1f} kN</b> (감소계수 {res["reduction_factor"]:.2f}) | <b>마찰계수 μ = {mu}</b></li>'
                        f'<li><b>요구 vs 보유 철근량:</b> 요구 Avf = <b>{res["Avf"]:.0f} mm²</b> vs 보유 Ast = <b>{res["Ast"]:.0f} mm²</b> ({res["tension_bars"]}-D{active_bar}, D/C {res["dc_sf"]:.2f})</li>'
                        f'<li><b>전단마찰 상한강도 검토 (Vu ≤ ΦVn,sf,max):</b> {res["Vu"]:.1f} kN ≤ {res["Vn_sf_max"]:.1f} kN (<b>{sf_max_txt}</b>)</li>'
                        f"<li><b>무보강 가능 최소 거리 (x_safe):</b> {x_safe_txt}</li>"
                        f"<li><b>추가 보강 소요량:</b> {add_req_li_txt}</li>"
                        f"</ul></div>",
                        unsafe_allow_html=True,
                    )

                with st.expander("[최적화 시뮬레이션] 단부 이어치기 위치(x)별 전단력 및 필요 보강근 분석 (클릭하여 펼치기)", expanded=False):
                    sim_rows = []
                    half_L = max(clear_span / 2.0, 1000.0)
                    x_safe = res["x_safe"]

                    if x_safe >= half_L - 1e-6:
                        st.warning(
                            f"⚠️ **수직이어치기 위치 가이드:** 전단 선형감소 하한(0.20·ΦVn = {0.20 * res['phiVn']:.1f} kN) 대비 "
                            f"보유 주근 내력(Vcap = {res['Vu_cap']:.1f} kN)이 부족하여 **전 구간 추가 보강근이 필요**합니다."
                        )
                    else:
                        st.info(
                            f"💡 **수직이어치기 위치 가이드:** 단부로부터 **$x \\ge {x_safe:.0f}\\text{{ mm}}$ ({x_safe / 1000:.2f} m)** 이상 떨어진 지점에서 "
                            f"수직이어치기 시공시 추가 보강근 없이 기존 주근({res['tension_bars']}-D{active_bar})만으로 전단마찰 안전성 확보가능"
                        )
                    for ratio in [0.0, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.5]:
                        x_pos = clear_span * ratio
                        red = max(0.20, (half_L - x_pos) / half_L)
                        vu_x = res["phiVn"] * red
                        avf_x = vu_x * 1000.0 / (0.75 * res["fy_eff"] * mu)
                        need_x = max(0.0, avf_x - res["Ast"])
                        ea_x = math.ceil(need_x / res["As_active_unit"]) if need_x > 0 else 0
                        sim_rows.append({
                            "단부 거리 x (mm)": int(x_pos),
                            "경간비 (x/Ln)": f"{ratio:.2f}",
                            "감소계수": round(red, 2),
                            "작용전단력 Vu(x) [kN]": round(vu_x, 1),
                            "요구철근량 Avf [mm²]": round(avf_x, 0),
                            "보유철근량 Ast [mm²]": round(res["Ast"], 0),
                            "추가 보강근 (EA)": ea_x,
                            "판정": "✅ 무보강 OK" if ea_x == 0 else f"🚨 +{ea_x}-D{active_bar} 보강",
                        })
                    st.dataframe(pd.DataFrame(sim_rows), width="stretch", hide_index=True)

            # [탭 2] 전체 보 일괄 구조검토표
            with tab_schedule:
                st.markdown(
                    '<div class="dw-section-card" style="margin-bottom:0.75rem;">'
                    '<div class="dw-section-header">'
                    '<div class="dw-section-title"><span class="dw-accent-bar"></span>전체 부재 구조검토표</div>'
                    '<span class="dw-pill-blue">전 부재 일괄 스크리닝</span>'
                    "</div></div>",
                    unsafe_allow_html=True,
                )
                if not st.session_state.extracted_beams:
                    st.warning("좌측 입력 패널에서 DXF 보 일람표 파일을 업로드하면 전체 부재 일괄 구조검토가 자동으로 수행됩니다.")
                else:
                    all_b_keys = list(st.session_state.extracted_beams.keys())
                    floor_list_batch = list(dict.fromkeys(split_floor_and_beam(bk)[0] for bk in all_b_keys))

                    bc1, bc2, bc3, bc4 = st.columns(4)
                    with bc1:
                        batch_floor = st.selectbox("층(Floor) 필터", ["전체 층 보기"] + floor_list_batch)
                    with bc2:
                        batch_mode = st.selectbox(
                            "일괄 검토 전단력 기준",
                            [
                                "보수적 스크리닝 (Vu = ΦVn, x=0 단부 최대전단 가정)",
                                "1/4 경간 위치 이어치기 (x = Ln/4, Vu = 0.5·ΦVn)",
                                "1/3 경간 위치 이어치기 (x = Ln/3, Vu = 0.33·ΦVn)",
                            ],
                            index=1,
                        )
                    with bc3:
                        filter_status = st.selectbox("검토 결과 필터", ["전체 보기", "🚨 보강 필요(NG)만 보기", "✅ 안전(OK)만 보기"])
                    with bc4:
                        search_beam = st.text_input("보 부호 검색 (예: G1, B11, -3 G1)", "")

                    batch_rows = []
                    for b_name, secs in st.session_state.extracted_beams.items():
                        fl_label, pure_mark = split_floor_and_beam(b_name)
                        if batch_floor != "전체 층 보기" and fl_label != batch_floor:
                            continue
                        if search_beam and search_beam.upper() not in b_name.upper():
                            continue
                        for s_name, s_info in secs.items():
                            m_dia = BAR_LIST[min(int(s_info["main_bar_idx"]), len(BAR_LIST) - 1)]
                            t_zone = (
                                "하부 인장 (정모멘트 +M)"
                                if (any(k in s_name.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in s_name))
                                else "상부 인장 (부모멘트 -M)"
                            )
                            if "1/4" in batch_mode:
                                c_meth, j_x = "위치 기반", 2000.0
                            elif "1/3" in batch_mode:
                                c_meth, j_x = "위치 기반", 2667.0
                            else:
                                c_meth, j_x = "보수적", 0.0

                            r_b = evaluate_beam_section(
                                bw=s_info["bw"],
                                H=s_info["depth"],
                                cover=cover,
                                fck=fck,
                                fy=fy,
                                fyt=stirrup_fy,
                                main_dia=m_dia,
                                top_bars=s_info["top_count"],
                                bot_bars=s_info["bot_count"],
                                st_dia=s_info["st_dia"],
                                st_legs=s_info["st_legs"],
                                st_spacing=s_info["st_spacing"],
                                tension_zone=t_zone,
                                mu=mu,
                                calc_method=c_meth,
                                clear_span=8000.0,
                                joint_x=j_x,
                                top_layers=s_info.get("top_layers"),
                                bot_layers=s_info.get("bot_layers"),
                                bot_dia=s_info.get("bot_dia"),
                                top_exact_as=s_info.get("top_exact_as"),
                                bot_exact_as=s_info.get("bot_exact_as"),
                            )
                            if not r_b["sf_max_ok"]:
                                status_str = f"🚨 상한강도 초과 (Vu>{r_b['Vn_sf_max']:.0f})"
                            elif r_b["sf_ok"]:
                                status_str = "✅ 안전 (OK)"
                            else:
                                status_str = f"🚨 보강 (+{r_b['add_ea']}-D{r_b['active_dia']})"
                            if filter_status == "🚨 보강 필요(NG)만 보기" and r_b["sf_ok"]:
                                continue
                            if filter_status == "✅ 안전(OK)만 보기" and not r_b["sf_ok"]:
                                continue

                            batch_rows.append({
                                "층 표기": fl_label,
                                "보 부호": pure_mark,
                                "전체 부재명(층+부호)": b_name,
                                "단면 위치": s_name,
                                "단면 (bw×H)": f"{s_info['bw']:.0f}×{s_info['depth']:.0f}",
                                "주근 직경": f"D{m_dia}" if m_dia == r_b["bot_dia"] else f"상D{m_dia}/하D{r_b['bot_dia']}",
                                "상부근(TOP)": s_info["top_count"],
                                "하부근(BOT)": s_info["bot_count"],
                                "스터럽": f"{s_info['st_legs']}-D{s_info['st_dia']}@{s_info['st_spacing']:.0f}",
                                "인장기준": t_zone,
                                "설계전단강도 ΦVn (kN)": round(r_b["phiVn"], 1),
                                "작용전단력 Vu (kN)": round(r_b["Vu"], 1),
                                "보유철근 Ast (mm²)": round(r_b["Ast"], 0),
                                "요구철근 Avf (mm²)": round(r_b["Avf"], 0),
                                "D/C 비": round(r_b["dc_sf"], 2),
                                "검토 판정": status_str,
                            })

                    batch_df = pd.DataFrame(batch_rows)
                    total_cnt = len(batch_df)
                    ok_cnt = sum(1 for r in batch_rows if "안전" in r["검토 판정"])
                    ng_cnt = total_cnt - ok_cnt

                    m1, m2, m3 = st.columns(3)
                    with m1:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">검토 단면 총수</div>'
                            f'<div class="dw-kpi-val">{total_cnt} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                            f'<div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>필터링된 전체 검토 대상</span></div></div>',
                            unsafe_allow_html=True,
                        )
                    with m2:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">안전 (무보강 OK)</div>'
                            f'<div class="dw-kpi-val" style="color:var(--color-brand-primary);">{ok_cnt} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                            f'<div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>비율: {(ok_cnt / max(total_cnt, 1)) * 100:.1f}%</span></div></div>',
                            unsafe_allow_html=True,
                        )
                    with m3:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">보강 필요 (NG)</div>'
                            f'<div class="dw-kpi-val" style="color:{"var(--color-danger)" if ng_cnt > 0 else "var(--color-text-primary)"};">{ng_cnt} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                            f'<div class="dw-kpi-foot" style="color:{"var(--color-danger)" if ng_cnt > 0 else "var(--color-success-text)"};"><span>{"다우얼바 보강 또는 위치 조정 대상" if ng_cnt > 0 else "전 단면 안전"}</span></div></div>',
                            unsafe_allow_html=True,
                        )

                    st.dataframe(batch_df, width="stretch", hide_index=True, height=480)
                    csv_bytes = batch_df.to_csv(index=False).encode("utf-8-sig")
                    st.download_button(
                        label="📥 전체 보 구조검토 일람표 (CSV/엑셀 호환) 다운로드",
                        data=csv_bytes,
                        file_name=f"보_구조검토_일람표_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                        mime="text/csv",
                        type="primary",
                    )

            # [탭 3] 수직 이어치기 구조검토의견서
            with tab_report:
                st.markdown(
                    '<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                    '<div class="dw-section-header">'
                    '<div class="dw-section-title"><span class="dw-accent-bar"></span>구조검토의견서(갑지 · 별첨) 출력 및 관리자 모드</div>'
                    '<span class="dw-pill-blue">A4 공식 의견서 · 실시간 미리보기</span>'
                    "</div></div>",
                    unsafe_allow_html=True,
                )

                proj_bj = st.session_state.bj_project
                with st.expander("📋 의견서 문서정보 입력 (사업명 · 작성자 · 검토자 · 연락처)", expanded=False):
                    vp1, vp2, vp3, vp4 = st.columns([1.6, 1.1, 1.1, 1.0], gap="small")
                    with vp1:
                        proj_bj["site_name"] = st.text_input("사업명 (현장명)", value=proj_bj.get("site_name", "(현장명 입력)"), key="vj_proj_site")
                    with vp2:
                        proj_bj["author"] = st.text_input("작성자", value=proj_bj.get("author", "㈜대우건설 건축기술팀"), key="vj_proj_author")
                    with vp3:
                        proj_bj["reviewer"] = st.text_input("검토자", value=proj_bj.get("reviewer", "㈜대우건설 건축기술팀"), key="vj_proj_reviewer")
                    with vp4:
                        proj_bj["contact"] = st.text_input("연락처", value=proj_bj.get("contact", "T : 02-2288-2788"), key="vj_proj_contact")

                is_vj_admin = is_admin_unlocked()
                vj_default_notes = default_vertical_notes_text(surface_cond, mu, is_pos_mode=is_vj_pos_mode)
                if "vj_report_notes" not in st.session_state:
                    st.session_state.vj_report_notes = vj_default_notes
                if "vj_report_opinion" not in st.session_state:
                    st.session_state.vj_report_opinion = ""
                if "vj_notes_ver" not in st.session_state:
                    st.session_state.vj_notes_ver = 0

                vj_action_slot = st.container()

                with st.container(border=True):
                    if st.session_state.extracted_beams:
                        vj_dxf_catalog = {}
                        for _bn, _secs in st.session_state.extracted_beams.items():
                            _fl, _ = split_floor_and_beam(_bn)
                            for _sn, _si in _secs.items():
                                vj_dxf_catalog[f"{_bn} ({_sn})"] = (_bn, _sn, _si, _fl)
                        vj_all_labels = list(vj_dxf_catalog.keys())
                        vj_floor_opts = ["전체 층"] + list(dict.fromkeys(v[3] for v in vj_dxf_catalog.values()))
                        cur_vj_lbl = st.session_state.selected_beam_label
                        dxf_sig_now = (st.session_state.dxf_filename, len(vj_all_labels))
                        if (
                            st.session_state.get("vj_rep_dxf_sig") != dxf_sig_now
                            or "vj_rep_selected" not in st.session_state
                        ):
                            st.session_state.vj_rep_dxf_sig = dxf_sig_now
                            st.session_state.vj_rep_selected = (
                                [cur_vj_lbl] if cur_vj_lbl in vj_dxf_catalog else (vj_all_labels[:1])
                            )
                            st.session_state.vj_rep_ms_ver = st.session_state.get("vj_rep_ms_ver", 0) + 1
                        if "vj_rep_ms_ver" not in st.session_state:
                            st.session_state.vj_rep_ms_ver = 0

                        st.session_state.vj_rep_selected = [
                            x for x in st.session_state.vj_rep_selected if x in vj_dxf_catalog
                        ]

                        vr_c1, vr_b1, vr_b2, vr_b3, vr_b4 = st.columns([1.25, 1.0, 1.15, 1.15, 0.9], gap="small")
                        with vr_c1:
                            vj_rep_floor = st.selectbox(
                                "층(Floor) 필터",
                                vj_floor_opts,
                                key="vj_rep_floor_filter",
                                label_visibility="collapsed",
                            )
                        vj_floor_labels = [
                            lbl for lbl, meta in vj_dxf_catalog.items()
                            if vj_rep_floor == "전체 층" or meta[3] == vj_rep_floor
                        ]
                        with vr_b1:
                            if st.button("⭐ 현재 부재만", width="stretch", key="vj_rep_btn_cur"):
                                st.session_state.vj_rep_selected = [cur_vj_lbl] if cur_vj_lbl in vj_dxf_catalog else []
                                st.session_state.vj_rep_ms_ver += 1
                                st.rerun()
                        with vr_b2:
                            if st.button("🚨 NG 전체 선택", width="stretch", key="vj_rep_btn_ng"):
                                ng_picked = []
                                for _lbl, (_bn, _sn, _si, _) in vj_dxf_catalog.items():
                                    if _lbl == cur_vj_lbl:
                                        if not res["sf_ok"]:
                                            ng_picked.append(_lbl)
                                    else:
                                        _md = BAR_LIST[min(int(_si["main_bar_idx"]), len(BAR_LIST) - 1)]
                                        _tz = "하부 인장 (정모멘트 +M)" if (any(k in _sn.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in _sn)) else "상부 인장 (부모멘트 -M)"
                                        _rb = evaluate_beam_section(
                                            bw=_si["bw"], H=_si["depth"], cover=cover,
                                            fck=fck, fy=fy, fyt=stirrup_fy,
                                            main_dia=_md, top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                            st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                            tension_zone=_tz, mu=mu,
                                            calc_method=calc_method, clear_span=clear_span, joint_x=joint_x,
                                            actual_vu=actual_vu,
                                            top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                            bot_dia=_si.get("bot_dia"),
                                            top_exact_as=_si.get("top_exact_as"), bot_exact_as=_si.get("bot_exact_as"),
                                        )
                                        if not _rb["sf_ok"]:
                                            ng_picked.append(_lbl)
                                st.session_state.vj_rep_selected = ng_picked
                                st.session_state.vj_rep_ms_ver += 1
                                if not ng_picked:
                                    st.toast("현재 조건에서 보강 필요(NG) 부재가 없습니다.", icon="✅")
                                st.rerun()
                        with vr_b3:
                            if st.button("📋 표시 층 전체", width="stretch", key="vj_rep_btn_fl"):
                                st.session_state.vj_rep_selected = list(dict.fromkeys(
                                    st.session_state.vj_rep_selected + vj_floor_labels
                                ))
                                st.session_state.vj_rep_ms_ver += 1
                                st.rerun()
                        with vr_b4:
                            if st.button("🗑️ 초기화", width="stretch", key="vj_rep_btn_clr"):
                                st.session_state.vj_rep_selected = []
                                st.session_state.vj_rep_ms_ver += 1
                                st.rerun()

                        vj_ms_opts = list(dict.fromkeys(st.session_state.vj_rep_selected + vj_floor_labels))
                        vj_picked_labels = st.multiselect(
                            f"🔍 의견서 수록 보 부재 검색·다중 선택 (총 {len(vj_all_labels)}개 단면 — 부호·층·END/CENTER 바로 검색)",
                            options=vj_ms_opts,
                            default=st.session_state.vj_rep_selected,
                            placeholder="예: FG1, G2, B11, END, CENTER 입력해 바로 검색·선택",
                            key=f"vj_rep_ms_{st.session_state.vj_rep_ms_ver}",
                        )
                        st.session_state.vj_rep_selected = vj_picked_labels
                    else:
                        if "vj_manual_basket" not in st.session_state:
                            st.session_state.vj_manual_basket = []
                        if "vj_manual_ver" not in st.session_state:
                            st.session_state.vj_manual_ver = 0
                        vm1, vm2, vm3 = st.columns([2.2, 1.3, 0.9], gap="small")
                        with vm1:
                            vj_add_name = st.text_input(
                                "의견서에 추가할 부재명 (직접 입력 모드)",
                                value=f"보 부재 #{len(st.session_state.vj_manual_basket) + 1}",
                                key=f"vj_man_name_{st.session_state.vj_manual_ver}",
                            )
                        with vm2:
                            st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                            if st.button("➕ 현재 부재 의견서에 담기", width="stretch", key="vj_man_add_btn"):
                                _nm = vj_add_name.strip() or f"보 부재 #{len(st.session_state.vj_manual_basket) + 1}"
                                _can_mv_m = (
                                    (not res["sf_ok"])
                                    and (0.0 < res["x_safe"] < clear_span / 2.0 - 1e-6)
                                    and (res["Vu_cap"] <= res["Vn_sf_max"] + 1e-6)
                                )
                                _elev_m = (
                                    elev_svg_html
                                    if is_vj_pos_mode
                                    else (
                                        render_vertical_joint_elevation_svg(
                                            clear_span=clear_span, joint_x=0.0,
                                            phiVn=res["phiVn"], Vu=res["phiVn"], Vu_cap=res["Vu_cap"],
                                            x_safe=res["x_safe"], reduction_factor=1.0,
                                            sf_ok=False, add_ea=res["add_ea"], main_dia=res["active_dia"],
                                            tension_zone=tension_zone, bw=bw, H=beam_depth,
                                        )
                                        if _can_mv_m
                                        else ""
                                    )
                                )
                                st.session_state.vj_manual_basket.append({
                                    "label": _nm,
                                    "bw": bw, "H": beam_depth, "cover": cover,
                                    "fck": fck, "fy": fy, "fyt": stirrup_fy,
                                    "main_dia": main_bar, "bot_dia": bot_bar,
                                    "top_bars": top_bars, "bot_bars": bot_bars,
                                    "st_dia": stirrup_bar, "st_legs": stirrup_legs, "st_spacing": stirrup_spacing,
                                    "tension_zone": tension_zone, "surface_cond": surface_cond, "mu": mu,
                                    "calc_method": calc_method, "is_pos_mode": is_vj_pos_mode,
                                    "clear_span": clear_span, "joint_x": joint_x,
                                    "res": dict(res),
                                    "vj_rec": get_vertical_joint_recommendation(H=beam_depth, clear_span=clear_span, x_safe=res["x_safe"], joint_x=joint_x),
                                    "can_move_safe": _can_mv_m,
                                    "svg_html": svg_html,
                                    "elev_svg_html": _elev_m,
                                })
                                st.session_state.vj_manual_ver += 1
                                st.toast(f"'{_nm}' 부재를 의견서 목록에 담았습니다.", icon="📌")
                                st.rerun()
                        with vm3:
                            st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                            if st.button("🗑️ 목록 비우기", width="stretch", key="vj_man_clr_btn"):
                                st.session_state.vj_manual_basket = []
                                st.session_state.vj_manual_ver += 1
                                st.rerun()
                        if st.session_state.vj_manual_basket:
                            _m_lbls = [f"{i + 1}. {it['label']}" for i, it in enumerate(st.session_state.vj_manual_basket)]
                            vj_picked_manual = st.multiselect(
                                f"📌 의견서 수록 대상 ({len(_m_lbls)}건 담김 — 제외할 항목은 X 클릭)",
                                options=_m_lbls,
                                default=_m_lbls,
                                key=f"vj_man_ms_{st.session_state.vj_manual_ver}",
                            )
                        else:
                            vj_picked_manual = []
                            st.caption("💡 부재를 담지 않으면 현재 검토 중인 단일 부재 1건으로 의견서가 자동 생성됩니다.")

                    va_c1, va_c2 = st.columns([2.6, 1.4], gap="small")
                    with va_c1:
                        vj_appx_mode = st.radio(
                            "별첨 상세 검토서 수록 범위",
                            ["선택 부재 전체 별첨", "NG 부재만 별첨", "별첨 생략 (갑지만)"],
                            index=0,
                            horizontal=True,
                            key="vj_rep_appx_mode",
                        )

                if is_vj_admin:
                    with st.expander("✏️ 보고서 문구 직접 편집 (관리자 모드 — 유의사항 · 종합의견)", expanded=True):
                        vec1, vec2 = st.columns([1.45, 1.0], gap="medium")
                        with vec1:
                            st.session_state.vj_report_notes = st.text_area(
                                "시공 및 수직이어치기 관리 필수 유의사항 (한 줄당 1개 항목 · ':' 앞은 굵게 자동 서식)",
                                value=st.session_state.vj_report_notes,
                                height=140,
                                key=f"vj_notes_editor_{st.session_state.vj_notes_ver}",
                            )
                        with vec2:
                            st.session_state.vj_report_opinion = st.text_area(
                                "구조검토 의견 직접 수정 (비워두면 판정 결과에 따라 자동 생성)",
                                value=st.session_state.vj_report_opinion,
                                height=140,
                                placeholder="비워두면 기본 자동 의견 문구가 적용됩니다.",
                                key=f"vj_op_editor_{st.session_state.vj_notes_ver}",
                            )
                        ver1, ver2 = st.columns([1.4, 4.6])
                        with ver1:
                            if st.button("↩️ 기본 문구로 되돌리기", width="stretch", key="vj_notes_reset_btn"):
                                st.session_state.vj_report_notes = vj_default_notes
                                st.session_state.vj_report_opinion = ""
                                st.session_state.vj_notes_ver += 1
                                st.rerun()
                        with ver2:
                            st.caption("💡 수정한 문구는 아래 **실시간 미리보기**와 상단 **HTML 의견서 다운로드**에 즉시 반영됩니다.")

                vj_rec_cur = get_vertical_joint_recommendation(
                    H=beam_depth, clear_span=clear_span, x_safe=res["x_safe"], joint_x=joint_x
                )
                vj_cur_can_move = (
                    (not res["sf_ok"])
                    and (0.0 < res["x_safe"] < clear_span / 2.0 - 1e-6)
                    and (res["Vu_cap"] <= res["Vn_sf_max"] + 1e-6)
                )
                vj_cur_elev_svg = (
                    elev_svg_html
                    if is_vj_pos_mode
                    else (
                        render_vertical_joint_elevation_svg(
                            clear_span=clear_span, joint_x=0.0,
                            phiVn=res["phiVn"], Vu=res["phiVn"], Vu_cap=res["Vu_cap"],
                            x_safe=res["x_safe"], reduction_factor=1.0,
                            sf_ok=False, add_ea=res["add_ea"], main_dia=res["active_dia"],
                            tension_zone=tension_zone, bw=bw, H=beam_depth,
                        )
                        if vj_cur_can_move
                        else ""
                    )
                )
                vj_cur_item = {
                    "label": st.session_state.selected_beam_label,
                    "bw": bw, "H": beam_depth, "cover": cover,
                    "fck": fck, "fy": fy, "fyt": stirrup_fy,
                    "main_dia": main_bar, "bot_dia": bot_bar,
                    "top_bars": top_bars, "bot_bars": bot_bars,
                    "st_dia": stirrup_bar, "st_legs": stirrup_legs, "st_spacing": stirrup_spacing,
                    "tension_zone": tension_zone, "surface_cond": surface_cond, "mu": mu,
                    "calc_method": calc_method, "is_pos_mode": is_vj_pos_mode,
                    "clear_span": clear_span, "joint_x": joint_x,
                    "res": res, "vj_rec": vj_rec_cur,
                    "can_move_safe": vj_cur_can_move,
                    "svg_html": svg_html,
                    "elev_svg_html": vj_cur_elev_svg,
                }

                vj_report_items = []
                if st.session_state.extracted_beams:
                    target_vj_labels = vj_picked_labels if vj_picked_labels else [st.session_state.selected_beam_label]
                    for _lbl in target_vj_labels:
                        if _lbl == st.session_state.selected_beam_label:
                            _it = dict(vj_cur_item)
                            _inc = (
                                True if vj_appx_mode == "선택 부재 전체 별첨"
                                else ((not _it["res"]["sf_ok"]) if vj_appx_mode == "NG 부재만 별첨" else False)
                            )
                            _it["include_appx"] = _inc
                            vj_report_items.append(_it)
                        elif _lbl in vj_dxf_catalog:
                            _bn, _sn, _si, _ = vj_dxf_catalog[_lbl]
                            _md = BAR_LIST[min(int(_si["main_bar_idx"]), len(BAR_LIST) - 1)]
                            _bd = int(_si.get("bot_dia", _md))
                            _tz = "하부 인장 (정모멘트 +M)" if (any(k in _sn.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in _sn)) else "상부 인장 (부모멘트 -M)"
                            _rb = evaluate_beam_section(
                                bw=_si["bw"], H=_si["depth"], cover=cover,
                                fck=fck, fy=fy, fyt=stirrup_fy,
                                main_dia=_md, top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                tension_zone=_tz, mu=mu,
                                calc_method=calc_method, clear_span=clear_span, joint_x=joint_x,
                                actual_vu=actual_vu,
                                top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                bot_dia=_bd,
                                top_exact_as=_si.get("top_exact_as"), bot_exact_as=_si.get("bot_exact_as"),
                            )
                            _rec_i = get_vertical_joint_recommendation(
                                H=_si["depth"], clear_span=clear_span, x_safe=_rb["x_safe"], joint_x=joint_x
                            )
                            _can_mv_i = (
                                (not _rb["sf_ok"])
                                and (0.0 < _rb["x_safe"] < clear_span / 2.0 - 1e-6)
                                and (_rb["Vu_cap"] <= _rb["Vn_sf_max"] + 1e-6)
                            )
                            _inc = (
                                True if vj_appx_mode == "선택 부재 전체 별첨"
                                else ((not _rb["sf_ok"]) if vj_appx_mode == "NG 부재만 별첨" else False)
                            )
                            _svg_i = ""
                            _elev_i = ""
                            if _inc:
                                _svg_i = render_beam_svg(
                                    bw=_si["bw"], H=_si["depth"], cover=cover, main_dia=_md,
                                    top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                    st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                    tension_zone=_tz, add_ea=_rb["add_ea"],
                                    top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                    can_fit_layer1=_rb["after_spacing_ok"], bot_dia=_bd,
                                )
                                if is_vj_pos_mode:
                                    _elev_i = render_vertical_joint_elevation_svg(
                                        clear_span=clear_span, joint_x=joint_x,
                                        phiVn=_rb["phiVn"], Vu=_rb["Vu"], Vu_cap=_rb["Vu_cap"],
                                        x_safe=_rb["x_safe"], reduction_factor=_rb["reduction_factor"],
                                        sf_ok=_rb["sf_ok"], add_ea=_rb["add_ea"], main_dia=_rb["active_dia"],
                                        tension_zone=_tz, bw=_si["bw"], H=_si["depth"],
                                    )
                                elif _can_mv_i:
                                    _elev_i = render_vertical_joint_elevation_svg(
                                        clear_span=clear_span, joint_x=0.0,
                                        phiVn=_rb["phiVn"], Vu=_rb["phiVn"], Vu_cap=_rb["Vu_cap"],
                                        x_safe=_rb["x_safe"], reduction_factor=1.0,
                                        sf_ok=False, add_ea=_rb["add_ea"], main_dia=_rb["active_dia"],
                                        tension_zone=_tz, bw=_si["bw"], H=_si["depth"],
                                    )
                            vj_report_items.append({
                                "label": _lbl,
                                "bw": _si["bw"], "H": _si["depth"], "cover": cover,
                                "fck": fck, "fy": fy, "fyt": stirrup_fy,
                                "main_dia": _md, "bot_dia": _bd,
                                "top_bars": _si["top_count"], "bot_bars": _si["bot_count"],
                                "st_dia": _si["st_dia"], "st_legs": _si["st_legs"], "st_spacing": _si["st_spacing"],
                                "tension_zone": _tz, "surface_cond": surface_cond, "mu": mu,
                                "calc_method": calc_method, "is_pos_mode": is_vj_pos_mode,
                                "clear_span": clear_span, "joint_x": joint_x,
                                "res": _rb, "vj_rec": _rec_i,
                                "can_move_safe": _can_mv_i,
                                "include_appx": _inc, "svg_html": _svg_i, "elev_svg_html": _elev_i,
                            })
                else:
                    if vj_picked_manual:
                        _pick_set = set(vj_picked_manual)
                        for _i_m, _it_m in enumerate(st.session_state.vj_manual_basket):
                            if f"{_i_m + 1}. {_it_m['label']}" in _pick_set:
                                _cp = dict(_it_m)
                                _cp["include_appx"] = (
                                    True if vj_appx_mode == "선택 부재 전체 별첨"
                                    else ((not _cp["res"]["sf_ok"]) if vj_appx_mode == "NG 부재만 별첨" else False)
                                )
                                vj_report_items.append(_cp)
                    if not vj_report_items:
                        _cp = dict(vj_cur_item)
                        _cp["include_appx"] = (
                            True if vj_appx_mode == "선택 부재 전체 별첨"
                            else ((not _cp["res"]["sf_ok"]) if vj_appx_mode == "NG 부재만 별첨" else False)
                        )
                        vj_report_items.append(_cp)

                n_vj_appx = sum(1 for it in vj_report_items if it.get("include_appx"))
                with va_c2:
                    st.markdown(
                        f"<div style='text-align:right; padding-top:1.35rem; font-size:0.84rem; font-weight:700; color:var(--color-brand-primary);'>"
                        f"수록 부재 <b>{len(vj_report_items)}개소</b> · 별첨 <b>{n_vj_appx}페이지</b></div>",
                        unsafe_allow_html=True,
                    )

                vj_proj_doc = {
                    **proj_bj,
                    "doc_title": "RC 보 수직이어치기 전단마찰 구조안전성 검토",
                    "review_date": datetime.now().strftime("%Y-%m-%d"),
                }
                vj_common_meta = {
                    "fck": fck, "fy": fy, "fyt": stirrup_fy, "cover": cover,
                    "surface_cond": surface_cond, "mu": mu,
                    "calc_method": calc_method, "is_pos_mode": is_vj_pos_mode,
                    "clear_span": clear_span, "joint_x": joint_x,
                }
                html_report = build_vertical_joint_opinion_report(
                    project=vj_proj_doc,
                    dxf_filename=st.session_state.dxf_filename,
                    common_meta=vj_common_meta,
                    items=vj_report_items,
                    custom_notes=st.session_state.vj_report_notes if is_vj_admin else None,
                    custom_opinion=st.session_state.vj_report_opinion if is_vj_admin else None,
                )

                safe_vj_tag = (
                    f"{len(vj_report_items)}개소"
                    if len(vj_report_items) > 1
                    else ("".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in str(vj_report_items[0]["label"])).strip("_") or "보부재")
                )
                today_vj_tag = datetime.now().strftime("%Y%m%d")

                with vj_action_slot:
                    if not is_vj_admin:
                        vc_html, vc_code, vc_go = st.columns([1.45, 1.35, 0.85], gap="small")
                        with vc_html:
                            st.download_button(
                                label=f"🖨️ 구조검토의견서 ({len(vj_report_items)}개소) HTML 다운로드",
                                data=html_report.encode("utf-8"),
                                file_name=f"수직이어치기_구조검토의견서_{safe_vj_tag}_{today_vj_tag}.html",
                                mime="text/html",
                                type="primary",
                                width="stretch",
                                key="vj_dl_html_btn",
                            )
                        with vc_code:
                            vj_sec_in = st.text_input(
                                "관리자 모드 보안 코드",
                                type="password",
                                label_visibility="collapsed",
                                placeholder="🔒 관리자 모드 보안 코드 (보고서 편집 · 정밀모드)",
                                max_chars=24,
                                key="vj_admin_code_input",
                            )
                        with vc_go:
                            if st.button("🔓 관리자 모드 전환", width="stretch", key="vj_admin_unlock_btn"):
                                if verify_admin_security_code(vj_sec_in):
                                    unlock_admin_mode()
                                    st.toast("🔓 관리자 모드 전환 완료 — 보고서 문구 직접 편집이 활성화되었습니다.", icon="✅")
                                    st.rerun()
                                else:
                                    st.error("관리자 보안 코드가 일치하지 않습니다.")
                    else:
                        vc_html, vc_lock = st.columns([2.8, 0.85], gap="small")
                        with vc_html:
                            st.download_button(
                                label=f"🖨️ 구조검토의견서 ({len(vj_report_items)}개소) HTML 다운로드",
                                data=html_report.encode("utf-8"),
                                file_name=f"수직이어치기_구조검토의견서_{safe_vj_tag}_{today_vj_tag}.html",
                                mime="text/html",
                                type="primary",
                                width="stretch",
                                key="vj_dl_html_btn_adm",
                            )
                        with vc_lock:
                            if st.button("🔒 관리자 종료", width="stretch", key="vj_relock_btn"):
                                lock_admin_mode()
                                st.rerun()

                st.markdown('<div style="height:0.4rem;"></div>', unsafe_allow_html=True)
                n_vj_elev = sum(1 for it in vj_report_items if it.get("include_appx") and it.get("elev_svg_html"))
                vj_est_h = min(1150 + len(vj_report_items) * 52 + (n_vj_appx - n_vj_elev) * 1080 + n_vj_elev * 1320, 14000)
                vj_appx_lbl = f" + 별첨 {n_vj_appx}p" if n_vj_appx else ""
                with st.expander(f"👁️ 구조검토의견서(갑지 {len(vj_report_items)}개소{vj_appx_lbl}) 실시간 미리보기", expanded=True):
                    render_html_preview(html_report, height=vj_est_h)

        # =====================================================
        # [분기 2] 수평 이어치기 검토 (Horizontal Joint)
        # =====================================================
        else:
            hj_can_render = True
            is_hj_precision_selected = False
            hj_p_perm = 0.0

            with tab_detail:
                hj_col_in, hj_col_vis = st.columns([1.25, 1])

                with hj_col_in:
                    st.markdown(
                        f'<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 1</span>단면 및 배근 제원 입력</div>'
                        f'<span class="dw-pill-blue">현재 부재: {escape(str(st.session_state.selected_beam_label))}</span>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    hic1, hic2, hic3 = st.columns(3)
                    with hic1:
                        hj_bw = st.number_input("보 폭 bw (mm)", min_value=150.0, max_value=5000.0, step=10.0, key="hj_bw", on_change=_sync_hj_to_vj, args=("bw",))
                        hj_H = st.number_input("보 춤 H (mm)", min_value=200.0, max_value=5000.0, step=10.0, key="hj_beam_depth", on_change=_sync_hj_to_vj, args=("beam_depth",))
                        hj_tension_zone = st.selectbox("인장부 위치 (검토 기준)", ["상부 인장 (부모멘트 -M)", "하부 인장 (정모멘트 +M)"], key="hj_tension_zone", on_change=_sync_hj_to_vj, args=("tension_zone",))
                    with hic2:
                        hic2_a, hic2_b = st.columns(2)
                        with hic2_a:
                            hj_main_dia = st.selectbox("상부 직경 (mm)", BAR_LIST, key="hj_main_bar", on_change=_sync_hj_to_vj, args=("main_bar",))
                        with hic2_b:
                            hj_bot_dia = st.selectbox("하부 직경 (mm)", BAR_LIST, key="hj_bot_bar", on_change=_sync_hj_to_vj, args=("bot_bar",))
                        hj_top_bars = st.number_input("상부 주근수 (TOP)", min_value=1, max_value=120, step=1, key="hj_top_bars", on_change=_sync_hj_to_vj, args=("top_bars",))
                        hj_bot_bars = st.number_input("하부 주근수 (BOT)", min_value=1, max_value=120, step=1, key="hj_bot_bars", on_change=_sync_hj_to_vj, args=("bot_bars",))
                    with hic3:
                        hj_st_dia = st.selectbox("스터럽 직경 (mm)", STIRRUP_BAR_LIST, key="hj_st_dia", on_change=_sync_hj_to_vj, args=("st_dia",))
                        hj_st_legs = st.number_input("스터럽 가닥수 (Legs)", min_value=1, max_value=24, step=1, key="hj_st_legs", on_change=_sync_hj_to_vj, args=("st_legs",))
                        hj_st_spacing = st.number_input("스터럽 간격 s (mm)", min_value=50.0, max_value=1000.0, step=10.0, key="hj_st_spacing", on_change=_sync_hj_to_vj, args=("st_spacing",))

                    hj_mode_options = [
                        "일반 검토 모드 (표준 보수적 검토 — 전단 흐름 최대치 기준)",
                        "정밀 검토 모드 (타설 높이별 전단 흐름 Q/I 정밀 검토 — 관리자 전용)",
                    ]
                    cur_hj_mode_preview = st.session_state.get("hj_mode_radio", hj_mode_options[0])
                    is_hj_prec_pill = "정밀 검토 모드" in cur_hj_mode_preview
                    st.markdown(
                        f'<div class="dw-section-card" style="margin-top:0.75rem; margin-bottom:0.5rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 2</span>수평 이어치기 검토 모드 및 조건</div>'
                        f'<span class="dw-pill-blue">{"정밀 모드 (Q/I)" if is_hj_prec_pill else "일반 모드 (표준)"}</span>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )
                    hj_selected_mode = st.radio(
                        "수평 이어치기 검토 모드 선택",
                        hj_mode_options,
                        key="hj_mode_radio",
                        on_change=_save_bj_backup,
                    )
                    is_hj_precision_selected = "정밀 검토 모드" in hj_selected_mode
                    hj_can_render = (not is_hj_precision_selected) or is_admin_unlocked()

                    if float(fy) > 500.0 or float(stirrup_fy) > 500.0:
                        st.warning(
                            "⚠️ **KDS 14 20 강도 상한 적용:** 수평 이어치기 전단철근 및 다우얼바 전단마찰 강도는 최대 **500 MPa**로 제한하며, 정착길이는 실제 강도 및 고강도 보정계수를 적용합니다."
                        )
                    if float(fck) > 70.56:
                        st.warning(
                            "⚠️ **KDS 14 20 22 4.1.2(1) 상한 적용:** 전단강도(Vc, Vs,max) 산정 시 √fck는 최대 **8.4 MPa**로 제한적용"
                        )

                    hj_p_perm = 0.0
                    hj_h_joint = hj_H * 0.5
                    hj_use_actual_vu = False
                    hj_actual_vu_val = 0.0
                    hj_moment_mode = None
                    hj_is_isolated_rect = False

                    if is_hj_precision_selected and not hj_can_render:
                        st.markdown(
                            '<div style="background:var(--color-bg-surface); border:1px solid var(--color-border-default); border-left:4px solid var(--color-admin-primary); '
                            'border-radius:var(--radius-xl); padding:1.0rem 1.25rem; margin:0.6rem 0 0.75rem 0; box-shadow:var(--shadow-xs);">'
                            '<div style="font-size:0.95rem; font-weight:800; color:var(--color-admin-primary); margin-bottom:0.25rem;">🔒 관리자 전용 정밀 검토 모드 잠금</div>'
                            '<div style="font-size:0.84rem; color:var(--color-text-secondary); line-height:1.5;">'
                            "타설 높이(<b>h_joint</b>)별 균열단면 압축대(<b>c</b>) 전단흐름 저감(<b>αq</b>) 및 영구 압축력 반영 검토는 "
                            "관리자 코드 인증 후 활성화됩니다."
                            "</div></div>",
                            unsafe_allow_html=True,
                        )
                        with st.form("hj_precision_unlock_form", clear_on_submit=False):
                            admin_input = st.text_input(
                                "정밀 검토 전용 관리자 코드 입력",
                                type="password",
                                placeholder="관리자 코드를 입력하세요",
                                key="hj_admin_code_input",
                            )
                            unlock_btn = st.form_submit_button("🔓 정밀 검토 모드 잠금 해제", type="primary", width="stretch")
                            if unlock_btn:
                                if verify_admin_security_code(admin_input):
                                    unlock_admin_mode()
                                    st.toast("정밀 검토 모드가 잠금 해제되었습니다!", icon="🔓")
                                    st.rerun()
                                else:
                                    st.error("정밀 검토 전용 코드가 일치하지 않습니다. 관리자에게 코드를 확인해 주세요.")

                    elif is_hj_precision_selected and hj_can_render:
                        ul_c1, ul_c2 = st.columns([3.5, 1.3])
                        with ul_c1:
                            st.success("🔓 **정밀 검토 모드 활성화됨** — 타설 높이(h_joint)별 전단흐름(Q/I) 저감이 적용됩니다.")
                        with ul_c2:
                            if st.button("🔒 잠금", key="hj_relock_btn", width="stretch"):
                                lock_admin_mode()
                                st.rerun()

                        hj_mm_options = [
                            "부모멘트 -M (상부 인장 / 하부 압축 — 보 단부 기준)",
                            "정모멘트 +M (하부 인장 / 상부 압축 — 보 중앙부 기준)",
                            "양방향 포락 (+M / -M 모멘트 반전 고려 — 보수적)",
                        ]
                        default_mm = hj_mm_options[0] if "상부" in hj_tension_zone else hj_mm_options[1]
                        if (
                            "hj_moment_mode_sel" not in st.session_state
                            or st.session_state.get("hj_last_tension_zone") != hj_tension_zone
                        ):
                            st.session_state["hj_moment_mode_sel"] = default_mm
                            st.session_state["hj_last_tension_zone"] = hj_tension_zone

                        hj_moment_mode = st.selectbox(
                            "모멘트 방향 및 압축/인장면 조건 (전단흐름 Q/I 압축대 기준)",
                            hj_mm_options,
                            key="hj_moment_mode_sel",
                            help="부모멘트(-M, 단부)는 보 하부가 압축대이므로 상부 타설면에서는 저감 불가(αq=1.0)입니다.",
                        )
                        hj_is_isolated_rect = st.checkbox(
                            "독립보(직사각형 단면) 적용 — 상부 슬래브 없음 (+M 상부압축대 저감 허용)",
                            key="hj_is_isolated_rect_chk",
                            on_change=_save_bj_backup,
                        )

                        if "hj_h_joint_slider" not in st.session_state or st.session_state.get("hj_last_H") != hj_H:
                            st.session_state["hj_h_joint_slider"] = float(round(hj_H * 0.5, 0))
                            st.session_state["hj_last_H"] = hj_H
                        else:
                            st.session_state["hj_h_joint_slider"] = float(
                                min(max(float(st.session_state["hj_h_joint_slider"]), 0.0), float(hj_H))
                            )

                        hj_h_joint = st.slider(
                            "보 하단으로부터의 수평 이어치기 높이 h_joint (mm)",
                            min_value=0.0,
                            max_value=float(hj_H),
                            step=10.0,
                            key="hj_h_joint_slider",
                        )
                        if "하부 압축" in hj_moment_mode:
                            y_ref_caption = f"하단 압축연단으로부터 깊이 **$y_{{comp}} = h_{{joint}} = {hj_h_joint:.0f}\\text{{ mm}}$**"
                        elif "상부 압축" in hj_moment_mode:
                            y_ref_caption = f"상단 압축연단으로부터 깊이 **$y_{{comp}} = H - h_{{joint}} = {hj_H - hj_h_joint:.0f}\\text{{ mm}}$**"
                        else:
                            y_ref_caption = f"상단 깊이 **{hj_H - hj_h_joint:.0f} mm** / 하단 높이 **{hj_h_joint:.0f} mm** (양방향 포락 max 적용)"
                        st.caption(
                            f"📏 현재 타설 높이: 하단에서 **{hj_h_joint:.0f} mm** (`{hj_h_joint / max(hj_H, 1) * 100:.1f}% H`) · {y_ref_caption}"
                        )

                        hj_p_perm = st.number_input(
                            "영구 압축력 P (kN/m) — 이어치기면에 수직으로 작용하는 영구 순압축력",
                            min_value=0.0,
                            max_value=5000.0,
                            step=10.0,
                            key="hj_p_perm_input",
                            on_change=_save_bj_backup,
                        )
                        hj_use_actual_vu = st.checkbox(
                            "실제 계수전단력 Vu (kN) 직접 입력 적용 (미체크 시 공칭전단강도 Vn 기준 보수적 적용)",
                            key="hj_use_actual_vu_chk",
                            on_change=_save_bj_backup,
                        )
                        if hj_use_actual_vu:
                            hj_actual_vu_val = st.number_input(
                                "실제 계수전단력 Vu (kN) — 내부 계산 시 Vu / φ (φ=0.75) 적용",
                                min_value=0.0,
                                max_value=20000.0,
                                step=10.0,
                                key="hj_actual_vu_input",
                                on_change=_save_bj_backup,
                            )

                if hj_can_render:
                    cur_anch_dia_pre = int(st.session_state.get("hj_anch_bar_dia", 13))
                    hj_res = evaluate_horizontal_joint(
                        bw=hj_bw,
                        H=hj_H,
                        cover=cover,
                        fck=fck,
                        fy=fy,
                        fyt=stirrup_fy,
                        main_dia=hj_main_dia,
                        top_bars=hj_top_bars,
                        bot_bars=hj_bot_bars,
                        st_dia=hj_st_dia,
                        st_legs=hj_st_legs,
                        st_spacing=hj_st_spacing,
                        tension_zone=hj_tension_zone,
                        mu=mu,
                        P_perm=hj_p_perm,
                        precision_mode=is_hj_precision_selected,
                        h_joint=hj_h_joint,
                        use_actual_vu=hj_use_actual_vu,
                        actual_vu_kN=hj_actual_vu_val,
                        moment_mode=hj_moment_mode,
                        bot_dia=hj_bot_dia,
                        is_isolated_rect=hj_is_isolated_rect,
                        top_layers=st.session_state.get("top_layers"),
                        bot_layers=st.session_state.get("bot_layers"),
                        anch_bar_dia=cur_anch_dia_pre,
                    )

                    if hj_res.get("joint_in_cover_warn"):
                        st.warning(
                            f"⚠️ **피복 영역 내 수평 이어치기 주의:** 현재 타설 높이(`h_joint={hj_res['h_joint']:.0f} mm`)가 "
                            f"순피복두께(`{cover:.0f} mm`) 이내에 위치하여 기존 폐쇄형 스터럽이 이어치기면을 유효하게 관통·정착하지 못합니다(`Asv,1m = 0`). "
                            f"타설 높이를 피복 안쪽 복부 구간으로 조정하세요."
                        )

                    # STEP 4 정착 옵션을 사전 반영해 STEP 3 종합 판정과 1:1 일치화
                    pre_use_07 = bool(st.session_state.get("hj_anch_use_07", True))
                    pre_use_ex = bool(st.session_state.get("hj_anch_use_excess", True))
                    pre_ab = REBAR_AREA[cur_anch_dia_pre]
                    if hj_res["Avf_req"] > 1e-6:
                        pre_min_ea = max(int(math.ceil(hj_res["Avf_req"] / pre_ab)), 1)
                        pre_n_p = max(int(st.session_state.get("hj_anch_n_prov", pre_min_ea)), pre_min_ea)
                        pre_avf_req_a = hj_res["Avf_req"]
                        pre_avf_prov_a = pre_n_p * pre_ab
                        pre_s_a = round(1000.0 / pre_n_p, 1)
                    else:
                        pre_avf_req_a = max(0.0, hj_res["Avf_total"] - hj_res["Avf_P"])
                        pre_avf_prov_a = max(hj_res["Asv_1m_eq"], 1.0)
                        pre_s_a = float(hj_st_spacing)
                        pre_n_p = max(int(round(hj_st_legs * (1000.0 / max(hj_st_spacing, 1.0)))), 1)

                    pre_anch = evaluate_horizontal_joint_anchorage(
                        bar_dia=cur_anch_dia_pre,
                        fck=fck,
                        fy=fy,
                        H=hj_H,
                        h_joint=hj_res["h_joint"],
                        cover=cover,
                        use_cover_07=pre_use_07,
                        use_excess_reduction=pre_use_ex,
                        Avf_req=pre_avf_req_a,
                        Avf_prov=pre_avf_prov_a,
                        s_prov=pre_s_a,
                        n_prov=pre_n_p,
                    )
                    hj_res["anch_ok"] = (not hj_res.get("joint_in_cover_warn", False)) and pre_anch["anch_ok"]
                    hj_res["hj_ok"] = hj_res["hj_sf_only_ok"] and hj_res["anch_ok"]

                    with hj_col_vis:
                        st.markdown(
                            f'<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                            f'<div class="dw-section-header">'
                            f'<div class="dw-section-title"><span class="dw-accent-bar"></span>수평 이어치기 단면도 & 전단흐름 분포</div>'
                            f'<span class="dw-pill-blue">αq = {hj_res["alpha_q"]:.2f}</span>'
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )
                        hj_svg_html = render_horizontal_joint_svg(
                            bw=hj_bw,
                            H=hj_H,
                            cover=cover,
                            main_dia=hj_main_dia,
                            top_bars=hj_top_bars,
                            bot_bars=hj_bot_bars,
                            st_dia=hj_st_dia,
                            st_legs=hj_st_legs,
                            st_spacing=hj_st_spacing,
                            tension_zone=hj_tension_zone,
                            hj_res=hj_res,
                            top_layers=st.session_state.get("top_layers"),
                            bot_layers=st.session_state.get("bot_layers"),
                            bot_dia=hj_bot_dia,
                        )
                        st.markdown(hj_svg_html, unsafe_allow_html=True)
                        if is_hj_precision_selected:
                            if hj_res["comp_face"] == "ENVELOPE":
                                pos_desc = f"독립보 c(+M)={hj_res['c_pos']:.0f}mm" if hj_res["is_isolated_rect"] else "T형보(+M) αq=1.00"
                                st.caption(
                                    f"🔷 **{hj_res['moment_mode_label']}** | "
                                    f"{pos_desc} / c(-M)={hj_res['c_neg']:.0f}mm → **αq = {hj_res['alpha_q']:.3f}**"
                                )
                            elif hj_res["comp_face"] == "TOP" and not hj_res["is_isolated_rect"]:
                                st.caption("🔷 **정모멘트 +M (T형보 슬래브 플랜지 거동)** | 슬래브 하단 분리타설 시 압축력 전량 전달 → **저감 불가 (αq = 1.000)**")
                            else:
                                comp_lbl = "상부 압축대 (+M, 독립보)" if hj_res["comp_face"] == "TOP" else "하부 압축대 (-M)"
                                zone_txt = f"{comp_lbl} 내부 (포물선 저감 적용)" if hj_res["in_comp_zone"] else "인장 균열구간 (저감 불가 αq=1.00)"
                                st.caption(
                                    f"🔷 **{comp_lbl} 중립축 c = {hj_res['c_depth']:.1f} mm** (k={hj_res['k_cr']:.3f}, y_comp={hj_res['y_comp']:.0f} mm) | "
                                    f"위치: **{zone_txt}** | **αq = {hj_res['alpha_q']:.3f}**"
                                )
                        else:
                            st.caption("🟧 **일반 검토 모드:** 타설 높이와 무관하게 복부 중앙(0.5H) 기준 최대 균일 전단흐름(q = Vn/d, αq = 1.00)을 적용합니다.")

                    st.markdown(
                        f'<div class="dw-section-card" style="margin-top:0.85rem; margin-bottom:0.75rem;">'
                        f'<div class="dw-section-header">'
                        f'<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 3</span>수평 이어치기 구조검토 결과요약</div>'
                        f'<span class="dw-pill-blue">{"정밀 검토 모드 (Q/I)" if is_hj_precision_selected else "일반 검토 모드 (표준 보수적)"}</span>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )

                    hj_status_col = "var(--color-success-text)" if hj_res["hj_ok"] else "var(--color-danger)"
                    if not hj_res["hj_max_ok"]:
                        hj_judge_label = "압괴상한 초과 (NG)"
                        hj_judge_sub = f"Vnh,1m({hj_res['Vnh_1m_kN']:.0f}) > Vnh,max({hj_res['Vnh_max_1m_kN']:.0f} kN/m)"
                    elif hj_res.get("joint_in_cover_warn"):
                        hj_judge_label = "피복 내 타설불가 (NG)"
                        hj_judge_sub = f"타설 높이 h={hj_res['h_joint']:.0f}mm (피복 {cover:.0f}mm 이내)"
                    elif hj_res["Avf_req"] > 1e-6:
                        hj_judge_label = f"+{hj_res['Avf_req']:.0f} mm²/m"
                        hj_judge_sub = f"추가 보강 필요 (D/C {hj_res['dc_hj']:.2f})"
                    elif not hj_res.get("anch_ok", True):
                        hj_judge_label = "정착길이 부족 (NG)"
                        hj_judge_sub = f"D{cur_anch_dia_pre} 상·하부 가용 정착깊이 부족"
                    else:
                        hj_judge_label = "보강 불필요 (OK)"
                        hj_judge_sub = "수평전단 및 정착 안전"

                    hk1, hk2, hk3, hk4 = st.columns(4)
                    with hk1:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">공칭전단강도 (Vn)</div>'
                            f'<div class="dw-kpi-val">{hj_res["Vn_eff_kN"]:.1f} <span style="font-size:1rem; font-weight:700; color:var(--color-text-muted);">kN</span></div>'
                            f'</div><div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>Vc {hj_res["Vc_kN"]:.1f} + Vs {hj_res["Vs_kN"]:.1f} kN</span></div></div>',
                            unsafe_allow_html=True,
                        )
                    with hk2:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">1m당 작용 수평전단력 (Vnh,1m)</div>'
                            f'<div class="dw-kpi-val">{hj_res["Vnh_1m_kN"]:.1f} <span style="font-size:1rem; font-weight:700; color:var(--color-text-muted);">kN/m</span></div>'
                            f'</div><div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>전단흐름 저감계수 αq = {hj_res["alpha_q"]:.3f}</span></div></div>',
                            unsafe_allow_html=True,
                        )
                    with hk3:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">기존 스터럽 보유 vs 총 필요량</div>'
                            f'<div class="dw-kpi-val">{hj_res["Asv_1m_eq"]:.0f} <span style="font-size:1.05rem; font-weight:700; color:var(--color-text-tertiary);">/ {hj_res["Avf_total"]:.0f} mm²/m</span></div>'
                            f'</div><div class="dw-kpi-foot" style="color:{hj_status_col};"><span>영구압축 감소 Avf,P = {hj_res["Avf_P"]:.0f} mm²/m</span></div></div>',
                            unsafe_allow_html=True,
                        )
                    with hk4:
                        st.markdown(
                            f'<div class="dw-kpi-card"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">수평전단 · 정착 최종 판정</div>'
                            f'<div class="dw-kpi-val" style="color:{hj_status_col};">{escape(hj_judge_label)}</div>'
                            f'</div><div class="dw-kpi-foot" style="color:{hj_status_col};"><span>{escape(hj_judge_sub)}</span></div></div>',
                            unsafe_allow_html=True,
                        )

                    if is_hj_precision_selected:
                        st.markdown(
                            f'<div style="background:var(--color-brand-primary-soft); border:1px solid rgba(10, 79, 77, 0.22); border-left:4px solid var(--color-brand-primary); '
                            f'border-radius:var(--radius-xl); padding:0.95rem 1.25rem; margin:0.65rem 0;">'
                            f'<div style="font-size:0.8rem; font-weight:800; color:var(--color-brand-primary); margin-bottom:4px;">💡 일반 검토 대비 정밀 검토(Q/I) 철근량 절감 효과</div>'
                            f'<div style="font-size:0.9rem; font-weight:700; color:var(--color-text-primary);">'
                            f'• 1m당 총 필요 전단마찰철근량: <b>{hj_res["Avf_total_std"]:.0f}</b> → <b>{hj_res["Avf_total_prec"]:.0f} mm²/m</b> '
                            f'(절감량 <b>ΔAvf = {hj_res["delta_Avf_total"]:.0f} mm²/m</b>, 절감률 <b>{hj_res["saving_pct_total"]:.1f}%</b>)<br/>'
                            f'• 1m당 추가 보강근 소요량: <b>{hj_res["Avf_req_std"]:.0f}</b> → <b>{hj_res["Avf_req_prec"]:.0f} mm²/m</b> '
                            f'(절감량 <b>ΔAvf,req = {hj_res["delta_Avf_req"]:.0f} mm²/m</b>, 절감률 <b>{hj_res["saving_pct_req"]:.1f}%</b>)'
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )

                    if hj_res["hj_ok"]:
                        st.markdown(
                            f'<div class="dw-conclusion-ok">'
                            f"<div>"
                            f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-brand-primary); letter-spacing:0.02em;">검토결과</div>'
                            f'<div style="font-size:0.95rem; font-weight:800; color:var(--color-text-primary); margin-top:4px;">'
                            f'기존 스터럽({hj_st_legs}-D{hj_st_dia}@{hj_st_spacing:.0f}, Asv,1m={hj_res["Asv_1m"]:.0f} mm²/m)만으로 '
                            f'1m당 필요 수평전단마찰 철근량(Avf,total={hj_res["Avf_total"]:.0f} mm²/m) 및 상·하부 정착 조건을 만족하여 추가 보강근이 불필요합니다.'
                            f"</div></div>"
                            f'<div class="dw-decision-pill-ok">보강 불필요 (OK)</div>'
                            f"</div>",
                            unsafe_allow_html=True,
                        )
                    else:
                        if not hj_res["hj_max_ok"]:
                            hj_ng_msg = (
                                f'1m당 작용 수평전단력(Vnh,1m={hj_res["Vnh_1m_kN"]:.1f} kN/m)이 KDS 14 20 22 콘크리트 압괴 상한강도'
                                f'(Vnh,max={hj_res["Vnh_max_1m_kN"]:.1f} kN/m)를 초과합니다. 단면 확대, 콘크리트 강도 상향 또는 전단력 저감 검토가 필요합니다.'
                            )
                            hj_ng_pill = "압괴상한 초과 (NG)"
                        elif hj_res.get("joint_in_cover_warn"):
                            hj_ng_msg = (
                                f'수평 이어치기면(h_joint={hj_res["h_joint"]:.0f} mm)이 피복두께({cover:.0f} mm) 영역 내부에 있어 '
                                f'폐쇄형 스터럽 및 다우얼바의 정착이 불가능합니다. 이어치기 높이를 복부 안쪽으로 조정하세요.'
                            )
                            hj_ng_pill = "피복 내 타설불가 (NG)"
                        elif hj_res["Avf_req"] > 1e-6:
                            hj_ng_msg = (
                                f'기존 스터럽 환산보유량({hj_res["Asv_1m_eq"]:.0f} mm²/m) 대비 1m당 <b>{hj_res["Avf_req"]:.0f} mm²/m</b>가 부족합니다. '
                                f"아래 가이드에 따라 스터럽 간격을 축소하거나 추가 다우얼바를 수평 이어치기면에 수직 정착하세요."
                            )
                            hj_ng_pill = f'+{hj_res["Avf_req"]:.0f} mm²/m 보강 필요'
                        else:
                            hj_ng_msg = (
                                f'전단마찰 철근량은 충족하나, 선택 규격(D{cur_anch_dia_pre}) 기준 상·하부 타설 구간 가용 정착 깊이가 부족합니다. '
                                f"아래 STEP 4에서 소구경(D10~D13) 전환, 초과배근 저감 또는 이어치기 높이 조정을 검토하세요."
                            )
                            hj_ng_pill = "정착길이 부족 (NG)"
                        st.markdown(
                            f'<div class="dw-conclusion-ng">'
                            f"<div>"
                            f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text); letter-spacing:0.02em;">검토결과</div>'
                            f'<div style="font-size:0.95rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">{hj_ng_msg}</div></div>'
                            f'<div class="dw-decision-pill-ng">{hj_ng_pill}</div>'
                            f"</div>",
                            unsafe_allow_html=True,
                        )

                        if hj_res["Avf_req"] > 1e-6 or not hj_res["hj_max_ok"]:
                            st.markdown(
                                '<div class="dw-section-card" style="margin-top:0.85rem; margin-bottom:0.65rem;">'
                                '<div class="dw-section-header">'
                                '<div class="dw-section-title"><span class="dw-accent-bar"></span>수평 이어치기 현장 조치 가이드</div>'
                                "</div></div>",
                                unsafe_allow_html=True,
                            )
                            st_warn = (
                                '<br/><span style="color:var(--color-warning-text); font-size:0.82rem; font-weight:600;">'
                                "※ 50mm 미만 과밀 배근 우려 → 스터럽 가닥수 증대 또는 추가 다우얼바 보강 권장</span>"
                                if hj_res["s_req_practical"] < 50
                                else ""
                            )
                            dowel_trs = (
                                ""
                                if hj_res["dowel_options"]
                                else '<tr><td colspan="6" style="padding:10px; text-align:center; color:var(--color-danger-text); font-weight:700;">철근 추가 소요 없음 — 콘크리트 압괴 상한 초과(단면 확대 또는 강도 상향 필요)</td></tr>'
                            )
                            for opt in hj_res["dowel_options"]:
                                is_sel_row = opt["보강근 규격"] == f"D{cur_anch_dia_pre}"
                                row_bg = "background:var(--color-brand-primary-soft);" if is_sel_row else ""
                                spec_col = "color:var(--color-brand-primary); font-weight:800;" if is_sel_row else "color:var(--color-text-primary); font-weight:700;"
                                dowel_trs += (
                                    f'<tr style="{row_bg} border-bottom:1px solid var(--color-border-subtle);">'
                                    f'<td style="padding:7px 10px; {spec_col}">{escape(opt["보강근 규격"])}</td>'
                                    f'<td style="padding:7px 10px; text-align:right; color:var(--color-text-secondary);">{opt["단면적 (mm²/본)"]:.2f}</td>'
                                    f'<td style="padding:7px 10px; text-align:center; font-weight:700; color:var(--color-text-primary);">{escape(opt["1m당 최소 본수 (EA/m)"])}</td>'
                                    f'<td style="padding:7px 10px; text-align:center; color:var(--color-text-body);">{escape(opt["1열(1가닥) 배근 간격"])}</td>'
                                    f'<td style="padding:7px 10px; text-align:center; color:var(--color-text-body);">{escape(opt["2열(양측 2가닥) 배근 간격"])}</td>'
                                    f'<td style="padding:7px 10px; text-align:right; font-weight:700; color:var(--color-text-primary);">{opt["확보 보강 단면적 (mm²/m)"]:.1f}</td>'
                                    f"</tr>"
                                )
                            st.markdown(
                                f'<div style="display:grid; grid-template-columns:1fr 1.85fr; gap:1rem; align-items:stretch; margin-bottom:0.5rem;">'
                                f'<div class="status-card" style="height:100%; display:flex; flex-direction:column; margin-bottom:0;">'
                                f'<h4><span><span class="dw-accent-bar" style="height:15px; margin-right:8px; vertical-align:middle;"></span>스터럽 간격 축소안</span>'
                                f'<span class="badge-warn">s ≤ {hj_res["s_req_practical"]} mm</span></h4>'
                                f'<ul style="flex:1;">'
                                f'<li><b>현재 스터럽:</b> {hj_st_legs}-D{hj_st_dia} @ {hj_st_spacing:.0f} mm (보유 {hj_res["Asv_1m"]:.0f} mm²/m)</li>'
                                f'<li><b>이론 필요 간격 (s_req):</b> <b>{hj_res["s_req"]:.1f} mm</b></li>'
                                f'<li><b>시공 권장 간격:</b> <b>{hj_st_legs}-D{hj_st_dia} @ {hj_res["s_req_practical"]} mm 이하</b>{st_warn}</li>'
                                f'<li><b>추가 소요 철근량 (Avf,req):</b> <b>{hj_res["Avf_req"]:.0f} mm²/m</b></li>'
                                f"</ul></div>"
                                f'<div class="status-card" style="height:100%; display:flex; flex-direction:column; margin-bottom:0;">'
                                f'<h4><span><span class="dw-accent-bar" style="height:15px; margin-right:8px; vertical-align:middle;"></span>추가 다우얼바 1m당 배근 본수 및 간격표</span></h4>'
                                f'<div style="overflow-x:auto; flex:1;">'
                                f'<table style="width:100%; border-collapse:collapse; font-size:0.84rem; margin-top:4px;">'
                                f"<thead>"
                                f'<tr style="background:var(--color-bg-subtle); border-top:1px solid var(--color-border-default); border-bottom:1.5px solid var(--color-border-default); color:var(--color-text-secondary); font-size:0.78rem;">'
                                f'<th style="padding:7px 10px; text-align:left; font-weight:700;">규격</th>'
                                f'<th style="padding:7px 10px; text-align:right; font-weight:700;">단면적<br/>(mm²/본)</th>'
                                f'<th style="padding:7px 10px; text-align:center; font-weight:700;">최소 본수<br/>(EA/m)</th>'
                                f'<th style="padding:7px 10px; text-align:center; font-weight:700;">1열(1가닥)<br/>배근 간격</th>'
                                f'<th style="padding:7px 10px; text-align:center; font-weight:700;">2열(양측 2가닥)<br/>배근 간격</th>'
                                f'<th style="padding:7px 10px; text-align:right; font-weight:700;">확보 단면적<br/>(mm²/m)</th>'
                                f"</tr>"
                                f"</thead>"
                                f"<tbody>{dowel_trs}</tbody>"
                                f"</table></div>"
                                f"</div></div>",
                                unsafe_allow_html=True,
                            )

                    # STEP 4: 정착길이 및 상·하부 정착 제한 검토
                    st.markdown(
                        '<div class="dw-section-card" style="margin-top:0.9rem; margin-bottom:0.65rem;">'
                        '<div class="dw-section-header">'
                        '<div class="dw-section-title"><span class="dw-accent-bar"></span><span class="dw-step-badge">STEP 4</span>전단마찰보강근 정착길이 및 상·하부 정착 제한 검토</div>'
                        "</div></div>",
                        unsafe_allow_html=True,
                    )

                    hj_need_dowel = hj_res["Avf_req"] > 1e-6
                    if hj_need_dowel:
                        ac_sel1, ac_sel2, ac_sel3, ac_sel4 = st.columns([1.15, 1.15, 1.15, 1.15])
                    else:
                        ac_sel1, ac_sel3, ac_sel4 = st.columns([1.2, 1.4, 1.4])
                        ac_sel2 = None

                    with ac_sel1:
                        hj_anch_dia = st.selectbox(
                            "전단마찰보강근 규격",
                            [10, 13, 16, 19, 22, 25],
                            format_func=lambda x: f"D{x} (db={REBAR_DB[x]:.2f} mm)",
                            key="hj_anch_bar_dia",
                            on_change=_save_bj_backup,
                        )

                    ab_anch = REBAR_AREA[hj_anch_dia]
                    min_ea_req = max(int(math.ceil(hj_res["Avf_req"] / ab_anch)), 1) if hj_need_dowel else 1

                    if hj_need_dowel and ac_sel2 is not None:
                        anch_sync_sig = (int(hj_anch_dia), round(float(hj_res["Avf_req"]), 1))
                        if (
                            "hj_anch_n_prov" not in st.session_state
                            or st.session_state.get("hj_anch_last_sig") != anch_sync_sig
                        ):
                            st.session_state["hj_anch_n_prov"] = min_ea_req
                            st.session_state["hj_anch_last_sig"] = anch_sync_sig
                        elif int(st.session_state["hj_anch_n_prov"]) < min_ea_req:
                            st.session_state["hj_anch_n_prov"] = min_ea_req

                        with ac_sel2:
                            hj_anch_n_prov_input = st.number_input(
                                f"시공 배근 본수 (EA/m · 최소 {min_ea_req})",
                                min_value=min_ea_req,
                                max_value=200,
                                step=1,
                                key="hj_anch_n_prov",
                            )
                    else:
                        hj_anch_n_prov_input = min_ea_req

                    with ac_sel3:
                        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                        hj_anch_use_07 = st.checkbox(
                            "90° 갈고리 피복 보정계수 0.7 적용 (D35 이하)",
                            key="hj_anch_use_07",
                            on_change=_save_bj_backup,
                        )
                    with ac_sel4:
                        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                        hj_anch_use_excess = st.checkbox(
                            "초과철근 저감계수 (Avf,req / Avf,prov) 적용",
                            key="hj_anch_use_excess",
                            on_change=_save_bj_backup,
                        )

                    if hj_need_dowel:
                        anch_Avf_req = hj_res["Avf_req"]
                        anch_n_prov = max(int(hj_anch_n_prov_input), min_ea_req)
                        anch_Avf_prov = anch_n_prov * ab_anch
                        anch_s_prov = round(1000.0 / anch_n_prov, 1)
                        anch_s_2leg = round(2000.0 / anch_n_prov, 1)
                    else:
                        anch_Avf_req = max(0.0, hj_res["Avf_total"] - hj_res["Avf_P"])
                        anch_Avf_prov = max(hj_res["Asv_1m_eq"], 1.0)
                        anch_s_prov = float(hj_st_spacing)
                        anch_n_prov = max(int(round(hj_st_legs * (1000.0 / max(hj_st_spacing, 1.0)))), 1)
                        anch_s_2leg = anch_s_prov

                    anch_res = evaluate_horizontal_joint_anchorage(
                        bar_dia=hj_anch_dia,
                        fck=fck,
                        fy=fy,
                        H=hj_H,
                        h_joint=hj_res["h_joint"],
                        cover=cover,
                        use_cover_07=hj_anch_use_07,
                        use_excess_reduction=hj_anch_use_excess,
                        Avf_req=anch_Avf_req,
                        Avf_prov=anch_Avf_prov,
                        s_prov=anch_s_prov,
                        n_prov=anch_n_prov,
                    )
                    hj_res["anch_ok"] = (not hj_res.get("joint_in_cover_warn", False)) and anch_res["anch_ok"]
                    hj_res["hj_ok"] = hj_res["hj_sf_only_ok"] and hj_res["anch_ok"]

                    if hj_need_dowel:
                        extra_ea_cnt = anch_n_prov - min_ea_req
                        prov_ratio_pct = (anch_Avf_prov / max(anch_Avf_req, 1e-6)) * 100.0
                        if extra_ea_cnt > 0 and anch_res["excess_applied"]:
                            extra_eff_txt = (
                                f" · ✅ **초과배근 +{extra_ea_cnt}EA/m 반영** "
                                f"(ψ_excess = **{anch_res['excess_factor']:.3f}**, 일자 ld `{anch_res['ld_base']:.0f} → {anch_res['ld']:.0f} mm`)"
                            )
                        else:
                            extra_eff_txt = f" · ψ_excess = {anch_res['excess_factor']:.3f}"
                        st.caption(
                            f"📐 **시공 배근량 (D{hj_anch_dia}):** 소요 **{anch_Avf_req:.0f}** vs 시공 **{anch_Avf_prov:.0f} mm²/m** "
                            f"({anch_n_prov}EA/m, 소요 대비 {prov_ratio_pct:.0f}% · 1열 @{anch_s_prov:.0f}mm / 2열 @{anch_s_2leg:.0f}mm){extra_eff_txt}"
                        )

                    ak1, ak2, ak3 = st.columns(3)
                    with ak1:
                        ld_min_note = " (최소 300mm 하한)" if anch_res["ld_min_applied"] else f" (계수 {anch_res['ld_coeff']:.2f}, ψg={anch_res['psi_g']:.2f})"
                        st.markdown(
                            f'<div class="dw-kpi-card" style="min-height:132px; height:132px;"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">일자(직선) 인장정착길이 (ld)</div>'
                            f'<div class="dw-kpi-val">{anch_res["ld"]:.0f} <span style="font-size:0.95rem; font-weight:700; color:var(--color-text-muted);">mm</span></div>'
                            f'</div><div class="dw-kpi-foot" style="color:var(--color-brand-primary);">'
                            f'<span>필요높이 ld+c = <b>{anch_res["req_h_straight"]:.0f} mm</b>{ld_min_note}</span>'
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )
                    with ak2:
                        cov_07_lbl = f"0.7 적용, 피복 max(c,50)={anch_res['ldh_cover_eff']:.0f}mm" if anch_res["use_cover_07"] else f"0.7 미적용, 피복 c={anch_res['ldh_cover_eff']:.0f}mm"
                        st.markdown(
                            f'<div class="dw-kpi-card" style="min-height:132px; height:132px;"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">90° 표준갈고리 정착길이 (ldh)</div>'
                            f'<div class="dw-kpi-val">{anch_res["ldh"]:.0f} <span style="font-size:0.95rem; font-weight:700; color:var(--color-text-muted);">mm</span></div>'
                            f'</div><div class="dw-kpi-foot" style="color:var(--color-admin-primary);">'
                            f'<span>필요높이 ldh+{anch_res["ldh_cover_eff"]:.0f} = <b>{anch_res["req_h_hook"]:.0f} mm</b> ({cov_07_lbl})</span>'
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )
                    with ak3:
                        st.markdown(
                            f'<div class="dw-kpi-card" style="min-height:132px; height:132px;"><div class="dw-kpi-top">'
                            f'<div class="dw-kpi-label">90° 표준갈고리 상세 & 감소계수</div>'
                            f'<div class="dw-kpi-val" style="font-size:0.95rem; line-height:1.38;">'
                            f'90° 끝단 연장: ≥ {anch_res["hook_90_ext"]:.0f} mm <span style="font-size:0.78rem; color:var(--color-text-muted);">(12db)</span><br/>'
                            f'초과저감 ψ_excess = {anch_res["excess_factor"]:.3f} <span style="font-size:0.78rem; color:var(--color-text-muted);">(ψg={anch_res["psi_g"]:.2f})</span>'
                            f'</div></div><div class="dw-kpi-foot" style="color:var(--color-text-secondary);">'
                            f'<span>하한: 일자 ≥300mm / 90° ≥max(8db,150)={anch_res["ldh_min"]:.0f}mm</span>'
                            f"</div></div>",
                            unsafe_allow_html=True,
                        )

                    anch_zone_cards = []
                    for z_data, z_title in [
                        (anch_res["top"], f"상부 타설 구간 (h_상 = {anch_res['h_top']:.0f} mm)"),
                        (anch_res["bot"], f"하부 타설 구간 (h_하 = {anch_res['h_bot']:.0f} mm)"),
                    ]:
                        st_m = z_data["straight"]
                        hk_m = z_data["hook90"]
                        st_margin_txt = f"OK (여유 +{st_m['margin']:.1f} mm)" if st_m["ok"] else f"NG (부족 {st_m['margin']:.1f} mm)"
                        hk_margin_txt = f"OK (여유 +{hk_m['margin']:.1f} mm)" if hk_m["ok"] else f"NG (부족 {hk_m['margin']:.1f} mm)"
                        st_excess_li = f"<br/><span style='color:var(--color-text-secondary); font-size:0.83rem;'>↳ 초과배근 검토: {escape(st_m['excess_msg'])}</span>" if not st_m["ok"] else ""
                        hk_excess_li = f"<br/><span style='color:var(--color-text-secondary); font-size:0.83rem;'>↳ 초과배근 검토: {escape(hk_m['excess_msg'])}</span>" if not hk_m["ok"] else ""
                        hk_cov_formula = f"h - max(c,50) = {z_data['h_zone']:.0f} - {hk_m['c_eff']:.0f}" if anch_res["use_cover_07"] else f"h - c = {z_data['h_zone']:.0f} - {hk_m['c_eff']:.0f}"
                        if z_data["badge_cls"] == "badge-ok":
                            concl_bg, concl_bd, concl_fg = "var(--color-brand-primary-soft)", "var(--color-brand-primary)", "var(--color-brand-primary)"
                        elif z_data["badge_cls"] == "badge-warn":
                            concl_bg, concl_bd, concl_fg = "var(--color-admin-primary-soft)", "var(--color-admin-primary)", "var(--color-text-primary)"
                        else:
                            concl_bg, concl_bd, concl_fg = "var(--color-danger-soft)", "var(--color-danger)", "var(--color-danger-text)"
                        anch_zone_cards.append(
                            f'<div class="status-card" style="height:100%; display:flex; flex-direction:column; margin-bottom:0;">'
                            f'<h4><span><span class="dw-accent-bar" style="height:15px; margin-right:8px; vertical-align:middle;"></span>{escape(z_title)}</span>'
                            f'<span class="{z_data["badge_cls"]}">{escape(z_data["status_label"])}</span></h4>'
                            f'<ul style="flex:1; margin-bottom:0.65rem;">'
                            f'<li><b>일자(직선) 배근 (ld={anch_res["ld"]:.0f} mm):</b> '
                            f'가용 h-c = <b>{st_m["h_avail"]:.1f} mm</b> / 필요높이 <b>{st_m["req_h"]:.0f} mm</b> → <b>{st_margin_txt}</b>{st_excess_li}</li>'
                            f'<li><b>90° 표준갈고리 (ldh={anch_res["ldh"]:.0f} mm):</b> '
                            f'가용 {hk_cov_formula} = <b>{hk_m["h_avail"]:.1f} mm</b> / 필요높이 <b>{hk_m["req_h"]:.0f} mm</b> → <b>{hk_margin_txt}</b>{hk_excess_li}</li>'
                            f"</ul>"
                            f'<div style="background:{concl_bg}; border-left:4px solid {concl_bd}; border-radius:8px; '
                            f'padding:0.65rem 0.85rem; margin-top:auto; color:{concl_fg}; font-size:0.86rem; line-height:1.5; font-weight:700;">'
                            f'종합 판정 및 조치: {escape(z_data["guidance"])}'
                            f"</div></div>"
                        )
                    st.markdown(
                        f'<div style="display:grid; grid-template-columns:1fr 1fr; gap:1rem; align-items:stretch; margin-bottom:0.75rem;">'
                        f'{"".join(anch_zone_cards)}</div>',
                        unsafe_allow_html=True,
                    )

                    anch_cmp_rows = []
                    for cmp_d in [10, 13, 16, 19, 22, 25]:
                        ab_c = REBAR_AREA[cmp_d]
                        if hj_res["Avf_req"] > 1e-6:
                            n_c = max(int(math.ceil(hj_res["Avf_req"] / ab_c)), 1)
                            avf_p_c = n_c * ab_c
                            s_c = round(1000.0 / n_c, 1)
                        else:
                            n_c = anch_n_prov
                            avf_p_c = anch_Avf_prov
                            s_c = anch_s_prov
                        r_c = evaluate_horizontal_joint_anchorage(
                            cmp_d, fck, fy, hj_H, hj_res["h_joint"], cover,
                            use_cover_07=hj_anch_use_07,
                            use_excess_reduction=hj_anch_use_excess,
                            Avf_req=anch_Avf_req, Avf_prov=avf_p_c, s_prov=s_c, n_prov=n_c,
                        )
                        anch_cmp_rows.append({
                            "규격": f"D{cmp_d}",
                            "일자 계수": f"{r_c['ld_coeff']:.2f}",
                            "일자 ld / 필요높이": f"{r_c['ld']:.0f} / {r_c['req_h_straight']:.0f} mm",
                            "90° ldh / 필요높이": f"{r_c['ldh']:.0f} / {r_c['req_h_hook']:.0f} mm",
                            "상부 일자 / 90°": f"{r_c['top']['straight']['status_label']} / {r_c['top']['hook90']['status_label']}",
                            "하부 일자 / 90°": f"{r_c['bot']['straight']['status_label']} / {r_c['bot']['hook90']['status_label']}",
                            "스터럽(≤D16) 정착": "가능 (90°/135°, 6db)" if r_c["stirrup_eligible"] else "불가 (ld/ldh 확보)",
                        })
                    with st.expander("📋 규격별(D10~D25) 정착길이 및 상·하부 정착 가능 여부 비교표 보기", expanded=False):
                        st.dataframe(pd.DataFrame(anch_cmp_rows), width="stretch", hide_index=True)
                else:
                    with hj_col_vis:
                        st.markdown(
                            '<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                            '<div class="dw-section-header">'
                            '<div class="dw-section-title"><span class="dw-accent-bar"></span>수평 이어치기 단면도 & 전단흐름(Q/I) 분포</div>'
                            '<span class="dw-pill-blue">관리자 인증 대기</span>'
                            "</div></div>",
                            unsafe_allow_html=True,
                        )
                        st.info("🔒 좌측 STEP 2에서 관리자 코드를 인증하면 정밀 검토 단면도 및 결과가 표시됩니다.")

            # 수평 일괄 구조검토표
            with tab_schedule:
                if not hj_can_render:
                    st.info("🔒 관리자 전용 정밀 검토 모드가 잠겨 있습니다. '부재별 검토' 탭에서 관리자 코드를 입력하거나 '일반 검토 모드'로 전환해 주세요.")
                else:
                    st.markdown(
                        '<div class="dw-section-card" style="margin-top:1.1rem; margin-bottom:0.65rem;">'
                        '<div class="dw-section-header">'
                        '<div class="dw-section-title"><span class="dw-accent-bar"></span>전체 보 일람표 수평 이어치기 일괄 검토</div>'
                        '<span class="dw-pill-blue">전 부재 일괄 스크리닝</span>'
                        "</div></div>",
                        unsafe_allow_html=True,
                    )
                    if not st.session_state.extracted_beams:
                        st.info("좌측 입력 패널에서 DXF 도면 파일을 업로드하면 전체 보 부재에 대한 수평 이어치기 일괄 검토가 자동으로 수행됩니다.")
                    else:
                        all_hb_keys = list(st.session_state.extracted_beams.keys())
                        hb_floors = list(dict.fromkeys(split_floor_and_beam(bk)[0] for bk in all_hb_keys))

                        if is_hj_precision_selected:
                            hb1, hb2, hb2b, hb3, hb4 = st.columns([1.0, 1.5, 1.5, 1.1, 1.0])
                            with hb1:
                                hj_batch_floor = st.selectbox("층(Floor) 필터", ["전체 층 보기"] + hb_floors, key="hj_batch_floor")
                            with hb2:
                                hj_batch_depth_mode = st.selectbox(
                                    "일괄 타설 위치 기준 (정밀)",
                                    [
                                        "상부 슬래브 하단 기준 (y_top = 180 mm)",
                                        "상부 슬래브 하단 기준 (y_top = 200 mm)",
                                        "상부 슬래브 하단 기준 (y_top = 150 mm)",
                                        "보 중앙 타설 기준 (h_joint = 0.5H)",
                                    ],
                                    key="hj_batch_depth_mode",
                                )
                            with hb2b:
                                hj_batch_mm_mode = st.selectbox(
                                    "압축/인장면 기준 (모멘트)",
                                    [
                                        "단면 자동 (단부 -M / 중앙 +M)",
                                        "양방향 포락 (+M/-M 보수적)",
                                        "전 단면 부모멘트 (-M 하부압축)",
                                        "전 단면 정모멘트 (+M 상부압축)",
                                    ],
                                    key="hj_batch_mm_mode",
                                )
                            with hb3:
                                hj_batch_filter = st.selectbox("검토 결과 필터", ["전체 보기", "🚨 보강 필요(NG)만 보기", "✅ 안전(OK)만 보기"], key="hj_batch_filter")
                            with hb4:
                                hj_batch_search = st.text_input("보 부호 검색", "", placeholder="예: G1, B2, -1RG", key="hj_batch_search")
                        else:
                            hb1, hb2, hb3 = st.columns(3)
                            with hb1:
                                hj_batch_floor = st.selectbox("층(Floor) 필터", ["전체 층 보기"] + hb_floors, key="hj_batch_floor_std")
                            with hb2:
                                hj_batch_filter = st.selectbox("검토 결과 필터", ["전체 보기", "🚨 보강 필요(NG)만 보기", "✅ 안전(OK)만 보기"], key="hj_batch_filter_std")
                            with hb3:
                                hj_batch_search = st.text_input("보 부호 검색", "", placeholder="예: G1, B2, -1RG", key="hj_batch_search_std")
                            hj_batch_depth_mode = "보 중앙 타설 기준 (h_joint = 0.5H)"
                            hj_batch_mm_mode = "단면 자동 (단부 -M / 중앙 +M)"

                        hj_batch_rows = []
                        cur_anch_d_batch = int(st.session_state.get("hj_anch_bar_dia", 13))
                        for b_name, secs in st.session_state.extracted_beams.items():
                            fl_lbl, pure_mk = split_floor_and_beam(b_name)
                            if hj_batch_floor != "전체 층 보기" and fl_lbl != hj_batch_floor:
                                continue
                            if hj_batch_search and hj_batch_search.upper() not in b_name.upper():
                                continue
                            for s_name, s_info in secs.items():
                                m_dia_b = BAR_LIST[min(int(s_info["main_bar_idx"]), len(BAR_LIST) - 1)]
                                t_zone_b = "하부 인장 (정모멘트 +M)" if ("CENTER" in s_name.upper() or "CEN" in s_name.upper()) else "상부 인장 (부모멘트 -M)"
                                H_b = float(s_info["depth"])
                                if is_hj_precision_selected:
                                    if "150" in hj_batch_depth_mode:
                                        h_j_b = max(0.0, H_b - 150.0)
                                    elif "180" in hj_batch_depth_mode:
                                        h_j_b = max(0.0, H_b - 180.0)
                                    elif "200" in hj_batch_depth_mode:
                                        h_j_b = max(0.0, H_b - 200.0)
                                    else:
                                        h_j_b = H_b * 0.5
                                    if "포락" in hj_batch_mm_mode:
                                        mm_b = "양방향 포락"
                                    elif "부모멘트" in hj_batch_mm_mode:
                                        mm_b = "부모멘트 -M"
                                    elif "정모멘트" in hj_batch_mm_mode:
                                        mm_b = "정모멘트 +M"
                                    else:
                                        mm_b = None
                                else:
                                    h_j_b = H_b * 0.5
                                    mm_b = None

                                r_hb = evaluate_horizontal_joint(
                                    bw=s_info["bw"],
                                    H=H_b,
                                    cover=cover,
                                    fck=fck,
                                    fy=fy,
                                    fyt=stirrup_fy,
                                    main_dia=m_dia_b,
                                    top_bars=s_info["top_count"],
                                    bot_bars=s_info["bot_count"],
                                    st_dia=s_info["st_dia"],
                                    st_legs=s_info["st_legs"],
                                    st_spacing=s_info["st_spacing"],
                                    tension_zone=t_zone_b,
                                    mu=mu,
                                    P_perm=hj_p_perm,
                                    precision_mode=is_hj_precision_selected,
                                    h_joint=h_j_b,
                                    moment_mode=mm_b,
                                    bot_dia=s_info.get("bot_dia"),
                                    is_isolated_rect=hj_is_isolated_rect,
                                    top_layers=s_info.get("top_layers"),
                                    bot_layers=s_info.get("bot_layers"),
                                    anch_bar_dia=cur_anch_d_batch,
                                )
                                if hj_batch_filter == "🚨 보강 필요(NG)만 보기" and r_hb["hj_ok"]:
                                    continue
                                if hj_batch_filter == "✅ 안전(OK)만 보기" and not r_hb["hj_ok"]:
                                    continue

                                d13_ea = math.ceil(r_hb["Avf_req"] / REBAR_AREA[13]) if r_hb["Avf_req"] > 1e-6 else 0
                                if not r_hb["hj_max_ok"]:
                                    hj_status_str = f"🚨 압괴상한 초과 (Vnh>{r_hb['Vnh_max_1m_kN']:.0f})"
                                elif r_hb.get("joint_in_cover_warn"):
                                    hj_status_str = "🚨 피복 내 타설불가"
                                elif r_hb["Avf_req"] > 1e-6:
                                    hj_status_str = f"🚨 보강 (+{r_hb['Avf_req']:.0f} mm²/m, D13 {d13_ea}EA/m)"
                                elif not r_hb.get("anch_ok", True):
                                    hj_status_str = "🚨 정착길이 부족 (NG)"
                                else:
                                    hj_status_str = "✅ 안전 (OK)"

                                row_dict = {
                                    "층 표기": fl_lbl,
                                    "보 부호": pure_mk,
                                    "단면 위치": s_name,
                                    "단면 (bw×H)": f"{s_info['bw']:.0f}×{H_b:.0f}",
                                    "기존 스터럽": f"{s_info['st_legs']}-D{s_info['st_dia']}@{s_info['st_spacing']:.0f}",
                                    "공칭전단 Vn (kN)": round(r_hb["Vn_kN"], 1),
                                    "저감계수 αq": round(r_hb["alpha_q"], 3),
                                    "수평전단 Vnh,1m (kN/m)": round(r_hb["Vnh_1m_kN"], 1),
                                    "총 필요 Avf (mm²/m)": round(r_hb["Avf_total"], 0),
                                    "스터럽 보유 Asv,1m (mm²/m)": round(r_hb["Asv_1m"], 0),
                                    "추가 소요 Avf,req (mm²/m)": round(r_hb["Avf_req"], 0),
                                    "스터럽 권장간격 s_req (mm)": "-" if r_hb["hj_ok"] else r_hb["s_req_practical"],
                                    "검토 판정": hj_status_str,
                                }
                                if is_hj_precision_selected:
                                    cf_lbl = "상부압축(+M)" if r_hb["comp_face"] == "TOP" else ("하부압축(-M)" if r_hb["comp_face"] == "BOTTOM" else "포락(±M)")
                                    row_dict["압축면 기준"] = cf_lbl
                                    row_dict["절감률 (%)"] = round(r_hb["saving_pct_total"], 1)
                                hj_batch_rows.append(row_dict)

                        hj_batch_df = pd.DataFrame(hj_batch_rows)
                        hb_tot = len(hj_batch_df)
                        hb_ok = sum(1 for r in hj_batch_rows if "안전" in r["검토 판정"])
                        hb_ng = hb_tot - hb_ok

                        hm1, hm2, hm3 = st.columns(3)
                        with hm1:
                            st.markdown(
                                f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">수평 이어치기 검토 총수</div>'
                                f'<div class="dw-kpi-val">{hb_tot} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                                f'<div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>적용 모드: {"정밀(Q/I)" if is_hj_precision_selected else "일반(표준)"}</span></div></div>',
                                unsafe_allow_html=True,
                            )
                        with hm2:
                            st.markdown(
                                f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">안전 (무보강 OK)</div>'
                                f'<div class="dw-kpi-val" style="color:var(--color-brand-primary);">{hb_ok} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                                f'<div class="dw-kpi-foot" style="color:var(--color-brand-primary);"><span>비율: {(hb_ok / max(hb_tot, 1)) * 100:.1f}%</span></div></div>',
                                unsafe_allow_html=True,
                            )
                        with hm3:
                            st.markdown(
                                f'<div class="dw-kpi-card"><div class="dw-kpi-top"><div class="dw-kpi-label">보강·조정 필요 (NG)</div>'
                                f'<div class="dw-kpi-val" style="color:{"var(--color-danger)" if hb_ng > 0 else "var(--color-text-primary)"};">{hb_ng} <span style="font-size:1rem; color:var(--color-text-muted);">개소</span></div></div>'
                                f'<div class="dw-kpi-foot" style="color:{"var(--color-danger)" if hb_ng > 0 else "var(--color-success-text)"};"><span>{"스터럽 간격 축소·다우얼바 또는 정착 조정" if hb_ng > 0 else "전 단면 안전"}</span></div></div>',
                                unsafe_allow_html=True,
                            )

                        st.dataframe(hj_batch_df, width="stretch", hide_index=True, height=440)
                        hj_csv_bytes = hj_batch_df.to_csv(index=False).encode("utf-8-sig")
                        st.download_button(
                            label="📥 전체 보 수평 이어치기 검토 일람표 (CSV/엑셀 호환) 다운로드",
                            data=hj_csv_bytes,
                            file_name=f"수평이어치기_일괄검토_{'정밀' if is_hj_precision_selected else '일반'}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                            mime="text/csv",
                            type="primary",
                            key="hj_batch_csv_dl_btn",
                        )

            # 수평 이어치기 구조검토의견서
            with tab_report:
                if not hj_can_render:
                    st.info("🔒 관리자 전용 정밀 검토 모드가 잠겨 있습니다. '부재별 검토' 탭에서 관리자 코드를 입력하거나 '일반 검토 모드'로 전환해 주세요.")
                else:
                    st.markdown(
                        '<div class="dw-section-card" style="margin-bottom:0.65rem;">'
                        '<div class="dw-section-header">'
                        '<div class="dw-section-title"><span class="dw-accent-bar"></span>수평 이어치기 구조검토의견서(갑지 · 별첨) 출력 및 관리자 모드</div>'
                        '<span class="dw-pill-blue">A4 공식 의견서 · KDS 14 20 22 / 52</span>'
                        "</div></div>",
                        unsafe_allow_html=True,
                    )

                    proj_h_bj = st.session_state.bj_project
                    with st.expander("📋 의견서 문서정보 입력 (사업명 · 작성자 · 검토자 · 연락처)", expanded=False):
                        hp1, hp2, hp3, hp4 = st.columns([1.6, 1.1, 1.1, 1.0], gap="small")
                        with hp1:
                            proj_h_bj["site_name"] = st.text_input("사업명 (현장명)", value=proj_h_bj.get("site_name", "(현장명 입력)"), key="hj_proj_site")
                        with hp2:
                            proj_h_bj["author"] = st.text_input("작성자", value=proj_h_bj.get("author", "㈜대우건설 건축기술팀"), key="hj_proj_author")
                        with hp3:
                            proj_h_bj["reviewer"] = st.text_input("검토자", value=proj_h_bj.get("reviewer", "㈜대우건설 건축기술팀"), key="hj_proj_reviewer")
                        with hp4:
                            proj_h_bj["contact"] = st.text_input("연락처", value=proj_h_bj.get("contact", "T : 02-2288-2788"), key="hj_proj_contact")

                    is_hj_admin = is_admin_unlocked()
                    hj_default_notes = default_horizontal_notes_text(
                        surface_cond, mu, anch_res["bar_dia"], anch_res["hook_90_ext"]
                    )
                    if "hj_report_notes" not in st.session_state:
                        st.session_state.hj_report_notes = hj_default_notes
                    if "hj_report_opinion" not in st.session_state:
                        st.session_state.hj_report_opinion = ""
                    if "hj_notes_ver" not in st.session_state:
                        st.session_state.hj_notes_ver = 0

                    hj_action_slot = st.container()

                    with st.container(border=True):
                        if st.session_state.extracted_beams:
                            hj_dxf_catalog = {}
                            for _bn, _secs in st.session_state.extracted_beams.items():
                                _fl, _ = split_floor_and_beam(_bn)
                                for _sn, _si in _secs.items():
                                    hj_dxf_catalog[f"{_bn} ({_sn})"] = (_bn, _sn, _si, _fl)
                            hj_all_labels = list(hj_dxf_catalog.keys())
                            hj_floor_opts = ["전체 층"] + list(dict.fromkeys(v[3] for v in hj_dxf_catalog.values()))
                            cur_hj_lbl = st.session_state.selected_beam_label
                            hj_dxf_sig_now = (st.session_state.dxf_filename, len(hj_all_labels))
                            if (
                                st.session_state.get("hj_rep_dxf_sig") != hj_dxf_sig_now
                                or "hj_rep_selected" not in st.session_state
                            ):
                                st.session_state.hj_rep_dxf_sig = hj_dxf_sig_now
                                st.session_state.hj_rep_selected = (
                                    [cur_hj_lbl] if cur_hj_lbl in hj_dxf_catalog else (hj_all_labels[:1])
                                )
                                st.session_state.hj_rep_ms_ver = st.session_state.get("hj_rep_ms_ver", 0) + 1
                            if "hj_rep_ms_ver" not in st.session_state:
                                st.session_state.hj_rep_ms_ver = 0

                            st.session_state.hj_rep_selected = [
                                x for x in st.session_state.hj_rep_selected if x in hj_dxf_catalog
                            ]

                            hr_c1, hr_b1, hr_b2, hr_b3, hr_b4 = st.columns([1.25, 1.0, 1.15, 1.15, 0.9], gap="small")
                            with hr_c1:
                                hj_rep_floor = st.selectbox(
                                    "층(Floor) 필터",
                                    hj_floor_opts,
                                    key="hj_rep_floor_filter",
                                    label_visibility="collapsed",
                                )
                            hj_floor_labels = [
                                lbl for lbl, meta in hj_dxf_catalog.items()
                                if hj_rep_floor == "전체 층" or meta[3] == hj_rep_floor
                            ]
                            with hr_b1:
                                if st.button("⭐ 현재 부재만", width="stretch", key="hj_rep_btn_cur"):
                                    st.session_state.hj_rep_selected = [cur_hj_lbl] if cur_hj_lbl in hj_dxf_catalog else []
                                    st.session_state.hj_rep_ms_ver += 1
                                    st.rerun()
                            with hr_b2:
                                if st.button("🚨 NG 전체 선택", width="stretch", key="hj_rep_btn_ng"):
                                    ng_h_picked = []
                                    for _lbl, (_bn, _sn, _si, _) in hj_dxf_catalog.items():
                                        if _lbl == cur_hj_lbl:
                                            if not hj_res["hj_ok"]:
                                                ng_h_picked.append(_lbl)
                                        else:
                                            _md = BAR_LIST[min(int(_si["main_bar_idx"]), len(BAR_LIST) - 1)]
                                            _tz = "하부 인장 (정모멘트 +M)" if (any(k in _sn.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in _sn)) else "상부 인장 (부모멘트 -M)"
                                            _H_i = float(_si["depth"])
                                            _hj_i = min(max(hj_h_joint, 0.0), _H_i) if is_hj_precision_selected else (_H_i * 0.5)
                                            _rh = evaluate_horizontal_joint(
                                                bw=_si["bw"], H=_H_i, cover=cover,
                                                fck=fck, fy=fy, fyt=stirrup_fy,
                                                main_dia=_md, top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                                st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                                tension_zone=_tz, mu=mu, P_perm=hj_p_perm,
                                                precision_mode=is_hj_precision_selected, h_joint=_hj_i,
                                                use_actual_vu=hj_use_actual_vu, actual_vu_kN=hj_actual_vu_val,
                                                moment_mode=hj_moment_mode, bot_dia=_si.get("bot_dia"),
                                                is_isolated_rect=hj_is_isolated_rect,
                                                top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                                anch_bar_dia=hj_anch_dia,
                                            )
                                            if not _rh["hj_ok"]:
                                                ng_h_picked.append(_lbl)
                                    st.session_state.hj_rep_selected = ng_h_picked
                                    st.session_state.hj_rep_ms_ver += 1
                                    if not ng_h_picked:
                                        st.toast("현재 조건에서 보강 필요(NG) 부재가 없습니다.", icon="✅")
                                    st.rerun()
                            with hr_b3:
                                if st.button("📋 표시 층 전체", width="stretch", key="hj_rep_btn_fl"):
                                    st.session_state.hj_rep_selected = list(dict.fromkeys(
                                        st.session_state.hj_rep_selected + hj_floor_labels
                                    ))
                                    st.session_state.hj_rep_ms_ver += 1
                                    st.rerun()
                            with hr_b4:
                                if st.button("🗑️ 초기화", width="stretch", key="hj_rep_btn_clr"):
                                    st.session_state.hj_rep_selected = []
                                    st.session_state.hj_rep_ms_ver += 1
                                    st.rerun()

                            hj_ms_opts = list(dict.fromkeys(st.session_state.hj_rep_selected + hj_floor_labels))
                            hj_picked_labels = st.multiselect(
                                f"🔍 의견서 수록 보 부재 검색·다중 선택 (총 {len(hj_all_labels)}개 단면 — 부호·층·END/CENTER 바로 검색)",
                                options=hj_ms_opts,
                                default=st.session_state.hj_rep_selected,
                                placeholder="예: FG1, G2, B11, END, CENTER 입력해 바로 검색·선택",
                                key=f"hj_rep_ms_{st.session_state.hj_rep_ms_ver}",
                            )
                            st.session_state.hj_rep_selected = hj_picked_labels
                        else:
                            if "hj_manual_basket" not in st.session_state:
                                st.session_state.hj_manual_basket = []
                            if "hj_manual_ver" not in st.session_state:
                                st.session_state.hj_manual_ver = 0
                            hm1_b, hm2_b, hm3_b = st.columns([2.2, 1.3, 0.9], gap="small")
                            with hm1_b:
                                hj_add_name = st.text_input(
                                    "의견서에 추가할 부재명 (직접 입력 모드)",
                                    value=f"보 부재 #{len(st.session_state.hj_manual_basket) + 1}",
                                    key=f"hj_man_name_{st.session_state.hj_manual_ver}",
                                )
                            with hm2_b:
                                st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                                if st.button("➕ 현재 부재 의견서에 담기", width="stretch", key="hj_man_add_btn"):
                                    _nm = hj_add_name.strip() or f"보 부재 #{len(st.session_state.hj_manual_basket) + 1}"
                                    st.session_state.hj_manual_basket.append({
                                        "label": _nm,
                                        "bw": hj_bw, "H": hj_H, "cover": cover,
                                        "fck": fck, "fy": fy, "fyt": stirrup_fy,
                                        "main_dia": hj_main_dia, "bot_dia": hj_bot_dia,
                                        "top_bars": hj_top_bars, "bot_bars": hj_bot_bars,
                                        "st_dia": hj_st_dia, "st_legs": hj_st_legs, "st_spacing": hj_st_spacing,
                                        "surface_cond": surface_cond, "mu": mu, "P_perm": hj_p_perm,
                                        "hj_res": dict(hj_res), "anch_res": dict(anch_res),
                                        "hj_svg_html": hj_svg_html,
                                    })
                                    st.session_state.hj_manual_ver += 1
                                    st.toast(f"'{_nm}' 부재를 의견서 목록에 담았습니다.", icon="📌")
                                    st.rerun()
                            with hm3_b:
                                st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                                if st.button("🗑️ 목록 비우기", width="stretch", key="hj_man_clr_btn"):
                                    st.session_state.hj_manual_basket = []
                                    st.session_state.hj_manual_ver += 1
                                    st.rerun()
                            if st.session_state.hj_manual_basket:
                                _hm_lbls = [f"{i + 1}. {it['label']}" for i, it in enumerate(st.session_state.hj_manual_basket)]
                                hj_picked_manual = st.multiselect(
                                    f"📌 의견서 수록 대상 ({len(_hm_lbls)}건 담김 — 제외할 항목은 X 클릭)",
                                    options=_hm_lbls,
                                    default=_hm_lbls,
                                    key=f"hj_man_ms_{st.session_state.hj_manual_ver}",
                                )
                            else:
                                hj_picked_manual = []
                                st.caption("💡 부재를 담지 않으면 현재 검토 중인 단일 부재 1건으로 의견서가 자동 생성됩니다.")

                        ha_c1, ha_c2 = st.columns([2.6, 1.4], gap="small")
                        with ha_c1:
                            hj_appx_mode = st.radio(
                                "별첨 상세 검토서 수록 범위",
                                ["선택 부재 전체 별첨", "NG 부재만 별첨", "별첨 생략 (갑지만)"],
                                index=0,
                                horizontal=True,
                                key="hj_rep_appx_mode",
                            )

                    if is_hj_admin:
                        with st.expander("✏️ 보고서 문구 직접 편집 (관리자 모드 — 유의사항 · 종합의견)", expanded=True):
                            hec1, hec2 = st.columns([1.45, 1.0], gap="medium")
                            with hec1:
                                st.session_state.hj_report_notes = st.text_area(
                                    "시공 및 수평이어치기 관리 필수 유의사항 (한 줄당 1개 항목 · ':' 앞은 굵게 자동 서식)",
                                    value=st.session_state.hj_report_notes,
                                    height=140,
                                    key=f"hj_notes_editor_{st.session_state.hj_notes_ver}",
                                )
                            with hec2:
                                st.session_state.hj_report_opinion = st.text_area(
                                    "수평전단 검토 의견 직접 수정 (비워두면 판정 결과에 따라 자동 생성)",
                                    value=st.session_state.hj_report_opinion,
                                    height=140,
                                    placeholder="비워두면 기본 자동 의견 문구가 적용됩니다.",
                                    key=f"hj_op_editor_{st.session_state.hj_notes_ver}",
                                )
                            her1, her2 = st.columns([1.4, 4.6])
                            with her1:
                                if st.button("↩️ 기본 문구로 되돌리기", width="stretch", key="hj_notes_reset_btn"):
                                    st.session_state.hj_report_notes = hj_default_notes
                                    st.session_state.hj_report_opinion = ""
                                    st.session_state.hj_notes_ver += 1
                                    st.rerun()
                            with her2:
                                st.caption("💡 수정한 문구는 아래 **실시간 미리보기**와 상단 **HTML 의견서 다운로드**에 즉시 반영됩니다.")

                    hj_cur_item = {
                        "label": st.session_state.selected_beam_label,
                        "bw": hj_bw, "H": hj_H, "cover": cover,
                        "fck": fck, "fy": fy, "fyt": stirrup_fy,
                        "main_dia": hj_main_dia, "bot_dia": hj_bot_dia,
                        "top_bars": hj_top_bars, "bot_bars": hj_bot_bars,
                        "st_dia": hj_st_dia, "st_legs": hj_st_legs, "st_spacing": hj_st_spacing,
                        "surface_cond": surface_cond, "mu": mu, "P_perm": hj_p_perm,
                        "hj_res": hj_res, "anch_res": anch_res,
                        "hj_svg_html": hj_svg_html,
                    }

                    hj_report_items = []
                    if st.session_state.extracted_beams:
                        target_hj_labels = hj_picked_labels if hj_picked_labels else [st.session_state.selected_beam_label]
                        for _lbl in target_hj_labels:
                            if _lbl == st.session_state.selected_beam_label:
                                _it = dict(hj_cur_item)
                                _it["include_appx"] = (
                                    True if hj_appx_mode == "선택 부재 전체 별첨"
                                    else ((not _it["hj_res"]["hj_ok"]) if hj_appx_mode == "NG 부재만 별첨" else False)
                                )
                                hj_report_items.append(_it)
                            elif _lbl in hj_dxf_catalog:
                                _bn, _sn, _si, _ = hj_dxf_catalog[_lbl]
                                _md = BAR_LIST[min(int(_si["main_bar_idx"]), len(BAR_LIST) - 1)]
                                _bd = int(_si.get("bot_dia", _md))
                                _tz = "하부 인장 (정모멘트 +M)" if (any(k in _sn.upper() for k in ("CENTER", "CEN", "MID")) or ("중앙" in _sn)) else "상부 인장 (부모멘트 -M)"
                                _H_i = float(_si["depth"])
                                _hj_i = min(max(hj_h_joint, 0.0), _H_i) if is_hj_precision_selected else (_H_i * 0.5)
                                _rh = evaluate_horizontal_joint(
                                    bw=_si["bw"], H=_H_i, cover=cover,
                                    fck=fck, fy=fy, fyt=stirrup_fy,
                                    main_dia=_md, top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                    st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                    tension_zone=_tz, mu=mu, P_perm=hj_p_perm,
                                    precision_mode=is_hj_precision_selected, h_joint=_hj_i,
                                    use_actual_vu=hj_use_actual_vu, actual_vu_kN=hj_actual_vu_val,
                                    moment_mode=hj_moment_mode, bot_dia=_bd,
                                    is_isolated_rect=hj_is_isolated_rect,
                                    top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                    anch_bar_dia=hj_anch_dia,
                                )
                                _ab_a = REBAR_AREA[hj_anch_dia]
                                if _rh["Avf_req"] > 1e-6:
                                    _n_a = max(int(math.ceil(_rh["Avf_req"] / _ab_a)), 1)
                                    _avf_req_a = _rh["Avf_req"]
                                    _avf_prov_a = _n_a * _ab_a
                                    _s_a = round(1000.0 / _n_a, 1)
                                else:
                                    _avf_req_a = max(0.0, _rh["Avf_total"] - _rh["Avf_P"])
                                    _avf_prov_a = max(_rh["Asv_1m_eq"], 1.0)
                                    _s_a = float(_si["st_spacing"])
                                    _n_a = max(int(round(_si["st_legs"] * (1000.0 / max(float(_si["st_spacing"]), 1.0)))), 1)
                                _an_i = evaluate_horizontal_joint_anchorage(
                                    bar_dia=hj_anch_dia, fck=fck, fy=fy,
                                    H=_H_i, h_joint=_rh["h_joint"], cover=cover,
                                    use_cover_07=hj_anch_use_07, use_excess_reduction=hj_anch_use_excess,
                                    Avf_req=_avf_req_a, Avf_prov=_avf_prov_a, s_prov=_s_a, n_prov=_n_a,
                                )
                                _rh["anch_ok"] = (not _rh.get("joint_in_cover_warn", False)) and _an_i["anch_ok"]
                                _rh["hj_ok"] = _rh["hj_sf_only_ok"] and _rh["anch_ok"]
                                _inc = (
                                    True if hj_appx_mode == "선택 부재 전체 별첨"
                                    else ((not _rh["hj_ok"]) if hj_appx_mode == "NG 부재만 별첨" else False)
                                )
                                _svg_h = ""
                                if _inc:
                                    _svg_h = render_horizontal_joint_svg(
                                        bw=_si["bw"], H=_H_i, cover=cover, main_dia=_md,
                                        top_bars=_si["top_count"], bot_bars=_si["bot_count"],
                                        st_dia=_si["st_dia"], st_legs=_si["st_legs"], st_spacing=_si["st_spacing"],
                                        tension_zone=_tz, hj_res=_rh,
                                        top_layers=_si.get("top_layers"), bot_layers=_si.get("bot_layers"),
                                        bot_dia=_bd,
                                    )
                                hj_report_items.append({
                                    "label": _lbl,
                                    "bw": _si["bw"], "H": _H_i, "cover": cover,
                                    "fck": fck, "fy": fy, "fyt": stirrup_fy,
                                    "main_dia": _md, "bot_dia": _bd,
                                    "top_bars": _si["top_count"], "bot_bars": _si["bot_count"],
                                    "st_dia": _si["st_dia"], "st_legs": _si["st_legs"], "st_spacing": _si["st_spacing"],
                                    "surface_cond": surface_cond, "mu": mu, "P_perm": hj_p_perm,
                                    "hj_res": _rh, "anch_res": _an_i,
                                    "include_appx": _inc, "hj_svg_html": _svg_h,
                                })
                    else:
                        if hj_picked_manual:
                            _h_pick_set = set(hj_picked_manual)
                            for _i_m, _it_m in enumerate(st.session_state.hj_manual_basket):
                                if f"{_i_m + 1}. {_it_m['label']}" in _h_pick_set:
                                    _cp = dict(_it_m)
                                    _cp["include_appx"] = (
                                        True if hj_appx_mode == "선택 부재 전체 별첨"
                                        else ((not _cp["hj_res"]["hj_ok"]) if hj_appx_mode == "NG 부재만 별첨" else False)
                                    )
                                    hj_report_items.append(_cp)
                        if not hj_report_items:
                            _cp = dict(hj_cur_item)
                            _cp["include_appx"] = (
                                True if hj_appx_mode == "선택 부재 전체 별첨"
                                else ((not _cp["hj_res"]["hj_ok"]) if hj_appx_mode == "NG 부재만 별첨" else False)
                            )
                            hj_report_items.append(_cp)

                    n_hj_appx = sum(1 for it in hj_report_items if it.get("include_appx"))
                    with ha_c2:
                        st.markdown(
                            f"<div style='text-align:right; padding-top:1.35rem; font-size:0.84rem; font-weight:700; color:var(--color-brand-primary);'>"
                            f"수록 부재 <b>{len(hj_report_items)}개소</b> · 별첨 <b>{n_hj_appx}페이지</b></div>",
                            unsafe_allow_html=True,
                        )

                    hj_proj_doc = {
                        **proj_h_bj,
                        "doc_title": "RC 보 수평이어치기 전단마찰 및 정착길이 구조안전성 검토",
                        "review_date": datetime.now().strftime("%Y-%m-%d"),
                    }
                    hj_common_meta = {
                        "fck": fck, "fy": fy, "fyt": stirrup_fy, "cover": cover,
                        "surface_cond": surface_cond, "mu": mu, "P_perm": hj_p_perm,
                        "precision_mode": is_hj_precision_selected,
                        "is_isolated_rect": hj_is_isolated_rect,
                        "anch_bar_dia": anch_res["bar_dia"],
                        "anch_hook_ext": anch_res["hook_90_ext"],
                    }
                    hj_html_report = build_horizontal_joint_opinion_report(
                        project=hj_proj_doc,
                        dxf_filename=st.session_state.dxf_filename,
                        common_meta=hj_common_meta,
                        items=hj_report_items,
                        custom_notes=st.session_state.hj_report_notes if is_hj_admin else None,
                        custom_opinion=st.session_state.hj_report_opinion if is_hj_admin else None,
                    )

                    safe_hj_tag = (
                        f"{len(hj_report_items)}개소"
                        if len(hj_report_items) > 1
                        else ("".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in str(hj_report_items[0]["label"])).strip("_") or "보부재")
                    )
                    today_hj_tag = datetime.now().strftime("%Y%m%d")

                    with hj_action_slot:
                        if not is_hj_admin:
                            hc_html, hc_code, hc_go = st.columns([1.45, 1.35, 0.85], gap="small")
                            with hc_html:
                                st.download_button(
                                    label=f"🖨️ 구조검토의견서 ({len(hj_report_items)}개소) HTML 다운로드",
                                    data=hj_html_report.encode("utf-8"),
                                    file_name=f"수평이어치기_구조검토의견서_{safe_hj_tag}_{today_hj_tag}.html",
                                    mime="text/html",
                                    type="primary",
                                    width="stretch",
                                    key="hj_html_dl_btn",
                                )
                            with hc_code:
                                hj_sec_in = st.text_input(
                                    "관리자 모드 보안 코드",
                                    type="password",
                                    label_visibility="collapsed",
                                    placeholder="🔒 관리자 모드 보안 코드 (보고서 편집 · 정밀모드)",
                                    max_chars=24,
                                    key="hj_report_admin_code_input",
                                )
                            with hc_go:
                                if st.button("🔓 관리자 모드 전환", width="stretch", key="hj_report_admin_unlock_btn"):
                                    if verify_admin_security_code(hj_sec_in):
                                        unlock_admin_mode()
                                        st.toast("🔓 관리자 모드 전환 완료 — 보고서 문구 직접 편집이 활성화되었습니다.", icon="✅")
                                        st.rerun()
                                    else:
                                        st.error("관리자 보안 코드가 일치하지 않습니다.")
                        else:
                            hc_html, hc_lock = st.columns([2.8, 0.85], gap="small")
                            with hc_html:
                                st.download_button(
                                    label=f"🖨️ 구조검토의견서 ({len(hj_report_items)}개소) HTML 다운로드",
                                    data=hj_html_report.encode("utf-8"),
                                    file_name=f"수평이어치기_구조검토의견서_{safe_hj_tag}_{today_hj_tag}.html",
                                    mime="text/html",
                                    type="primary",
                                    width="stretch",
                                    key="hj_html_dl_btn_adm",
                                )
                            with hc_lock:
                                if st.button("🔒 관리자 종료", width="stretch", key="hj_report_relock_btn"):
                                    lock_admin_mode()
                                    st.rerun()

                    st.markdown('<div style="height:0.4rem;"></div>', unsafe_allow_html=True)
                    hj_est_h = min(1150 + len(hj_report_items) * 52 + n_hj_appx * 1160, 14000)
                    hj_appx_lbl = f" + 별첨 {n_hj_appx}p" if n_hj_appx else ""
                    with st.expander(f"👁️ 구조검토의견서(갑지 {len(hj_report_items)}개소{hj_appx_lbl}) 실시간 미리보기", expanded=True):
                        render_html_preview(hj_html_report, height=hj_est_h)

        # [탭 4] 참고기준 · 자재규격
        with tab_kds:
            _render_bj_kds_reference_tab()

        # 상단 1줄 콤팩트 헤더 렌더링 (좌측 모듈명+KDS / 우측 검토 저장·불러오기)
        with header_slot:
            ModuleLayout.header(
                title="보 이어치기 구조검토",
                kds_caption="KDS 14 20 22 · KDS 14 20 52",
                right_actions=lambda: ModuleLayout.project_io_actions(
                    key_prefix="bj",
                    save_json_str=serialize_bj_project_json(st.session_state),
                    save_filename=build_bj_project_filename(st.session_state),
                    save_help="현재 이어치기 방향·재료·단면·배근·검토옵션·DXF 보 일람표·문서정보를 .json 파일로 저장합니다.",
                    parse_fn=parse_bj_project_json,
                    preview_fn=format_bj_project_preview,
                    pending_session_key="_bj_pending_project_payload",
                ),
                key="beam_joint",
            )

        # 미니 도우미용 현재 NG 진단 동기화
        bj_ng_list: List[str] = []
        if is_vertical and res is not None:
            if not res["sf_max_ok"]:
                bj_ng_list.append("수직이어치기 전단마찰 상한강도 초과")
            elif not res["sf_ok"]:
                bj_ng_list.append(f"수직이어치기 전단마찰 보강 필요 (+{res['add_ea']}EA)")
            if not res["spacing_ok"]:
                bj_ng_list.append("주근 최소 순간격 미달 (분산 배근)")
        elif (not is_vertical) and hj_can_render and hj_res is not None:
            if not hj_res["hj_max_ok"]:
                bj_ng_list.append("수평이어치기 콘크리트 압괴 상한 초과")
            elif hj_res.get("joint_in_cover_warn"):
                bj_ng_list.append("수평이어치기 피복 영역 내 정착 불가")
            elif hj_res["Avf_req"] > 1e-6:
                bj_ng_list.append("수평이어치기 다우얼/스터럽 보강 필요")
            elif not hj_res.get("anch_ok", True):
                bj_ng_list.append("수평이어치기 정착길이 부족")
        st.session_state["bj_ng_statuses"] = bj_ng_list

        _save_bj_backup()
