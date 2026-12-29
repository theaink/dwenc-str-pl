"""[모듈 3] 타워크레인 지내력기초(직접기초) Streamlit UI 렌더러 (STEP 2 결과 · 전문가 수동검증 · A4 의견서)."""

from __future__ import annotations

import base64
from datetime import datetime
from html import escape
import json
import math
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from core.auth import (
    is_admin_unlocked,
    lock_admin_mode,
    unlock_admin_mode,
    verify_admin_security_code,
)
from core.theme import render_html_preview, render_section_header
from modules.tower_crane_pile.adapters.midas_gen_nx import (
    MidasGenNxAdapter,
    SpreadMidasConfig,
    build_spread_midas_report_context,
    build_spread_phase1_vs_midas_comparison,
    default_spread_kv_kN_per_m3,
    evaluate_spread_fem_add_rebar,
)
from modules.tower_crane_pile.engine.analyzer import format_combo_label_ko
from modules.tower_crane_pile.engine.constants import DesignConstants
from modules.tower_crane_pile.engine.spread_footing import (
    SpreadFootingEvaluation,
    SpreadFootingGeometry,
    SpreadOptimizationResult,
    SpreadSoilConfig,
    evaluate_spread_footing,
)
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput, ExtraColumnLoad, polygon_area_and_centroid
from modules.tower_crane_pile.reports.excel_exporter import generate_spread_excel_report
from modules.tower_crane_pile.reports.spread_opinion_report import (
    build_spread_opinion_report,
    default_spread_opinion_notes_text,
    default_spread_opinion_summary_text,
)
from modules.tower_crane_pile.visuals.cad_sketchpad import render_cad_polygon_sketchpad
from modules.tower_crane_pile.visuals.spread_view import (
    build_spread_combined_plan_and_3d_html,
    build_spread_midas_contour_pack_svgs,
)


def _spread_midas_geom_sig(evaluation: SpreadFootingEvaluation) -> str:
    """지내력기초 설계안의 기하·지반 시그니처 (TAB 3 MIDAS 결과 → TAB 4 의견서 자동 매칭용)."""
    g = evaluation.geometry
    return (
        f"{g.cap_width_x_m:.3f}x{g.cap_width_y_m:.3f}x{g.cap_thickness_m:.3f}|"
        f"{g.cap_area_m2:.2f}|{g.is_irregular_cap}|"
        f"{g.mast_offset_x_m:.3f},{g.mast_offset_y_m:.3f},{g.mast_angle_deg:.1f}|"
        f"{evaluation.soil.allowable_bearing_kPa:.1f}"
    )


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


def _short_rebar_spec(spec: str) -> str:
    return spec.split(" (")[0].strip() if " (" in spec else spec.strip()


def _convert_spread_check_row(ck, us: UnitSystem) -> dict[str, object]:
    dem, cap, unit = ck.demand, ck.capacity, ck.unit
    if unit == "kN":
        dem, cap, unit = us.kN_to_force(dem), us.kN_to_force(cap), us.force_label
    elif unit == "kN·m":
        dem, cap, unit = us.kNm_to_moment(dem), us.kNm_to_moment(cap), us.moment_label
    elif unit == "kN/m²":
        dem, cap, unit = us.kPa_to_bearing(dem), us.kPa_to_bearing(cap), us.bearing_label
    return {
        "구분": "지반안정" if ck.category == "pile" else "기초판(RC)",
        "검토 항목": ck.name,
        "설계 작용값": dem,
        "허용/설계 강도": cap,
        "단위": unit,
        "D/C 비": ck.dc_ratio,
        "판정": "OK" if ck.is_ok else "NG",
        "지배 조합": format_combo_label_ko(ck.governing_combo),
        "비고": ck.note,
    }


