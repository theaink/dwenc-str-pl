"""[모듈 3] 타워크레인 PHC 말뚝기초 A4 구조검토의견서(갑지 + 별첨 1·2) HTML 빌더.

- 갑지 (1페이지): 현장 시공에 즉시 필요한 [기초판 규격 · PHC 파일 본수/배치 · 상/하부 주철근 배근표 · 종합 의견/시공 유의사항]을 최우선 배치
- 별첨 1 (2페이지): 말뚝 평면 배치도 · 360° 선회 반력 포락도 · 말뚝 좌표표
- 별첨 2 (3페이지): 타워크레인 작용하중 상세표 · KDS 항목별 OK/NG 검토 근거표 · 기초판 휨철근 산정 근거표

대우건설 건축기술팀 공식 A4 세로 규격·144칸 공통 격자 스타일을 적용하며,
외부 폰트 CDN 없이 현장 폐쇄망에서도 즉시 렌더링·인쇄/PDF 저장이 가능하다.
"""

from __future__ import annotations

import base64
from datetime import datetime
from html import escape
from io import BytesIO
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt

from modules.tower_crane_pile.engine.analyzer import (
    _resolve_fy_for_spec,
    _resolve_fy_small_MPa,
    format_combo_label_ko,
)
from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput, SingleDesignEvaluation
from modules.tower_crane_pile.visuals.interactive_view import build_cad_plan_svg, build_polar_reactions_svg


def _split_rebar_spec(spec: str) -> tuple[str, str]:
    """'D22@200 (1,936 mm²/m)' -> ('D22@200', '1,936 mm²/m') 분리."""
    txt = str(spec or "").strip()
    if "(" in txt and txt.endswith(")"):
        head, rest = txt.split("(", 1)
        return head.strip(), rest[:-1].strip()
    return txt, ""


def _format_pile_count_line(n_piles: int, pattern_name: str) -> str:
    """'5본 (중심1 + 외곽4)' -> '총 5본 (중심1+외곽4)'."""
    pat = str(pattern_name or "").strip()
    if "(" in pat and ")" in pat:
        inner = pat.split("(", 1)[1].rsplit(")", 1)[0].replace(" + ", "+").strip()
        if inner == f"{n_piles}본":
            outer = pat.split("(", 1)[0].strip()
            return f"총 {n_piles}본 ({outer})" if outer else f"총 {n_piles}본"
        return f"총 {n_piles}본 ({inner})"
    return f"총 {n_piles}본 ({pat})" if pat else f"총 {n_piles}본"


def default_tc_opinion_summary_text(
    design_input: AutoDesignInput,
    evaluation: SingleDesignEvaluation,
    crane_label: str = "",
) -> str:
    """타워크레인 PHC 말뚝기초 구조검토의견서 기본 종합 구조검토 의견 (담당자 편집 초기값 겸용)."""
    geom = evaluation.geometry
    pile = evaluation.pile
    cap = evaluation.cap_result
    dc = design_input.design_constraints
    crane_desc = crane_label or design_input.project_info.name
    bot_main, _ = _split_rebar_spec(cap.rebar_spec_bot_x)
    top_main, _ = _split_rebar_spec(cap.rebar_spec_top_x)
    if evaluation.is_all_ok:
        return (
            f"{crane_desc} 기초로 기초판 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m "
            f"(fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa) 및 {pile.name} {geom.n_piles}본 ({geom.pattern_name}), "
            f"하부 주철근 {bot_main} (X·Y 동일), 상부 주철근 {top_main} (X·Y 동일) 적용 시 "
            f"360° 전 방향 선회 말뚝 지지력·수평거동 및 기초판 전단·휨 강도를 모두 만족하여 "
            f"구조적으로 적정(OK, 최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
            f"(세부 항목별 검토 근거 및 도식은 별첨 참조)"
        )
    failed_str = " / ".join(evaluation.failed_reasons)
    return (
        f"[보강·재설계 필요] 검토 대상 기초안({pile.name} {geom.n_piles}본, "
        f"{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m)에서 "
        f"{failed_str} 항목이 기준을 초과(최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
        f"말뚝 규격 상향(PHC D600), 본수 증대 또는 기초판 폭·두께 확대를 검토하십시오. (세부 근거 별첨 참조)"
    )


