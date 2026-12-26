"""[모듈 3] 타워크레인 PHC 말뚝기초 자동 최적 설계 · KDS 구조검토 · MIDAS GEN NX 연동 (전문가 모드)."""

from __future__ import annotations

import hashlib
from html import escape
import json
from pathlib import Path
from typing import Literal

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

from core.auth import verify_admin_security_code
from core.theme import (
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
from modules.tower_crane_pile.engine.analyzer import evaluate_single_design
from modules.tower_crane_pile.engine.constants import DesignConstants, TipBearingPreset, load_design_constants
from modules.tower_crane_pile.engine.optimizer import (
    PATTERN_ORDER,
    build_soil_profile_with_tip_bearing,
    generate_pattern_coordinates_from_half_spans,
    resolve_lateral_model_pile_length,
    run_auto_optimization,
)
from modules.tower_crane_pile.engine.units import DistUnitCode, ForceUnitCode, UnitSystem
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    CandidatePile,
    DesignGeometry,
    MidasBoundaryConfig,
    OptimizationResult,
    PileCoordinate,
    SingleDesignEvaluation,
)
from modules.tower_crane_pile.reports.excel_exporter import generate_excel_report
from modules.tower_crane_pile.visuals.plotter import (
    plot_lateral_fem_profiles,
    plot_plan_layout,
    plot_polar_reactions,
)


DEFAULT_JSON_PATH = Path(__file__).resolve().parent / "data" / "auto_design_input_18t_50m.json"


def _is_specialist_unlocked() -> bool:
    """담당자(전문가) 보안코드 해제 여부 — 엑셀(.xlsx) 다운로드 및 MIDAS GEN NX 연동 공용."""
    return bool(
        st.session_state.get("precision_unlocked", False)
        or st.session_state.get("excel_export_unlocked", False)
    )


def _unlock_specialist_mode() -> None:
    st.session_state.precision_unlocked = True
    st.session_state.excel_export_unlocked = True


def _lock_specialist_mode() -> None:
    st.session_state.precision_unlocked = False
    st.session_state.excel_export_unlocked = False


def _render_disclaimer_banner(text: str) -> None:
    st.markdown(
        f'<div style="background:#fffbeb; border:1px solid #fde68a; border-left:4px solid #d97706; '
        f'border-radius:10px; padding:0.62rem 1.0rem; margin:0.35rem 0 0.75rem 0; '
        f'color:#78350f; font-size:0.82rem; font-weight:600; line-height:1.45;">'
        f'⚠️ <b>[엔지니어링 면책 고지]</b> {escape(text)}'
        f'</div>',
        unsafe_allow_html=True,
    )


def _load_default_raw_dict() -> dict:
    with DEFAULT_JSON_PATH.open("r", encoding="utf-8") as fp:
        return json.load(fp)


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
        "구분": "말뚝" if ck.category == "pile" else "기초판(RC)",
        "검토 항목": ck.name,
        "설계 작용값": dem,
        "허용/설계 강도": cap,
        "단위": unit,
        "D/C 비": ck.dc_ratio,
        "판정": "OK" if ck.is_ok else "NG",
        "지배 조합": ck.governing_combo,
        "비고": ck.note,
    }


