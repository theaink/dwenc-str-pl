"""[모듈 3] 타워크레인 PHC 말뚝기초 A4 구조검토의견서(갑지 + 별첨 도식) HTML 빌더.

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

from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput, SingleDesignEvaluation
from modules.tower_crane_pile.visuals.plotter import plot_plan_layout, plot_polar_reactions


def _fig_to_base64_png(fig: plt.Figure) -> str:
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=135, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def default_tc_opinion_notes_text(
    design_input: AutoDesignInput,
    evaluation: SingleDesignEvaluation,
) -> str:
    """타워크레인 PHC 말뚝기초 구조검토의견서 기본 시공 유의사항."""
    geom = evaluation.geometry
    pile = evaluation.pile
    dc = design_input.design_constraints
    return "\n".join([
        f"말뚝 지지력 확인: 현장 시공 말뚝({pile.name}, {geom.n_piles}본)은 설계 허용압축지지력({pile.allowable_compression_kN:,.0f} kN) 100% 및 인발지지력(10%, {pile.resolved_uplift_kN:,.0f} kN) 이상을 확보할 수 있는 지지층(풍화암 근입 등)에 안착하고 동재하/정재하시험으로 검증할 것.",
        f"말뚝 두부 정착 상세: PHC 말뚝 두부 보강철근 및 기초판 정착 상세는 인발력({evaluation.governing_max_uplift_kN:,.1f} kN)과 두부 결합조건({geom.pile_head_condition})에 부합하도록 시공하고 두부 매립깊이(100 mm 이상)를 준수할 것.",
        f"기초판 배근 및 콘크리트 품질: 기초판 치수({geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m, fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa)와 상·하부 주철근 배근을 준수하고, 들뜸·인발 발생 시 상부 인장철근 정착길이를 확보할 것.",
        "타워크레인 앵커(Fixing Angle) 별도 확인: 기초판 내 타워크레인 마스트 고정용 앵커볼트·픽싱앵글 상세는 타워크레인 제조사 제공 도면 및 시방서에 따라 별도 시공·검측할 것.",
        "최종 날인 및 승인: 본 검토서는 사전 설계·검토용이며, 최종 시공 전 관계전문기술자(구조·토질 및 기초기술사)의 확인 및 날인이 필수입니다.",
    ])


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
    border: 1px solid #cbd5e1; padding: 4.8px 3.5px; text-align: center; vertical-align: middle;
    word-break: keep-all; overflow-wrap: break-word; font-size: 9.0px;
  }
  th { background: #e5eaf1; color: #1e293b; font-weight: 800; line-height: 1.24; }
  .meta-tbl th { background: #e5eaf1; font-size: 9.4px; }
  .meta-tbl td { text-align: left; padding: 5.5px 8px; font-weight: 600; font-size: 9.5px; }
  .g-end { border-right: 1px solid #94a3b8 !important; }
  td.td-ro { background: #f4f7fa; color: #0f274c; font-weight: 700; }
  td.td-l { text-align: left; padding-left: 6px; padding-right: 6px; }
  td.st-ok { background: #f0fdf4; color: #15803d; font-weight: 900; }
  td.st-ng { background: #fef2f2; color: #dc2626; font-weight: 900; }

  .opinion-box th { background: #e5eaf1; font-size: 9.4px; }
  .opinion-box td { text-align: left; padding: 7px 9px; line-height: 1.55; font-size: 9.4px; }
  .notes {
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 8px 11px; font-size: 9.1px; color: #334155; line-height: 1.56;
    margin-top: 8px;
  }
  .fig-grid {
    display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 8px;
  }
  .fig-box {
    border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px; background: #fff; text-align: center;
  }
  .fig-box img { width: 100%; height: auto; max-height: 92mm; object-fit: contain; display: block; margin: 0 auto; }
  .fig-cap { font-size: 8.8px; font-weight: 700; color: #334155; margin-top: 4px; }

  @media print {
    body { background: #fff; padding: 0; }
    .print-bar { display: none; }
    .sheet { width: 100%; border: none; box-shadow: none; padding: 0; border-radius: 0; }
    .sheet.appendix-sheet { margin-top: 0; }
  }
"""