def render_spread_design_detail(
    design: SpreadFootingEvaluation,
    design_input: AutoDesignInput,
    unit_sys: UnitSystem,
    consts: DesignConstants,
    key_prefix: str,
) -> None:
    """단일 지내력기초 설계안의 5 KPI 카드 · 요약 배너 · CAD+3D 뷰어 · KDS 상세표 렌더링."""
    geom = design.geometry
    soil = design.soil
    cap = design.cap_result
    m_lbl = unit_sys.moment_label
    s_lbl = unit_sys.bearing_label

    qa_disp = unit_sys.kPa_to_bearing(soil.allowable_bearing_kPa)
    qmax_disp = unit_sys.kPa_to_bearing(design.governing_q_max_kPa) if math.isfinite(design.governing_q_max_kPa) else 0.0
    q_pct = (design.governing_q_max_kPa / max(soil.allowable_bearing_kPa, 1e-6)) * 100.0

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
        q_col = "var(--color-brand-primary)" if q_pct <= 100.0 else "var(--color-danger)"
        _render_kpi_card(
            f"최대 접지압 ({s_lbl})",
            f'<span style="color:{q_col};">{qmax_disp:,.1f}</span> <span style="font-size:0.82rem; font-weight:700; color:var(--color-text-muted);">({q_pct:.0f}%)</span>',
            f"허용 {qa_disp:,.1f} {s_lbl} · 접지율 {design.governing_out_service_contact_ratio*100:.1f}%",
            foot_color=q_col,
        )
    with c3:
        cap_dim_lbl = "비정형 외접 치수 (m)" if geom.is_irregular_cap else "기초판 치수 (m)"
        cap_vol_txt = (
            f"면적 {geom.cap_area_m2:.1f} m² · 체적 {design.concrete_volume_m3:.1f} m³"
            if geom.is_irregular_cap
            else f"콘크리트 체적 {design.concrete_volume_m3:.1f} m³"
        )
        _render_kpi_card(
            cap_dim_lbl,
            f'<span style="font-size:1.22rem;">{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f}</span>',
            cap_vol_txt,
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
            f"지내력기초 {geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m "
            f"(허용지내력 {qa_disp:,.1f} {escape(s_lbl)}, 할증 없음 · μ={soil.friction_coeff_mu:.2f}) 구성으로 "
            f"360° 접지압·전도(편심)·활동 및 기초판 전단·휨 강도를 모두 만족합니다 (최대 D/C = {design.max_dc_ratio:.3f})."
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

    for w_msg in cap.fem_2nd_check_reasons:
        st.warning(f"⚠️ {w_msg}")

    render_section_header(
        "지내력기초 CAD 접지압 평면도 (mm 치수) 및 인터랙티브 3D 타워 선회 · 360° 포락도",
        right_badge="24×24 무인장 평형 해 · 360° 실시간 접지압 컨투어 연동",
    )
    combined_html = build_spread_combined_plan_and_3d_html(
        evaluation=design,
        design_input=design_input,
        unit_sys=unit_sys,
        constants=consts,
    )
    render_html_preview(combined_html, height=540)

    with st.expander(
        "📊 상세 검토 결과 (KDS 11 50 05 지반안정성 · KDS 14 20 기초판 단면 · 상·하부 배근)",
        expanded=False,
    ):
        geo_checks = [ck for ck in design.checks if ck.category == "pile"]
        cap_checks = [ck for ck in design.checks if ck.category != "pile"]
        geo_all_ok = all(ck.is_ok for ck in geo_checks)
        cap_all_ok = all(ck.is_ok for ck in cap_checks)

        sc1, sc2 = st.columns(2, gap="medium")
        with sc1:
            g_badge = '<span class="badge-pass">OK (적합)</span>' if geo_all_ok else '<span class="badge-ng">NG (초과)</span>'
            g_items = "".join(
                f"<li><b>{escape(ck.name)}:</b> D/C = <b>{ck.dc_ratio:.3f}</b> "
                f"({'OK' if ck.is_ok else 'NG'} · {escape(format_combo_label_ko(ck.governing_combo))})</li>"
                for ck in geo_checks
            )
            st.markdown(
                f'<div class="status-card"><h4><span>지반 지지력 · 전도 · 활동 검토 (KDS 11 50 05)</span>{g_badge}</h4>'
                f"<ul>{g_items}</ul></div>",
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
                f'<div class="status-card"><h4><span>기초판 전단 · 펀칭 · 휨 검토 (KDS 14 20)</span>{c_badge}</h4>'
                f"<ul>{c_items}</ul></div>",
                unsafe_allow_html=True,
            )

        st.markdown("##### ① 항목별 상세 검토 결과표")
        ck_df = pd.DataFrame([_convert_spread_check_row(ck, unit_sys) for ck in design.checks])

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

        bot_cov_lbl = (
            float(design_input.design_constraints.bottom_cover_mm)
            if design_input.design_constraints.bottom_cover_mm is not None
            else float(consts.spread_footing_design.default_bottom_cover_mm)
        )
        top_cov_lbl = (
            float(design_input.design_constraints.top_cover_mm)
            if design_input.design_constraints.top_cover_mm is not None
            else float(consts.spread_footing_design.default_top_cover_mm)
        )
        st.markdown(f"##### ② 기초판 상·하부 휨철근 산정 요약 (적용 피복: 하부 {bot_cov_lbl:.0f} mm / 상부 {top_cov_lbl:.0f} mm)")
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
                    "최소 As,min (mm²)": cap.As_min_top_x_mm2 or 0.0,
                    "설계 As (mm²)": cap.As_design_top_x_mm2,
                    "추천 배근": cap.rebar_spec_top_x,
                },
                {
                    "배근 위치": "상부 인장철근 (Y방향)",
                    f"Mu ({m_lbl})": unit_sys.kNm_to_moment(cap.Mu_top_y_kNm),
                    f"φMn,max ({m_lbl})": unit_sys.kNm_to_moment(cap.phi_Mn_max_top_y_kNm),
                    "유효깊이 d (m)": cap.d_top_m,
                    "필요 As,req (mm²)": cap.As_req_top_y_mm2,
                    "최소 As,min (mm²)": cap.As_min_top_y_mm2 or 0.0,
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
            " · ⚠️ **중앙부 ADD 보강 및 2차 판요소(FEM) 검증 권장**"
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


def render_spread_step2_results(
    snapshot: Dict[str, Any] | None,
    consts: DesignConstants,
    ng_statuses_for_helper: list[str],
) -> tuple[SpreadFootingEvaluation | None, list[tuple[str, SpreadFootingEvaluation, AutoDesignInput, UnitSystem]]]:
    """STEP 2 지내력기초 자동 최적화 Top 3 결과 비교 및 상세 검토 렌더링."""
    candidates: list[tuple[str, SpreadFootingEvaluation, AutoDesignInput, UnitSystem]] = []
    chosen_spread: SpreadFootingEvaluation | None = None

    if snapshot is None:
        st.info(
            "👆 위 STEP 0~1에서 타워 기종·허용지내력(`qa`)·마찰계수(`μ`) 및 가동·비가동 하중표를 확인한 뒤 "
            "**[🧮 지내력기초 설계 계산 실행]** 버튼을 눌러주세요."
        )
        return None, candidates

    opt_result: SpreadOptimizationResult = snapshot["opt_result"]
    snap_input: AutoDesignInput = snapshot["design_input"]
    snap_soil: SpreadSoilConfig = snapshot["soil"]
    snap_unit: UnitSystem = snapshot["unit_sys"]
    s_lbl = snap_unit.bearing_label
    qa_disp = snap_unit.kPa_to_bearing(snap_soil.allowable_bearing_kPa)

    render_section_header(
        f"지내력기초 자동 최적화 탐색 결과 — {snap_input.project_info.name}",
        right_badge="",
        step_label="STEP 2",
    )
    ok_col = "var(--color-success-text)" if opt_result.passed_count > 0 else "var(--color-danger-text)"
    ok_bg = "var(--color-success-bg)" if opt_result.passed_count > 0 else "var(--color-danger-soft)"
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
            <span>지반 조건 <b style="color:var(--color-text-primary);">{escape(snap_soil.soil_label)}</b> <span style="color:var(--color-text-muted);">(qa={qa_disp:,.1f} {escape(s_lbl)} · μ={snap_soil.friction_coeff_mu:.2f})</span></span>
            <span style="color:var(--color-border-strong);">|</span>
            <span>총 탐색 <b style="color:var(--color-text-primary);">{opt_result.total_candidates_explored:,}개</b> <span style="color:var(--color-text-muted);">(구조검토 {opt_result.structural_evaluated_count:,}개)</span></span>
            <span style="color:var(--color-border-strong);">|</span>
            <span>최대 폭 제약 <b style="color:var(--color-text-primary);">{snap_input.design_constraints.max_cap_width_m:.1f} m</b></span>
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

    if not opt_result.top_designs:
        ng_statuses_for_helper.append(opt_result.bottleneck_summary)
        st.markdown(
            f'<div class="dw-conclusion-ng">'
            f"<div>"
            f'<div style="font-size:0.78rem; font-weight:800; color:var(--color-danger-text);">지내력기초 자동 탐색 결과</div>'
            f'<div style="font-size:0.94rem; font-weight:800; color:var(--color-danger-text); margin-top:4px;">{escape(opt_result.bottleneck_summary)}</div>'
            f"</div>"
            f'<div class="dw-decision-pill-ng">유효 설계안 없음 (NG)</div>'
            f"</div>",
            unsafe_allow_html=True,
        )
        st.markdown("##### 💡 설계 제약 완화 권장 방안")
        for rec in opt_result.relaxation_recommendations:
            st.markdown(f"- {rec}")
        return None, candidates

    render_section_header(
        "구조·지반 최적 Top 3 추천 지내력기초 비교",
        right_badge="표준규격표 우선 (7.0~10.0m) · 최소 콘크리트 체적 → 최소 폭 → 최소 D/C 순",
    )
    top_df = pd.DataFrame([
        {
            "순위": f"Top {d.rank}",
            "기초판 Bx×By×H (m)": f"{d.geometry.cap_width_x_m:.2f} × {d.geometry.cap_width_y_m:.2f} × {d.geometry.cap_thickness_m:.2f}",
            "체적 (m³)": d.concrete_volume_m3,
            f"최대 접지압 ({s_lbl})": snap_unit.kPa_to_bearing(d.governing_q_max_kPa),
            "비가동 접지율 (%)": d.governing_out_service_contact_ratio * 100.0,
            "비가동 전도 FS": d.governing_out_service_fs_ot,
            "활동 FS": d.governing_fs_sliding,
            "하부 주철근": _short_rebar_spec(d.cap_result.rebar_spec_bot_x),
            "최대 D/C": d.max_dc_ratio,
        }
        for d in opt_result.top_designs
    ])
    st.dataframe(
        top_df.style.format({
            "체적 (m³)": "{:,.1f}",
            f"최대 접지압 ({s_lbl})": "{:,.1f}",
            "비가동 접지율 (%)": "{:.1f}",
            "비가동 전도 FS": "{:.2f}",
            "활동 FS": "{:.2f}",
            "최대 D/C": "{:.3f}",
        }),
        width="stretch",
        hide_index=True,
    )

    choice_labels = [
        f"Top {d.rank}: 지내력기초 {d.geometry.cap_width_x_m:.2f}×{d.geometry.cap_width_y_m:.2f}×{d.geometry.cap_thickness_m:.2f} m "
        f"(체적 {d.concrete_volume_m3:.1f}m³, q_max={snap_unit.kPa_to_bearing(d.governing_q_max_kPa):,.1f} {s_lbl}, 최대 D/C={d.max_dc_ratio:.3f})"
        for d in opt_result.top_designs
    ]
    sel_idx = st.radio(
        "상세 검토할 지내력기초 추천안을 선택하십시오:",
        options=list(range(len(choice_labels))),
        format_func=lambda i: choice_labels[i],
        horizontal=False,
        key="tc_sp_auto_top_radio",
    )
    chosen_spread = opt_result.top_designs[sel_idx]
    for d in opt_result.top_designs:
        title = (
            f"[지내력 자동 Top {d.rank}] {d.geometry.cap_width_x_m:.2f}×{d.geometry.cap_width_y_m:.2f}×{d.geometry.cap_thickness_m:.2f}m "
            f"(qa={qa_disp:,.0f} {s_lbl})"
        )
        candidates.append((title, d, snap_input, snap_unit))

    render_spread_design_detail(
        design=chosen_spread,
        design_input=snap_input,
        unit_sys=snap_unit,
        consts=consts,
        key_prefix="tc_sp_auto",
    )
    return chosen_spread, candidates


def _sp_rect_poly_df(bx_val: float, by_val: float) -> pd.DataFrame:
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


def render_spread_expert_workspace(
    design_input: AutoDesignInput | None,
    soil_cfg: SpreadSoilConfig,
    unit_sys: UnitSystem,
    consts: DesignConstants,
    state_si: Dict[str, Any],
    chosen_spread: SpreadFootingEvaluation | None,
    spread_candidates: list[tuple[str, SpreadFootingEvaluation, AutoDesignInput, UnitSystem]],
    ng_statuses_for_helper: list[str],
) -> None:
    """TAB 2 (전문가 모드 — 지내력기초): 직사각형 및 비정형 다각형(CAD 스케치패드) 수동 검증 + Phase 2 안내."""
    sub_manual, sub_midas, sub_excel = st.tabs([
        "📐 지내력기초 수동 치수 · 비정형 다각형 검증",
        "🏗️ MIDAS GEN NX 연동",
        "📥 KDS 수식 계산서 (.xlsx)",
    ])

    with sub_manual:
        if design_input is None:
            st.warning("`1. 자동 최적 설계 · 판정` 탭의 STEP 0~1 입력 조건을 먼저 유효하게 설정해 주세요.")
        else:
            if chosen_spread is not None:
                auto_sig = (
                    f"{chosen_spread.rank}|{chosen_spread.geometry.cap_width_x_m:.2f}x"
                    f"{chosen_spread.geometry.cap_width_y_m:.2f}x{chosen_spread.geometry.cap_thickness_m:.2f}|"
                    f"{chosen_spread.soil.allowable_bearing_kPa:.1f}"
                )
                if st.session_state.get("tc_sp_man_synced_sig") != auto_sig:
                    state_si["spread_man_bx"] = float(chosen_spread.geometry.cap_width_x_m)
                    state_si["spread_man_by"] = float(chosen_spread.geometry.cap_width_y_m)
                    state_si["spread_man_hc"] = float(chosen_spread.geometry.cap_thickness_m)
                    st.session_state["tc_sp_man_bx"] = float(chosen_spread.geometry.cap_width_x_m)
                    st.session_state["tc_sp_man_by"] = float(chosen_spread.geometry.cap_width_y_m)
                    st.session_state["tc_sp_man_hc"] = float(chosen_spread.geometry.cap_thickness_m)
                    st.session_state["tc_sp_cap_shape"] = "직사각형 (Bx × By)"
                    st.session_state["tc_sp_poly_df"] = _sp_rect_poly_df(
                        chosen_spread.geometry.cap_width_x_m, chosen_spread.geometry.cap_width_y_m
                    )
                    st.session_state["tc_sp_poly_ver"] = st.session_state.get("tc_sp_poly_ver", 0) + 1
                    st.session_state["tc_sp_man_synced_sig"] = auto_sig

            if "tc_sp_poly_df" not in st.session_state:
                st.session_state["tc_sp_poly_df"] = _sp_rect_poly_df(
                    float(state_si.get("spread_man_bx", 8.5)),
                    float(state_si.get("spread_man_by", 8.5)),
                )
            if "tc_sp_poly_ver" not in st.session_state:
                st.session_state["tc_sp_poly_ver"] = 0

            render_section_header(
                "지내력기초 수동 기초판 형상 · 치수 검증 (직사각형 / 비정형 다각형 CAD)",
                right_badge="0.1m 자유 치수 · CAD 점찍기 비정형 다각형 · 24×24 무인장 360° 정밀 검토",
                step_label="STEP 1",
            )
            if chosen_spread is not None:
                g_c = chosen_spread.geometry
                sc1, sc2 = st.columns([3.2, 1.3], gap="small", vertical_alignment="center")
                with sc1:
                    st.caption(
                        f"📌 현재 기본모드 선택 추천안: **Top {chosen_spread.rank} — "
                        f"{g_c.cap_width_x_m:.2f}×{g_c.cap_width_y_m:.2f}×{g_c.cap_thickness_m:.2f} m** "
                        "(전문가 모드 진입 시 자동 세팅됨)"
                    )
                with sc2:
                    if st.button("📥 기본모드 추천안 복원", width="stretch", key="tc_sp_man_restore_btn"):
                        state_si["spread_man_bx"] = float(g_c.cap_width_x_m)
                        state_si["spread_man_by"] = float(g_c.cap_width_y_m)
                        state_si["spread_man_hc"] = float(g_c.cap_thickness_m)
                        st.session_state["tc_sp_man_bx"] = float(g_c.cap_width_x_m)
                        st.session_state["tc_sp_man_by"] = float(g_c.cap_width_y_m)
                        st.session_state["tc_sp_man_hc"] = float(g_c.cap_thickness_m)
                        st.session_state["tc_sp_mast_ox"] = 0.0
                        st.session_state["tc_sp_mast_oy"] = 0.0
                        st.session_state["tc_sp_mast_ang"] = 0.0
                        st.session_state["tc_sp_cap_shape"] = "직사각형 (Bx × By)"
                        st.session_state["tc_sp_poly_df"] = _sp_rect_poly_df(g_c.cap_width_x_m, g_c.cap_width_y_m)
                        st.session_state["tc_sp_poly_ver"] += 1
                        st.rerun()

            with st.container(border=True, key="dw_step_box_tc_sp_man"):
                s_lbl = unit_sys.bearing_label
                sp_shape = st.radio(
                    "기초판 형상 선택",
                    options=["직사각형 (Bx × By)", "비정형 다각형 (CAD 그리기 · 좌표표)"],
                    horizontal=True,
                    key="tc_sp_cap_shape",
                )
                is_poly_mode = sp_shape != "직사각형 (Bx × By)"

                m1, m2, m3, m4 = st.columns(4, gap="small")
                with m1:
                    sp_bx = st.number_input(
                        "기초판 가로 Bx (m)",
                        min_value=2.0,
                        max_value=25.0,
                        value=float(st.session_state.get("tc_sp_man_bx", state_si.get("spread_man_bx", 8.5))),
                        step=0.1,
                        disabled=is_poly_mode,
                        key="tc_sp_man_bx",
                    )
                with m2:
                    sp_by = st.number_input(
                        "기초판 세로 By (m)",
                        min_value=2.0,
                        max_value=25.0,
                        value=float(st.session_state.get("tc_sp_man_by", state_si.get("spread_man_by", 8.5))),
                        step=0.1,
                        disabled=is_poly_mode,
                        key="tc_sp_man_by",
                    )
                with m3:
                    sp_hc = st.number_input(
                        "기초판 두께 H (m)",
                        min_value=0.5,
                        max_value=5.0,
                        value=float(st.session_state.get("tc_sp_man_hc", state_si.get("spread_man_hc", 1.6))),
                        step=0.1,
                        key="tc_sp_man_hc",
                    )
                with m4:
                    st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                    run_sp_man = st.button("🧮 지내력기초 수동 검증 실행", type="primary", width="stretch", key="tc_sp_man_run_btn")

                mo1, mo2, mo3 = st.columns(3, gap="small")
                with mo1:
                    sp_mast_ox = st.number_input(
                        "마스트 중심 X 편심 dx (m)",
                        min_value=-10.0,
                        max_value=10.0,
                        value=float(st.session_state.get("tc_sp_mast_ox", 0.0)),
                        step=0.1,
                        format="%.2f",
                        key="tc_sp_mast_ox",
                        help="기초판 배근 축(X·Y)은 유지한 채 마스트 설치 중심만 X축으로 이동합니다.",
                    )
                with mo2:
                    sp_mast_oy = st.number_input(
                        "마스트 중심 Y 편심 dy (m)",
                        min_value=-10.0,
                        max_value=10.0,
                        value=float(st.session_state.get("tc_sp_mast_oy", 0.0)),
                        step=0.1,
                        format="%.2f",
                        key="tc_sp_mast_oy",
                        help="기초판 배근 축(X·Y)은 유지한 채 마스트 설치 중심만 Y축으로 이동합니다.",
                    )
                with mo3:
                    sp_mast_ang = st.number_input(
                        "마스트 회전각 θ (° · 반시계)",
                        min_value=-180.0,
                        max_value=180.0,
                        value=float(st.session_state.get("tc_sp_mast_ang", 0.0)),
                        step=5.0,
                        format="%.1f",
                        key="tc_sp_mast_ang",
                        help="기초판 X축(주철근 방향) 대비 마스트의 설치 회전각(°)입니다. Phase 2 MIDAS 연동 시 회전된 4개 픽싱앵글 절점에 등가 우력이 자동 재하됩니다.",
                    )

                state_si["spread_man_bx"] = float(sp_bx)
                state_si["spread_man_by"] = float(sp_by)
                state_si["spread_man_hc"] = float(sp_hc)
                qa_disp_man = unit_sys.kPa_to_bearing(soil_cfg.allowable_bearing_kPa)
                st.caption(
                    f"적용 지반조건: **{soil_cfg.soil_label}** · 허용지내력 `qa = {qa_disp_man:,.1f} {s_lbl}` (할증 없음) · "
                    f"마찰계수 `μ = {soil_cfg.friction_coeff_mu:.2f}` · 부력={'반영' if soil_cfg.apply_buoyancy else '미반영'}"
                )

                edited_sp_poly_df: pd.DataFrame | None = None
                if is_poly_mode:
                    st.markdown("---")
                    mx_sp, my_sp = design_input.crane_loads.effective_mast_dims_m()
                    cur_poly_df = st.session_state["tc_sp_poly_df"].dropna(subset=["x_m", "y_m"])
                    init_poly_pts = [(float(r["x_m"]), float(r["y_m"])) for _, r in cur_poly_df.iterrows()]
                    if len(init_poly_pts) < 3:
                        init_poly_pts = [
                            (-0.5 * sp_bx, -0.5 * sp_by),
                            (0.5 * sp_bx, -0.5 * sp_by),
                            (0.5 * sp_bx, 0.5 * sp_by),
                            (-0.5 * sp_bx, 0.5 * sp_by),
                        ]

                    st.markdown(
                        f"**🎨 비정형 지내력기초 미니 CAD 스케치패드** "
                        f"(기초 원점 = `0, 0` · 마스트 중심 `({sp_mast_ox:+.2f}, {sp_mast_oy:+.2f}) m`, `{sp_mast_ang:+.1f}°`)"
                    )
                    st.caption(
                        "💡 격자 스냅·직교(ON) 상태로 클릭하여 꼭짓점을 찍고 시작점(초록 원)을 클릭하거나 "
                        "**[✅ 기초판 형상 반영]**을 누르면 아래 꼭짓점 좌표표에 즉시 이관됩니다."
                    )
                    cad_res = render_cad_polygon_sketchpad(
                        init_polygon=init_poly_pts,
                        piles_payload=[],
                        mast_wx_m=mx_sp,
                        mast_wy_m=my_sp,
                        bx_ref_m=float(sp_bx),
                        by_ref_m=float(sp_by),
                        h_cap_m=float(sp_hc),
                        allow_piles=False,
                        mast_offset_x_m=float(sp_mast_ox),
                        mast_offset_y_m=float(sp_mast_oy),
                        mast_angle_deg=float(sp_mast_ang),
                        key="tc_sp_cad_sketch",
                    )
                    if cad_res is not None:
                        new_poly_pts, _ = cad_res
                        st.session_state["tc_sp_poly_df"] = pd.DataFrame(
                            [{"선택": False, "x_m": p[0], "y_m": p[1]} for p in new_poly_pts]
                        )
                        st.session_state["tc_sp_poly_ver"] += 1
                        st.toast(f"✅ CAD 스케치 기초판({len(new_poly_pts)}각형)이 좌표표에 반영되었습니다!", icon="📐")
                        st.rerun()

                    pb_h1, pb_b1, pb_b2, pb_b3 = st.columns([2.2, 0.9, 0.9, 1.0], gap="small", vertical_alignment="center")
                    with pb_h1:
                        st.markdown("**📐 기초판 외곽 꼭짓점 좌표표 (시계/반시계 순서 · m)**")
                    with pb_b1:
                        sp_add_v_btn = st.button("➕ 꼭짓점 추가", width="stretch", key="tc_sp_poly_add_btn")
                    with pb_b2:
                        sp_del_v_btn = st.button("🗑️ 선택 삭제", width="stretch", key="tc_sp_poly_del_btn")
                    with pb_b3:
                        sp_rst_v_btn = st.button("⬜ 직사각형 초기화", width="stretch", key="tc_sp_poly_rst_btn")

                    edited_sp_poly_df = st.data_editor(
                        st.session_state["tc_sp_poly_df"],
                        num_rows="dynamic",
                        width="stretch",
                        column_config={
                            "선택": st.column_config.CheckboxColumn("삭제선택", width="small"),
                            "x_m": st.column_config.NumberColumn("X 좌표 (m)", step=0.1, format="%.3f"),
                            "y_m": st.column_config.NumberColumn("Y 좌표 (m)", step=0.1, format="%.3f"),
                        },
                        key=f"tc_sp_poly_editor_{st.session_state['tc_sp_poly_ver']}",
                    )
                    if sp_add_v_btn:
                        cur_p = edited_sp_poly_df.copy()
                        if "선택" not in cur_p.columns:
                            cur_p.insert(0, "선택", False)
                        cur_p["선택"] = cur_p["선택"].fillna(False).astype(bool)
                        st.session_state["tc_sp_poly_df"] = pd.concat(
                            [cur_p, pd.DataFrame([{"선택": False, "x_m": 0.0, "y_m": 0.0}])], ignore_index=True
                        )
                        st.session_state["tc_sp_poly_ver"] += 1
                        st.rerun()
                    if sp_del_v_btn:
                        cur_p = edited_sp_poly_df.copy().reset_index(drop=True)
                        sel_m = cur_p["선택"].fillna(False).astype(bool) if "선택" in cur_p.columns else pd.Series([False] * len(cur_p))
                        kept_p = cur_p.loc[~sel_m].reset_index(drop=True) if sel_m.any() else cur_p.iloc[:-1].reset_index(drop=True)
                        if len(kept_p) < 3:
                            st.warning("다각형 기초판은 최소 3개 이상의 꼭짓점이 필요합니다.")
                        else:
                            kept_p["선택"] = False
                            st.session_state["tc_sp_poly_df"] = kept_p
                            st.session_state["tc_sp_poly_ver"] += 1
                            st.rerun()
                    if sp_rst_v_btn:
                        st.session_state["tc_sp_poly_df"] = _sp_rect_poly_df(float(sp_bx), float(sp_by))
                        st.session_state["tc_sp_poly_ver"] += 1
                        st.rerun()

                    preview_p = edited_sp_poly_df.dropna(subset=["x_m", "y_m"])
                    if len(preview_p) >= 3:
                        pts_prev = [(float(r["x_m"]), float(r["y_m"])) for _, r in preview_p.iterrows()]
                        p_area, p_cx, p_cy = polygon_area_and_centroid(pts_prev)
                        if p_area > 0.5:
                            st.caption(
                                f"📐 다각형 면적: **{p_area:.2f} m²** · 체적: **{p_area * sp_hc:.2f} m³** · "
                                f"실제 도심: `({p_cx:+.3f}, {p_cy:+.3f}) m` (무인장 평형 해에 도심 편심 자동 반영)"
                            )

                # 인접 건물 기둥 추가 축하중 (일체화 기초 선택 입력)
                if "tc_sp_extra_cols_df" not in st.session_state:
                    st.session_state["tc_sp_extra_cols_df"] = pd.DataFrame(columns=["선택", "label", "x_m", "y_m", "P_user"])
                if "tc_sp_extra_cols_ver" not in st.session_state:
                    st.session_state["tc_sp_extra_cols_ver"] = 0
                if "선택" not in st.session_state["tc_sp_extra_cols_df"].columns:
                    st.session_state["tc_sp_extra_cols_df"].insert(0, "선택", False)

                has_sp_ec = len(st.session_state["tc_sp_extra_cols_df"]) > 0
                with st.expander(
                    f"🏢 인접 건물 기둥 추가 축하중 ({len(st.session_state['tc_sp_extra_cols_df'])}개소 · 일체화 기초 검토 시 선택 입력)",
                    expanded=has_sp_ec,
                ):
                    f_lbl_man = unit_sys.force_label
                    ec_h1, ec_b1, ec_b2 = st.columns([2.8, 1.0, 1.1], gap="small", vertical_alignment="center")
                    with ec_h1:
                        st.caption(
                            f"💡 지반 접지압·단면은 기둥하중 동시작용, 들뜸(0.9D)은 시공 초기 미작용으로 자동 포락됩니다 (단위: `{f_lbl_man}`)."
                        )
                    with ec_b1:
                        sp_add_col_btn = st.button("➕ 기둥 추가", width="stretch", key="tc_sp_add_col_btn")
                    with ec_b2:
                        sp_del_col_btn = st.button(
                            "🗑️ 선택 삭제", width="stretch", disabled=not has_sp_ec, key="tc_sp_del_col_btn"
                        )
                    edited_sp_cols = st.data_editor(
                        st.session_state["tc_sp_extra_cols_df"],
                        num_rows="dynamic",
                        width="stretch",
                        column_config={
                            "선택": st.column_config.CheckboxColumn("삭제선택", width="small"),
                            "label": st.column_config.TextColumn("기둥명", width="small"),
                            "x_m": st.column_config.NumberColumn("X 좌표 (m)", step=0.1, format="%.3f"),
                            "y_m": st.column_config.NumberColumn("Y 좌표 (m)", step=0.1, format="%.3f"),
                            "P_user": st.column_config.NumberColumn(f"사용 축하중 P ({f_lbl_man})", min_value=0.0, step=10.0, format="%.1f"),
                        },
                        key=f"tc_sp_extra_cols_editor_{st.session_state['tc_sp_extra_cols_ver']}",
                    )
                    if sp_add_col_btn:
                        cur_ec = edited_sp_cols.copy()
                        if "선택" not in cur_ec.columns:
                            cur_ec.insert(0, "선택", False)
                        cur_ec["선택"] = cur_ec["선택"].fillna(False).astype(bool)
                        new_ec = pd.DataFrame([{
                            "선택": False,
                            "label": f"C{len(cur_ec) + 1}",
                            "x_m": -2.5,
                            "y_m": -2.0,
                            "P_user": round(unit_sys.kN_to_force(500.0), 1),
                        }])
                        st.session_state["tc_sp_extra_cols_df"] = pd.concat([cur_ec, new_ec], ignore_index=True)
                        st.session_state["tc_sp_extra_cols_ver"] += 1
                        st.rerun()
                    if sp_del_col_btn:
                        cur_ec = edited_sp_cols.copy().reset_index(drop=True)
                        sel_ec = cur_ec["선택"].fillna(False).astype(bool) if "선택" in cur_ec.columns else pd.Series([False] * len(cur_ec))
                        kept_ec = cur_ec.loc[~sel_ec].reset_index(drop=True) if sel_ec.any() else cur_ec.iloc[:-1].reset_index(drop=True)
                        if "선택" in kept_ec.columns:
                            kept_ec["선택"] = False
                        st.session_state["tc_sp_extra_cols_df"] = kept_ec
                        st.session_state["tc_sp_extra_cols_ver"] += 1
                        st.rerun()

            if run_sp_man:
                poly_pts_arg: list[tuple[float, float]] | None = None
                eff_bx_man = float(sp_bx)
                eff_by_man = float(sp_by)
                poly_valid = True
                if is_poly_mode and edited_sp_poly_df is not None:
                    clean_poly = edited_sp_poly_df.dropna(subset=["x_m", "y_m"])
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
                            preserved_p = clean_poly.copy().reset_index(drop=True)
                            preserved_p["선택"] = False
                            st.session_state["tc_sp_poly_df"] = preserved_p

                if poly_valid:
                    extra_cols: list[ExtraColumnLoad] = []
                    if edited_sp_cols is not None and not edited_sp_cols.empty:
                        clean_ec = edited_sp_cols.dropna(subset=["x_m", "y_m", "P_user"])
                        preserved_ec = clean_ec.copy().reset_index(drop=True)
                        preserved_ec["선택"] = False
                        st.session_state["tc_sp_extra_cols_df"] = preserved_ec
                        for idx_c, (_, rc) in enumerate(clean_ec.iterrows(), start=1):
                            p_kN = unit_sys.force_to_kN(max(0.0, float(rc["P_user"])))
                            if p_kN > 1e-6:
                                extra_cols.append(
                                    ExtraColumnLoad(
                                        label=str(rc.get("label") or f"C{idx_c}").strip(),
                                        x_m=float(rc["x_m"]),
                                        y_m=float(rc["y_m"]),
                                        P_service_kN=p_kN,
                                    )
                                )
                    else:
                        st.session_state["tc_sp_extra_cols_df"] = pd.DataFrame(
                            columns=["선택", "label", "x_m", "y_m", "P_user"]
                        )

                    geom_man = SpreadFootingGeometry(
                        cap_width_x_m=eff_bx_man,
                        cap_width_y_m=eff_by_man,
                        cap_thickness_m=float(sp_hc),
                        cap_polygon_xy_m=poly_pts_arg,
                        extra_column_loads=extra_cols,
                        mast_offset_x_m=float(sp_mast_ox),
                        mast_offset_y_m=float(sp_mast_oy),
                        mast_angle_deg=float(sp_mast_ang),
                    )
                    with st.spinner("지내력기초 360° 무인장 평형 해석 및 KDS 단면 검토 중..."):
                        man_ev = evaluate_spread_footing(
                            design_input=design_input,
                            soil=soil_cfg,
                            geometry=geom_man,
                            constants=consts,
                            fast_mode=False,
                        )
                    st.session_state["tc_sp_manual_snapshot"] = {
                        "eval": man_ev,
                        "design_input": design_input,
                        "unit_sys": unit_sys,
                    }

            man_snap = st.session_state.get("tc_sp_manual_snapshot")
            if man_snap is not None:
                man_ev: SpreadFootingEvaluation = man_snap["eval"]
                if not man_ev.is_all_ok:
                    ng_statuses_for_helper.extend(man_ev.failed_reasons)
                shape_tag = (
                    f"비정형 {man_ev.geometry.cap_area_m2:.1f}m²"
                    if man_ev.geometry.is_irregular_cap
                    else f"{man_ev.geometry.cap_width_x_m:.2f}×{man_ev.geometry.cap_width_y_m:.2f}"
                )
                mast_tag = (
                    f" · 마스트({man_ev.geometry.mast_offset_x_m:+.2f},{man_ev.geometry.mast_offset_y_m:+.2f}m/{man_ev.geometry.mast_angle_deg:+.0f}°)"
                    if man_ev.geometry.has_mast_ecc_or_rotation
                    else ""
                )
                man_title = (
                    f"[지내력 수동 검증안] {shape_tag}×{man_ev.geometry.cap_thickness_m:.2f}m{mast_tag} "
                    f"(qa={man_snap['unit_sys'].kPa_to_bearing(man_ev.soil.allowable_bearing_kPa):,.0f} {man_snap['unit_sys'].bearing_label})"
                )
                spread_candidates.append((man_title, man_ev, man_snap["design_input"], man_snap["unit_sys"]))
                render_spread_design_detail(
                    design=man_ev,
                    design_input=man_snap["design_input"],
                    unit_sys=man_snap["unit_sys"],
                    consts=consts,
                    key_prefix="tc_sp_man",
                )
            else:
                st.info("기초판 형상·치수를 확인한 뒤 **[🧮 지내력기초 수동 검증 실행]** 버튼을 눌러주세요.")

    with sub_excel:
        render_section_header(
            "지내력기초 KDS 실시간 수식 구조계산서 (.xlsx) 다운로드",
            right_badge="KDS 11 50 05 편심·전도·활동 + KDS 14 20 1·2방향 전단·상하부 휨 `=` 수식 포함",
        )
        if not spread_candidates:
            st.info("📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 지내력기초 설계 계산 실행]** (또는 `📐 수동 치수 검증`)을 실행해 주세요.")
        else:
            ex_idx = st.selectbox(
                "엑셀(.xlsx) 수식 계산서로 내보낼 지내력기초 설계안 선택",
                options=list(range(len(spread_candidates))),
                format_func=lambda i: spread_candidates[i][0],
                key="tc_sp_expert_excel_sel",
            )
            _, ex_eval, ex_input, ex_unit = spread_candidates[ex_idx]
            ex_g = ex_eval.geometry
            sp_snap = st.session_state.get("tc_sp_auto_snapshot")
            ex_opt = sp_snap["opt_result"] if (sp_snap and ex_eval.rank is not None) else None
            xlsx_bytes = generate_spread_excel_report(
                design_input=ex_input,
                evaluation=ex_eval,
                opt_result=ex_opt,
                constants=consts,
                unit_sys=ex_unit,
            )
            st.download_button(
                label=f"📥 지내력기초 KDS 수식 계산서 다운로드 (.xlsx | {ex_unit.force}/{ex_unit.dist})",
                data=xlsx_bytes,
                file_name=f"TC_Spread_Footing_KDS_{ex_g.cap_width_x_m:.1f}x{ex_g.cap_thickness_m:.1f}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="tc_sp_expert_excel_dl",
                type="primary",
            )
            st.caption(
                "💡 파란색 셀은 엑셀 `=` 수식(자중, 유효깊이, 편심, 전도/활동 안전율, 주축 접지압, 1·2방향 전단 `ks·kbo·vc`, "
                "휨 `As,req·As,min·φMn` 및 `OK/NG` 판정)으로 구성되어 있어 셀 클릭 시 계산식을 직접 검증할 수 있습니다."
            )

    with sub_midas:
        midas_cands = list(spread_candidates)
        man_res_m = st.session_state.get("tc_sp_manual_result")
        if man_res_m is not None:
            m_ev = man_res_m["eval"]
            m_g = m_ev.geometry
            m_lbl_tag = "비정형 수동" if m_g.is_irregular_cap else "수동"
            midas_cands.insert(
                0,
                (
                    f"[지내력 {m_lbl_tag}] {m_g.cap_width_x_m:.2f}×{m_g.cap_width_y_m:.2f}×{m_g.cap_thickness_m:.2f}m",
                    m_ev,
                    man_res_m["input"],
                    man_res_m["unit"],
                ),
            )
        if not midas_cands:
            st.info(
                "📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 지내력기초 설계 계산 실행]** "
                "(또는 `📐 수동 치수 · 비정형 다각형 검증`)을 실행해 주세요."
            )
        else:
            render_section_header(
                "연동 대상 지내력기초 설계안 · 지반스프링(kv) 및 Plate 메쉬 설정",
                right_badge="압축전담 무인장(COMP, Dz-) · 비정형 다각형 자동 메쉬 지원",
                step_label="STEP 1",
            )
            with st.container(border=True, key="dw_step_box_tc_sp_midas_1"):
                mc_sel1, mc_sel2 = st.columns([2.2, 1.3], gap="small")
                with mc_sel1:
                    sel_m_idx = st.selectbox(
                        "MIDAS GEN NX로 전송할 지내력기초 검토안 선택",
                        options=list(range(len(midas_cands))),
                        format_func=lambda i: midas_cands[i][0],
                        key="tc_sp_midas_cand_sel",
                    )
                _, m_eval, m_input, m_unit = midas_cands[sel_m_idx]
                m_geom = m_eval.geometry
                m_soil = m_eval.soil
                def_kv = default_spread_kv_kN_per_m3(m_soil.allowable_bearing_kPa)

                # 대상 지반 qa가 바뀌면 기본 kv 추천값 갱신
                if st.session_state.get("tc_sp_midas_last_qa") != round(m_soil.allowable_bearing_kPa, 2):
                    st.session_state["tc_sp_midas_last_qa"] = round(m_soil.allowable_bearing_kPa, 2)
                    st.session_state["tc_sp_midas_kv_in"] = float(def_kv)

                with mc_sel2:
                    sp_type_choice = st.radio(
                        "연직 지반스프링 거동 타입",
                        options=["COMP", "LINEAR"],
                        index=0,
                        format_func=lambda v: "압축전담 무인장 (COMP, 권장)" if v == "COMP" else "선형 탄성 (LINEAR)",
                        horizontal=True,
                        key="tc_sp_midas_sp_type",
                        help="COMP: 들뜸 발생 시 인장력을 0으로 해제(Dz-)하며, 비선형 정합을 위해 자중+크레인 동시 재하 정적 케이스를 자동 생성합니다.",
                    )

                ms1, ms2, ms3, ms4 = st.columns([1.15, 0.95, 0.95, 1.35], gap="small")
                with ms1:
                    kv_val = st.number_input(
                        "연직 지반반력계수 kv (kN/m³)",
                        min_value=1000.0,
                        max_value=500000.0,
                        value=float(st.session_state.get("tc_sp_midas_kv_in", def_kv)),
                        step=1000.0,
                        format="%.0f",
                        key="tc_sp_midas_kv_in",
                        help=f"Bowles(1996) 근사 추천값: 120 × qa({m_soil.allowable_bearing_kPa:,.0f}) = {def_kv:,.0f} kN/m³. 지반조사보고서 값이 있으면 직접 입력하세요.",
                    )
                with ms2:
                    kh_ratio = st.number_input(
                        "수평 스프링 비율 (kh / kv)",
                        min_value=0.05,
                        max_value=1.00,
                        value=0.25,
                        step=0.05,
                        format="%.2f",
                        key="tc_sp_midas_kh_ratio",
                        help="수평력(H)·비틀림(Mt) 작용 시 기초판 강체 이동·회전 특이점(Singularity) 방지용 수평 전단 스프링 비율입니다.",
                    )
                with ms3:
                    mesh_sz = st.number_input(
                        "Plate 메쉬 목표 간격 (m)",
                        min_value=0.30,
                        max_value=1.20,
                        value=0.50,
                        step=0.10,
                        format="%.2f",
                        key="tc_sp_midas_mesh_sz",
                        help="간격이 작을수록 접지압·판모멘트 정밀도가 높아지나 절점/요소 수가 증가합니다. (권장 0.50 m)",
                    )
                with ms4:
                    needs_8dir = bool(
                        m_geom.is_irregular_cap
                        or m_geom.extra_column_loads
                        or m_geom.has_mast_ecc_or_rotation
                    )
                    cand_dir_sig = (
                        f"{sel_m_idx}|{m_geom.is_irregular_cap}|{len(m_geom.extra_column_loads)}|"
                        f"{m_geom.mast_offset_x_m:.3f}|{m_geom.mast_offset_y_m:.3f}|{m_geom.mast_angle_deg:.2f}"
                    )
                    if st.session_state.get("tc_sp_midas_dir_sig") != cand_dir_sig:
                        st.session_state["tc_sp_midas_dir_sig"] = cand_dir_sig
                        st.session_state["tc_sp_midas_ang_mode"] = "8dir" if needs_8dir else "2dir"
                    ang_mode_choice = st.radio(
                        "재하 방향 케이스",
                        options=["2dir", "8dir"],
                        format_func=lambda v: "2방위 (0°·45°)" if v == "2dir" else "8방위 (0°~315° 전방위)",
                        horizontal=True,
                        key="tc_sp_midas_ang_mode",
                        help="대칭 직사각형은 2방위(0°·45°)로 충분하며, 비정형 다각형(L자 등)·인접 기둥·마스트 편심/회전 시 8방위(45° 간격 전방위)를 권장합니다.",
                    )

                dir_note = (
                    "8방위(0°/45°/90°/135°/180°/225°/270°/315°) 비대칭 전방위 동시 재하"
                    if ang_mode_choice == "8dir"
                    else "2방위(0°/45°) 대칭 표준 동시 재하"
                )
                st.caption(
                    f"📌 **Bowles 추천 kv = {def_kv:,.0f} kN/m³** (`120 × qa`) · **{dir_note}** · "
                    f"각 절점의 실제 지배면적 $A_i = \\sum A_e / 4$에 $k_v$를 곱해 `/db/NSPR` 스프링 강성을 자동 산정하며, "
                    f"단일 절점 집중모멘트 특이점 방지를 위해 **마스트 4개 모서리(픽싱앵글 위치) 등가 우력 분산(`/db/CNLD`) + 자중(`/db/BODF`) 동시 재하 정적 케이스(`/db/STLD`)**를 자동 생성합니다."
                )

            spread_m_cfg = SpreadMidasConfig(
                kv_kN_per_m3=float(kv_val),
                kh_ratio_of_kv=float(kh_ratio),
                spring_type=sp_type_choice,
                mesh_size_m=float(mesh_sz),
                load_angle_mode=ang_mode_choice,
            )

            render_section_header(
                "MIDAS GEN NX API 연결 및 모델 전송 / Dry-Run",
                right_badge=".env 자동 로드 및 화면 직접 키 입력 지원",
                step_label="STEP 2",
            )
            with st.container(border=False, key="dw_step_box_tc_sp_midas_2"):
                env_adapter = MidasGenNxAdapter(constants=consts)
                default_url = env_adapter.base_url or "https://moa-engineers.midasit.com:443/gen"
                default_key = env_adapter.api_key if env_adapter.is_live_configured else ""

                col_api1, col_api2, col_api3 = st.columns([1.15, 1.35, 1.15], gap="small")
                with col_api1:
                    ui_base_url = st.text_input(
                        "MIDAS Base URL",
                        value=st.session_state.get("tc_midas_ui_base_url", default_url),
                        key="tc_sp_midas_base_url_in",
                    )
                    st.session_state["tc_midas_ui_base_url"] = ui_base_url.strip()
                with col_api2:
                    ui_api_key = st.text_input(
                        "MAPI-Key (GEN NX → Apps → API Settings)",
                        value=st.session_state.get("tc_midas_ui_api_key", default_key),
                        type="password",
                        placeholder="영문/숫자 MAPI-Key 붙여넣기",
                        key="tc_sp_midas_api_key_in",
                    )
                    st.session_state["tc_midas_ui_api_key"] = ui_api_key.strip()
                with col_api3:
                    def_save_win = f"C:\\Users\\Public\\Documents\\tc_spread_{m_geom.cap_width_x_m:.1f}x{m_geom.cap_width_y_m:.1f}.mgbx"
                    ui_save_path = st.text_input(
                        "PC 모델 저장 경로 (.mgbx)",
                        value=st.session_state.get("tc_sp_midas_save_path", def_save_win),
                        key="tc_sp_midas_save_path_in",
                        help="MIDAS GEN NX가 실행 중인 Windows PC에 존재하는 폴더 경로를 입력하세요.",
                    )
                    st.session_state["tc_sp_midas_save_path"] = ui_save_path.strip()

                adapter = MidasGenNxAdapter(
                    base_url=st.session_state["tc_midas_ui_base_url"],
                    api_key=st.session_state["tc_midas_ui_api_key"],
                    constants=consts,
                )
                bundle = adapter.build_spread_model_bundle(
                    design_input=m_input,
                    evaluation=m_eval,
                    unit_sys=m_unit,
                    spread_config=spread_m_cfg,
                    save_file_path=st.session_state["tc_sp_midas_save_path"],
                )

                mk1, mk2, mk3, mk4 = st.columns(4, gap="small")
                with mk1:
                    _render_kpi_card("MIDAS 단위계 (/db/UNIT)", f"{m_unit.force} / {m_unit.dist}", "자동 단위 매핑")
                with mk2:
                    _render_kpi_card(
                        "생성 메쉬 (절점 / Plate)",
                        f"{len(bundle.footing_node_ids)} / {len(bundle.cap_plate_elem_ids)}",
                        f"유효면적 {bundle.total_area_m2:.1f} m² · H={m_geom.cap_thickness_m:.2f}m",
                        foot_color="var(--color-brand-primary)",
                    )
                with mk3:
                    _render_kpi_card(
                        "지반스프링 (/db/NSPR)",
                        f"{spread_m_cfg.spring_type} (Dz-)" if spread_m_cfg.spring_type == "COMP" else "LINEAR",
                        f"kv={spread_m_cfg.kv_kN_per_m3:,.0f} kN/m³ · kh/kv={spread_m_cfg.kh_ratio_of_kv:.2f}",
                    )
                with mk4:
                    _render_kpi_card(
                        "API 스텝 / 동시 하중케이스",
                        f"{len(bundle.steps)} 스텝",
                        f"사용 {len(bundle.service_lc_names)} + 계수 {len(bundle.ultimate_lc_names)}건",
                    )

                col_test, col_live, col_dl = st.columns(3, gap="small")
                with col_test:
                    if st.button(
                        "🔌 GEN NX 연결 테스트",
                        width="stretch",
                        disabled=not adapter.is_live_configured,
                        key="tc_sp_midas_ping_btn",
                    ):
                        ok_ping, msg_ping = adapter.test_connection()
                        if ok_ping:
                            st.success(msg_ping)
                        else:
                            st.error(msg_ping)

                live_tables_key = f"tc_sp_midas_live_tables_{sel_m_idx}"
                with col_live:
                    if st.button(
                        "🚀 MIDAS 모델 생성 및 해석 실행",
                        type="primary",
                        width="stretch",
                        disabled=not adapter.is_live_configured,
                        key="tc_sp_midas_live_btn",
                    ):
                        try:
                            with st.spinner("MIDAS GEN NX REST API 지내력기초 모델 생성(.mgbx 저장) 및 해석 실행 중..."):
                                live_out = adapter.execute_live_workflow(bundle)
                            st.session_state[live_tables_key] = live_out["table_responses"]
                            st.success(f"MIDAS GEN NX 지내력기초 해석 완료 ({len(live_out['step_logs'])}개 API 호출 성공)")
                        except Exception as exc:
                            st.error(f"MIDAS GEN NX API 통신 오류: {exc}")

                with col_dl:
                    dry_run_json = bundle.to_dry_run_json(indent=2)
                    st.download_button(
                        label="📦 JSON Dry-Run 다운로드",
                        data=dry_run_json.encode("utf-8"),
                        file_name=f"MIDAS_GEN_NX_Spread_{m_geom.cap_width_x_m:.1f}x{m_geom.cap_width_y_m:.1f}_{m_unit.force}_{m_unit.dist}.json",
                        mime="application/json",
                        width="stretch",
                        key="tc_sp_midas_dryrun_dl",
                    )

                with st.expander("📋 생성된 REST API 단계별 요청 페이로드 미리보기 (Dry-Run)", expanded=False):
                    step_df = pd.DataFrame([
                        {"순서": s.step_no, "Method": s.method, "Endpoint": s.endpoint, "설명": s.description}
                        for s in bundle.steps
                    ])
                    st.dataframe(step_df, width="stretch", hide_index=True)

            render_section_header(
                "Phase 1 (강체 2D 무인장 평형 해) vs Phase 2 (MIDAS Plate+Spring FEM) 비교",
                right_badge="/post/TABLE (DISPLACEMENTG → q=kv·δz 역산 · PLATEFORCEUL 휨모멘트)",
                step_label="STEP 3",
            )
            with st.container(border=False, key="dw_step_box_tc_sp_midas_3"):
                live_tables = st.session_state.get(live_tables_key, {})
                disp_resp = live_tables.get("DISPLACEMENTG")
                pf_resp = live_tables.get("PLATEFORCEUL")

                with st.expander("🔍 오프라인 /post/TABLE 응답 JSON 업로드로 비교 테이블 검증 (선택)", expanded=False):
                    up_c1, up_c2 = st.columns(2, gap="small")
                    with up_c1:
                        up_disp = st.file_uploader("DISPLACEMENTG 응답 JSON", type=["json"], key="tc_sp_up_disp")
                        if up_disp is not None:
                            try:
                                disp_resp = json.loads(up_disp.getvalue().decode("utf-8"))
                            except Exception as exc:
                                st.error(f"DISPLACEMENTG JSON 파싱 오류: {exc}")
                    with up_c2:
                        up_pf = st.file_uploader("PLATEFORCEUL 응답 JSON", type=["json"], key="tc_sp_up_pf")
                        if up_pf is not None:
                            try:
                                pf_resp = json.loads(up_pf.getvalue().decode("utf-8"))
                            except Exception as exc:
                                st.error(f"PLATEFORCEUL JSON 파싱 오류: {exc}")

                use_wa = st.checkbox(
                    "Wood-Armer 비틀림 모멘트(|Mxy|) 합산 적용 (권장: Mu* = M ± |Mxy|)",
                    value=True,
                    key="tc_sp_midas_wood_armer",
                )
                comp_df = build_spread_phase1_vs_midas_comparison(
                    evaluation=m_eval,
                    kv_kN_per_m3=spread_m_cfg.kv_kN_per_m3,
                    node_tributary_areas_m2=bundle.node_tributary_areas_m2,
                    unit_sys=m_unit,
                    displacement_resp=disp_resp,
                    plateforce_resp=pf_resp,
                    elem_centers_xy_m=bundle.elem_centers_xy_m,
                    mast_dims_xy_m=m_input.crane_loads.effective_mast_dims_m(),
                    use_wood_armer=use_wa,
                )
                st.dataframe(comp_df, width="stretch", hide_index=True)
                st.caption(
                    "💡 단위폭 최대 휨모멘트(`Mu/m`)는 **KDS 14 20 70 (4.2.2.1) 기초판 유효폭(단변길이) 설계대 단면 평균** 기준으로 "
                    "Phase 1(강체 평형 해)과 Phase 2(MIDAS Plate+Spring `PLATEFORCEUL` 설계대 적분 평균)가 동일 물리량으로 비교됩니다."
                )

                st.markdown("##### ② 2차 FEM 판요소(`PLATEFORCEUL`) 기반 KDS 유효 설계대 휨철근 · 보강근(ADD) 자동 산정")
                fem_rebar_df, fem_rebar_sum = evaluate_spread_fem_add_rebar(
                    design_input=m_input,
                    evaluation=m_eval,
                    plateforce_resp=pf_resp,
                    elem_centers_xy_m=bundle.elem_centers_xy_m,
                    unit_sys=m_unit,
                    constants=consts,
                    use_wood_armer=use_wa,
                )
                if fem_rebar_sum["has_results"]:
                    pf_mode_txt = fem_rebar_sum.get("pf_filter_mode", "")
                    if pf_mode_txt:
                        st.caption(f"🔎 `PLATEFORCEUL` 추출 기준: **{pf_mode_txt}**")
                    if fem_rebar_sum["any_add_needed"]:
                        rec_lines = "  \n".join(f"- {r}" for r in fem_rebar_sum["add_recommendations"])
                        st.warning(f"⚠️ **2차 FEM 국부 모멘트 집중 — 보강근(ADD) 추가 권장:**  \n{rec_lines}")
                    else:
                        st.success("✅ **2차 FEM 판요소(`PLATEFORCEUL`) 검토 결과:** 전 영역(중앙 주열대 포함)에서 Phase 1 기본 배근으로 충분합니다 (ADD 보강 불필요).")
                st.dataframe(fem_rebar_df, width="stretch", hide_index=True)

                # ③ MIDAS GEN NX 2차 FEM 컨투어 실시간 미리보기 및 [4. 구조검토의견서] 자동 연동
                if disp_resp is not None or pf_resp is not None:
                    midas_ctx = build_spread_midas_report_context(
                        design_input=m_input,
                        evaluation=m_eval,
                        bundle=bundle,
                        displacement_resp=disp_resp,
                        plateforce_resp=pf_resp,
                        unit_sys=m_unit,
                        constants=consts,
                        use_wood_armer=use_wa,
                    )
                    if midas_ctx.get("has_results"):
                        ctx_store = st.session_state.setdefault("tc_sp_midas_verified_ctx", {})
                        ctx_store[_spread_midas_geom_sig(m_eval)] = midas_ctx
                        c_data_live = midas_ctx["contour_data"]
                        avail_angs_live: list[int] = [int(a) for a in (c_data_live.get("available_angles_deg") or [])]
                        gov_ang_live = c_data_live.get("gov_angle_deg")

                        st.markdown("##### ③ MIDAS GEN NX 해석 컨투어 미리보기 (접지압 · 상/하부 휨모멘트)")
                        ct_mode_arg = "envelope"
                        ct_ang_arg: int | None = None
                        if avail_angs_live:
                            n_a_lbl = f"{len(avail_angs_live)}방위"
                            mc_m1, mc_m2 = st.columns([1.8, 1.2], gap="small")
                            with mc_m1:
                                mode_opt = st.radio(
                                    "컨투어 표시 기준",
                                    options=[f"전 방위 포락 ({n_a_lbl} 최대값 중첩)", "방위별 개별 분포 (단일 선회각)"],
                                    horizontal=True,
                                    key=f"tc_sp_ct_mode_{sel_m_idx}",
                                    label_visibility="collapsed",
                                )
                            if mode_opt.startswith("방위별"):
                                ct_mode_arg = "angle"
                                def_idx = avail_angs_live.index(int(gov_ang_live)) if (gov_ang_live is not None and int(gov_ang_live) in avail_angs_live) else 0
                                with mc_m2:
                                    ct_ang_arg = st.selectbox(
                                        "선회각 선택 (θ)",
                                        options=avail_angs_live,
                                        index=def_idx,
                                        format_func=lambda a: f"선회각 θ = {a}°{' (지배)' if (gov_ang_live is not None and a == int(gov_ang_live)) else ''}",
                                        key=f"tc_sp_ct_ang_{sel_m_idx}",
                                        label_visibility="collapsed",
                                    )

                        svgs_live = build_spread_midas_contour_pack_svgs(
                            evaluation=m_eval,
                            design_input=m_input,
                            contour_data=c_data_live,
                            unit_sys=m_unit,
                            mode=ct_mode_arg,
                            angle_deg=ct_ang_arg,
                            svg_width=340,
                            svg_height=345,
                            uid_prefix=f"tc_sp_live_{sel_m_idx}_{ct_mode_arg}_{ct_ang_arg}",
                        )
                        active_svgs = [
                            s for s in (
                                svgs_live.get("bearing_svg"),
                                svgs_live.get("bot_moment_svg"),
                                svgs_live.get("top_moment_svg"),
                            )
                            if s
                        ]
                        if active_svgs:
                            ct_cols = st.columns(len(active_svgs), gap="small")
                            for col_ct, svg_html in zip(ct_cols, active_svgs):
                                with col_ct:
                                    st.markdown(svg_html, unsafe_allow_html=True)
                            if svgs_live.get("mode_note"):
                                st.caption(f"💡 {svgs_live['mode_note']}")
                        st.info(
                            "📎 **검토의견서 자동 연동 완료:** 본 MIDAS GEN NX 2차 FEM 결과(최종 배근 판정 · 컨투어 3종 · 비교표)가 "
                            "`4. 구조검토의견서 (A4)` 탭의 갑지 및 `[별첨 3]` 에 자동 연결되었습니다."
                        )


def render_spread_opinion_report_tab(
    active_candidates: list[tuple[str, SpreadFootingEvaluation, AutoDesignInput, UnitSystem]],
    state_si: Dict[str, Any],
    consts: DesignConstants,
) -> None:
    """TAB 4: 타워크레인 지내력기초 A4 HTML 구조검토의견서(갑지 + 별첨 1·2) 미리보기 · 다운로드 · 담당자 편집."""
    render_section_header(
        "타워크레인 지내력기초 A4 구조검토의견서(갑지 · 별첨 도식)",
        right_badge=(
            "전문가 모드 활성 · 의견 문구 직접 편집 가능"
            if is_admin_unlocked()
            else "A4 세로 인쇄 · PDF 저장 지원"
        ),
    )

    tc_proj: Dict[str, Any] = state_si["project"]
    with st.expander("📋 의견서 문서정보 입력 (타워크레인 검토 전용 — 타 모듈과 독립 관리)", expanded=False):
        p1, p2, p3, p4 = st.columns([1.6, 1.1, 1.1, 1.0], gap="small")
        with p1:
            tc_proj["site_name"] = st.text_input("사업명 (현장명)", value=tc_proj.get("site_name", "(현장명 입력)"), key="tc_sp_rep_site")
        with p2:
            tc_proj["author"] = st.text_input("작성자", value=tc_proj.get("author", "㈜대우건설 건축기술팀"), key="tc_sp_rep_author")
        with p3:
            tc_proj["reviewer"] = st.text_input("검토자", value=tc_proj.get("reviewer", "㈜대우건설 건축기술팀"), key="tc_sp_rep_reviewer")
        with p4:
            tc_proj["contact"] = st.text_input("연락처", value=tc_proj.get("contact", "T : 02-2288-2788"), key="tc_sp_rep_contact")

    if not active_candidates:
        st.info("📌 먼저 `1. 자동 최적 설계 · 판정` 탭에서 **[🧮 지내력기초 설계 계산 실행]** 버튼을 눌러 검토 대상 설계안을 생성해 주세요.")
        return

    c_sel, c_opt = st.columns([2.2, 1.2], gap="small")
    with c_sel:
        rep_idx = st.selectbox(
            "의견서에 수록할 지내력기초 검토안 선택",
            options=list(range(len(active_candidates))),
            format_func=lambda i: active_candidates[i][0],
            key="tc_sp_rep_target_sel",
        )
    with c_opt:
        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
        inc_plots = st.checkbox("별첨 도식(접지압 평면도·360° 극좌표·각도표) 포함", value=True, key="tc_sp_rep_inc_plots")

    _, design, design_input, unit_sys = active_candidates[rep_idx]
    is_adm = is_admin_unlocked()
    crane_lbl_cur = state_si.get("crane_model_label", design_input.project_info.name)

    # TAB 3 (MIDAS GEN NX 연동)에서 실행한 동일 검토안의 2차 FEM 결과 자동 매칭
    matched_midas_ctx = st.session_state.get("tc_sp_midas_verified_ctx", {}).get(_spread_midas_geom_sig(design))
    has_matched_midas = bool(matched_midas_ctx and matched_midas_ctx.get("has_results"))
    inc_midas_report = False
    midas_shot_uri: str | None = None
    rep_ct_mode = "envelope"
    rep_ct_ang: int | None = None
    if has_matched_midas:
        mc_chk1, mc_chk2, mc_chk3 = st.columns([1.6, 1.0, 1.3], gap="small")
        with mc_chk1:
            inc_midas_report = st.checkbox(
                "MIDAS GEN NX 2차 FEM 최종 배근 채택 · 컨투어 검증서([별첨 3]) 수록",
                value=True,
                key="tc_sp_rep_inc_midas",
                help="갑지 배근표·종합의견에 GEN NX 2차 FEM 검증 배근을 반영하고, 접지압·상/하부 휨모멘트 컨투어 및 비교표를 [별첨 3]으로 자동 수록합니다.",
            )
        with mc_chk2:
            if inc_midas_report:
                rep_avail_angs = [int(a) for a in (matched_midas_ctx.get("contour_data", {}).get("available_angles_deg") or [])]
                rep_gov_ang = matched_midas_ctx.get("contour_data", {}).get("gov_angle_deg")
                view_opts: list[tuple[str, str, int | None]] = [
                    (f"전 방위 포락 ({len(rep_avail_angs)}방위 중첩)" if len(rep_avail_angs) >= 2 else "전 조합 포락", "envelope", None)
                ]
                for av in rep_avail_angs:
                    lbl_a = f"단일 θ={av}°{' (지배)' if (rep_gov_ang is not None and av == int(rep_gov_ang)) else ''}"
                    view_opts.append((lbl_a, "angle", av))
                sel_view = st.selectbox(
                    "별첨 3 초기 컨투어 뷰",
                    options=view_opts,
                    format_func=lambda x: x[0],
                    key="tc_sp_rep_midas_ct_view",
                    label_visibility="collapsed",
                )
                rep_ct_mode, rep_ct_ang = sel_view[1], sel_view[2]
        with mc_chk3:
            if inc_midas_report:
                up_shot = st.file_uploader(
                    "MIDAS GEN NX 원본 화면 캡처 추가 첨부 (선택, PNG/JPG)",
                    type=["png", "jpg", "jpeg"],
                    key="tc_sp_rep_midas_shot",
                    label_visibility="collapsed",
                )
                if up_shot is not None:
                    raw_img = up_shot.getvalue()
                    mime_img = "image/png" if up_shot.name.lower().endswith(".png") else "image/jpeg"
                    midas_shot_uri = f"data:{mime_img};base64,{base64.b64encode(raw_img).decode('ascii')}"
        st.caption(
            "✅ **MIDAS GEN NX 2차 FEM 해석 결과가 연결되었습니다.** "
            "(HTML 미리보기·다운로드 파일 내 `[별첨 3]` 상단 버튼으로도 포락 ↔ 방위별(0°~315°) 전환 후 PDF 출력이 가능합니다.)"
        )
    else:
        st.caption(
            "💡 `3. 전문가 검증 · MIDAS 연동` 탭에서 GEN NX 해석을 실행하면 "
            "**2차 FEM 최종 배근 채택 및 컨투어 검증서([별첨 3])**가 이곳 의견서에 자동 연동됩니다."
        )

    active_midas_ctx = matched_midas_ctx if (has_matched_midas and inc_midas_report) else None
    def_notes = default_spread_opinion_notes_text(design_input, design, unit_sys)
    def_opinion = default_spread_opinion_summary_text(
        design_input,
        design,
        unit_sys,
        crane_label=crane_lbl_cur,
        midas_context=active_midas_ctx,
        adopt_midas_rebar=bool(inc_midas_report),
    )

    midas_sig_part = (
        f"|MIDAS:{inc_midas_report}:{active_midas_ctx['final_rebar']['any_add_needed']}:"
        f"{active_midas_ctx['model_meta'].get('n_elems', 0)}:{active_midas_ctx['contour_data'].get('bot_max_kNm_m', 0.0)}"
        if active_midas_ctx
        else "|NO_MIDAS"
    )
    cand_sig = (
        f"{rep_idx}|{design.geometry.cap_width_x_m:.2f}x{design.geometry.cap_width_y_m:.2f}x{design.geometry.cap_thickness_m:.2f}|"
        f"{design.soil.allowable_bearing_kPa:.1f}|{design.cap_result.rebar_spec_bot_x}|{design.max_dc_ratio:.4f}{midas_sig_part}"
    )
    if "tc_sp_rep_ver" not in st.session_state:
        st.session_state["tc_sp_rep_ver"] = 0
    if st.session_state.get("tc_sp_rep_cand_sig") != cand_sig:
        st.session_state["tc_sp_rep_cand_sig"] = cand_sig
        st.session_state["tc_sp_rep_notes_txt"] = def_notes
        st.session_state["tc_sp_rep_opinion_txt"] = def_opinion
        st.session_state["tc_sp_rep_ver"] += 1

    if not is_adm:
        with st.expander("🔐 담당자(전문가) 모드 전환 — 유의사항 · 구조검토 의견 직접 수정", expanded=False):
            u1, u2 = st.columns([2.2, 1.0], gap="small", vertical_alignment="bottom")
            with u1:
                rep_adm_code = st.text_input(
                    "담당자 보안코드 입력",
                    type="password",
                    placeholder="보안코드 입력 후 해제 버튼 클릭",
                    key="tc_sp_rep_adm_code_in",
                )
            with u2:
                if st.button("🔓 담당자 모드 해제", width="stretch", key="tc_sp_rep_adm_unlock_btn"):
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
                st.session_state["tc_sp_rep_notes_txt"] = st.text_area(
                    "시공 및 품질관리 필수 유의사항 (한 줄당 1개 항목)",
                    value=st.session_state["tc_sp_rep_notes_txt"],
                    height=155,
                    key=f"tc_sp_rep_notes_ed_{st.session_state['tc_sp_rep_ver']}",
                )
            with e2:
                st.session_state["tc_sp_rep_opinion_txt"] = st.text_area(
                    "종합 구조검토 의견 직접 수정",
                    value=st.session_state["tc_sp_rep_opinion_txt"],
                    height=155,
                    key=f"tc_sp_rep_op_ed_{st.session_state['tc_sp_rep_ver']}",
                )
            eb1, eb2 = st.columns([1.2, 1.0], gap="small")
            with eb1:
                if st.button("↩️ 기본 유의사항·의견으로 복원", key="tc_sp_rep_reset_btn"):
                    st.session_state["tc_sp_rep_notes_txt"] = def_notes
                    st.session_state["tc_sp_rep_opinion_txt"] = def_opinion
                    st.session_state["tc_sp_rep_ver"] += 1
                    st.rerun()
            with eb2:
                if st.button("🔒 담당자 모드 잠그기", key="tc_sp_rep_adm_lock_btn"):
                    lock_admin_mode()
                    st.rerun()

    custom_op_arg = (
        st.session_state["tc_sp_rep_opinion_txt"]
        if (is_adm and st.session_state.get("tc_sp_rep_opinion_txt", "").strip() != def_opinion.strip())
        else None
    )
    html_doc = build_spread_opinion_report(
        project={**tc_proj, "review_date": datetime.now().strftime("%Y-%m-%d")},
        design_input=design_input,
        evaluation=design,
        unit_sys=unit_sys,
        crane_label=crane_lbl_cur,
        constants=consts,
        include_appendix_plots=inc_plots,
        custom_opinion=custom_op_arg,
        custom_notes=st.session_state["tc_sp_rep_notes_txt"] if is_adm else None,
        midas_context=active_midas_ctx,
        adopt_midas_rebar=bool(inc_midas_report),
        include_midas_appendix=bool(inc_midas_report),
        midas_screenshot_data_uri=midas_shot_uri,
        midas_contour_mode=rep_ct_mode,
        midas_contour_angle_deg=rep_ct_ang,
    )

    today_tag = datetime.now().strftime("%Y%m%d")
    g = design.geometry
    d1, d2 = st.columns([1.8, 2.2], gap="small")
    with d1:
        st.download_button(
            label="🖨️ 구조검토의견서 (A4 HTML) 다운로드",
            data=html_doc.encode("utf-8"),
            file_name=f"타워크레인_지내력기초_구조검토의견서_{g.cap_width_x_m:.1f}x{g.cap_thickness_m:.1f}_{today_tag}.html",
            mime="text/html",
            type="primary",
            width="stretch",
            key="tc_sp_rep_html_dl",
        )
    with d2:
        st.caption("💡 다운로드한 HTML 파일을 브라우저에서 열고 **[A4 세로 인쇄 / PDF 저장]** 버튼을 누르면 공식 제출용 PDF가 생성됩니다.")

    preview_h = (3350 if inc_plots else 1240) + (1150 if active_midas_ctx else 0)
    with st.expander("👁️ 구조검토의견서(갑지 + 별첨) 실시간 미리보기", expanded=True):
        render_html_preview(html_doc, height=preview_h, scrolling=True)
