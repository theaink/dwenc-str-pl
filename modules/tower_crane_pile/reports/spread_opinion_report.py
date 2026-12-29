"""[모듈 3] 타워크레인 지내력기초(직접기초) A4 구조검토의견서(갑지 + 별첨 1·2) HTML 빌더.

- 갑지 (1페이지): 현장 시공에 즉시 필요한 [기초판 규격 · 적용 지내력/마찰계수 · 상/하부 주철근 배근표 · 종합 의견/시공 유의사항]
- 별첨 1 (2페이지): 지내력기초 CAD 접지압 평면도 · 360° 접지압 포락도 · 주요 선회각별 접지압/접지율 요약표
- 별첨 2 (3페이지): 타워크레인 작용하중 상세표 · KDS 11 50 05 / 14 20 항목별 OK/NG 판정표 · 기초판 휨철근 산정 근거표

대우건설 건축기술팀 공식 A4 세로 규격·144칸 공통 격자(24/48/24/48) 스타일을 적용하며,
외부 폰트 CDN 없이 폐쇄망에서도 즉시 렌더링·인쇄/PDF 저장이 가능하다.
"""

from __future__ import annotations

from datetime import datetime
from html import escape
import math
from typing import Any, Dict, List, Optional

from modules.tower_crane_pile.engine.analyzer import (
    _resolve_fy_for_spec,
    _resolve_fy_small_MPa,
    format_combo_label_ko,
)
from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.spread_footing import SpreadFootingEvaluation
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput
from modules.tower_crane_pile.reports.opinion_report import (
    _IFRAME_AUTOFIT_SCRIPT,
    _common_tc_report_css,
    _format_notes_html,
    _split_rebar_spec,
)
from modules.tower_crane_pile.visuals.spread_view import (
    build_spread_cad_plan_svg,
    build_spread_midas_contour_pack_svgs,
    build_spread_polar_svg,
)


def default_spread_opinion_summary_text(
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    unit_sys: UnitSystem,
    crane_label: str = "",
    midas_context: Optional[Dict[str, Any]] = None,
    adopt_midas_rebar: bool = True,
) -> str:
    """지내력기초 구조검토의견서 기본 종합 구조검토 의견 (담당자 편집 초기값 겸용)."""
    geom = evaluation.geometry
    soil = evaluation.soil
    cap = evaluation.cap_result
    dc = design_input.design_constraints
    crane_desc = crane_label or design_input.project_info.name
    bot_main, _ = _split_rebar_spec(cap.rebar_spec_bot_x)
    top_main, _ = _split_rebar_spec(cap.rebar_spec_top_x)
    qa_disp = unit_sys.kPa_to_bearing(soil.allowable_bearing_kPa)
    s_lbl = unit_sys.bearing_label

    has_midas = bool(midas_context and midas_context.get("has_results") and adopt_midas_rebar)
    midas_note = ""
    if has_midas:
        fin = midas_context.get("final_rebar", {})
        if fin.get("any_add_needed"):
            add_items = ", ".join(fin.get("add_recommendations", [])[:2])
            midas_note = f" 아울러 MIDAS GEN NX 2차 탄성판(Plate+Spring) 정밀해석 결과에 따라 [{add_items}] 보강근(ADD)을 최종 배근에 반영하였습니다."
        else:
            midas_note = " 아울러 MIDAS GEN NX 2차 탄성판(Plate+Spring) 정밀해석 교차검증 결과, 기본 배근만으로 전 영역 적정(ADD 불필요)함을 확인하였습니다."

    if evaluation.is_all_ok:
        return (
            f"{crane_desc} 지내력기초(직접기초)로 기초판 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m "
            f"(fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa), 설계 허용지내력 qa={qa_disp:,.1f} {s_lbl} (할증 없음, μ={soil.friction_coeff_mu:.2f}), "
            f"하부 주철근 {bot_main} (X·Y 동일), 상부 주철근 {top_main} (X·Y 동일) 적용 시 "
            f"360° 전 방향 선회 지반 접지압·전도(편심)·활동 안정성 및 기초판 1·2방향 전단·휨 강도를 모두 만족하여 "
            f"구조적으로 적정(OK, 최대 D/C = {evaluation.max_dc_ratio:.3f})합니다.{midas_note} "
            f"(세부 항목별 검토 근거 및 도식은 별첨 참조)"
        )
    failed_str = " / ".join(evaluation.failed_reasons)
    return (
        f"[보강·재설계 필요] 검토 대상 지내력기초안({geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m, "
        f"qa={qa_disp:,.1f} {s_lbl})에서 {failed_str} 항목이 기준을 초과(최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
        f"기초판 폭·두께 확대, 지반 개량(치환) 또는 PHC 말뚝기초 전환을 검토하십시오. (세부 근거 별첨 참조)"
    )