def default_tc_opinion_notes_text(
    design_input: AutoDesignInput,
    evaluation: SingleDesignEvaluation,
) -> str:
    """타워크레인 PHC 말뚝기초 구조검토의견서 기본 시공 유의사항."""
    geom = evaluation.geometry
    pile = evaluation.pile
    dc = design_input.design_constraints
    items = [
        f"말뚝 길이 및 지지력 확인: 구조해석 모델링에 적용한 말뚝 길이는 참고용 가정치이므로, 현장 지반조건에 따라 설계 허용압축지지력({pile.allowable_compression_kN:,.0f} kN) 100% 및 허용인발지지력(10%, {pile.resolved_uplift_kN:,.0f} kN) 이상을 만족하는 관입 길이를 현장에서 확인 후 시공하고 동재하/정재하시험으로 검증할 것.",
        f"말뚝 두부 정착 상세: PHC 말뚝 두부 보강철근 및 기초판 정착 상세는 인발력({evaluation.governing_max_uplift_kN:,.1f} kN)과 두부 결합조건({geom.pile_head_condition})에 부합하도록 시공하고 두부 매립깊이(100 mm 이상)를 준수할 것.",
        f"기초판 배근 및 콘크리트 품질: 기초판 치수({geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m, fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa)와 상·하부 주철근 배근을 준수하고 정착길이를 확보할 것.",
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
            f"인접 건물 기둥 추가 축하중 반영: 일체화 영역 내 기둥 축하중 [{col_desc}]에 대해 압축·단면은 동시 작용, 인발(0.9D)은 시공 초기 미작용 조건으로 포락 검토하였으므로 시공 단계별 하중 조건을 준수할 것."
        )
    items.extend([
        "타워크레인 앵커(Fixing Angle) 별도 확인: 기초판 내 타워크레인 마스트 고정용 앵커볼트·픽싱앵글 상세는 타워크레인 제조사 제공 도면 및 시방서에 따라 별도 시공·검측할 것.",
        "최종 날인 및 승인: 본 검토서는 사전 설계·검토용이며, 최종 시공 전 관계전문기술자(구조·토질 및 기초기술사)의 확인 및 날인이 필수입니다.",
    ])
    return "\n".join(items)


def _format_notes_html(raw_text: str) -> str:
    lines = [ln.strip() for ln in str(raw_text or "").splitlines() if ln.strip()]
    out = []
    for i, ln in enumerate(lines, start=1):
        clean = ln
        if len(clean) >= 2 and clean[0].isdigit() and clean[1] in (".", ")"):
            clean = clean[2:].strip()
        if ":" in clean:
            head, body = clean.split(":", 1)
            out.append(f"{i}. <b>{escape(head.strip())}:</b> {escape(body.strip())}")
        else:
            out.append(f"{i}. {escape(clean)}")
    return "<br>\n      ".join(out)