def _render_kpi_card(label: str, val_html: str, foot_text: str, foot_color: str = "#475569") -> None:
    st.markdown(
        f'<div class="dw-kpi-card">'
        f'<div class="dw-kpi-top">'
        f'<div class="dw-kpi-label">{escape(label)}</div>'
        f'<div class="dw-kpi-val">{val_html}</div>'
        f'</div>'
        f'<div class="dw-kpi-foot" style="color:{foot_color};"><span>{escape(foot_text)}</span></div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def _render_excel_download_gate(
    design: SingleDesignEvaluation,
    design_input: AutoDesignInput,
    opt_result: OptimizationResult | None,
    unit_sys: UnitSystem,
    consts: DesignConstants,
    key_prefix: str,
) -> None:
    """담당자(전문가) 보안코드 인증 기반 엑셀(.xlsx) 리포트 다운로드 바."""
    geom = design.geometry
    if not _is_specialist_unlocked():
        st.markdown(
            '<div class="dw-lock-box">'
            '🔒 <b>원본 엑셀(.xlsx) 구조검토 리포트 다운로드 및 MIDAS GEN NX 연동</b>은 구조기술지원 담당자(전문가 모드) 전용 기능입니다. '
            '아래에 담당자 보안코드를 입력하면 즉시 활성화됩니다.'
            '</div>',
            unsafe_allow_html=True,
        )
        c_in, c_btn, _ = st.columns([1.6, 1.0, 2.2], gap="small")
        with c_in:
            sec_code = st.text_input(
                "담당자 보안코드",
                type="password",
                label_visibility="collapsed",
                placeholder="🔒 담당자 보안코드 입력 (엑셀 · MIDAS 전문가 모드)",
                max_chars=24,
                key=f"{key_prefix}_sec_code_in",
            )
        with c_btn:
            if st.button(
                "🔓 전문가 모드 전환",
                use_container_width=True,
                key=f"{key_prefix}_sec_unlock_btn",
            ):
                if verify_admin_security_code(sec_code):
                    _unlock_specialist_mode()
                    st.toast("🔓 전문가 모드 활성화 — 엑셀 리포트 다운로드 및 MIDAS GEN NX 연동이 열렸습니다.", icon="✅")
                    st.rerun()
                else:
                    st.error("담당자 보안코드가 일치하지 않습니다.")
    else:
        excel_bytes = generate_excel_report(
            design_input=design_input,
            selected_design=design,
            opt_result=opt_result,
            constants=consts,
            unit_sys=unit_sys,
        )
        c_dl, c_lock, c_info = st.columns([1.8, 0.85, 2.15], gap="small")
        with c_dl:
            st.download_button(
                label=f"📥 상세 구조검토 리포트 다운로드 (.xlsx | {unit_sys.force}/{unit_sys.dist})",
                data=excel_bytes,
                file_name=f"TC_PHC_Foundation_{geom.n_piles}P_{geom.cap_width_x_m:.1f}x{geom.cap_thickness_m:.1f}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"{key_prefix}_excel_dl",
                type="primary",
                use_container_width=True,
            )
        with c_lock:
            if st.button("🔒 전문가 종료", use_container_width=True, key=f"{key_prefix}_sec_relock_btn"):
                _lock_specialist_mode()
                st.rerun()
        with c_info:
            st.caption("🔓 전문가 모드 활성 상태 — `3. MIDAS GEN NX 연동` 탭도 함께 열려 있습니다.")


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

    # 1) 플랫폼 표준 5열 KPI 카드 (.dw-kpi-card)
    c1, c2, c3, c4, c5 = st.columns(5, gap="small")
    with c1:
        status_col = "#15803d" if design.is_all_ok else "#dc2626"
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
            f'{geom.n_piles}본 <span style="font-size:0.92rem; font-weight:700; color:#64748b;">({escape(geom.pile_head_condition)})</span>',
            f"{design.pile.name} | L={geom.pile_length_m:.1f}m",
            foot_color="#137fec",
        )
    with c3:
        _render_kpi_card(
            "기초판 치수 (m)",
            f'<span style="font-size:1.22rem;">{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f}</span>',
            f"콘크리트 체적 {design.concrete_volume_m3:.1f} m³",
        )
    with c4:
        comp_ok = design.governing_max_comp_kN <= design.pile.allowable_compression_kN + 1e-6
        _render_kpi_card(
            f"말뚝 최대 압축 P_max ({f_lbl})",
            f'{unit_sys.kN_to_force(design.governing_max_comp_kN):,.1f}',
            f"허용 {unit_sys.kN_to_force(design.pile.allowable_compression_kN):,.1f} {f_lbl}",
            foot_color="#15803d" if comp_ok else "#dc2626",
        )
    with c5:
        p_min_signed = (
            -design.governing_max_uplift_kN
            if design.governing_max_uplift_kN > 1e-6
            else min(s.min_axial_kN for s in design.service_combos.values())
        )
        up_ok = design.governing_max_uplift_kN <= design.pile.resolved_uplift_kN + 1e-6
        _render_kpi_card(
            f"말뚝 최소/인발 P_min ({f_lbl})",
            f'{unit_sys.kN_to_force(p_min_signed):+,.1f}',
            f"허용인발(10%) -{unit_sys.kN_to_force(design.pile.resolved_uplift_kN):,.1f} {f_lbl}",
            foot_color="#15803d" if up_ok else "#dc2626",
        )

    # 2) 플랫폼 표준 최종 판정 배너 (.dw-conclusion-ok / .dw-conclusion-ng)
    if design.is_all_ok:
        st.markdown(
            f'<div class="dw-conclusion-ok">'
            f'<div>'
            f'<div style="font-size:0.78rem; font-weight:800; color:#1e40af; letter-spacing:0.02em;">검토결과 요약</div>'
            f'<div style="font-size:0.94rem; font-weight:800; color:#1e3a8a; margin-top:4px;">'
            f'{escape(design.pile.name)} {geom.n_piles}본 ({escape(geom.pattern_name)}) 및 기초판 '
            f'{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m 구성으로 '
            f'360° 선회 말뚝 지지력·수평변위 및 기초판 1·2방향 전단·휨 강도를 모두 만족합니다 (최대 D/C = {design.max_dc_ratio:.3f}).'
            f'</div></div>'
            f'<div class="dw-decision-pill-ok">구조 안전성 적합 (OK)</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    else:
        reasons_txt = escape(" / ".join(design.failed_reasons))
        st.markdown(
            f'<div class="dw-conclusion-ng">'
            f'<div>'
            f'<div style="font-size:0.78rem; font-weight:800; color:#991b1b; letter-spacing:0.02em;">부적합(NG) 항목 감지</div>'
            f'<div style="font-size:0.94rem; font-weight:800; color:#b91c1c; margin-top:4px;">'
            f'{reasons_txt} (최대 D/C = {design.max_dc_ratio:.3f})'
            f'</div></div>'
            f'<div class="dw-decision-pill-ng">설계 보강 필요 (NG)</div>'
            f'</div>',
            unsafe_allow_html=True,
        )

    for w_msg in design.warnings:
        st.warning(f"⚠️ {w_msg}")

    # 3) 기초판·말뚝 평면 배치도 & 360° 말뚝 반력 극좌표 그래프
    render_section_header(
        "기초판·말뚝 평면 배치도 및 360° 선회 말뚝 반력 분포",
        right_badge=f"중심 1본 필수 · 외곽 연단 {design_input.design_constraints.min_edge_distance_ratio_D:.2f}D 기준",
    )
    col_p1, col_p2 = st.columns(2, gap="medium")
    with col_p1:
        fig_plan = plot_plan_layout(design, design_input, consts, unit_sys)
        st.pyplot(fig_plan, use_container_width=True)
        plt.close(fig_plan)
    with col_p2:
        fig_polar = plot_polar_reactions(design, unit_sys)
        st.pyplot(fig_polar, use_container_width=True)
        plt.close(fig_polar)

    # 4) 담당자 보안코드 기반 엑셀(.xlsx) 리포트 다운로드
    _render_excel_download_gate(
        design=design,
        design_input=design_input,
        opt_result=opt_result,
        unit_sys=unit_sys,
        consts=consts,
        key_prefix=key_prefix,
    )

    # 5) 접이식 패널 1: KDS 검토표 & 기초판 배근 (.status-card + 스타일 표)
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
                f"({'OK' if ck.is_ok else 'NG'} · {escape(ck.governing_combo)})</li>"
                for ck in pile_checks
            )
            st.markdown(
                f'<div class="status-card"><h4><span>말뚝 지지력 · 수평거동 검토 (KDS 11 50)</span>{p_badge}</h4>'
                f'<ul>{p_items}</ul></div>',
                unsafe_allow_html=True,
            )
        with sc2:
            c_badge = '<span class="badge-pass">OK (적합)</span>' if cap_all_ok else '<span class="badge-ng">NG (부족)</span>'
            c_items = "".join(
                f"<li><b>{escape(ck.name)}:</b> D/C = <b>{ck.dc_ratio:.3f}</b> "
                f"({'OK' if ck.is_ok else 'NG'} · {escape(ck.governing_combo)})</li>"
                for ck in cap_checks
            )
            st.markdown(
                f'<div class="status-card"><h4><span>기초판 전단 · 펀칭 · 휨 검토 (KDS 14 20)</span>{c_badge}</h4>'
                f'<ul>{c_items}</ul></div>',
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
            use_container_width=True,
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
                    "최소 As,min (mm²)": cap.As_min_face_x_mm2,
                    "설계 As (mm²)": cap.As_design_top_x_mm2,
                    "추천 배근": cap.rebar_spec_top_x,
                },
                {
                    "배근 위치": "상부 인장철근 (Y방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_top_y_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_top_y_kNm),
                    "유효깊이 d (m)": cap.d_top_m,
                    "필요 As,req (mm²)": cap.As_req_top_y_mm2,
                    "최소 As,min (mm²)": cap.As_min_face_y_mm2,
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
            use_container_width=True,
            hide_index=True,
        )

    # 6) 접이식 패널 2: 말뚝 수평거동 1D Winkler FEM 그래프 (별도 분리)
    with st.expander(
        "📈 [참고] 말뚝 수평거동 1D Winkler FEM 그래프 (수평변위 · 휨모멘트 · 전단력)",
        expanded=False,
    ):
        fig_fem = plot_lateral_fem_profiles(design, design_input, unit_sys)
        st.pyplot(fig_fem, use_container_width=True)
        plt.close(fig_fem)