def default_spread_opinion_notes_text(
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    unit_sys: UnitSystem,
) -> str:
    """지내력기초 구조검토의견서 기본 시공 및 품질관리 유의사항."""
    geom = evaluation.geometry
    soil = evaluation.soil
    dc = design_input.design_constraints
    qa_disp = unit_sys.kPa_to_bearing(soil.allowable_bearing_kPa)
    s_lbl = unit_sys.bearing_label

    bot_cov_mm = (
        float(dc.bottom_cover_mm)
        if dc.bottom_cover_mm is not None
        else 80.0
    )
    top_cov_mm = (
        float(dc.top_cover_mm)
        if dc.top_cover_mm is not None
        else 50.0
    )

    items = [
        f"원지반 지내력 현장 검증(평판재하시험): 기초 저면 굴착 완료 후 설계 허용지내력({qa_disp:,.1f} {s_lbl}, 할증 미적용) 이상이 원지반에 균일하게 확보되는지 지반조사보고서 대조 및 평판재하시험(PBT)으로 반드시 확인할 것.",
        f"기초 저면 정지·버림콘크리트 및 활동 마찰 확보: 이완토·연약부·지하수 유입부를 완전 제거하고 잡석다짐 및 버림콘크리트(t≥50~100mm)를 수평 타설하여 저면 마찰계수(μ={soil.friction_coeff_mu:.2f})와 균일 접지를 확보할 것.",
        f"기초판 배근 및 피복두께 준수: 기초판 치수({geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m, fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa)와 설계 피복두께(하부 {bot_cov_mm:.0f} mm / 상부 {top_cov_mm:.0f} mm) 및 상·하부 주철근 정착길이를 준수할 것.",
    ]
    if geom.is_irregular_cap:
        items.append(
            "비정형 일체기초 보강 및 타설: 타워 기초와 인접 기초 일체화 시 1회 동시 타설(수직 이어치기 금지)하고, 두께 단차 구간은 상·하부 주철근을 정착길이(ld) 이상 관통 정착하며, 오목 모서리(꺾임부)에는 45° 사보강근을 추가 배근할 것."
        )
    if geom.extra_column_loads:
        col_desc = ", ".join(
            f"{ec.label}({ec.x_m:+.2f},{ec.y_m:+.2f}m: {ec.P_service_kN:,.0f}kN)"
            for ec in geom.extra_column_loads
        )
        items.append(
            f"인접 건물 기둥 추가 축하중 반영: 일체화 영역 내 기둥 축하중 [{col_desc}]에 대해 지반 접지압·기초판 단면은 동시 작용, 들뜸(0.9D)은 시공 초기 미작용 조건으로 포락 검토하였으므로 시공 단계별 하중 조건을 준수할 것."
        )
    items.extend([
        "기초판 1회 동시 타설 및 앵커 상세: 기초판은 수직 이어치기 없이 1회 동시 타설을 원칙으로 하며, 타워크레인 마스트 고정용 픽싱앵글·앵커볼트 상세는 제조사 도면 및 시방서에 따라 별도 검측할 것.",
        "최종 날인 및 승인: 본 검토서는 사전 설계·검토용이며, 최종 시공 전 관계전문기술자(구조·토질 및 기초기술사)의 확인 및 날인이 필수입니다.",
    ])
    return "\n".join(items)