def _common_tc_report_css() -> str:
    return """
  @page { size: A4 portrait; margin: 12mm 12mm; }
  * {
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  body {
    font-family: 'Pretendard', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
    color: #0f172a; background: #eef2f6; margin: 0; padding: 16px;
    font-size: 9.8px; line-height: 1.45; font-variant-numeric: tabular-nums;
  }
  .sheet {
    width: 210mm; max-width: 100%; margin: 0 auto; background: #ffffff;
    border: 1px solid #cbd5e1; border-radius: 8px; padding: 12mm 12mm;
    box-shadow: 0 6px 20px rgba(15,23,42,0.06);
  }
  .sheet.appendix-sheet {
    margin-top: 18px;
    break-before: page;
    page-break-before: always;
  }
  .print-bar {
    width: 210mm; max-width: 100%; margin: 0 auto 10px auto;
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
  }
  .print-hint { font-size: 11.5px; font-weight: 700; color: #475569; }
  .print-btn {
    background: #137fec; color: #fff; border: none; border-radius: 8px;
    padding: 8px 16px; font-weight: 800; font-size: 12.5px; cursor: pointer;
  }
  .disclaimer-strip {
    background: #fffbeb; border: 1px solid #fde68a; border-left: 4px solid #d97706;
    border-radius: 5px; padding: 5.5px 9px; margin-bottom: 10px;
    font-size: 8.8px; font-weight: 700; color: #78350f;
  }
  .doc-header {
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 2.5px solid #14233c; padding-bottom: 8px; margin-bottom: 11px;
  }
  .doc-brand { font-size: 13px; font-weight: 900; color: #137fec; font-style: italic; letter-spacing: -0.04em; }
  .doc-title { font-size: 21px; font-weight: 900; letter-spacing: 0.24em; color: #14233c; }

  .spec-hero-grid {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px;
    margin: 9px 0 11px 0;
  }
  .spec-hero-card {
    background: #f8fafc; border: 1.4px solid #cbd5e1; border-top: 3px solid #137fec;
    border-radius: 6px; padding: 7px 9px;
  }
  .spec-hero-card.accent {
    background: #eff6ff; border-color: #93c5fd; border-top-color: #1d4ed8;
  }
  .spec-hero-lbl { font-size: 8.2px; font-weight: 800; color: #475569; letter-spacing: 0.01em; }
  .spec-hero-val { font-size: 12.4px; font-weight: 900; color: #0f172a; margin-top: 3px; line-height: 1.25; }
  .spec-hero-sub { font-size: 8.1px; font-weight: 600; color: #64748b; margin-top: 2px; }

  .report-sec { margin-top: 13px; }
  .keep-together { break-inside: avoid; page-break-inside: avoid; }
  .sec-title {
    font-size: 11.2px; font-weight: 900; color: #14233c;
    border-left: 4px solid #137fec; padding-left: 8px; margin: 0 0 7px 0;
  }
  .cond-bar {
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 5.5px 9px; font-size: 9.0px; font-weight: 700; color: #334155;
    margin-bottom: 7px; line-height: 1.45;
  }
  .cond-sep { color: #94a3b8; margin: 0 5px; font-weight: 500; }
  table { width: 100%; border-collapse: collapse; margin: 0; table-layout: fixed; border: 1px solid #94a3b8; }
  tr { break-inside: avoid; page-break-inside: avoid; }
  th, td {
    border: 1px solid #cbd5e1; padding: 4.5px 5.5px; text-align: center;
    vertical-align: middle; word-break: keep-all; overflow-wrap: anywhere;
  }
  thead th {
    background: #e2e8f0; color: #0f172a; font-weight: 800; font-size: 8.8px;
    border-bottom: 1.5px solid #94a3b8;
  }
  tbody td { font-size: 8.9px; }
  .g-end { border-right: 1.4px solid #94a3b8 !important; }
  .td-l { text-align: left !important; padding-left: 7px !important; }
  .td-ro { background: #f8fafc; font-weight: 700; color: #334155; }
  .td-emph { background: #eff6ff; font-weight: 900; color: #1e3a8a; font-size: 9.8px !important; }

  .meta-tbl th { background: #f1f5f9; font-weight: 800; color: #1e293b; font-size: 9.2px; }
  .meta-tbl td { text-align: left; padding: 5px 8px; font-size: 9.4px; }

  .st-ok { background: #dcfce7; color: #15803d; font-weight: 900; }
  .st-ng { background: #fee2e2; color: #dc2626; font-weight: 900; }

  .opinion-box { width: 100%; border-collapse: collapse; border: 1.3px solid #94a3b8; }
  .opinion-box th {
    background: #f1f5f9; font-weight: 800; color: #14233c; font-size: 9.2px;
    text-align: center; padding: 6.5px 6px; border: 1px solid #cbd5e1;
  }
  .opinion-box td {
    text-align: left; padding: 7px 9px; font-size: 9.3px; line-height: 1.55;
    border: 1px solid #cbd5e1; color: #0f172a;
  }
  .notes {
    margin-top: 8px; padding: 8px 10px; background: #f8fafc;
    border: 1px solid #cbd5e1; border-radius: 6px; font-size: 8.7px; line-height: 1.52; color: #334155;
  }

  .fig-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 8px;
  }
  .fig-box {
    border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px; text-align: center; background: #ffffff;
  }
  .fig-box img { max-width: 100%; height: auto; display: block; margin: 0 auto; }
  .fig-cap { font-size: 8.5px; font-weight: 800; color: #475569; margin-top: 4px; }

  @media print {
    body { background: #ffffff; padding: 0; }
    .print-bar { display: none !important; }
    .sheet { border: none; border-radius: 0; box-shadow: none; padding: 0; width: 100%; }
    .sheet.appendix-sheet { margin-top: 0; }
  }
"""


_IFRAME_AUTOFIT_SCRIPT = """
<script>
(function() {
  function fitIframe() {
    try {
      if (window.frameElement) {
        var h = Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);
        if (h > 200) window.frameElement.style.height = (h + 24) + "px";
      }
    } catch (e) {}
  }
  window.addEventListener("load", fitIframe);
  if (window.ResizeObserver) { new ResizeObserver(fitIframe).observe(document.body); }
  setTimeout(fitIframe, 120);
})();
</script>"""