_IFRAME_AUTOFIT_SCRIPT = """<script>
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
    """타워크레인 PHC 말뚝기초 A4 구조검토의견서(갑지 + 별첨 배치/극좌표 도식) HTML 생성."""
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

    now_str = str(project.get("review_date") or datetime.now().strftime("%Y-%m-%d"))
    site_name = str(project.get("site_name") or design_input.project_info.name or "(현장명 입력)")
    author = str(project.get("author") or "㈜대우건설 건축기술팀")
    reviewer = str(project.get("reviewer") or "㈜대우건설 건축기술팀")
    contact = str(project.get("contact") or "T : 02-2288-2788")
    doc_title = str(project.get("doc_title") or "타워크레인 PHC 말뚝기초 구조안전성 검토")
    crane_desc = crane_label or design_input.project_info.name

    # 1. 크레인 작용하중 표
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
            f"<td>마스트 폭 {us.m_to_dist(cl.mast_base_width_m):,.2f} {escape(d_lbl)}</td>"
            f"</tr>"
        )

    # 2. KDS 항목별 구조·지반 검토 결과표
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
            f"<td class='td-l'>{escape(ck.governing_combo)}</td>"
            f"</tr>"
        )

    # 3. 종합 의견
    if custom_opinion and str(custom_opinion).strip():
        opinion_html = "<br>".join(escape(ln.strip()) for ln in str(custom_opinion).splitlines() if ln.strip())
    elif evaluation.is_all_ok:
        opinion_html = (
            f"• <b>{escape(crane_desc)}</b>의 기초로 <b>{escape(pile.name)} {geom.n_piles}본 ({escape(geom.pattern_name)})</b> 및 "
            f"기초판 <b>{geom.cap_width_x_m:.2f} × {geom.cap_width_y_m:.2f} × {geom.cap_thickness_m:.2f} m</b> "
            f"(fck={dc.fck_MPa:.0f} MPa, fy={dc.fy_MPa:.0f} MPa)를 적용하여 360° 전 방향 선회 검토를 수행한 결과, "
            f"말뚝 최대 압축력({us.kN_to_force(evaluation.governing_max_comp_kN):,.1f} {escape(f_lbl)}), "
            f"최대 인발력({us.kN_to_force(evaluation.governing_max_uplift_kN):,.1f} {escape(f_lbl)}), "
            f"두부 수평변위({evaluation.fem_result.max_disp_mm:.2f} mm) 및 기초판 전단·휨 강도가 모두 KDS 기준을 충족하여 "
            f"<b style='color:#15803d;'>구조적으로 적정(OK, 최대 D/C = {evaluation.max_dc_ratio:.3f})</b>합니다."
        )
    else:
        failed_str = escape(" / ".join(evaluation.failed_reasons))
        opinion_html = (
            f"• <b style='color:#dc2626;'>[보강·재설계 필요]</b> 검토 대상 기초안({escape(pile.name)} {geom.n_piles}본, "
            f"{geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m)에서 "
            f"<b>{failed_str}</b> 항목이 기준을 초과(최대 D/C = {evaluation.max_dc_ratio:.3f})합니다. "
            f"말뚝 규격 상향(PHC D600), 본수 증대 또는 기초판 폭·두께 확대를 검토하십시오."
        )

    notes_src = (
        custom_notes
        if (custom_notes is not None and str(custom_notes).strip())
        else default_tc_opinion_notes_text(design_input, evaluation)
    )
    notes_html = _format_notes_html(notes_src)

    # 4. 별첨 페이지 (배치도 + 360° 극좌표 + 말뚝 좌표표)
    appendix_html = ""
    if include_appendix_plots:
        fig_plan = plot_plan_layout(evaluation, design_input, consts, us)
        b64_plan = _fig_to_base64_png(fig_plan)
        fig_polar = plot_polar_reactions(evaluation, us)
        b64_polar = _fig_to_base64_png(fig_polar)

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
    <div style="font-size:13.5px; font-weight:900; color:#14233c;">[별첨] 말뚝 평면 배치도 · 360° 반력 분포 및 좌표표</div>
  </div>
  <div class="fig-grid">
    <div class="fig-box">
      <img src="data:image/png;base64,{b64_plan}" alt="기초판 말뚝 평면 배치도">
      <div class="fig-cap">그림 1. 기초판·말뚝 평면 배치도 ({escape(geom.pattern_name)})</div>
    </div>
    <div class="fig-box">
      <img src="data:image/png;base64,{b64_polar}" alt="360도 선회 말뚝 반력 분포">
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
</div>"""

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서(타워크레인 기초) - {escape(site_name)}</title>
<style>{_common_tc_report_css()}</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(타워크레인 기초 구조검토 요약){' + 별첨(평면 배치도·360° 극좌표·좌표표) 1페이지' if include_appendix_plots else ''}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>