def build_spread_opinion_report(
    project: Dict[str, Any],
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    unit_sys: UnitSystem,
    crane_label: str = "",
    constants: Optional[DesignConstants] = None,
    include_appendix_plots: bool = True,
    custom_opinion: Optional[str] = None,
    custom_notes: Optional[str] = None,
    midas_context: Optional[Dict[str, Any]] = None,
    adopt_midas_rebar: bool = True,
    include_midas_appendix: bool = True,
    midas_screenshot_data_uri: Optional[str] = None,
    midas_contour_mode: str = "envelope",
    midas_contour_angle_deg: Optional[int] = None,
) -> str:
    """지내력기초(직접기초) A4 구조검토의견서 HTML 생성 (갑지 + 별첨 1·2 + 선택 별첨 3 MIDAS GEN NX FEM 검증서)."""
    consts = constants or load_design_constants()
    us = unit_sys
    f_lbl = us.force_label
    m_lbl = us.moment_label
    d_lbl = us.dist_label
    s_lbl = us.bearing_label

    geom = evaluation.geometry
    soil = evaluation.soil
    cap = evaluation.cap_result
    dc = design_input.design_constraints
    cl = design_input.crane_loads
    mx_m, my_m = cl.effective_mast_dims_m()

    bot_cov_mm_rep = (
        float(dc.bottom_cover_mm)
        if dc.bottom_cover_mm is not None
        else float(consts.spread_footing_design.default_bottom_cover_mm)
    )
    top_cov_mm_rep = (
        float(dc.top_cover_mm)
        if dc.top_cover_mm is not None
        else float(consts.spread_footing_design.default_top_cover_mm)
    )
    qa_disp = us.kPa_to_bearing(soil.allowable_bearing_kPa)
    qmax_disp = us.kPa_to_bearing(evaluation.governing_q_max_kPa) if math.isfinite(evaluation.governing_q_max_kPa) else 0.0
    now_str = str(project.get("review_date") or datetime.now().strftime("%Y-%m-%d"))
    site_name = str(project.get("site_name") or design_input.project_info.name or "(현장명 입력)")
    author = str(project.get("author") or "㈜대우건설 건축기술팀")
    reviewer = str(project.get("reviewer") or "㈜대우건설 건축기술팀")
    contact = str(project.get("contact") or "T : 02-2288-2788")
    doc_title = str(project.get("doc_title") or "타워크레인 지내력기초(직접기초) 구조안전성 검토")
    crane_desc = crane_label or design_input.project_info.name

    # 1. 작용하중 상세표
    load_rows_html: List[str] = []
    for idx_i, c_in in enumerate(cl.active_in_service_cases(), start=1):
        tag = f" ({c_in.label})" if c_in.label else (f" #{idx_i}" if len(cl.active_in_service_cases()) > 1 else "")
        load_rows_html.append(
            f"<tr>"
            f"<td class='td-ro g-end'>가동시{escape(tag)}</td>"
            f"<td>{us.kNm_to_moment(c_in.M_overturning_kNm):,.1f}</td>"
            f"<td>{us.kN_to_force(c_in.P_vertical_kN):,.1f}</td>"
            f"<td>{us.kN_to_force(c_in.H_horizontal_kN):,.1f}</td>"
            f"<td class='g-end'>{us.kNm_to_moment(c_in.T_torsion_kNm):,.1f}</td>"
            f"<td>{'계수하중' if cl.is_factored else '사용하중(비계수)'}</td>"
            f"</tr>"
        )
    for idx_o, c_out in enumerate(cl.active_out_of_service_cases(), start=1):
        tag = f" ({c_out.label})" if c_out.label else (f" #{idx_o}" if len(cl.active_out_of_service_cases()) > 1 else "")
        load_rows_html.append(
            f"<tr>"
            f"<td class='td-ro g-end'>비가동시{escape(tag)}</td>"
            f"<td>{us.kNm_to_moment(c_out.M_overturning_kNm):,.1f}</td>"
            f"<td>{us.kN_to_force(c_out.P_vertical_kN):,.1f}</td>"
            f"<td>{us.kN_to_force(c_out.H_horizontal_kN):,.1f}</td>"
            f"<td class='g-end'>{us.kNm_to_moment(c_out.T_torsion_kNm):,.1f}</td>"
            f"<td>마스트 {us.m_to_dist(mx_m):,.2f}×{us.m_to_dist(my_m):,.2f} {escape(d_lbl)}</td>"
            f"</tr>"
        )

    # 2. KDS 항목별 검토표
    check_rows_html: List[str] = []
    for ck in evaluation.checks:
        dem, cap_val, u_str = ck.demand, ck.capacity, ck.unit
        if u_str == "kN":
            dem, cap_val, u_str = us.kN_to_force(dem), us.kN_to_force(cap_val), f_lbl
        elif u_str == "kN·m":
            dem, cap_val, u_str = us.kNm_to_moment(dem), us.kNm_to_moment(cap_val), m_lbl
        elif u_str == "kN/m²":
            dem, cap_val, u_str = us.kPa_to_bearing(dem), us.kPa_to_bearing(cap_val), s_lbl
        cat_txt = "지반안정" if ck.category == "pile" else "기초판"
        st_cls = "st-ok" if ck.is_ok else "st-ng"
        st_txt = "OK" if ck.is_ok else "NG"
        check_rows_html.append(
            f"<tr>"
            f"<td class='td-ro'>{cat_txt}</td>"
            f"<td class='td-l g-end'><b>{escape(ck.name)}</b></td>"
            f"<td>{dem:,.2f}</td>"
            f"<td>{cap_val:,.2f}</td>"
            f"<td>{escape(u_str)}</td>"
            f"<td class='td-ro'>{ck.dc_ratio:.3f}</td>"
            f"<td class='{st_cls}'>{st_txt}</td>"
            f"<td class='td-l'>{escape(format_combo_label_ko(ck.governing_combo))}</td>"
            f"</tr>"
        )

    # 3. 배근 및 의견 (MIDAS GEN NX 2차 FEM 최종 배근 연동 지원)
    fy_sm = _resolve_fy_small_MPa(dc.fy_MPa, dc.fy_small_MPa, consts)
    fy_bot_disp = _resolve_fy_for_spec(cap.rebar_spec_bot_x, dc.fy_MPa, fy_sm, consts)
    fy_top_disp = _resolve_fy_for_spec(cap.rebar_spec_top_x, dc.fy_MPa, fy_sm, consts)
    bot_main, bot_area_txt = _split_rebar_spec(cap.rebar_spec_bot_x)
    bot_y_main, _ = _split_rebar_spec(cap.rebar_spec_bot_y)
    top_main, top_area_txt = _split_rebar_spec(cap.rebar_spec_top_x)
    top_y_main, _ = _split_rebar_spec(cap.rebar_spec_top_y)

    has_midas_ctx = bool(midas_context and midas_context.get("has_results"))
    midas_adopted = bool(has_midas_ctx and adopt_midas_rebar)
    add_rebar_row_html = ""
    if midas_adopted and midas_context is not None:
        fin_rb = midas_context.get("final_rebar", {})
        if fin_rb.get("any_add_needed"):
            add_bx = fin_rb.get("add_bot_x") or "ADD 불필요"
            add_by = fin_rb.get("add_bot_y") or "ADD 불필요"
            add_tx = fin_rb.get("add_top_x") or "ADD 불필요"
            add_ty = fin_rb.get("add_top_y") or "ADD 불필요"
            if fin_rb.get("add_bot_x") or fin_rb.get("add_bot_y"):
                add_rebar_row_html += (
                    f"        <tr>\n"
                    f"          <td class=\"td-ro g-end\">하부 보강근 (FEM)</td>\n"
                    f"          <td class=\"td-emph g-end\" style=\"color:#b45309; background:#fffbeb;\">{escape(add_bx)}</td>\n"
                    f"          <td class=\"td-ro g-end\">하부 보강근 (FEM)</td>\n"
                    f"          <td class=\"td-emph\" style=\"color:#b45309; background:#fffbeb;\">{escape(add_by)}</td>\n"
                    f"        </tr>\n"
                )
            if fin_rb.get("add_top_x") or fin_rb.get("add_top_y"):
                add_rebar_row_html += (
                    f"        <tr>\n"
                    f"          <td class=\"td-ro g-end\">상부 보강근 (FEM)</td>\n"
                    f"          <td class=\"td-emph g-end\" style=\"color:#b45309; background:#fffbeb;\">{escape(add_tx)}</td>\n"
                    f"          <td class=\"td-ro g-end\">상부 보강근 (FEM)</td>\n"
                    f"          <td class=\"td-emph\" style=\"color:#b45309; background:#fffbeb;\">{escape(add_ty)}</td>\n"
                    f"        </tr>\n"
                )
        else:
            add_rebar_row_html = (
                f"        <tr>\n"
                f"          <td class=\"td-ro g-end\">2차 FEM 검증</td>\n"
                f"          <td colspan=\"3\" class=\"td-emph\" style=\"color:#15803d; background:#f0fdf4;\">"
                f"✅ MIDAS GEN NX 탄성판(Plate+Spring) 교차검증 완료 — 기본 배근 적정 (추가 보강근 불필요)</td>\n"
                f"        </tr>\n"
            )
    elif cap.fem_2nd_check_reasons:
        add_rebar_row_html = (
            f"        <tr>\n"
            f"          <td class=\"td-ro g-end\">하부 보강근 (중앙)</td>\n"
            f"          <td colspan=\"3\" class=\"td-emph\" style=\"color:#b45309; background:#fffbeb;\">"
            f"중앙 주열대 (폭 {cap.col_strip_width_m:.2f} m) 하부 보강근(ADD) 추가 검토 권장 (2차 판요소 해석 확인)</td>\n"
            f"        </tr>\n"
        )

    if custom_opinion and str(custom_opinion).strip():
        opinion_html = "<br>".join(
            f"• {escape(ln.lstrip('•').strip())}"
            for ln in str(custom_opinion).splitlines()
            if ln.strip()
        )
    elif evaluation.is_all_ok:
        midas_op_inline = ""
        if midas_adopted and midas_context is not None:
            fin_rb = midas_context.get("final_rebar", {})
            if fin_rb.get("any_add_needed"):
                recs_txt = escape(", ".join(fin_rb.get("add_recommendations", [])[:2]))
                midas_op_inline = f" 아울러 <b>MIDAS GEN NX 2차 탄성판(Plate+Spring) 정밀해석</b> 결과에 따라 <b>{recs_txt}</b> 보강근을 최종 배근에 반영하였습니다."
            else:
                midas_op_inline = " 아울러 <b>MIDAS GEN NX 2차 탄성판(Plate+Spring) 정밀해석</b> 교차검증 결과, 기본 배근만으로 전 영역 적정(ADD 불필요)함을 확인하였습니다."
        opinion_html = (
            f"• <b>{escape(crane_desc)}</b> 지내력기초로 <b>기초판 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m</b> "
            f"(fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa), <b>허용지내력 qa={qa_disp:,.1f} {escape(s_lbl)}</b> (할증 없음), "
            f"하부 주철근 <b>{escape(bot_main)} (X·Y 동일)</b>, 상부 주철근 <b>{escape(top_main)} (X·Y 동일)</b> 적용 시 "
            f"360° 전 방향 지반 접지압·전도·활동 안정성 및 기초판 1·2방향 전단·휨 강도를 모두 만족하여 "
            f"<b style='color:#15803d;'>구조적으로 적정(OK, 최대 D/C = {evaluation.max_dc_ratio:.3f})</b>합니다.{midas_op_inline} "
            f"(세부 항목별 검토 근거 및 도식은 별첨 참조)"
        )
    else:
        failed_str = escape(" / ".join(evaluation.failed_reasons))
        opinion_html = (
            f"• <b style='color:#dc2626;'>[보강·재설계 필요]</b> 검토 대상 지내력기초안({geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m)에서 "
            f"<b>{failed_str}</b> 항목이 기준을 초과(최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
            f"기초판 폭·두께 확대, 지반 개량 또는 PHC 말뚝기초 전환을 검토하십시오. (세부 근거 별첨 참조)"
        )

    notes_src = (
        custom_notes
        if (custom_notes is not None and str(custom_notes).strip())
        else default_spread_opinion_notes_text(design_input, evaluation, us)
    )
    notes_html = _format_notes_html(notes_src)

    # 4. 별첨 구성
    appendix_html = ""
    if include_appendix_plots:
        cad_svg = build_spread_cad_plan_svg(evaluation, design_input, consts, us, uid="tc_sp_rep_plan")
        polar_svg = build_spread_polar_svg(evaluation, us)

        out_sum = max(
            [s for s in evaluation.service_combos.values() if s.load_state == "out_of_service"],
            key=lambda s: s.max_q_kPa,
        )
        key_angs = [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]
        ang_rows: List[str] = []
        for ka in key_angs:
            st_m = min(out_sum.angle_states, key=lambda s: abs(s.angle_deg - ka)) if out_sum.angle_states else None
            if st_m is None:
                continue
            qv_disp = us.kPa_to_bearing(st_m.q_max_kPa) if math.isfinite(st_m.q_max_kPa) else 0.0
            st_ok = st_m.q_max_kPa <= soil.allowable_bearing_kPa + 1e-6
            ang_rows.append(
                f"<tr>"
                f"<td class='td-ro'>{ka:.0f}°</td>"
                f"<td>{qv_disp:,.1f}</td>"
                f"<td>{qa_disp:,.1f}</td>"
                f"<td>{st_m.contact_ratio * 100.0:.1f}%</td>"
                f"<td>{st_m.ecc_mag_m:.3f} m ({st_m.ecc_ratio * 100.0:.1f}%B)</td>"
                f"<td>{st_m.fs_overturning:.2f}</td>"
                f"<td class='{'st-ok' if st_ok else 'st-ng'}'>{'OK' if st_ok else 'NG'}</td>"
                f"</tr>"
            )

        appendix_html = f"""
<div class="sheet appendix-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:700; margin-top:2px;">{escape(site_name)}</div>
    </div>
    <div style="font-size:13.5px; font-weight:900; color:#14233c;">[별첨 1] 지내력기초 CAD 접지압 평면도 · 360° 포락도 및 각도별 요약</div>
  </div>
  <div class="fig-grid">
    <div class="fig-box">
      {cad_svg}
      <div class="fig-cap">그림 1. 지내력기초 CAD 평면도 · 지배각 2D 무인장 접지압 분포 (단위: mm / {escape(s_lbl)})</div>
    </div>
    <div class="fig-box">
      {polar_svg}
      <div class="fig-cap">그림 2. 360° 선회 각도별 최대 접지압 q_max 포락도 ({escape(s_lbl)})</div>
    </div>
  </div>
  <div class="report-sec keep-together">
    <div class="sec-title">■ 360° 주요 선회각별 지반 접지압 · 유효접지율 · 전도 안전율 요약 (비가동시 지배 기준)</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 20 / 144);">
        <col style="width:calc(100% * 32 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 14 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th>선회각</th><th>최대 접지압 ({escape(s_lbl)})</th><th>허용지내력 ({escape(s_lbl)})</th>
          <th>유효접지율</th><th>편심거리 e (e/B)</th><th>전도 FS</th><th>판정</th>
        </tr>
      </thead>
      <tbody>{''.join(ang_rows)}</tbody>
    </table>
  </div>
</div>

<div class="sheet appendix-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:700; margin-top:2px;">{escape(site_name)} · {escape(crane_desc)}</div>
    </div>
    <div style="font-size:13.5px; font-weight:900; color:#14233c;">[별첨 2] KDS 11 50 05 / 14 20 지반안정 · 단면 상세 검토 근거</div>
  </div>

  <!-- 별첨 2 전체 표: 144등분 공통 열 축 정렬 (28 | 52 | 68 | 84 | 100 | 116 | 144) -->
  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. 적용 타워크레인 작용하중 상세 (단위: {escape(f_lbl)}, {escape(m_lbl)})</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 28 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 44 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">운전 상태 (지브각)</th>
          <th>전도 M ({escape(m_lbl)})</th>
          <th>수직 V ({escape(f_lbl)})</th>
          <th>수평 H ({escape(f_lbl)})</th>
          <th class="g-end">비틀림 Mt ({escape(m_lbl)})</th>
          <th>비고</th>
        </tr>
      </thead>
      <tbody>{''.join(load_rows_html)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 2. KDS 11 50 05 지반안정성 · KDS 14 20 기초판 단면 검토 결과</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 40 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 10 / 144);">
        <col style="width:calc(100% * 10 / 144);">
        <col style="width:calc(100% * 28 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th>구분</th><th class="g-end">검토 항목</th><th>작용값</th><th>허용/강도</th><th>단위</th><th>D/C 비</th><th>판정</th><th>지배 하중조합</th>
        </tr>
      </thead>
      <tbody>{''.join(check_rows_html)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 3. 기초판 상·하부 휨철근 산정 근거 (KDS 14 20 20 · 피복 하부 {bot_cov_mm_rep:.0f} / 상부 {top_cov_mm_rep:.0f} mm)</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 28 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 28 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">배근 위치</th>
          <th>Mu ({escape(m_lbl)})</th>
          <th>φMn,max ({escape(m_lbl)})</th>
          <th>d (m)</th>
          <th>필요 As (mm²)</th>
          <th>설계 As (mm²)</th>
          <th>적용 배근</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td class="td-ro g-end">하부 주철근 (X)</td>
          <td>{us.kNm_to_moment(cap.Mu_bot_x_kNm):,.1f}</td>
          <td>{us.kNm_to_moment(cap.phi_Mn_max_bot_x_kNm):,.1f}</td>
          <td>{cap.d_bot_m:.2f}</td>
          <td>{cap.As_req_bot_x_mm2:,.0f}</td>
          <td>{cap.As_design_bot_x_mm2:,.0f}</td>
          <td class="td-emph">{escape(cap.rebar_spec_bot_x)}</td>
        </tr>
        <tr>
          <td class="td-ro g-end">하부 주철근 (Y)</td>
          <td>{us.kNm_to_moment(cap.Mu_bot_y_kNm):,.1f}</td>
          <td>{us.kNm_to_moment(cap.phi_Mn_max_bot_y_kNm):,.1f}</td>
          <td>{cap.d_bot_m:.2f}</td>
          <td>{cap.As_req_bot_y_mm2:,.0f}</td>
          <td>{cap.As_design_bot_y_mm2:,.0f}</td>
          <td class="td-emph">{escape(cap.rebar_spec_bot_y)}</td>
        </tr>
        <tr>
          <td class="td-ro g-end">상부 인장근 (X)</td>
          <td>{us.kNm_to_moment(cap.Mu_top_x_kNm):,.1f}</td>
          <td>{us.kNm_to_moment(cap.phi_Mn_max_top_x_kNm):,.1f}</td>
          <td>{cap.d_top_m:.2f}</td>
          <td>{cap.As_req_top_x_mm2:,.0f}</td>
          <td>{cap.As_design_top_x_mm2:,.0f}</td>
          <td class="td-emph">{escape(cap.rebar_spec_top_x)}</td>
        </tr>
        <tr>
          <td class="td-ro g-end">상부 인장근 (Y)</td>
          <td>{us.kNm_to_moment(cap.Mu_top_y_kNm):,.1f}</td>
          <td>{us.kNm_to_moment(cap.phi_Mn_max_top_y_kNm):,.1f}</td>
          <td>{cap.d_top_m:.2f}</td>
          <td>{cap.As_req_top_y_mm2:,.0f}</td>
          <td>{cap.As_design_top_y_mm2:,.0f}</td>
          <td class="td-emph">{escape(cap.rebar_spec_top_y)}</td>
        </tr>
      </tbody>
    </table>
  </div>
</div>"""

    # 4-2. 별첨 3: MIDAS GEN NX 2차 유한요소(Plate+Spring) 정밀해석 컨투어 및 검증서
    midas_appendix_html = ""
    midas_ct_script_html = ""
    if has_midas_ctx and include_midas_appendix and midas_context is not None:
        m_meta = midas_context.get("model_meta", {})
        c_data = midas_context.get("contour_data", {})
        avail_angs_rep: List[int] = [int(a) for a in (c_data.get("available_angles_deg") or [])]
        n_ang_rep = len(avail_angs_rep)
        env_btn_lbl = f"{n_ang_rep}방위 포락(중첩)" if n_ang_rep >= 2 else "전 조합 포락"

        init_ct_key = "envelope"
        if midas_contour_mode == "angle" and avail_angs_rep:
            cand_a = midas_contour_angle_deg if midas_contour_angle_deg is not None else c_data.get("gov_angle_deg")
            if cand_a is not None and int(cand_a) in avail_angs_rep:
                init_ct_key = f"ang_{int(cand_a)}"
            else:
                init_ct_key = f"ang_{avail_angs_rep[0]}"

        def _render_contour_panel(panel_key: str, mode_arg: str, ang_arg: Optional[int], is_active: bool) -> str:
            pack = build_spread_midas_contour_pack_svgs(
                evaluation=evaluation,
                design_input=design_input,
                contour_data=c_data,
                unit_sys=us,
                mode=mode_arg,
                angle_deg=ang_arg,
                svg_width=310,
                svg_height=315,
                uid_prefix=f"tc_sp_rep_{panel_key}",
            )
            mode_tag_cap = f"θ={ang_arg}°" if (mode_arg == "angle" and ang_arg is not None) else env_btn_lbl
            cards: List[str] = []
            for svg_key, cap_txt in (
                ("bearing_svg", f"그림 3. 지반 접지압 (q=kv·δz) [{mode_tag_cap}] ({s_lbl})"),
                ("bot_moment_svg", f"그림 4. 하부 휨모멘트 [{mode_tag_cap}] ({m_lbl}/m)"),
                ("top_moment_svg", f"그림 5. 상부 휨모멘트 [{mode_tag_cap}] ({m_lbl}/m)"),
            ):
                svg_str = pack.get(svg_key)
                if svg_str:
                    cards.append(
                        f'<div class="fig-box" style="padding:5px;">{svg_str}'
                        f'<div class="fig-cap" style="font-size:8.0px;">{escape(cap_txt)}</div></div>'
                    )
            if not cards:
                return ""
            n_cols = len(cards)
            disp_css = "block" if is_active else "none"
            note_txt = str(pack.get("mode_note") or "")
            note_html = (
                f'<div style="font-size:8.1px; color:#475569; font-weight:700; margin-top:4px; text-align:right;">'
                f'※ {escape(note_txt)}</div>'
                if note_txt
                else ""
            )
            return (
                f'<div class="fem-ct-panel" data-ct-key="{panel_key}" style="display:{disp_css}; margin-bottom:8px;">'
                f'<div style="display:grid; grid-template-columns:repeat({n_cols}, 1fr); gap:8px;">'
                f"{''.join(cards)}</div>{note_html}</div>"
            )

        panel_entries: List[tuple[str, str, str, Optional[int]]] = [("envelope", env_btn_lbl, "envelope", None)]
        for a_val in avail_angs_rep:
            panel_entries.append((f"ang_{a_val}", f"{a_val}°", "angle", a_val))

        panel_blocks: List[str] = []
        btn_items: List[str] = []
        for p_key, p_lbl, p_mode, p_ang in panel_entries:
            blk = _render_contour_panel(p_key, p_mode, p_ang, is_active=(p_key == init_ct_key))
            if blk:
                panel_blocks.append(blk)
                act_cls = " active" if p_key == init_ct_key else ""
                btn_items.append(
                    f'<button type="button" class="fem-ct-btn{act_cls}" data-ct-key="{p_key}" '
                    f'onclick="setFemCtMode(\'{p_key}\')">{escape(p_lbl)}</button>'
                )

        contour_switcher_html = ""
        if len(btn_items) > 1:
            contour_switcher_html = (
                '<div class="fem-ct-bar">'
                '<span class="fem-ct-lbl">컨투어 표시 전환 (인쇄 시 선택한 뷰로 출력):</span>'
                f'<div class="fem-ct-btns">{"".join(btn_items)}</div>'
                "</div>"
            )
            midas_ct_script_html = """<script>
function setFemCtMode(key) {
  document.querySelectorAll('.fem-ct-panel').forEach(function(el) {
    el.style.display = (el.getAttribute('data-ct-key') === key) ? 'block' : 'none';
  });
  document.querySelectorAll('.fem-ct-btn').forEach(function(btn) {
    btn.classList.toggle('active', btn.getAttribute('data-ct-key') === key);
  });
}
</script>"""
        contour_grid_html = contour_switcher_html + "".join(panel_blocks)

        def _fmt_opt_num(val: Any, fmt: str, suffix: str = "") -> str:
            if val is None:
                return "-"
            try:
                fv = float(val)
                if math.isnan(fv) or math.isinf(fv):
                    return "-"
                return f"{format(fv, fmt)}{suffix}"
            except (TypeError, ValueError):
                return escape(str(val))

        comp_rows_html: List[str] = []
        for r in midas_context.get("comp_rows", []):
            p1_txt = _fmt_opt_num(r.get("Phase 1 (강체 2D 무인장)"), ",.2f")
            p2_txt = _fmt_opt_num(r.get("Phase 2 (MIDAS Plate+Spring)"), ",.2f")
            df_txt = _fmt_opt_num(r.get("차이 (%)"), "+.2f", "%")
            st_v = str(r.get("검토 상태") or "-")
            st_cls = "st-ok" if "정합" in st_v else ""
            comp_rows_html.append(
                f"<tr>"
                f"<td class='td-l g-end'><b>{escape(str(r.get('비교 항목', '')))}</b></td>"
                f"<td>{escape(str(r.get('단위', '')))}</td>"
                f"<td>{p1_txt}</td>"
                f"<td class='td-emph'>{p2_txt}</td>"
                f"<td>{df_txt}</td>"
                f"<td class='{st_cls}'>{escape(st_v)}</td>"
                f"</tr>"
            )

        fem_rows_html: List[str] = []
        mu_col_key = next((c for c in midas_context.get("fem_rebar_columns", []) if str(c).startswith("FEM Mu*")), f"FEM Mu* ({m_lbl}/m)")
        for r in midas_context.get("fem_rebar_rows", []):
            mu_txt = _fmt_opt_num(r.get(mu_col_key), ",.1f")
            as_txt = _fmt_opt_num(r.get("FEM 필요 As (mm²/m)"), ",.0f")
            st_v = str(r.get("판정") or "-")
            st_cls = "st-ok" if st_v == "OK" else "st-ng"
            fem_rows_html.append(
                f"<tr>"
                f"<td class='td-ro g-end'>{escape(str(r.get('검토 면 (방향)', '')))}</td>"
                f"<td>{mu_txt}</td>"
                f"<td class='td-l' style='font-size:8.2px;'>{escape(str(r.get('지배 요소 / 영역', '-')))}</td>"
                f"<td>{as_txt}</td>"
                f"<td>{escape(str(r.get('기본 배근 (As)', '-')))}</td>"
                f"<td class='td-l'>{escape(str(r.get('2차 FEM 보강근 (ADD)', '-')))}</td>"
                f"<td class='{st_cls}'>{escape(st_v)}</td>"
                f"</tr>"
            )

        screenshot_html = ""
        if midas_screenshot_data_uri:
            screenshot_html = (
                f'<div class="report-sec keep-together" style="margin-top:6px;">'
                f'<div class="sec-title">■ 3. 첨부: MIDAS GEN NX 해석 화면 캡처</div>'
                f'<div class="fig-box" style="text-align:center; padding:6px;">'
                f'<img src="{midas_screenshot_data_uri}" style="max-width:100%; max-height:190px; object-fit:contain;"/>'
                f'</div></div>'
            )

        sp_lbl = "압축전담 무인장(COMP, Dz-)" if m_meta.get("spring_type") == "COMP" else "선형 탄성(LINEAR)"
        ang_lbl = "8방위(0°~315°)" if m_meta.get("ang_mode") == "8dir" else "2방위(0°·45°)"
        midas_appendix_html = f"""
<div class="sheet appendix-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:700; margin-top:2px;">{escape(site_name)} · {escape(crane_desc)}</div>
    </div>
    <div style="font-size:13.0px; font-weight:900; color:#14233c;">[별첨 3] MIDAS GEN NX 2차 유한요소(Plate+Spring) 정밀해석 컨투어 · 검증</div>
  </div>

  <div class="cond-bar" style="margin-bottom:7px;">
    • <b>FEM 모델링:</b> Thick Plate <b>{m_meta.get('n_elems', 0)}요소</b> / <b>{m_meta.get('n_nodes', 0)}절점</b> (간격 {m_meta.get('mesh_size_m', 0.5):.2f}m, 면적 {m_meta.get('total_area_m2', 0):.1f}m²)
    <span class="cond-sep">|</span>
    <b>지반스프링:</b> {sp_lbl}, kv={m_meta.get('kv_kN_per_m3', 0):,.0f} kN/m³ (kh/kv={m_meta.get('kh_ratio', 0.25):.2f})<br>
    • <b>하중·추출:</b> 마스트 4모서리 픽싱앵글 정착폭 패치 분산 · {ang_lbl} (사용 {m_meta.get('n_svc_lc', 0)} / 계수 {m_meta.get('n_ult_lc', 0)}건)
    <span class="cond-sep">|</span>
    Wood-Armer={'적용' if m_meta.get('use_wood_armer', True) else '미적용'} · {escape(str(m_meta.get('pf_filter_mode', '-')))}
  </div>

  {contour_grid_html}

  <!-- 별첨 3 전체 표: 144등분 공통 열 축 정렬 (40 | 72 | 90 | 108 | 144) -->
  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. Phase 1 (강체 2D 무인장) vs Phase 2 (MIDAS GEN NX Plate+Spring) 정합성 비교</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 40 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 36 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">비교 항목</th><th>단위</th><th>Phase 1 (강체)</th><th>Phase 2 (GEN NX)</th><th>차이 (%)</th><th>검토 상태</th>
        </tr>
      </thead>
      <tbody>{''.join(comp_rows_html)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 2. 2차 FEM 판요소(PLATEFORCEUL) KDS 14 20 70 유효 설계대 휨철근 · 보강근(ADD) 최종 판정</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 32 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 12 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">검토 면</th><th>{escape(mu_col_key)}</th><th>지배 단면 / 영역</th><th>필요 As</th><th>기본 배근</th><th>보강근 (ADD)</th><th>판정</th>
        </tr>
      </thead>
      <tbody>{''.join(fem_rows_html)}</tbody>
    </table>
  </div>
  {screenshot_html}
</div>"""

    gov_in = max(cl.active_in_service_cases(), key=lambda c: abs(c.M_overturning_kNm))
    gov_out = max(cl.active_out_of_service_cases(), key=lambda c: abs(c.M_overturning_kNm))
    combo_header_note = (
        ' · <span style="color:#b45309; font-weight:800;">(비교용 1.2D+1.6TC 포함)</span>'
        if dc.include_conservative_16_combo
        else ""
    )

    midas_badge_html = (
        ' · <span style="color:#0a4f4d; font-weight:800;">MIDAS GEN NX 2차 FEM 검증 반영</span>'
        if midas_adopted
        else ""
    )
    print_hint_appendix = ""
    if include_appendix_plots:
        print_hint_appendix += " + 별첨 1(접지압 평면도·360° 포락도·각도표) + 별첨 2(KDS 항목별 OK/NG 근거)"
    if midas_appendix_html:
        print_hint_appendix += " + 별첨 3(MIDAS GEN NX FEM 컨투어·검증표)"

    extra_ct_css = """
  .fem-ct-bar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px;
    background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 6px;
    padding: 5px 8px; margin-bottom: 7px;
  }
  .fem-ct-lbl { font-size: 8.6px; font-weight: 800; color: #334155; }
  .fem-ct-btns { display: flex; flex-wrap: wrap; gap: 4px; }
  .fem-ct-btn {
    background: #ffffff; color: #334155; border: 1px solid #cbd5e1; border-radius: 4px;
    padding: 2.5px 7px; font-size: 8.4px; font-weight: 700; cursor: pointer;
  }
  .fem-ct-btn.active {
    background: #137fec; color: #ffffff; border-color: #137fec;
  }
  @media print { .fem-ct-bar { display: none !important; } }
"""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서(타워크레인 지내력기초) - {escape(site_name)}</title>
<style>{_common_tc_report_css()}{extra_ct_css}</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(확정 기초판 규격·지내력·배근 요약){print_hint_appendix}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>