def _render_midas_specialist_tab(
    active_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, UnitSystem]],
    selected_tip_preset: TipBearingPreset,
    consts: DesignConstants,
) -> None:
    """TAB 3: 담당자 보안코드 인증 시 열리는 MIDAS GEN NX 연동 · Dry-Run · 결과 비교 워크스페이스."""
    render_section_header(
        "MIDAS GEN NX 해석 모델 자동 생성 및 1D FEM 비교 검증",
        right_badge="구조기술지원 담당자(전문가 모드) 전용",
        step_label="PHASE 2",
    )

    if not _is_specialist_unlocked():
        st.markdown(
            '<div class="dw-lock-box">'
            '🔒 <b>MIDAS GEN NX REST API 자동 모델링 · 실서버 해석 · Dry-Run JSON 추출</b>은 담당자(전문가 모드) 전용 기능입니다.<br/>'
            '아래에 담당자 보안코드를 입력해 전문가 모드로 전환하면 MIDAS 연동 및 원본 엑셀(.xlsx) 리포트 다운로드가 함께 활성화됩니다.'
            '</div>',
            unsafe_allow_html=True,
        )
        c1, c2, _ = st.columns([1.6, 1.0, 2.2], gap="small")
        with c1:
            code_in = st.text_input(
                "담당자 보안코드",
                type="password",
                label_visibility="collapsed",
                placeholder="🔒 담당자 보안코드 입력",
                max_chars=24,
                key="tc_midas_tab_sec_in",
            )
        with c2:
            if st.button("🔓 전문가 모드 전환", type="primary", use_container_width=True, key="tc_midas_tab_unlock_btn"):
                if verify_admin_security_code(code_in):
                    _unlock_specialist_mode()
                    st.toast("🔓 전문가 모드 활성화 완료 — MIDAS GEN NX 연동이 열렸습니다.", icon="✅")
                    st.rerun()
                else:
                    st.error("담당자 보안코드가 일치하지 않습니다.")
        return

    top_u1, top_u2 = st.columns([4.2, 1.0], gap="small")
    with top_u1:
        st.markdown(
            '<div class="dw-unlock-box">'
            '🔓 <b>전문가 모드 활성화됨:</b> 선택된 설계안을 MIDAS GEN NX 모델(Plate 기초판 + 0.5m Beam 말뚝 + 지반스프링 + 하중조합)로 자동 변환합니다.'
            '</div>',
            unsafe_allow_html=True,
        )
    with top_u2:
        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
        if st.button("🔒 전문가 종료", use_container_width=True, key="tc_midas_tab_relock_btn"):
            _lock_specialist_mode()
            st.rerun()

    if not active_candidates:
        st.info("👈 먼저 좌측 입력 패널의 **[🧮 설계 계산 실행]** (또는 `2. 수동 배치 검증` 탭의 검증 실행)을 눌러 검토 대상 설계안을 생성해 주세요.")
        return

    # STEP 1: 연동 대상 설계안 & 선단 경계조건 설정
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
                    f"📌 **{selected_tip_preset.layer_name or '암반 근입'}** 기준: 말뚝 선단 절점에 `/db/CONS` `Dz` 연직 구속을 적용합니다 "
                    f"(연직 스프링 입력 불필요)."
                )

        midas_bc = MidasBoundaryConfig(
            tip_support_mode=tip_mode,
            tip_vertical_spring_SDz_kN_per_m=tip_sdz_kN_per_m,
            shaft_vertical_spring_SDz_kN_per_m=0.0,
            restrain_tip_torsion_Rz=restrain_rz,
        )

    # STEP 2: REST API 접속 설정 · 실서버 실행 · Dry-Run 추출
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
                foot_color="#137fec",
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
                use_container_width=True,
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
                use_container_width=True,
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
                use_container_width=True,
                key="tc_midas_dryrun_dl",
            )

        if not adapter.is_live_configured:
            st.caption("👆 `MAPI-Key` 입력란에 키를 붙여넣고 Enter를 누르면 연결 테스트 및 실서버 해석 실행 버튼이 즉시 활성화됩니다.")

        with st.expander("📋 생성된 REST API 단계별 요청 페이로드 미리보기 (Dry-Run)", expanded=False):
            step_df = pd.DataFrame(
                [
                    {
                        "순서": s.step_no,
                        "Method": s.method,
                        "Endpoint": s.endpoint,
                        "설명": s.description,
                    }
                    for s in bundle.steps
                ]
            )
            st.dataframe(step_df, use_container_width=True, hide_index=True)

    # STEP 3: Phase 1 vs Phase 2 비교 테이블
    render_section_header(
        "Phase 1 (Python 1D FEM) vs Phase 2 (MIDAS GEN NX) 해석 결과 비교",
        right_badge="/post/TABLE (REACTIONG · DISPLACEMENTG · BEAMFORCE · PLATEFORCEUL)",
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
        st.dataframe(comp_df, use_container_width=True, hide_index=True)


def _render_input_panel(consts: DesignConstants) -> tuple[
    AutoDesignInput | None,
    Literal["fixed", "pinned"],
    UnitSystem,
    TipBearingPreset,
    bool,
]:
    """2열 좌측 화이트 카드 입력 패널 (`dwenc-str-pl` 공통 레이아웃 규격)."""
    default_raw = _load_default_raw_dict()
    phc_cat = consts.phc_pile_catalog
    uplift_ratio = phc_cat.uplift_to_compression_ratio

    with st.container(border=True):
        render_input_panel_header("설계조건 · 하중 입력", "T/C 기초")

        run_calc_top = st.button(
            "🧮 설계 계산 실행",
            type="primary",
            use_container_width=True,
            key="tc_btn_run_auto_calc_top",
        )
        st.caption("조건을 수정한 뒤 위 버튼을 누르면 최적 설계 및 구조검토가 실행됩니다.")

        # 1. 단위계 설정
        st.markdown('<div class="dw-sidebar-sec-title">1. 단위계 설정 (UI & MIDAS 연동)</div>', unsafe_allow_html=True)
        cu1, cu2 = st.columns(2, gap="small")
        force_options: list[ForceUnitCode] = ["KN", "TONF", "KGF", "N"]
        dist_options: list[DistUnitCode] = ["M", "MM", "CM"]
        with cu1:
            sel_force: ForceUnitCode = st.selectbox(
                "힘 (FORCE)",
                options=force_options,
                index=force_options.index(consts.midas_options.default_force_unit),
                format_func=lambda u: {"KN": "kN", "TONF": "tonf (t)", "KGF": "kgf", "N": "N"}[u],
                key="tc_unit_force",
            )
        with cu2:
            sel_dist: DistUnitCode = st.selectbox(
                "길이 (DIST)",
                options=dist_options,
                index=dist_options.index(consts.midas_options.default_dist_unit),
                format_func=lambda u: {"M": "m", "MM": "mm", "CM": "cm"}[u],
                key="tc_unit_dist",
            )
        unit_sys = UnitSystem(force=sel_force, dist=sel_dist)
        st.caption(f"MIDAS `/db/UNIT`: `{unit_sys.force}` / `{unit_sys.dist}` (모멘트: `{unit_sys.moment_label}`)")

        # 2. PHC 말뚝 · 길이 · 선단 지지층
        st.markdown('<div class="dw-sidebar-sec-title">2. PHC 말뚝 · 길이 · 선단 조건</div>', unsafe_allow_html=True)
        cp1, cp2 = st.columns(2, gap="small")
        with cp1:
            use_d500 = st.checkbox("PHC D500", value=True, key="tc_use_d500")
        with cp2:
            use_d600 = st.checkbox("PHC D600", value=True, key="tc_use_d600")

        spec_500 = phc_cat.specs["PHC_D500"]
        spec_600 = phc_cat.specs["PHC_D600"]
        f_lbl = unit_sys.force_label

        ra_500_user = st.number_input(
            f"D500 허용압축지지력 ({f_lbl})",
            min_value=1.0,
            value=round(unit_sys.kN_to_force(spec_500.default_allowable_compression_kN), 2),
            step=round(unit_sys.kN_to_force(50.0), 2) or 1.0,
            key="tc_ra_500",
        )
        st.caption(f"↳ D500 허용인발(10%): **{ra_500_user * uplift_ratio:,.2f} {f_lbl}**")

        ra_600_user = st.number_input(
            f"D600 허용압축지지력 ({f_lbl})",
            min_value=1.0,
            value=round(unit_sys.kN_to_force(spec_600.default_allowable_compression_kN), 2),
            step=round(unit_sys.kN_to_force(50.0), 2) or 1.0,
            key="tc_ra_600",
        )
        st.caption(f"↳ D600 허용인발(10%): **{ra_600_user * uplift_ratio:,.2f} {f_lbl}**")

        pile_length_m = st.number_input(
            "모델링 말뚝 길이 L (m)",
            min_value=3.0,
            max_value=50.0,
            value=float(consts.analysis_options.default_lateral_fem_length_m),
            step=0.5,
            help="1D 수평거동 FEM 및 MIDAS GEN NX 말뚝 Beam 분할 길이를 지정합니다 (예: 7.0m, 12.0m).",
            key="tc_pile_len_m",
        )

        tip_presets = consts.tip_bearing_presets
        tip_labels = [tp.label for tp in tip_presets]
        default_tip_idx = next((i for i, tp in enumerate(tip_presets) if tp.key == "weathered_rock_1m"), 0)
        sel_tip_label = st.selectbox(
            "선단 지지층 조건 (기본: 풍화암 1m 근입)",
            options=tip_labels,
            index=default_tip_idx,
            key="tc_tip_preset_sel",
        )
        selected_tip_preset = next(tp for tp in tip_presets if tp.label == sel_tip_label)

        head_cond: Literal["fixed", "pinned"] = st.selectbox(
            "말뚝 두부 결합 조건",
            options=["fixed", "pinned"],
            index=0 if consts.analysis_options.default_pile_head_condition == "fixed" else 1,
            format_func=lambda v: "두부 고정 (Fixed)" if v == "fixed" else "두부 힌지 (Pinned — FRLS 해제)",
            key="tc_head_cond",
        )

        selected_piles: list[CandidatePile] = []
        if use_d500:
            ra500_kN = unit_sys.force_to_kN(ra_500_user)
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
            ra600_kN = unit_sys.force_to_kN(ra_600_user)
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

        # 3. 하중 및 현장 제약 입력
        st.markdown('<div class="dw-sidebar-sec-title">3. 크레인 하중 및 기초판 조건</div>', unsafe_allow_html=True)
        input_mode = st.radio(
            "입력 방식",
            options=["제원표 직접 입력 (M, V, H, Mt)", "JSON 파일 로드"],
            index=0,
            key="tc_input_mode",
        )

        parsed_result: AutoDesignInput | None = None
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
            m_lbl = unit_sys.moment_label
            cl_def = default_raw["crane_loads"]
            with st.expander("타워크레인 제원표 하중 (M, V, H, Mt)", expanded=True):
                proj_name = st.text_input("프로젝트명", value=default_raw["project_info"]["name"], key="tc_proj_name")
                is_factored = st.checkbox("입력 하중이 계수하중임", value=bool(cl_def["is_factored"]), key="tc_is_factored")
                mast_w_user = st.number_input(
                    f"마스트 외곽 폭 ({unit_sys.dist_label})",
                    min_value=0.1,
                    value=round(unit_sys.m_to_dist(float(cl_def["mast_base_width_m"])), 3),
                    key="tc_mast_w",
                )
                st.markdown("**가동시 (In-Service)** — `Mt` = 선회 토션")
                in_M_u = st.number_input(
                    f"가동시 M ({m_lbl})",
                    value=round(unit_sys.kNm_to_moment(float(cl_def["in_service"]["M_overturning_kNm"])), 2),
                    key="tc_in_M",
                )
                in_V_u = st.number_input(
                    f"가동시 V ({f_lbl})",
                    min_value=0.1,
                    value=round(unit_sys.kN_to_force(float(cl_def["in_service"]["P_vertical_kN"])), 2),
                    key="tc_in_V",
                )
                in_H_u = st.number_input(
                    f"가동시 H ({f_lbl})",
                    min_value=0.0,
                    value=round(unit_sys.kN_to_force(float(cl_def["in_service"]["H_horizontal_kN"])), 2),
                    key="tc_in_H",
                )
                in_Mt_u = st.number_input(
                    f"가동시 Mt ({m_lbl})",
                    value=round(unit_sys.kNm_to_moment(float(cl_def["in_service"]["T_torsion_kNm"])), 2),
                    key="tc_in_Mt",
                )

                st.markdown("**비가동시 (Out-of-Service)**")
                out_M_u = st.number_input(
                    f"비가동시 M ({m_lbl})",
                    value=round(unit_sys.kNm_to_moment(float(cl_def["out_of_service"]["M_overturning_kNm"])), 2),
                    key="tc_out_M",
                )
                out_V_u = st.number_input(
                    f"비가동시 V ({f_lbl})",
                    min_value=0.1,
                    value=round(unit_sys.kN_to_force(float(cl_def["out_of_service"]["P_vertical_kN"])), 2),
                    key="tc_out_V",
                )
                out_H_u = st.number_input(
                    f"비가동시 H ({f_lbl})",
                    min_value=0.0,
                    value=round(unit_sys.kN_to_force(float(cl_def["out_of_service"]["H_horizontal_kN"])), 2),
                    key="tc_out_H",
                )
                out_Mt_u = st.number_input(
                    f"비가동시 Mt ({m_lbl})",
                    value=round(unit_sys.kNm_to_moment(float(cl_def["out_of_service"]["T_torsion_kNm"])), 2),
                    key="tc_out_Mt",
                )

            with st.expander("기초판 기하 제약 및 재료 강도", expanded=False):
                dc_def = default_raw["design_constraints"]
                max_cap_w = st.number_input("최대 기초판 폭 (m)", min_value=2.0, value=float(dc_def["max_cap_width_m"]), step=0.5, key="tc_max_cap_w")
                min_cap_h = st.number_input("최소 기초판 두께 (m)", min_value=0.5, value=float(dc_def["min_cap_thickness_m"]), step=0.1, key="tc_min_cap_h")
                max_cap_h = st.number_input("최대 기초판 두께 (m)", min_value=0.5, value=float(dc_def["max_cap_thickness_m"]), step=0.1, key="tc_max_cap_h")
                fck = st.number_input("콘크리트 fck (MPa)", min_value=18.0, value=float(dc_def["fck_MPa"]), step=3.0, key="tc_fck")
                fy = st.number_input("철근 fy (MPa)", min_value=300.0, value=float(dc_def["fy_MPa"]), step=50.0, key="tc_fy")
                max_sp = st.number_input("최대 말뚝 간격 (m)", min_value=1.0, value=float(dc_def["max_pile_spacing_m"]), step=0.25, key="tc_max_sp")

                use_custom_disp = st.checkbox(
                    "허용 두부 수평변위 직접 입력",
                    value=False,
                    key="tc_use_custom_disp",
                )
                allow_disp_val: float | None = None
                if use_custom_disp:
                    allow_disp_val = st.number_input("허용 두부 수평변위 (mm)", min_value=1.0, value=15.0, step=1.0, key="tc_allow_disp")
                else:
                    st.caption("KDS 11 50 15 보수기준 자동: D500=5.0mm, D600=6.0mm (min(1%D, 15mm))")

            # 4. 지반 조건 (간편 모드 + 고급 다층 지반 접기)
            st.markdown('<div class="dw-sidebar-sec-title">4. 지반 조건 (간편 / 다층)</div>', unsafe_allow_html=True)
            presets = consts.soil_presets
            preset_labels = [p.label for p in presets] + ["직접 입력 (단일 지반 kh)"]
            default_preset_idx = next((i for i, p in enumerate(presets) if p.key == "medium"), 0)
            sel_soil_label = st.selectbox(
                "상부 지반 상태 선택",
                options=preset_labels,
                index=default_preset_idx,
                key="tc_soil_preset",
            )
            if sel_soil_label == "직접 입력 (단일 지반 kh)":
                simple_kh = st.number_input(
                    "상부 지반 kh (kN/m³)",
                    min_value=1000.0,
                    value=20000.0,
                    step=1000.0,
                    key="tc_custom_kh",
                )
                simple_layer_name = "사용자 단일 지반"
            else:
                matched_preset = next(p for p in presets if p.label == sel_soil_label)
                simple_kh = matched_preset.kh_kN_m3
                simple_layer_name = matched_preset.label.split("(")[0].strip()

            simple_profile = build_soil_profile_with_tip_bearing(
                pile_length_m=float(pile_length_m),
                upper_layer_name=simple_layer_name,
                upper_kh_kN_m3=float(simple_kh),
                tip_preset=selected_tip_preset,
            )
            soil_layers_payload: list[dict[str, object]] = [ly.model_dump() for ly in simple_profile.layers]
            if len(simple_profile.layers) == 2:
                st.caption(
                    f"↳ 자동 지층 (L={pile_length_m:.1f}m): "
                    f"`0~{simple_profile.layers[0].z_bottom_m:.1f}m` {simple_profile.layers[0].name} + "
                    f"`{simple_profile.layers[1].z_top_m:.1f}~{pile_length_m:.1f}m` {simple_profile.layers[1].name}"
                )
            else:
                st.caption(f"↳ 자동 지층 (L={pile_length_m:.1f}m): 단일 {simple_profile.layers[0].name}")

            with st.expander("고급 옵션: 다층 지반 주상도 입력", expanded=False):
                use_multilayer = st.checkbox("다층 지반 주상도 사용", value=False, key="tc_use_multilayer")
                if use_multilayer:
                    st.caption("0.0m부터 심도가 연속되도록 입력하십시오.")
                    default_layer_df = pd.DataFrame(
                        [
                            {
                                "name": ly["name"],
                                "z_top_m": float(ly["z_top_m"]),
                                "z_bottom_m": float(ly["z_bottom_m"]),
                                "kh_kN_m3": float(ly["kh_kN_m3"]),
                            }
                            for ly in default_raw["soil_profile"]["layers"]
                        ]
                    )
                    edited_layers_df = st.data_editor(
                        default_layer_df,
                        num_rows="dynamic",
                        use_container_width=True,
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
                "project_info": {"name": proj_name},
                "crane_loads": {
                    "is_factored": is_factored,
                    "mast_base_width_m": unit_sys.dist_to_m(mast_w_user),
                    "in_service": {
                        "P_vertical_kN": unit_sys.force_to_kN(in_V_u),
                        "H_horizontal_kN": unit_sys.force_to_kN(in_H_u),
                        "M_overturning_kNm": unit_sys.moment_to_kNm(in_M_u),
                        "T_torsion_kNm": unit_sys.moment_to_kNm(in_Mt_u),
                    },
                    "out_of_service": {
                        "P_vertical_kN": unit_sys.force_to_kN(out_V_u),
                        "H_horizontal_kN": unit_sys.force_to_kN(out_H_u),
                        "M_overturning_kNm": unit_sys.moment_to_kNm(out_M_u),
                        "T_torsion_kNm": unit_sys.moment_to_kNm(out_Mt_u),
                    },
                },
                "design_constraints": {
                    "max_cap_width_m": max_cap_w,
                    "min_cap_thickness_m": min_cap_h,
                    "max_cap_thickness_m": max_cap_h,
                    "cap_thickness_step_m": float(dc_def["cap_thickness_step_m"]),
                    "fck_MPa": fck,
                    "fy_MPa": fy,
                    "min_pile_spacing_ratio_D": float(dc_def["min_pile_spacing_ratio_D"]),
                    "max_pile_spacing_m": max_sp,
                    "min_edge_distance_ratio_D": float(dc_def["min_edge_distance_ratio_D"]),
                    "allowable_lateral_disp_mm": allow_disp_val,
                    "lateral_fem_pile_length_m": float(pile_length_m),
                },
                "candidate_piles": [p.model_dump() for p in selected_piles],
                "soil_profile": {"layers": soil_layers_payload},
            }
            try:
                parsed_result = AutoDesignInput.model_validate(assembled)
            except Exception as exc:
                st.error(f"입력 파라미터 검증 오류: {exc}")

        st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
        run_calc_bottom = st.button(
            "🧮 설계 계산 실행",
            type="primary",
            use_container_width=True,
            key="tc_btn_run_auto_calc_bottom",
        )

    return parsed_result, head_cond, unit_sys, selected_tip_preset, (run_calc_top or run_calc_bottom)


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
    """`dwenc-str-pl` 플랫폼 표준 진입 함수."""
    consts = load_design_constants()

    col_input, col_main = st.columns([0.215, 0.785], gap="medium")

    with col_input:
        design_input, head_cond, unit_sys, selected_tip_preset, trigger_calc = _render_input_panel(consts)

    with col_main:
        mode_badge = "🔓 전문가 모드 활성" if _is_specialist_unlocked() else "🔒 일반 검토 모드"
        render_topbar(
            badge_text=f"{consts.design_code} 기준 적용",
            status_text=f"단위계: {unit_sys.force}/{unit_sys.dist} · {mode_badge}",
        )
        lp_disp = (
            resolve_lateral_model_pile_length(design_input, consts)
            if design_input is not None
            else consts.analysis_options.default_lateral_fem_length_m
        )
        render_page_header(
            title="타워크레인 PHC 말뚝기초 구조검토 시스템",
            subtitle="PHC D500·D600 중심 1본 + 외곽 1.25D 자동 최적 설계 · 360° 선회 반력 · KDS 기초판 검토 · MIDAS GEN NX 연동",
            right_pill_html=(
                f'모델링 길이: <span style="color:#137fec; font-weight:900;">L={lp_disp:.1f}m</span> '
                f'| 선단: <b>{escape(selected_tip_preset.layer_name or "상부동일")}</b>'
            ),
        )
        _render_disclaimer_banner(consts.disclaimer_text)

        if design_input is None:
            with st.sidebar:
                render_mini_helper("tower_crane_pile", title="타워크레인 기초 도우미")
            _render_disclaimer_banner(consts.disclaimer_text)
            return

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
                "ℹ️ 좌측 입력 조건이 변경되었습니다. 변경된 조건을 결과에 반영하려면 좌측 패널의 **[🧮 설계 계산 실행]** 버튼을 눌러주세요."
            )

        midas_tab_lbl = (
            "3. MIDAS GEN NX 연동 (🔓 전문가)"
            if _is_specialist_unlocked()
            else "3. MIDAS GEN NX 연동 (🔒 전문가)"
        )
        tab_auto, tab_manual, tab_midas, tab_kds = st.tabs(
            [
                "1. 자동 최적 설계 · 판정",
                "2. 수동 배치 검증",
                midas_tab_lbl,
                "4. KDS 산정기준 · 참고",
            ]
        )

        ng_statuses_for_helper: list[str] = []
        midas_candidates: list[tuple[str, SingleDesignEvaluation, AutoDesignInput, UnitSystem]] = []

        # =====================================================================
        # TAB 1: 자동 최적 설계 · 판정
        # =====================================================================
        with tab_auto:
            if snapshot is None:
                st.info(
                    "👈 좌측 입력 패널에서 단위계, PHC D500/D600 허용압축지지력, 말뚝 길이 L, 선단 지지층 조건 및 "
                    "크레인 하중(`M, V, H, Mt`)을 확인한 뒤 **[🧮 설계 계산 실행]** 버튼을 눌러주세요."
                )
            else:
                opt_result: OptimizationResult = snapshot["opt_result"]
                snap_input: AutoDesignInput = snapshot["design_input"]
                snap_unit: UnitSystem = snapshot["unit_sys"]
                f_lbl = snap_unit.force_label

                render_section_header(
                    f"자동 최적화 탐색 요약 — {snap_input.project_info.name}",
                    right_badge="중심 1본 필수 · 최소간격 2.5D · 연단 1.25D · 기초판 폭 0.1m 올림",
                )
                s1, s2, s3, s4 = st.columns(4, gap="small")
                with s1:
                    _render_kpi_card(
                        "후보 PHC 규격",
                        f"{len(snap_input.candidate_piles)} 종",
                        " / ".join(p.name for p in snap_input.candidate_piles),
                    )
                with s2:
                    _render_kpi_card(
                        "총 탐색 조합",
                        f"{opt_result.total_candidates_explored:,} 개",
                        f"구조검토 {opt_result.structural_evaluated_count:,}개 수행",
                    )
                with s3:
                    _render_kpi_card(
                        "기초판 폭 제약 제외",
                        f"{opt_result.geometry_filtered_count:,} 개",
                        f"최대 허용 폭 {snap_input.design_constraints.max_cap_width_m:.1f}m 기준",
                    )
                with s4:
                    ok_col = "#15803d" if opt_result.passed_count > 0 else "#dc2626"
                    _render_kpi_card(
                        "전 항목 통과(OK) 설계안",
                        f'<span style="color:{ok_col};">{opt_result.passed_count:,} 개</span>',
                        "구조·기하 최적 Top 3 선정",
                        foot_color=ok_col,
                    )

                if opt_result.passed_count == 0:
                    ng_statuses_for_helper.append(opt_result.bottleneck_summary)
                    st.markdown(
                        f'<div class="dw-conclusion-ng">'
                        f'<div>'
                        f'<div style="font-size:0.78rem; font-weight:800; color:#991b1b;">자동 설계 탐색 결과</div>'
                        f'<div style="font-size:0.94rem; font-weight:800; color:#b91c1c; margin-top:4px;">{escape(opt_result.bottleneck_summary)}</div>'
                        f'</div>'
                        f'<div class="dw-decision-pill-ng">유효 설계안 없음 (NG)</div>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                    st.markdown("##### 💡 설계 제약 완화 권장 방안")
                    for rec in opt_result.relaxation_recommendations:
                        st.markdown(f"- {rec}")
                else:
                    render_section_header(
                        "구조·기하 최적 Top 3 추천 설계안 비교",
                        right_badge="최소 본수 → 최소 기초판 체적 → 최소 직경 → 최소 D/C 순",
                    )
                    top_df = pd.DataFrame(
                        [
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
                        ]
                    )
                    st.dataframe(
                        top_df.style.format(
                            {
                                "말뚝 간격 S (m)": "{:.2f}",
                                "기초판 체적 (m³)": "{:,.2f}",
                                f"최대 압축력 ({f_lbl})": "{:,.1f}",
                                f"최대 인발력 ({f_lbl})": "{:,.1f}",
                                "두부 변위 (mm)": "{:.2f}",
                                "최대 D/C": "{:.3f}",
                            }
                        ),
                        use_container_width=True,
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
                        midas_candidates.append(
                            (
                                f"[자동 Top {d.rank}] {d.pile.name} | {d.geometry.pattern_name} "
                                f"({d.geometry.cap_width_x_m:.1f}×{d.geometry.cap_width_y_m:.1f}×{d.geometry.cap_thickness_m:.1f}m)",
                                d,
                                snap_input,
                                snap_unit,
                            )
                        )
                    _render_design_detail(
                        design=chosen_auto,
                        design_input=snap_input,
                        opt_result=opt_result,
                        unit_sys=snap_unit,
                        key_prefix="tc_auto_tab",
                    )

        # =====================================================================
        # TAB 2: 수동 배치 검증 모드
        # =====================================================================
        with tab_manual:
            render_section_header(
                "수동 PHC 말뚝 규격 · 기초판 치수 · 프리셋 설정",
                right_badge="중심 1본 + 외곽 1.25D 자동 프리셋 지원",
                step_label="STEP 1",
            )
            f_lbl_man = unit_sys.force_label
            default_lp = resolve_lateral_model_pile_length(design_input, consts)
            snap_opt_for_seed: OptimizationResult | None = snapshot["opt_result"] if snapshot else None
            if snap_opt_for_seed and snap_opt_for_seed.top_designs:
                seed_d = snap_opt_for_seed.top_designs[0]
                default_bx = seed_d.geometry.cap_width_x_m
                default_by = seed_d.geometry.cap_width_y_m
                default_hc = seed_d.geometry.cap_thickness_m
            else:
                default_bx, default_by, default_hc = 6.5, 6.5, 1.8

            with st.container(border=False, key="dw_step_box_tc_man_1"):
                cm1, cm2, cm3 = st.columns(3, gap="medium")
                with cm1:
                    pile_names = [p.name for p in design_input.candidate_piles]
                    sel_pile_idx = st.selectbox(
                        "PHC 말뚝 규격 선택",
                        options=list(range(len(pile_names))),
                        format_func=lambda i: pile_names[i],
                        index=0,
                        key="tc_man_pile_idx",
                    )
                    base_pile = design_input.candidate_piles[sel_pile_idx]
                    man_comp_user = st.number_input(
                        f"수동 허용압축지지력 ({f_lbl_man})",
                        min_value=1.0,
                        value=round(unit_sys.kN_to_force(base_pile.allowable_compression_kN), 2),
                        key="tc_man_comp_user",
                    )
                    man_up_user = round(man_comp_user * consts.phc_pile_catalog.uplift_to_compression_ratio, 2)
                    st.caption(f"↳ 허용인발지지력 (10% 자동): **{man_up_user:,.2f} {f_lbl_man}**")

                with cm2:
                    man_bx = st.number_input("기초판 가로 폭 Bx (m)", min_value=2.0, value=float(default_bx), step=0.1, key="tc_man_bx")
                    man_by = st.number_input("기초판 세로 폭 By (m)", min_value=2.0, value=float(default_by), step=0.1, key="tc_man_by")
                    man_hc = st.number_input("기초판 두께 H_cap (m)", min_value=0.5, value=float(default_hc), step=0.1, key="tc_man_hc")

                with cm3:
                    preset_pat = st.selectbox(
                        "배치 좌표 프리셋 (중심 1본 + 외곽 1.25D 이격)",
                        options=[p[0] for p in PATTERN_ORDER],
                        index=0,
                        key="tc_man_preset_pat",
                    )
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
                        f"외곽 연단거리: **{edge_offset_m:.3f} m ({edge_ratio_pref:.2f}D)** | "
                        f"외곽 좌표 `±{half_x_edge:.3f}m, ±{half_y_edge:.3f}m` | 최소 말뚝간격 **{min_pair_sp:.2f} m**"
                    )
                    if min_pair_sp < min_req_sp - 1e-6:
                        st.warning(
                            f"최소 말뚝간격({min_pair_sp:.2f}m)이 기준 {min_req_sp:.2f}m({min_sp_ratio:.1f}D) 미만입니다. 기초판 폭(Bx, By) 확대를 권장합니다."
                        )

            render_section_header(
                "말뚝 좌표 편집 및 수동 배치 검증 실행",
                right_badge="행 추가/삭제 자유 편집 가능",
                step_label="STEP 2",
            )
            with st.container(border=False, key="dw_step_box_tc_man_2"):
                init_coord_df = pd.DataFrame(
                    [{"x_m": c.x_m, "y_m": c.y_m, "is_center_pile": c.is_center_pile} for c in preset_coords]
                )
                edited_df = st.data_editor(
                    init_coord_df,
                    num_rows="dynamic",
                    use_container_width=True,
                    key=f"tc_coord_editor_{preset_pat}_{base_pile.name}_{man_bx:.2f}_{man_by:.2f}",
                )
                run_manual_calc = st.button(
                    "🧮 수동 배치 검증 실행",
                    type="primary",
                    key="tc_btn_run_manual_calc",
                )

            if run_manual_calc:
                clean_df = edited_df.dropna(subset=["x_m", "y_m"])
                if len(clean_df) < 3:
                    st.error("최소 3본 이상의 유효한 말뚝 좌표를 입력해야 합니다.")
                else:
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
                    manual_geom = DesignGeometry(
                        pattern_name=f"수동 배치 ({len(manual_coords)}본)",
                        n_piles=len(manual_coords),
                        spacing_x_m=0.0,
                        spacing_y_m=0.0,
                        cap_width_x_m=man_bx,
                        cap_width_y_m=man_by,
                        cap_thickness_m=man_hc,
                        pile_length_m=default_lp,
                        coordinates=manual_coords,
                        pile_head_condition=head_cond,
                    )

                    man_warnings: list[str] = []
                    for c in manual_coords:
                        if (
                            abs(c.x_m) + 0.5 * manual_pile.diameter_m > 0.5 * man_bx + 1e-6
                            or abs(c.y_m) + 0.5 * manual_pile.diameter_m > 0.5 * man_by + 1e-6
                        ):
                            man_warnings.append(
                                f"기하 경고: Pile #{c.id} ({c.x_m:+.2f}, {c.y_m:+.2f})가 기초판 외곽 경계 밖으로 벗어났습니다."
                            )

                    try:
                        with st.spinner("수동 배치 360° 선회 해석 및 KDS 구조검토 중..."):
                            man_eval = evaluate_single_design(
                                design_input=design_input,
                                pile=manual_pile,
                                geometry=manual_geom,
                                constants=consts,
                                warnings=man_warnings,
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
                midas_candidates.append(
                    (
                        f"[수동 검증안] {man_ev.pile.name} | {man_ev.geometry.pattern_name} "
                        f"({man_ev.geometry.cap_width_x_m:.1f}×{man_ev.geometry.cap_width_y_m:.1f}×{man_ev.geometry.cap_thickness_m:.1f}m)",
                        man_ev,
                        man_snap["design_input"],
                        man_snap["unit_sys"],
                    )
                )
                _render_design_detail(
                    design=man_ev,
                    design_input=man_snap["design_input"],
                    opt_result=None,
                    unit_sys=man_snap["unit_sys"],
                    key_prefix="tc_manual_tab",
                )
            else:
                st.info("말뚝 좌표와 기초판 치수를 확인한 뒤 **[🧮 수동 배치 검증 실행]** 버튼을 눌러주세요.")

        # =====================================================================
        # TAB 3: MIDAS GEN NX 연동 (전문가 모드 — 담당자 보안코드 인증 필수)
        # =====================================================================
        with tab_midas:
            _render_midas_specialist_tab(
                active_candidates=midas_candidates,
                selected_tip_preset=selected_tip_preset,
                consts=consts,
            )

        # =====================================================================
        # TAB 4: KDS 산정기준 · 참고
        # =====================================================================
        with tab_kds:
            render_section_header(
                "타워크레인 PHC 말뚝기초 KDS 구조·지반 산정기준 요약",
                right_badge="KDS 14 20 · KDS 11 50 15",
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
                    "검토 구분": "말뚝 길이 L 및 선단 지지 조건",
                    "적용 산정식 / 원리": "모델링 길이 L 사용자 지정 (기본 12.0m), 하부 1m 풍화암(kh=120,000 kN/m³) 근입 기본 구성",
                    "설계기준 / 기본값": "암반 근입 시 /db/CONS Dz 구속 기본 · 비암반 시 Kv = a·Ep·Ap/L (a=0.014(L/D)+0.72)",
                    "비고": "풍화암/연암/풍화토/단일지반 4종 선택 가능",
                },
                {
                    "검토 구분": "기초판 1·2방향 전단 및 휨 배근",
                    "적용 산정식 / 원리": "계수하중(1.2D+1.4L, 1.2D+1.3W, 0.9D+1.3W) 기준 마스트·외곽말뚝 2방향 펀칭전단(φ=0.75), 1방향 전단, 상·하부 복배근(φ=0.85)",
                    "설계기준 / 기본값": "KDS 14 20 20 · KDS 14 20 22 (fck=24 MPa, fy=600 MPa 기본)",
                    "비고": "인발·들뜸 시 상부 인장철근 자동 산정",
                },
            ]
            st.dataframe(pd.DataFrame(criteria_rows), use_container_width=True, hide_index=True)

        _render_disclaimer_banner(consts.disclaimer_text)

    with st.sidebar:
        render_mini_helper(
            "tower_crane_pile",
            title="타워크레인 기초 도우미",
            current_ng_statuses=ng_statuses_for_helper,
        )