<div class="sheet cover-sheet">
  <div class="disclaimer-strip">⚠️ {escape(consts.disclaimer_text)}</div>
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:9.8px; color:#64748b; font-weight:600; margin-top:2px;">{escape(consts.design_code)} 기준 적용 · 단위계: {escape(us.force)} / {escape(us.dist)}</div>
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

  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. 타워크레인 적용 기종 및 기초 설계 조건</div>
    <div class="cond-bar">
      • 기종: {escape(crane_desc)}<span class="cond-sep">|</span>말뚝: {escape(pile.name)} {geom.n_piles}본 (L={geom.pile_length_m:.1f}m, 두부 {escape(geom.pile_head_condition)})<span class="cond-sep">|</span>기초판: {geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m (체적 {evaluation.concrete_volume_m3:.1f} m³)<br>
      • 허용지지력: 압축 {us.kN_to_force(pile.allowable_compression_kN):,.1f} / 인발(10%) {us.kN_to_force(pile.resolved_uplift_kN):,.1f} {escape(f_lbl)}<span class="cond-sep">|</span>재료: fck={dc.fck_MPa:.0f} / fy={dc.fy_MPa:.0f} MPa<span class="cond-sep">|</span>선단 지지: {escape(tip_bearing_label or '풍화암 1m 근입')}
    </div>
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
    <div class="sec-title">■ 2. KDS 말뚝 지지력 · 수평거동 · 기초판 단면 검토 결과</div>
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
    <div class="cond-bar" style="margin-top:6px;">
      • 기초판 추천 배근 (d_bot={cap.d_bot_m:.2f}m, d_top={cap.d_top_m:.2f}m):
      <b>하부X</b> {escape(cap.rebar_spec_bot_x)} <span class="cond-sep">|</span>
      <b>하부Y</b> {escape(cap.rebar_spec_bot_y)} <span class="cond-sep">|</span>
      <b>상부X</b> {escape(cap.rebar_spec_top_x)} <span class="cond-sep">|</span>
      <b>상부Y</b> {escape(cap.rebar_spec_top_y)}
    </div>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 3. 종합 구조검토 의견 및 시공 시 유의사항</div>
    <table class="opinion-box">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 120 / 144);">
      </colgroup>
      <tr>
        <th class="g-end">종합 판정</th>
        <td><b style="color:{'#15803d' if evaluation.is_all_ok else '#dc2626'};">{'구조 안전성 적합 (OK)' if evaluation.is_all_ok else '보강·재설계 필요 (NG)'}</b> &nbsp;—&nbsp; 최대 D/C = <b>{evaluation.max_dc_ratio:.3f}</b> &nbsp;/&nbsp; {escape(pile.name)} {geom.n_piles}본 &nbsp;/&nbsp; 기초판 {geom.cap_width_x_m:.2f}×{geom.cap_width_y_m:.2f}×{geom.cap_thickness_m:.2f} m</td>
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