<div class="sheet cover-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:600; margin-top:2px;">KDS 11 50 05 / KDS 14 20 기준 적용 · 단위계: {escape(us.force)} / {escape(us.dist)}{combo_header_note}{midas_badge_html}</div>
    </div>
    <div class="doc-title">구 조 검 토 의 견 서</div>
  </div>

  <table class="meta-tbl">
    <colgroup>
      <col style="width:calc(100% * 24 / 144);">
      <col style="width:calc(100% * 48 / 144);">
      <col style="width:calc(100% * 24 / 144);">
      <col style="width:calc(100% * 48 / 144);">
    </colgroup>
    <tr>
      <th class="g-end">사 업 명</th><td class="g-end">{escape(site_name)}</td>
      <th class="g-end">검 토 일</th><td>{escape(now_str)}</td>
    </tr>
    <tr>
      <th class="g-end">작 성 자</th><td class="g-end">{escape(author)}</td>
      <th class="g-end">연 락 처</th><td>{escape(contact)}</td>
    </tr>
    <tr>
      <th class="g-end">검 토 자</th><td class="g-end">{escape(reviewer)}</td>
      <th class="g-end">제    목</th><td><b>{escape(doc_title)}</b></td>
    </tr>
  </table>

  <div class="spec-hero-grid">
    <div class="spec-hero-card accent">
      <div class="spec-hero-lbl">{'확정 기초판 규격 (비정형 다각형)' if geom.is_irregular_cap else '확정 기초판 규격 (Bx×By×H)'}</div>
      <div class="spec-hero-val">{'외접 ' if geom.is_irregular_cap else ''}{geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m</div>
      <div class="spec-hero-sub">{f'면적 {geom.cap_area_m2:.1f} m² · ' if geom.is_irregular_cap else ''}콘크리트 {evaluation.concrete_volume_m3:.1f} m³ (fck={dc.fck_MPa:.0f} MPa)</div>
    </div>
    <div class="spec-hero-card accent">
      <div class="spec-hero-lbl">최대 접지압 / 허용 지내력</div>
      <div class="spec-hero-val">{qmax_disp:,.1f} / {qa_disp:,.1f} {escape(s_lbl)}</div>
      <div class="spec-hero-sub">{escape(soil.soil_label)} (할증 없음)</div>
    </div>
    <div class="spec-hero-card">
      <div class="spec-hero-lbl">기초판 하부 주철근 (X·Y 동일)</div>
      <div class="spec-hero-val">{escape(bot_main)}</div>
      <div class="spec-hero-sub">{escape(bot_area_txt + ' · ' if bot_area_txt else '')}fy={fy_bot_disp:.0f} MPa</div>
    </div>
    <div class="spec-hero-card">
      <div class="spec-hero-lbl">기초판 상부 주철근 (X·Y 동일)</div>
      <div class="spec-hero-val">{escape(top_main)}</div>
      <div class="spec-hero-sub">{escape(top_area_txt + ' · ' if top_area_txt else '')}fy={fy_top_disp:.0f} MPa</div>
    </div>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. 확정 지내력기초 규격 · 지반조건 및 배근 상세</div>
    <table>
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 48 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 48 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">구분</th>
          <th class="g-end">기초판 · 타워크레인 제원</th>
          <th class="g-end">구분</th>
          <th>지반 · 작용하중 제원</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <th class="td-ro g-end">기초판 치수 (m)</th>
          <td class="td-emph g-end">{f'비정형 다각형 (면적 {geom.cap_area_m2:.1f} m²)<br>외접 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × 두께 {geom.cap_thickness_m:.2f} m' if geom.is_irregular_cap else f'가로 {geom.cap_width_x_m:.2f} × 세로 {geom.cap_width_y_m:.2f} × 두께 {geom.cap_thickness_m:.2f} m'}</td>
          <th class="td-ro g-end">기초 형식 / 지반</th>
          <td class="td-emph">지내력기초 (직접기초)<br>{escape(soil.soil_label)}</td>
        </tr>
        <tr>
          <th class="td-ro g-end">재료 강도</th>
          <td class="td-l g-end">fck = {dc.fck_MPa:.0f} MPa / fy = {dc.fy_MPa:.0f} (D16↑), {fy_sm:.0f} MPa (D13↓)</td>
          <th class="td-ro g-end">허용지내력 / 마찰</th>
          <td class="td-l">qa = {qa_disp:,.1f} {escape(s_lbl)} (할증 1.0배) / μ = {soil.friction_coeff_mu:.2f}</td>
        </tr>
        <tr>
          <th class="td-ro g-end">적용 타워크레인</th>
          <td class="td-l g-end"><b>{escape(crane_desc)}</b> (마스트 {us.m_to_dist(mx_m):,.2f}×{us.m_to_dist(my_m):,.2f} {escape(d_lbl)})</td>
          <th class="td-ro g-end">지배 작용하중 요약</th>
          <td class="td-l">가동 M={us.kNm_to_moment(gov_in.M_overturning_kNm):,.0f} / 비가동 M={us.kNm_to_moment(gov_out.M_overturning_kNm):,.0f} {escape(m_lbl)}</td>
        </tr>
      </tbody>
    </table>

    <table style="margin-top:7px;">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 48 / 144);">
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 48 / 144);">
      </colgroup>
      <thead>
        <tr>
          <th class="g-end">배근 구분</th>
          <th class="g-end">X방향 배근 (D16↑ {dc.fy_MPa:.0f} / D13↓ {fy_sm:.0f} MPa)</th>
          <th class="g-end">배근 구분</th>
          <th>Y방향 배근 (D16↑ {dc.fy_MPa:.0f} / D13↓ {fy_sm:.0f} MPa)</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td class="td-ro g-end">하부 주철근</td>
          <td class="td-emph g-end">{escape(bot_main)}</td>
          <td class="td-ro g-end">하부 주철근</td>
          <td class="td-emph">{escape(bot_y_main)}</td>
        </tr>
        <tr>
          <td class="td-ro g-end">상부 주철근</td>
          <td class="td-emph g-end">{escape(top_main)}</td>
          <td class="td-ro g-end">상부 주철근</td>
          <td class="td-emph">{escape(top_y_main)}</td>
        </tr>
{add_rebar_row_html}      </tbody>
    </table>
    <div class="cond-bar" style="margin-top:6px;">
      • 지반 안정성 요약 (사용하중 360° 포락):
      <b>최대 접지압 q_max</b> = {qmax_disp:,.1f} {escape(s_lbl)} (허용 {qa_disp:,.1f})
      <span class="cond-sep">|</span>
      <b>유효접지율</b> = 가동 {evaluation.governing_in_service_contact_ratio*100:.1f}% / 비가동 {evaluation.governing_out_service_contact_ratio*100:.1f}%
      <span class="cond-sep">|</span>
      <b>전도·활동 FS</b> = {evaluation.governing_out_service_fs_ot:.2f} / {evaluation.governing_fs_sliding:.2f}<br>
      ※ 항목별 OK/NG 판정표 및 상세 산정근거는 <b>[{'별첨 1·2·3' if midas_appendix_html else '별첨 1·2'}]</b> 참조
    </div>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 2. 종합 구조검토 의견 및 시공 시 유의사항</div>
    <table class="opinion-box">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 120 / 144);">
      </colgroup>
      <tr>
        <th class="g-end">종합 판정</th>
        <td><b style="color:{'#15803d' if evaluation.is_all_ok else '#dc2626'};">{'구조 안전성 적합 (OK)' if evaluation.is_all_ok else '보강·재설계 필요 (NG)'}</b> &nbsp;—&nbsp; 최대 D/C = <b>{evaluation.max_dc_ratio:.3f}</b> &nbsp;/&nbsp; 지내력기초 {geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m &nbsp;/&nbsp; qa = {qa_disp:,.1f} {escape(s_lbl)}</td>
      </tr>
      <tr>
        <th class="g-end">구조검토 의견</th>
        <td>{opinion_html}</td>
      </tr>
    </table>
    <div class="notes">
      <b>[시공 및 품질관리 필수 유의사항]</b><br>
      {notes_html}
    </div>
  </div>
</div>

{appendix_html}
{midas_appendix_html}
{midas_ct_script_html}
{_IFRAME_AUTOFIT_SCRIPT}
</body>
</html>"""