def build_tower_crane_opinion_report(
    project: Dict[str, Any],
    design_input: AutoDesignInput,
    evaluation: SingleDesignEvaluation,
    unit_sys: UnitSystem,
    crane_label: str = "",
    tip_bearing_label: str = "",
    constants: Optional[DesignConstants] = None,
    include_appendix_plots: bool = True,
    custom_opinion: Optional[str] = None,
    custom_notes: Optional[str] = None,
) -> str:
    """타워크레인 PHC 말뚝기초 A4 구조검토의견서 HTML 생성.

    - 갑지(1p): 기초판 규격 · 파일 본수/배치 · 상/하부 주철근 배근표 최우선 요약 + 종합 의견/유의사항
    - 별첨 1(2p): 평면 배치도 · 360° 반력 포락도 · 말뚝 좌표표
    - 별첨 2(3p): 타워크레인 작용하중표 · KDS 항목별 OK/NG 상세 검토 근거표 · 휨철근 산정근거표
    """
    consts = constants or load_design_constants()
    us = unit_sys
    f_lbl = us.force_label
    m_lbl = us.moment_label
    d_lbl = us.dist_label
    geom = evaluation.geometry
    pile = evaluation.pile
    cap = evaluation.cap_result
    dc = design_input.design_constraints
    cl = design_input.crane_loads
    mx_m, my_m = cl.effective_mast_dims_m()

    now_str = str(project.get("review_date") or datetime.now().strftime("%Y-%m-%d"))
    site_name = str(project.get("site_name") or design_input.project_info.name or "(현장명 입력)")
    author = str(project.get("author") or "㈜대우건설 건축기술팀")
    reviewer = str(project.get("reviewer") or "㈜대우건설 건축기술팀")
    contact = str(project.get("contact") or "T : 02-2288-2788")
    doc_title = str(project.get("doc_title") or "타워크레인 PHC 말뚝기초 구조안전성 검토")
    crane_desc = crane_label or design_input.project_info.name
    tip_desc = tip_bearing_label or "풍화암 1m 근입"
    head_desc = "두부 고정 (Fixed)" if geom.pile_head_condition == "fixed" else "두부 힌지 (Pinned)"

    # 1. 크레인 작용하중 상세표 (별첨 2 수록용)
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

    # 2. KDS 항목별 상세 검토표 (별첨 2 수록용)
    check_rows_html: List[str] = []
    for ck in evaluation.checks:
        dem, cap_val, u_str = ck.demand, ck.capacity, ck.unit
        if u_str == "kN":
            dem, cap_val, u_str = us.kN_to_force(dem), us.kN_to_force(cap_val), f_lbl
        elif u_str == "kN·m":
            dem, cap_val, u_str = us.kNm_to_moment(dem), us.kNm_to_moment(cap_val), m_lbl
        cat_txt = "말뚝" if ck.category == "pile" else ("기하" if ck.category == "geometry" else "기초판")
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

    # 3. 종합 의견 (갑지 수록)
    fy_sm = _resolve_fy_small_MPa(dc.fy_MPa, dc.fy_small_MPa, consts)
    fy_bot_disp = _resolve_fy_for_spec(cap.rebar_spec_bot_x, dc.fy_MPa, fy_sm, consts)
    fy_top_disp = _resolve_fy_for_spec(cap.rebar_spec_top_x, dc.fy_MPa, fy_sm, consts)
    bot_main, bot_area_txt = _split_rebar_spec(cap.rebar_spec_bot_x)
    bot_y_main, _ = _split_rebar_spec(cap.rebar_spec_bot_y)
    top_main, top_area_txt = _split_rebar_spec(cap.rebar_spec_top_x)
    top_y_main, _ = _split_rebar_spec(cap.rebar_spec_top_y)
    pile_count_line = _format_pile_count_line(geom.n_piles, geom.pattern_name)
    add_rebar_row_html = ""
    if cap.fem_2nd_check_reasons:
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
        opinion_html = (
            f"• <b>{escape(crane_desc)}</b> 기초로 <b>기초판 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m</b> "
            f"(fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa) 및 <b>{escape(pile.name)} {geom.n_piles}본 ({escape(geom.pattern_name)})</b>, "
            f"하부 주철근 <b>{escape(bot_main)} (X·Y 동일)</b>, "
            f"상부 주철근 <b>{escape(top_main)} (X·Y 동일)</b> 적용 시 "
            f"360° 전 방향 선회 말뚝 지지력·수평거동 및 기초판 전단·휨 강도를 모두 만족하여 "
            f"<b style='color:#15803d;'>구조적으로 적정(OK, 최대 D/C = {evaluation.max_dc_ratio:.3f})</b>합니다. "
            f"(세부 항목별 검토 근거 및 도식은 별첨 참조)"
        )
    else:
        failed_str = escape(" / ".join(evaluation.failed_reasons))
        opinion_html = (
            f"• <b style='color:#dc2626;'>[보강·재설계 필요]</b> 검토 대상 기초안({escape(pile.name)} {geom.n_piles}본, "
            f"{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m)에서 "
            f"<b>{failed_str}</b> 항목이 기준을 초과(최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
            f"말뚝 규격 상향(PHC D600), 본수 증대 또는 기초판 폭·두께 확대를 검토하십시오. (세부 근거 별첨 참조)"
        )

    notes_src = (
        custom_notes
        if (custom_notes is not None and str(custom_notes).strip())
        else default_tc_opinion_notes_text(design_input, evaluation)
    )
    notes_html = _format_notes_html(notes_src)

    # 4. 별첨 페이지 구성 (별첨 1: 도식/좌표표 + 별첨 2: KDS 검토 근거표)
    appendix_html = ""
    if include_appendix_plots:
        cad_plan_svg = build_cad_plan_svg(evaluation, design_input, consts, us, uid="tc_rep_plan")
        polar_svg = build_polar_reactions_svg(evaluation, us)

        coord_rows = "".join(
            f"<tr>"
            f"<td class='td-ro'>P{c.id}</td>"
            f"<td>{us.m_to_dist(c.x_m):+,.2f}</td>"
            f"<td>{us.m_to_dist(c.y_m):+,.2f}</td>"
            f"<td>{us.m_to_dist((c.x_m ** 2 + c.y_m ** 2) ** 0.5):,.2f}</td>"
            f"<td>{'중앙 말뚝' if c.is_center_pile else '외곽 말뚝'}</td>"
            f"</tr>"
            for c in geom.coordinates
        )

        appendix_html = f"""
<div class="sheet appendix-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:700; margin-top:2px;">{escape(site_name)}</div>
    </div>
    <div style="font-size:13.5px; font-weight:900; color:#14233c;">[별첨 1] 말뚝 평면 배치도 (mm 치수) · 360° 반력 분포 및 좌표표</div>
  </div>
  <div class="fig-grid">
    <div class="fig-box">
      {cad_plan_svg}
      <div class="fig-cap">그림 1. 기초판·말뚝 CAD 평면 배치도 ({escape(geom.pattern_name)}, 단위: mm)</div>
    </div>
    <div class="fig-box">
      {polar_svg}
      <div class="fig-cap">그림 2. 360° 선회 각도별 최대 압축·인발력 포락도 ({escape(f_lbl)})</div>
    </div>
  </div>
  <div class="report-sec keep-together">
    <div class="sec-title">■ 말뚝 배치 좌표표 (마스트 중심 = 0, 0 / 단위: {escape(d_lbl)})</div>
    <table>
      <colgroup>
        <col style="width:16%;"><col style="width:22%;"><col style="width:22%;"><col style="width:20%;"><col style="width:20%;">
      </colgroup>
      <thead>
        <tr><th>말뚝 번호</th><th>X 좌표 ({escape(d_lbl)})</th><th>Y 좌표 ({escape(d_lbl)})</th><th>중심거리 r ({escape(d_lbl)})</th><th>배치 구분</th></tr>
      </thead>
      <tbody>{coord_rows}</tbody>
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
    <div style="font-size:13.5px; font-weight:900; color:#14233c;">[별첨 2] KDS 구조·지반 상세 검토 근거 (OK/NG 판정표)</div>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. 적용 타워크레인 작용하중 상세 (단위: {escape(f_lbl)}, {escape(m_lbl)})</div>
    <table>
      <colgroup>
        <col style="width:24%;"><col style="width:15%;"><col style="width:14%;"><col style="width:13%;"><col style="width:14%;"><col style="width:20%;">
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
    <div class="sec-title">■ 2. KDS 항목별 말뚝 지지력 · 수평거동 · 기초판 단면 검토 결과</div>
    <table>
      <colgroup>
        <col style="width:8%;"><col style="width:27%;"><col style="width:11%;"><col style="width:11%;"><col style="width:8%;"><col style="width:9%;"><col style="width:7%;"><col style="width:19%;">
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
    <div class="sec-title">■ 3. 기초판 상·하부 휨철근 산정 근거 (KDS 14 20 20)</div>
    <table>
      <colgroup>
        <col style="width:18%;"><col style="width:13%;"><col style="width:13%;"><col style="width:11%;"><col style="width:12%;"><col style="width:12%;"><col style="width:21%;">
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

    # 지배 가동/비가동 요약(갑지 1줄 참고용)
    gov_in = max(cl.active_in_service_cases(), key=lambda c: abs(c.M_overturning_kNm))
    gov_out = max(cl.active_out_of_service_cases(), key=lambda c: abs(c.M_overturning_kNm))
    combo_header_note = (
        ' · <span style="color:#b45309; font-weight:800;">(비교용 1.2D+1.6TC 포함)</span>'
        if dc.include_conservative_16_combo
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서(타워크레인 기초) - {escape(site_name)}</title>
<style>{_common_tc_report_css()}</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(확정 기초판 규격·파일 본수·배근 요약){' + 별첨 1(배치도·극좌표·좌표표) + 별첨 2(KDS 항목별 OK/NG 근거)' if include_appendix_plots else ''}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>

<div class="sheet cover-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:600; margin-top:2px;">{escape(consts.design_code)} 기준 적용 · 단위계: {escape(us.force)} / {escape(us.dist)}{combo_header_note}</div>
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
      <div class="spec-hero-lbl">확정 말뚝 규격 · 본수</div>
      <div class="spec-hero-val">{escape(pile.name)} · {geom.n_piles}본</div>
      <div class="spec-hero-sub">{escape(geom.pattern_name)}</div>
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
    <div class="sec-title">■ 1. 확정 기초판 규격 · 파일 본수 및 배근 상세</div>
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
          <th>말뚝 · 작용하중 제원</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <th class="td-ro g-end">기초판 치수 (m)</th>
          <td class="td-emph g-end">{f'비정형 다각형 (면적 {geom.cap_area_m2:.1f} m²)<br>외접 {geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × 두께 {geom.cap_thickness_m:.2f} m' if geom.is_irregular_cap else f'가로 {geom.cap_width_x_m:.2f} × 세로 {geom.cap_width_y_m:.2f} × 두께 {geom.cap_thickness_m:.2f} m'}</td>
          <th class="td-ro g-end">말뚝 규격 / 본수</th>
          <td class="td-emph">{escape(pile.name)}<br>{escape(pile_count_line)}</td>
        </tr>
        <tr>
          <th class="td-ro g-end">재료 강도</th>
          <td class="td-l g-end">fck = {dc.fck_MPa:.0f} MPa / fy = {dc.fy_MPa:.0f} (D16↑), {fy_sm:.0f} MPa (D13↓)</td>
          <th class="td-ro g-end">말뚝 지지력 (설계)</th>
          <td class="td-l">압축 {us.kN_to_force(pile.allowable_compression_kN):,.0f} / 인발(10%) {us.kN_to_force(pile.resolved_uplift_kN):,.0f} {escape(f_lbl)}</td>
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
      • 말뚝 최대 반력 요약 (사용하중 360° 포락):
      <b>최대 압축 P_max</b> = {us.kN_to_force(evaluation.governing_max_comp_kN):,.1f} {escape(f_lbl)}
      <span class="cond-sep">|</span>
      <b>최대 인발 P_up</b> = {us.kN_to_force(evaluation.governing_max_uplift_kN):,.1f} {escape(f_lbl)}
      <span class="cond-sep">|</span>
      <b>두부 수평변위</b> = {evaluation.fem_result.max_disp_mm:.2f} mm<br>
      ※ 항목별 OK/NG 판정표 및 상세 산정근거는 <b>[별첨 1·2]</b> 참조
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
        <td><b style="color:{'#15803d' if evaluation.is_all_ok else '#dc2626'};">{'구조 안전성 적합 (OK)' if evaluation.is_all_ok else '보강·재설계 필요 (NG)'}</b> &nbsp;—&nbsp; 최대 D/C = <b>{evaluation.max_dc_ratio:.3f}</b> &nbsp;/&nbsp; 기초판 {geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m &nbsp;/&nbsp; {escape(pile.name)} {geom.n_piles}본</td>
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
{_IFRAME_AUTOFIT_SCRIPT}
</body>
</html>"""
