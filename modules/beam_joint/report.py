"""[모듈 1] RC 보 수직·수평 이어치기 다중 부재 A4 구조검토의견서(갑지 + 부재별 별첨) HTML 빌더.

장비하중 검토의견서(modules/equip_load/report.py)와 동일한
DAEWOO E&C 공식 A4 세로 규격·144칸 공통 격자·beST/MIDAS 스타일 산정근거 시트를 적용한다.
- 갑지(1페이지): 선택된 복수 보 부재의 제원·검토결과 통합 요약표 + 종합 판정·의견·시공 유의사항
- 별첨(2페이지~): 부재별 상세 검토서 (1부재 = A4 1페이지: SVG 모식도 + KDS 상세 산정근거)
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional


# =============================================================================
# 1. 기본 시공 유의사항 및 공통 HTML 포맷 헬퍼
# =============================================================================
def default_vertical_notes_text(surface_cond: str, mu: float, is_pos_mode: bool = False) -> str:
    """수직 이어치기 구조검토의견서 기본 시공 유의사항."""
    pos_note = (
        "이어치기 위치 준수: 2차 본사 검토(위치 기반 전단력 감소) 적용 시 도면 및 현장 먹메김에 이어치기 거리(x)를 명확히 표기하고, 추천 구간(D ~ D+1,000 mm) 내 시공을 원칙으로 함."
        if is_pos_mode
        else "단부 위험구간 회피: 수직 이어치기는 가급적 기둥면으로부터 보 춤(D) 이상 이격된 구간(추천 D ~ D+1,000 mm)에 계획하여 단부 부모멘트·전단 집중을 회피할 것."
    )
    return "\n".join([
        f"이어치기면 표면 처리: 콘크리트 타설 전 레이턴스·이물질을 완전히 제거하고, 설계 마찰계수(μ={mu:g}, {surface_cond})에 부합하는 표면 상태(조면 시 6 mm 이상 거칠기 치핑)를 확보할 것.",
        "추가 보강근 정착 및 배근: 추가 보강이 필요한 경우 이어치기면 양측으로 KDS 14 20 52 인장정착길이(ld) 이상을 확보하여 배근하며, 1열 순간격(s_min) 미달 시 2열 이상 분산 배근을 적용할 것.",
        pos_note,
        "집중하중·횡력 지배 부재: 작은보 교차부(집중전단) 또는 지진·횡력 지배 보 부재는 별도 구조계산서의 실제 계수전단력(Vu)을 적용해 재검토해야 함.",
        "현장 시공 검측: 후속 타설 전 이어치기면 습윤 양생, 철근 피복두께 및 순간격을 감리자 입회 하에 확인한 후 타설을 진행할 것.",
    ])


def default_horizontal_notes_text(
    surface_cond: str,
    mu: float,
    bar_dia: int,
    hook_ext_mm: float,
) -> str:
    """수평 이어치기 구조검토의견서 기본 시공 유의사항."""
    return "\n".join([
        f"이어치기면 표면 처리: 하부 1차 타설면의 레이턴스·이물질을 제거하고, 설계 마찰계수(μ={mu:g}, {surface_cond}) 조건(조면 시 6 mm 이상 거칠기 확보)을 만족시킨 후 상부 2차 타설을 진행할 것.",
        f"추가 다우얼바 정착 확보: 수평 이어치기면을 관통하는 전단마찰 보강근(D{bar_dia})은 상·하부 타설 구간 각각에 KDS 14 20 52 인장정착길이(일자 ld 또는 90° 표준갈고리 ldh, 끝단 연장 12db ≥ {hook_ext_mm:.0f} mm)를 확보할 것.",
        "90° 갈고리 0.7 저감 조건: 측면 피복 65 mm 이상(스터럽 내측 이격) 및 단부 피복 50 mm 이상 확보 시에만 적용 가능하며, 90° 구부림 끝단은 보 길이 방향(종방향)으로 배근할 것.",
        "초과철근 저감 적용 제한: 지진하중 저항 등 철근 항복강도(fy)의 완전 발휘가 필수인 구간에는 초과철근 정착길이 저감계수(Avf,req/Avf,prov)를 적용할 수 없음.",
        "스터럽 간이 정착 구분: D16 이하 폐쇄형 스터럽(종방향 주근을 감싸는 90°/135° 갈고리, 6db 이상 연장)만 KDS 14 20 52 4.4.4(2) 간이 정착이 가능하며, D19 이상 또는 단독 다우얼바는 상·하부 정착길이를 개별 확보할 것.",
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


def _status_td(text: str, level: str) -> str:
    cls_map = {"ok": "st-ok", "warn": "st-warn", "ng": "st-ng", "muted": "st-muted"}
    cls = cls_map.get(level, "st-muted")
    txt = str(text or "-")
    if "(" in txt and ")" in txt:
        idx = txt.find("(")
        head = txt[:idx].strip()
        sub = txt[idx:].strip()
        if head:
            return (
                f"<td class='{cls}'>"
                f"<div class='st-head'>{escape(head)}</div>"
                f"<div class='st-sub'>{escape(sub)}</div>"
                f"</td>"
            )
    return f"<td class='{cls}'><div class='st-only'>{escape(txt)}</div></td>"


def _eng_row(
    sym: str,
    val: str,
    unit: str = "",
    note: str = "",
    cmp_sym: str = "",
    rhs: str = "",
    res: str = "",
    row_cls: str = "",
) -> str:
    cls_attr = f" class='{row_cls}'" if row_cls else ""
    if cmp_sym:
        return (
            f"<tr{cls_attr}>"
            f"<td class='c-sym'>{sym}</td>"
            f"<td class='c-eq'>=</td>"
            f"<td class='c-num'>{val}</td>"
            f"<td class='c-unit'>{unit}</td>"
            f"<td class='c-cmp'>{cmp_sym}</td>"
            f"<td class='c-rhs'>{rhs}</td>"
            f"<td class='c-res'>{res}</td>"
            f"</tr>"
        )
    return (
        f"<tr{cls_attr}>"
        f"<td class='c-sym'>{sym}</td>"
        f"<td class='c-eq'>=</td>"
        f"<td class='c-num'>{val}</td>"
        f"<td class='c-unit'>{unit}</td>"
        f"<td class='c-note' colspan='3'>{note}</td>"
        f"</tr>"
    )


def _common_report_css() -> str:
    """장비하중 구조검토의견서와 1:1 통일된 A4 세로 스타일시트."""
    return """
  @page { size: A4 portrait; margin: 12mm 12mm; }
  * {
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }
  body {
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
    color: #0f172a; background: #eef2f6; margin: 0; padding: 16px;
    font-size: 10.0px; line-height: 1.46; font-variant-numeric: tabular-nums;
  }
  .sheet {
    width: 210mm; max-width: 100%; margin: 0 auto; background: #ffffff;
    border: 1px solid #cbd5e1; border-radius: 8px; padding: 13mm 12mm;
    box-shadow: 0 6px 20px rgba(15,23,42,0.06);
  }
  .sheet.appendix-sheet {
    margin-top: 20px;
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
  .doc-header {
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 2.5px solid #14233c; padding-bottom: 9px; margin-bottom: 14px;
  }
  .doc-brand { font-size: 13px; font-weight: 900; color: #137fec; font-style: italic; letter-spacing: -0.04em; }
  .doc-title { font-size: 21.5px; font-weight: 900; letter-spacing: 0.26em; color: #14233c; }

  .report-sec { margin-top: 17px; }
  .keep-together { break-inside: avoid; page-break-inside: avoid; }
  .sec-title {
    font-size: 11.6px; font-weight: 900; color: #14233c;
    border-left: 4px solid #137fec; padding-left: 8px; margin: 0 0 8px 0;
    break-after: avoid; page-break-after: avoid;
  }
  .cond-bar {
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 6.5px 10px; font-size: 9.4px; font-weight: 700; color: #334155;
    margin-bottom: 8px; line-height: 1.45;
    break-after: avoid; page-break-after: avoid;
  }
  .cond-sep { color: #94a3b8; margin: 0 5px; font-weight: 500; }
  .nowrap { white-space: nowrap; }
  .num { white-space: nowrap; font-size: 9.4px; }
  .cs-main { font-weight: 700; line-height: 1.22; }
  .cs-sub { font-size: 8.3px; color: #475569; line-height: 1.22; margin-top: 1.5px; }

  table { width: 100%; border-collapse: collapse; margin: 0; table-layout: fixed; border: 1px solid #94a3b8; }
  tr { break-inside: avoid; page-break-inside: avoid; }
  thead { display: table-header-group; }
  th, td {
    border: 1px solid #cbd5e1; padding: 5.5px 3px; text-align: center; vertical-align: middle;
    word-break: keep-all; overflow-wrap: break-word; font-size: 9.3px;
  }
  th {
    background: #e5eaf1; color: #1e293b; font-weight: 800; font-size: 9.0px;
    line-height: 1.24; padding: 5px 2.5px;
  }
  thead tr.r1 th { height: 22px; font-size: 9.4px; font-weight: 800; border-bottom: 1px solid #b0becf; }
  thead tr.r2 th { height: 27px; font-size: 8.8px; font-weight: 700; border-bottom: 1.5px solid #94a3b8; border-right-color: #b0becf; }
  th.g-c1 { background: #e5eaf1; color: #1e293b; }
  th.g-c2 { background: #dae3ef; color: #162d4d; }
  th.g-c3 { background: #dfe5ec; color: #0f172a; }
  .g-end { border-right: 1px solid #94a3b8 !important; }
  td.td-ro { background: #f4f7fa; color: #0f274c; font-weight: 700; }
  td.td-l { text-align: left; padding-left: 7px; padding-right: 7px; }

  .meta-tbl th { background: #e5eaf1; color: #1e293b; font-size: 9.7px; }
  .meta-tbl td { text-align: left; padding: 6.5px 9px; font-weight: 600; font-size: 9.9px; }

  td.st-ok { background: #f0fdf4; color: #15803d; padding: 5px 2.5px; }
  td.st-warn { background: #fffbeb; color: #b45309; padding: 5px 2.5px; }
  td.st-ng { background: #fef2f2; color: #dc2626; padding: 5px 2.5px; }
  td.st-muted { background: #f8fafc; color: #64748b; padding: 5px 2.5px; }
  .st-head { font-size: 9.5px; font-weight: 900; line-height: 1.16; white-space: nowrap; }
  .st-sub { font-size: 8.0px; font-weight: 700; line-height: 1.2; margin-top: 1.5px; }
  .st-only { font-size: 9.0px; font-weight: 800; line-height: 1.2; }

  .opinion-box th { background: #e5eaf1; white-space: normal; line-height: 1.35; font-size: 9.5px; }
  .opinion-box td { text-align: left; padding: 7.5px 10px; line-height: 1.58; font-size: 9.7px; }
  .appx-ref { margin-top: 7px; font-size: 9.2px; color: #1e3a8a; font-weight: 600; }
  .notes {
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 9px 12px; font-size: 9.5px; color: #334155; line-height: 1.62;
    margin-top: 10px;
  }

  /* 별첨 페이지 */
  .appx-header {
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 2px solid #14233c; padding-bottom: 7px; margin-bottom: 10px;
  }
  .appx-site { font-size: 10px; font-weight: 700; color: #475569; margin-left: 8px; }
  .appx-heading { font-size: 13.0px; font-weight: 900; color: #14233c; letter-spacing: -0.01em; }
  .appx-card {
    border: 1px solid #94a3b8; border-radius: 7px; overflow: hidden; background: #ffffff;
    margin-bottom: 9px; break-inside: avoid; page-break-inside: avoid;
  }
  .appx-card-hdr {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    background: #f1f5f9; border-bottom: 1px solid #cbd5e1; padding: 5px 10px;
  }
  .appx-card-title { font-size: 9.6px; color: #0f172a; display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }
  .appx-num {
    background: #14233c; color: #ffffff; font-size: 8.5px; font-weight: 800;
    padding: 1.5px 6px; border-radius: 4px; margin-right: 3px;
  }
  .appx-pill { font-size: 8.9px; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }
  .p-ok { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
  .p-warn { background: #fef3c7; color: #b45309; border: 1px solid #fcd34d; }
  .p-ng { background: #fee2e2; color: #dc2626; border: 1px solid #fca5a5; }
  .appx-svg-wrap { padding: 6px 10px; text-align: center; background: #ffffff; }
  .appx-svg-wrap > div {
    display: inline-block !important; width: auto !important; max-width: 100% !important;
    padding: 6px !important; border-radius: 8px !important;
  }
  .appx-svg-wrap svg {
    width: auto !important; max-width: 100% !important; max-height: 74mm !important;
    height: auto !important; display: block; margin: 0 auto;
  }
  .appx-svg-wrap.compact svg { max-height: 56mm !important; }
  .appx-svg-wrap.wide > div { display: block !important; width: 100% !important; }
  .appx-svg-wrap.wide svg { width: 100% !important; max-height: 62mm !important; }
  .appx-svg-cap {
    margin-top: 4px; font-size: 8.6px; font-weight: 600; color: #1e3a8a; text-align: left;
    padding: 0 2px; line-height: 1.4;
  }

  /* 별첨 하단 beST/MIDAS 스타일 KDS 상세 산정근거 시트 */
  .appx-calc-wrap { margin-top: 8px; }
  .appx-eng-fset {
    border: 1px solid #334155; border-radius: 2px; background: #ffffff;
    padding: 6px 13px 8px 13px; margin: 0 0 8px 0;
    break-inside: avoid; page-break-inside: avoid;
  }
  .appx-eng-fset:last-child { margin-bottom: 0; }
  .appx-eng-legend {
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
    font-size: 10.2px; font-weight: 800; color: #0f172a; padding: 0 6px;
  }
  table.appx-eng-tbl {
    width: auto !important; table-layout: auto !important; border: none !important;
    border-collapse: collapse; margin: 0 0 2px 10px;
    font-family: 'Consolas', 'D2Coding', 'Pretendard', monospace;
    font-size: 9.3px; line-height: 1.48; color: #111827; font-variant-numeric: tabular-nums;
  }
  table.appx-eng-tbl td {
    border: none !important; background: transparent !important;
    padding: 1px 0 !important; vertical-align: baseline; white-space: nowrap; font-size: 9.3px;
  }
  table.appx-eng-tbl sub { font-size: 0.72em; line-height: 0; }
  table.appx-eng-tbl td.c-sym  { width: 68px; min-width: 68px; text-align: left; }
  table.appx-eng-tbl td.c-eq   { width: 16px; min-width: 16px; text-align: center; }
  table.appx-eng-tbl td.c-num  { width: 58px; min-width: 58px; text-align: right; font-weight: 600; }
  table.appx-eng-tbl td.c-unit { width: 56px; min-width: 56px; padding-left: 4px !important; text-align: left; }
  table.appx-eng-tbl td.c-cmp  { width: 26px; min-width: 26px; text-align: center; font-weight: 700; }
  table.appx-eng-tbl td.c-rhs  { text-align: left; font-weight: 600; }
  table.appx-eng-tbl td.c-res  { padding-left: 10px !important; text-align: left; font-weight: 700; }
  table.appx-eng-tbl td.c-note {
    padding-left: 8px !important; text-align: left; color: #475569;
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif; font-size: 8.8px;
  }
  table.appx-eng-tbl tr.chk-ok td    { color: #1d4ed8; }
  table.appx-eng-tbl tr.chk-ng td    { color: #dc2626; }
  table.appx-eng-tbl tr.chk-warn td  { color: #b45309; }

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
  if (document.fonts && document.fonts.ready) { document.fonts.ready.then(fitIframe); }
  if (window.ResizeObserver) { new ResizeObserver(fitIframe).observe(document.body); }
  setTimeout(fitIframe, 120);
})();
</script>"""


# =============================================================================
# 2. 수직 이어치기 다중 부재 A4 구조검토의견서 HTML 빌더
# =============================================================================
def _vj_status_meta(res: Dict[str, Any]) -> tuple[str, str, str]:
    """(표시 문구, pill class, level)"""
    ab = int(res["active_dia"])
    if not res["sf_max_ok"]:
        txt = f"NG (상한초과 · +{res['add_ea']}-D{ab})" if res["add_ea"] > 0 else "NG (상한강도 초과)"
        return txt, "p-ng", "ng"
    if res["sf_ok"]:
        return "OK (보강 불필요)", "p-ok", "ok"
    return f"NG (+{res['add_ea']}-D{ab} 보강)", "p-ng", "ng"


def build_vertical_joint_opinion_report(
    project: Dict[str, Any],
    dxf_filename: Optional[str],
    common_meta: Dict[str, Any],
    items: List[Dict[str, Any]],
    custom_notes: Optional[str] = None,
    custom_opinion: Optional[str] = None,
) -> str:
    """복수 RC 보 수직이어치기 통합 A4 구조검토의견서 (갑지 요약 + 부재별 별첨 상세) HTML 생성."""
    now_str = project.get("review_date") or datetime.now().strftime("%Y-%m-%d")
    site_name = project.get("site_name", "(현장명 입력)")
    author = project.get("author", "㈜대우건설 건축기술팀")
    reviewer = project.get("reviewer", "㈜대우건설 건축기술팀")
    contact = project.get("contact", "T : 02-2288-2788")
    doc_title = project.get("doc_title") or "RC 보 수직이어치기 전단마찰 구조안전성 검토"

    fck = float(common_meta["fck"])
    fy = float(common_meta["fy"])
    fyt = float(common_meta["fyt"])
    cover = float(common_meta["cover"])
    surface_cond = str(common_meta["surface_cond"])
    mu = float(common_meta["mu"])
    calc_method = str(common_meta["calc_method"])
    is_pos_mode = bool(common_meta.get("is_pos_mode", False))
    clear_span = float(common_meta.get("clear_span", 8000.0))
    joint_x = float(common_meta.get("joint_x", 2000.0))
    method_short = calc_method.split("(")[0].strip()

    cap_parts = []
    if fck > 70.56:
        cap_parts.append("√fck≤8.4 적용")
    if fy > 500 or fyt > 500:
        cap_parts.append("fy·fyt≤500 적용")
    cap_note_html = f" ({', '.join(cap_parts)})" if cap_parts else ""
    pos_cond_html = (
        f"<span class='cond-sep'>|</span><span class='nowrap'>위치조건: x={joint_x:.0f} / Ln={clear_span:.0f} mm</span>"
        if is_pos_mode
        else ""
    )

    sec1_rows = []
    sec2_rows = []
    ok_cnt = 0
    rebar_ng_cnt = 0
    max_ng_cnt = 0
    ng_briefs: List[str] = []

    for idx, it in enumerate(items, start=1):
        r = it["res"]
        lbl = str(it["label"])
        bw = float(it["bw"])
        H = float(it["H"])
        m_dia = int(it["main_dia"])
        b_dia = int(it["bot_dia"])
        t_cnt = int(it["top_bars"])
        b_cnt = int(it["bot_bars"])
        st_d = int(it["st_dia"])
        st_l = int(it["st_legs"])
        st_s = float(it["st_spacing"])
        t_zone = str(it["tension_zone"])
        t_short = "상부(-M)" if "상부" in t_zone else "하부(+M)"
        phivc = 0.75 * r["Vc"]
        phivs = 0.75 * min(r["Vs"], r["Vs_max"])
        ab = int(r["active_dia"])

        status_txt, _, status_lvl = _vj_status_meta(r)
        if not r["sf_max_ok"]:
            max_ng_cnt += 1
            ng_briefs.append(f"{lbl}(상한초과" + (f"·+{r['add_ea']}-D{ab}" if r["add_ea"] > 0 else "") + ")")
        elif r["sf_ok"]:
            ok_cnt += 1
        else:
            rebar_ng_cnt += 1
            ng_briefs.append(f"{lbl}(+{r['add_ea']}-D{ab})")

        sec1_rows.append(
            f"<tr>"
            f"<td class='num td-ro'>{idx}</td>"
            f"<td class='g-end' style='font-weight:800;'>{escape(lbl)}</td>"
            f"<td class='num'>{bw:.0f}×{H:.0f}</td>"
            f"<td class='num'>{t_cnt}-D{m_dia}<div class='cs-sub'>As={r['As_top']:.0f}</div></td>"
            f"<td class='num'>{b_cnt}-D{b_dia}<div class='cs-sub'>As={r['As_bot']:.0f}</div></td>"
            f"<td class='num g-end'>{st_l}-D{st_d}@{st_s:.0f}<div class='cs-sub'>Asv={r['Asv']:.0f}</div></td>"
            f"<td class='num td-ro'>{r['d']:.1f}</td>"
            f"<td>{t_short}</td>"
            f"<td class='num td-ro'>{r['phiVn']:.1f}<div class='cs-sub'>{phivc:.0f}+{phivs:.0f}</div></td>"
            f"</tr>"
        )

        xs_disp = (
            "전구간 OK"
            if r["x_safe"] <= 1e-6
            else ("전구간 보강" if r["x_safe"] >= float(it.get("clear_span", clear_span)) / 2.0 - 1e-6 else f"x ≥ {r['x_safe']:.0f}")
        )
        sec2_rows.append(
            f"<tr>"
            f"<td class='num td-ro'>{idx}</td>"
            f"<td class='g-end' style='font-weight:800;'>{escape(lbl)}</td>"
            f"<td class='num td-ro'>{r['Vu']:.1f}<div class='cs-sub'>감소 {r['reduction_factor']:.2f}</div></td>"
            f"<td class='num'>{r['Ast']:.0f}<div class='cs-sub'>{r['tension_bars']}-D{ab}</div></td>"
            f"<td class='num'>{r['Avf']:.0f}<div class='cs-sub'>D/C {r['dc_sf']:.2f}</div></td>"
            f"<td class='num g-end'>{xs_disp}<div class='cs-sub'>Vcap {r['Vu_cap']:.0f}</div></td>"
            f"{_status_td('OK' if r['sf_max_ok'] else 'NG (초과)', 'ok' if r['sf_max_ok'] else 'ng')}"
            f"{_status_td('OK' if r['spacing_ok'] else '분산배근', 'ok' if r['spacing_ok'] else 'warn')}"
            f"{_status_td(status_txt, status_lvl)}"
            f"</tr>"
        )

    total_cnt = len(items)
    ng_total = rebar_ng_cnt + max_ng_cnt

    # 종합 의견 문구
    if custom_opinion and str(custom_opinion).strip():
        opinion_html = "<br>".join(
            escape(ln.strip()) for ln in str(custom_opinion).splitlines() if ln.strip()
        )
    elif total_cnt == 0:
        opinion_html = "• 선택된 검토 대상 보 부재가 없습니다. 검토 부재를 선택한 후 의견서를 출력하십시오."
    elif ng_total == 0:
        opinion_html = (
            f"• 검토 대상 보 부재 <b>총 {total_cnt}개소</b> 모두 보유 인장측 주근만으로 요구 전단마찰 철근량(Avf) 및 "
            f"KDS 14 20 22 전단마찰 상한강도(ΦVn,sf,max)를 충족하므로 <b>추가 보강근 없이 수직이어치기 시공이 가능</b>합니다."
        )
    else:
        ng_list_str = ", ".join(ng_briefs[:12]) + (f" 외 {len(ng_briefs) - 12}건" if len(ng_briefs) > 12 else "")
        max_warn = (
            " 특히 <b>상한강도 초과 부재</b>는 철근 보강만으로 해결이 불가하므로 단면 확대·강도 상향 또는 이어치기 위치 이동이 필수입니다."
            if max_ng_cnt > 0
            else ""
        )
        opinion_html = (
            f"• <b style='color:#dc2626;'>[보강·조정 필요]</b> 검토 대상 {total_cnt}개소 중 <b>{ng_total}개소</b>"
            f"({escape(ng_list_str)})에서 전단마찰 보강 또는 상한강도 조치가 필요합니다. "
            f"해당 부재는 별첨 상세 검토서에 표기된 추가 보강근을 배근하거나 무보강 가능 거리(x_safe) 이후로 이어치기 위치를 조정하십시오.{max_warn}"
        )

    notes_src = (
        custom_notes
        if (custom_notes is not None and str(custom_notes).strip())
        else default_vertical_notes_text(surface_cond, mu, is_pos_mode=is_pos_mode)
    )
    notes_html = _format_notes_html(notes_src)

    # 별첨 페이지 생성 (1부재 = A4 1페이지)
    appx_items = [it for it in items if it.get("include_appx", True)]
    appx_sheets: List[str] = []
    n_appx = len(appx_items)
    for p_idx, it in enumerate(appx_items, start=1):
        r = it["res"]
        lbl = str(it["label"])
        bw = float(it["bw"])
        H = float(it["H"])
        cov = float(it["cover"])
        m_dia = int(it["main_dia"])
        b_dia = int(it["bot_dia"])
        t_cnt = int(it["top_bars"])
        b_cnt = int(it["bot_bars"])
        st_d = int(it["st_dia"])
        st_l = int(it["st_legs"])
        st_s = float(it["st_spacing"])
        ab = int(r["active_dia"])
        it_pos = bool(it.get("is_pos_mode", is_pos_mode))
        it_ln = float(it.get("clear_span", clear_span))
        it_jx = float(it.get("joint_x", joint_x))
        it_meth = str(it.get("calc_method", calc_method)).split("(")[0].strip()
        status_txt, pill_cls, _ = _vj_status_meta(r)
        vj_rec = it.get("vj_rec")

        shear_rows = "".join([
            _eng_row("d", f"{r['d']:.1f}", "mm", f"H({H:.0f}) - cc({cov:.0f}) - dst({st_d}) - db/2({ab / 2.0:.1f})"),
            _eng_row("V<sub>c</sub>", f"{r['Vc']:.1f}", "kN", f"(1/6)·√{r['fck_v']:g} · {bw:.0f} · {r['d']:.1f} / 1000"),
            _eng_row("V<sub>s</sub>", f"{r['Vs']:.1f}", "kN", f"Asv({r['Asv']:.1f})·fyt({r['fyt_eff']:.0f})·d / s({st_s:.0f})  [Vs,max={r['Vs_max']:.1f} kN]"),
            _eng_row("φV<sub>n</sub>", f"{r['phiVn']:.1f}", "kN", f"0.75 × (Vc {r['Vc']:.1f} + min(Vs, Vs,max) {min(r['Vs'], r['Vs_max']):.1f})"),
            _eng_row(
                "A<sub>sv</sub>", f"{r['Asv']:.1f}", "mm²",
                cmp_sym="≥" if r["Asv"] >= r["Av_min"] - 1e-6 else "&lt;",
                rhs=f"A<sub>v,min</sub> = {r['Av_min']:.1f} mm²  |  s={st_s:.0f} vs s<sub>max</sub>={r['s_max']:.0f} mm",
                res="---> O.K." if r["stirrup_detail_ok"] else "---> CHECK",
                row_cls="chk-ok" if r["stirrup_detail_ok"] else "chk-warn",
            ),
        ])

        sf_rows = "".join([
            _eng_row("V<sub>u</sub>", f"{r['Vu']:.1f}", "kN", f"산정방식: {escape(it_meth)} (감소계수 {r['reduction_factor']:.3f})"),
            _eng_row(
                "V<sub>u</sub>", f"{r['Vu']:.1f}", "kN",
                cmp_sym="≤" if r["sf_max_ok"] else "&gt;",
                rhs=f"φV<sub>n,sf,max</sub> = {r['Vn_sf_max']:.1f} kN",
                res="---> O.K." if r["sf_max_ok"] else "---> N.G. (상한초과)",
                row_cls="chk-ok" if r["sf_max_ok"] else "chk-ng",
            ),
            _eng_row("A<sub>vf</sub>", f"{r['Avf']:.1f}", "mm²", f"Vu / (φ·fy·μ) = {r['Vu']:.1f}×1000 / (0.75×{r['fy_eff']:.0f}×{mu:g})"),
            _eng_row(
                "A<sub>st</sub>", f"{r['Ast']:.1f}", "mm²",
                cmp_sym="≥" if r["add_ea"] == 0 else "&lt;",
                rhs=f"A<sub>vf</sub> = {r['Avf']:.1f} mm²  (D/C = {r['dc_sf']:.2f})",
                res="---> O.K." if r["sf_ok"] else (f"---> N.G. (+{r['add_ea']}-D{ab})" if r["add_ea"] > 0 else "---> N.G. (상한초과)"),
                row_cls="chk-ok" if r["sf_ok"] else "chk-ng",
            ),
            _eng_row("V<sub>cap</sub>", f"{r['Vu_cap']:.1f}", "kN", f"무보강 최소거리 x_safe = {r['x_safe']:.0f} mm" + (f" · {escape(vj_rec['status_label'])}" if vj_rec else "")),
            _eng_row(
                "s<sub>clr</sub>", f"{(r['s_after'] if r['add_ea'] > 0 else r['s_curr']):.1f}", "mm",
                cmp_sym="≥" if r["spacing_ok"] else "&lt;",
                rhs=f"s<sub>min</sub> = {r['s_min']:.1f} mm (1열 {r['n1_tension']}EA 기준)",
                res="---> O.K." if r["spacing_ok"] else "---> 분산배근 필요",
                row_cls="chk-ok" if r["spacing_ok"] else "chk-warn",
            ),
        ])

        elev_svg = it.get("elev_svg_html") or ""
        can_move_safe = bool(it.get("can_move_safe", False))
        elev_card = ""
        if elev_svg and (it_pos or can_move_safe):
            xs_ratio = r["x_safe"] / max(it_ln, 1.0)
            if it_pos:
                elev_title_html = (
                    f"<b>보 종단면(입면도) 및 전단력 분포도(SFD)</b>"
                    f"<span class='cond-sep'>|</span>Ln={it_ln:.0f} mm · x={it_jx:.0f} mm (감소 {r['reduction_factor']:.2f})"
                )
                elev_pill_html = f"<span class='appx-pill {pill_cls}'>{escape(status_txt)}</span>"
                elev_cap_html = ""
            else:
                elev_title_html = (
                    f"<b>무보강 이어치기 가능 위치 안내도 (입면도 · SFD)</b>"
                    f"<span class='cond-sep'>|</span>단부 이격 <b>x ≥ {r['x_safe']:.0f} mm ({xs_ratio:.2f}·Ln)</b> 시 무보강 가능"
                )
                elev_pill_html = f"<span class='appx-pill p-ok'>거리조정 무보강 가능 (x ≥ {r['x_safe']:.0f}mm)</span>"
                elev_cap_html = (
                    f"<div class='appx-svg-cap'>"
                    f"※ 기준 순경간 Ln = {it_ln:.0f} mm 예시 표기 — 실제 보 순경간(Ln)에 경간비(<b>{xs_ratio:.2f}·Ln</b>)를 적용한 거리 이상 이격 시 추가 보강근 없이 시공 가능합니다."
                    f"</div>"
                )
            elev_card = (
                f"<div class='appx-card'>"
                f"<div class='appx-card-hdr'>"
                f"<div class='appx-card-title'><span class='appx-num'>별첨 {p_idx}-②</span>{elev_title_html}</div>"
                f"{elev_pill_html}"
                f"</div>"
                f"<div class='appx-svg-wrap wide'>{elev_svg}{elev_cap_html}</div>"
                f"</div>"
            )

        sec_svg_cls = "appx-svg-wrap compact" if elev_card else "appx-svg-wrap"
        appx_sheets.append(
            f"<div class='sheet appendix-sheet'>"
            f"<div class='appx-header'>"
            f"<div><span class='doc-brand'>DAEWOO E&amp;C · 건축기술팀</span><span class='appx-site'>{escape(site_name)}</span></div>"
            f"<div class='appx-heading'>[별첨 {p_idx}/{n_appx}] {escape(lbl)} — 수직이어치기 상세 검토서</div>"
            f"</div>"
            f"<div class='appx-card'>"
            f"<div class='appx-card-hdr'>"
            f"<div class='appx-card-title'><span class='appx-num'>별첨 {p_idx}{'-①' if elev_card else ''}</span>"
            f"<b>{escape(lbl)}</b> ({bw:.0f}×{H:.0f} mm · TOP {t_cnt}-D{m_dia} / BOT {b_cnt}-D{b_dia} · {st_l}-D{st_d}@{st_s:.0f})</div>"
            f"<span class='appx-pill {pill_cls}'>{escape(status_txt)}</span>"
            f"</div>"
            f"<div class='{sec_svg_cls}'>{it.get('svg_html', '')}</div>"
            f"</div>"
            f"{elev_card}"
            f"<div class='appx-calc-wrap'>"
            f"<fieldset class='appx-eng-fset'><legend class='appx-eng-legend'>1. 단면 전단강도 및 스터럽 상세 검토 (KDS 14 20 22)</legend>"
            f"<table class='appx-eng-tbl'>{shear_rows}</table></fieldset>"
            f"<fieldset class='appx-eng-fset'><legend class='appx-eng-legend'>2. 수직이어치기 전단마찰 · 상한강도 · 순간격 검토 (KDS 14 20 22 / 14 20 50)</legend>"
            f"<table class='appx-eng-tbl'>{sf_rows}</table></fieldset>"
            f"</div>"
            f"</div>"
        )

    sec1_cls = "report-sec keep-together" if total_cnt <= 5 else "report-sec"
    sec2_cls = "report-sec keep-together" if total_cnt <= 5 else "report-sec"
    has_any_elev = any(it.get("elev_svg_html") and (it.get("is_pos_mode") or it.get("can_move_safe")) for it in appx_items)
    appx_ref_note = (
        f"<div class='appx-ref'>※ 부재별 단면 배근 모식도{'·무보강 가능 위치 안내도(입면도/SFD)' if has_any_elev else ''} 및 KDS 상세 산정근거는 후면 [별첨 1 ~ {n_appx}] ({n_appx}페이지)를 참조하시기 바랍니다.</div>"
        if n_appx > 0
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서(수직이어치기) - {escape(site_name)} ({total_cnt}개소)</title>
<style>{_common_report_css()}</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(총 {total_cnt}개소 요약·종합의견){f' + 별첨(부재별 상세 검토서) {n_appx}페이지' if n_appx else ''}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>

<div class="sheet cover-sheet">
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:10.0px; color:#64748b; font-weight:600; margin-top:2px;">KDS 14 20 22 · KDS 14 20 50 기준 직접 적용</div>
    </div>
    <div class="doc-title">구 조 검 토 의 견 서</div>
  </div>

  <!-- [144칸 공통 수직 격자] 문서정보: 24 | 48 | 24 | 48 -->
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

  <div class="{sec1_cls}">
    <div class="sec-title">■ 1. 검토 대상 보 부재 제원 요약 ({total_cnt}개소)</div>
    <div class="cond-bar">
      <span class="nowrap">• 검토 방식: {escape(method_short)}</span>{pos_cond_html}<span class="cond-sep">|</span><span class="nowrap">재료: fck={fck:g} / fy={fy:g} / fyt={fyt:g} MPa{cap_note_html}</span><span class="cond-sep">|</span><span class="nowrap">피복 cc={cover:.0f} mm</span><span class="cond-sep">|</span><span class="nowrap">마찰계수 μ={mu:g}</span><span class="cond-sep">|</span><span class="nowrap">도면: {escape(dxf_filename or '직접 입력')}</span>
    </div>
    <!-- [144칸 공통 수직 격자] 부재구분(6+30=36) | 단면·배근(12+16+16+16=60) | 유효춤·내력(12+18+18=48) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 6 / 144);">
        <col style="width:calc(100% * 30 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 18 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="2" class="g-c1 g-end">부재 구분</th>
          <th colspan="4" class="g-c2 g-end">단면 · 배근 조건</th>
          <th colspan="3" class="g-c3">유효춤 · 설계 전단내력</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">No</th>
          <th class="g-c1 g-end">부재명 (단면)</th>
          <th class="g-c2">bw×H<br>(mm)</th>
          <th class="g-c2">상부 주근<br>(TOP)</th>
          <th class="g-c2">하부 주근<br>(BOT)</th>
          <th class="g-c2 g-end">스터럽<br>(Stirrup)</th>
          <th class="g-c3">유효춤<br>d (mm)</th>
          <th class="g-c3">인장 기준</th>
          <th class="g-c3">설계전단<br>ΦVn (kN)</th>
        </tr>
      </thead>
      <tbody>{''.join(sec1_rows)}</tbody>
    </table>
  </div>

  <div class="{sec2_cls}">
    <div class="sec-title">■ 2. 부재별 수직이어치기 전단마찰 구조검토 결과</div>
    <!-- [144칸 공통 수직 격자] 부재구분(6+30=36) | 전단·철근량(14+14+14+18=60) | 세부·최종판정(14+14+20=48) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 6 / 144);">
        <col style="width:calc(100% * 30 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 20 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="2" class="g-c1 g-end">부재 구분</th>
          <th colspan="4" class="g-c2 g-end">전단력 · 전단마찰 철근량</th>
          <th colspan="3" class="g-c3">검토 판정</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">No</th>
          <th class="g-c1 g-end">부재명 (단면)</th>
          <th class="g-c2">적용전단<br>Vu (kN)</th>
          <th class="g-c2">보유철근<br>Ast (mm²)</th>
          <th class="g-c2">요구철근<br>Avf (mm²)</th>
          <th class="g-c2 g-end">무보강 거리<br>x_safe (mm)</th>
          <th class="g-c3">상한강도<br>(압괴)</th>
          <th class="g-c3">주근<br>순간격</th>
          <th class="g-c3">최종 판정</th>
        </tr>
      </thead>
      <tbody>{''.join(sec2_rows)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 3. 종합 구조검토 의견 및 시공 시 유의사항</div>
    <table class="opinion-box">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 120 / 144);">
      </colgroup>
      <tr>
        <th class="g-end">종합 판정 요약</th>
        <td><b>총 {total_cnt}개소 검토 결과</b> — [무보강 안전 OK: {ok_cnt}건] &nbsp;/&nbsp; [보강 필요 NG: {rebar_ng_cnt}건] &nbsp;/&nbsp; [상한강도 초과 NG: {max_ng_cnt}건]</td>
      </tr>
      <tr>
        <th class="g-end">구조검토 의견</th>
        <td>{opinion_html}</td>
      </tr>
    </table>
    {appx_ref_note}

    <div class="notes">
      <b>[시공 및 수직이어치기 관리 필수 유의사항]</b><br>
      {notes_html}
    </div>
  </div>
</div>

{''.join(appx_sheets)}
{_IFRAME_AUTOFIT_SCRIPT}
</body>
</html>"""


# =============================================================================
# 3. 수평 이어치기 다중 부재 A4 구조검토의견서 HTML 빌더
# =============================================================================
def _hj_status_meta(hj_res: Dict[str, Any], anch_res: Optional[Dict[str, Any]] = None) -> tuple[str, str, str]:
    if not hj_res["hj_max_ok"]:
        return "NG (압괴상한 초과)", "p-ng", "ng"
    if hj_res.get("joint_in_cover_warn", False):
        return "NG (피복 내 타설불가)", "p-ng", "ng"
    anch_ng = False
    if anch_res is not None:
        anch_ng = (
            anch_res.get("top", {}).get("status_code") == "INSUFFICIENT"
            or anch_res.get("bot", {}).get("status_code") == "INSUFFICIENT"
        )
    elif not hj_res.get("anch_ok", True):
        anch_ng = True
    if hj_res["Avf_req"] > 1e-6:
        return f"NG (+{hj_res['Avf_req']:.0f} mm²/m)", "p-ng", "ng"
    if anch_ng:
        return "NG (정착길이 부족)", "p-ng", "ng"
    if hj_res["hj_ok"]:
        return "OK (보강 불필요)", "p-ok", "ok"
    return "NG (정착·보강 확인)", "p-ng", "ng"


def _anch_short_td(z_dict: Dict[str, Any]) -> str:
    code = z_dict.get("status_code", "")
    if code == "STRAIGHT_OK":
        return _status_td("일자 OK", "ok")
    if code == "HOOK_REQUIRED":
        return _status_td("90° 갈고리", "warn")
    return _status_td("정착 부족 (NG)", "ng")


def _anch_lvl(z_dict: Dict[str, Any]) -> str:
    code = z_dict.get("status_code", "")
    if code == "STRAIGHT_OK":
        return "ok"
    if code == "HOOK_REQUIRED":
        return "warn"
    return "ng"


def build_horizontal_joint_opinion_report(
    project: Dict[str, Any],
    dxf_filename: Optional[str],
    common_meta: Dict[str, Any],
    items: List[Dict[str, Any]],
    custom_notes: Optional[str] = None,
    custom_opinion: Optional[str] = None,
) -> str:
    """복수 RC 보 수평이어치기 통합 A4 구조검토의견서 (갑지 요약 + 부재별 별첨 상세) HTML 생성."""
    now_str = project.get("review_date") or datetime.now().strftime("%Y-%m-%d")
    site_name = project.get("site_name", "(현장명 입력)")
    author = project.get("author", "㈜대우건설 건축기술팀")
    reviewer = project.get("reviewer", "㈜대우건설 건축기술팀")
    contact = project.get("contact", "T : 02-2288-2788")
    doc_title = project.get("doc_title") or "RC 보 수평이어치기 전단마찰 및 정착길이 구조안전성 검토"

    fck = float(common_meta["fck"])
    fy = float(common_meta["fy"])
    fyt = float(common_meta["fyt"])
    cover = float(common_meta["cover"])
    surface_cond = str(common_meta["surface_cond"])
    mu = float(common_meta["mu"])
    P_perm = float(common_meta.get("P_perm", 0.0))
    is_prec = bool(common_meta.get("precision_mode", False))
    is_rect = bool(common_meta.get("is_isolated_rect", False))
    anch_bar_dia = int(common_meta.get("anch_bar_dia", 13))
    anch_hook_ext = float(common_meta.get("anch_hook_ext", 12.0 * anch_bar_dia))
    mode_lbl = "정밀 검토 모드 (타설 높이 Q/I)" if is_prec else "일반 검토 모드 (표준 보수적)"
    sec_shape_lbl = "독립보 직사각형" if is_rect else "슬래브 일체 T형보"

    cap_parts = []
    if fck > 70.56:
        cap_parts.append("√fck≤8.4")
    if fy > 500 or fyt > 500:
        cap_parts.append("fy·fyt≤500")
    cap_txt = f" ({', '.join(cap_parts)} 적용)" if cap_parts else ""

    sec1_rows = []
    sec2_rows = []
    ok_cnt = 0
    rebar_ng_cnt = 0
    max_ng_cnt = 0
    anch_ng_cnt = 0
    ng_briefs: List[str] = []

    for idx, it in enumerate(items, start=1):
        hj = it["hj_res"]
        an = it["anch_res"]
        lbl = str(it["label"])
        bw = float(it["bw"])
        H = float(it["H"])
        m_dia = int(it["main_dia"])
        b_dia = int(it["bot_dia"])
        t_cnt = int(it["top_bars"])
        b_cnt = int(it["bot_bars"])
        st_d = int(it["st_dia"])
        st_l = int(it["st_legs"])
        st_s = float(it["st_spacing"])

        st_txt, _, st_lvl = _hj_status_meta(hj, an)
        is_an_ng = (_anch_lvl(an["top"]) == "ng" or _anch_lvl(an["bot"]) == "ng")
        if is_an_ng:
            anch_ng_cnt += 1
        if not hj["hj_max_ok"]:
            max_ng_cnt += 1
            ng_briefs.append(f"{lbl}(압괴상한 초과)")
        elif hj["Avf_req"] > 1e-6:
            rebar_ng_cnt += 1
            ng_briefs.append(f"{lbl}(+{hj['Avf_req']:.0f} mm²/m, s≤{hj['s_req_practical']})")
        elif hj.get("joint_in_cover_warn", False) or is_an_ng or (not hj["hj_ok"]):
            rebar_ng_cnt += 1
            ng_briefs.append(f"{lbl}(정착길이 부족)")
        else:
            ok_cnt += 1

        sec1_rows.append(
            f"<tr>"
            f"<td class='num td-ro'>{idx}</td>"
            f"<td class='g-end' style='font-weight:800;'>{escape(lbl)}</td>"
            f"<td class='num'>{bw:.0f}×{H:.0f}</td>"
            f"<td class='num'>{t_cnt}-D{m_dia}</td>"
            f"<td class='num'>{b_cnt}-D{b_dia}</td>"
            f"<td class='num g-end'>{st_l}-D{st_d}@{st_s:.0f}<div class='cs-sub'>{hj['Asv_1m']:.0f} mm²/m</div></td>"
            f"<td class='num td-ro'>{hj['d']:.1f}</td>"
            f"<td class='num'>{an['h_bot']:.0f}/{an['h_top']:.0f}<div class='cs-sub'>αq {hj['alpha_q']:.2f}</div></td>"
            f"<td class='num td-ro'>{hj['Vn_eff_kN']:.1f}</td>"
            f"</tr>"
        )

        sec2_rows.append(
            f"<tr>"
            f"<td class='num td-ro'>{idx}</td>"
            f"<td class='g-end' style='font-weight:800;'>{escape(lbl)}</td>"
            f"<td class='num td-ro'>{hj['Vnh_1m_kN']:.1f}<div class='cs-sub'>상한 {hj['Vnh_max_1m_kN']:.0f}</div></td>"
            f"<td class='num'>{hj['Asv_1m_eq'] + hj['Avf_P']:.0f} / {hj['Avf_total']:.0f}<div class='cs-sub'>D/C {hj['dc_hj']:.2f}</div></td>"
            f"<td class='num td-ro'>{hj['Avf_req']:.0f}</td>"
            f"<td class='num g-end'>{'-' if hj['hj_ok'] else ('@' + str(hj['s_req_practical']))}</td>"
            f"{_anch_short_td(an['top'])}"
            f"{_anch_short_td(an['bot'])}"
            f"{_status_td(st_txt, st_lvl)}"
            f"</tr>"
        )

    total_cnt = len(items)
    ng_total = rebar_ng_cnt + max_ng_cnt

    if custom_opinion and str(custom_opinion).strip():
        opinion_html = "<br>".join(
            escape(ln.strip()) for ln in str(custom_opinion).splitlines() if ln.strip()
        )
    elif total_cnt == 0:
        opinion_html = "• 선택된 검토 대상 보 부재가 없습니다. 검토 부재를 선택한 후 의견서를 출력하십시오."
    elif ng_total == 0:
        opinion_html = (
            f"• 검토 대상 보 부재 <b>총 {total_cnt}개소</b> 모두 기존 스터럽 보유량만으로 1m당 필요 수평전단마찰 철근량, 정착 조건 및 "
            f"콘크리트 압괴 상한강도(Vnh,max)를 충족하므로 <b>추가 보강근 없이 수평이어치기 시공이 가능</b>합니다."
        )
    else:
        ng_list_str = ", ".join(ng_briefs[:12]) + (f" 외 {len(ng_briefs) - 12}건" if len(ng_briefs) > 12 else "")
        max_warn = (
            " 특히 <b>압괴상한 초과 부재</b>는 단면 확대, 콘크리트 강도 상향 또는 실제 Vu 적용·타설 높이 조정이 필요합니다."
            if max_ng_cnt > 0
            else ""
        )
        opinion_html = (
            f"• <b style='color:#dc2626;'>[보강·조정 필요]</b> 검토 대상 {total_cnt}개소 중 <b>{ng_total}개소</b>"
            f"({escape(ng_list_str)})에서 수평전단 보강 또는 단면 조정이 필요합니다. "
            f"스터럽 간격을 권장 간격 이하로 축소하거나 별첨 다우얼바 배근 대안표에 따라 추가 보강근을 수직 정착하십시오.{max_warn}"
        )

    anch_opinion_html = (
        f"• <b>검토 규격 D{anch_bar_dia}</b> (KDS 14 20 52 일자 ld 및 90° 표준갈고리 ldh 기준) — "
        + (
            f"<b style='color:#dc2626;'>상·하부 정착 깊이 부족 부재 {anch_ng_cnt}개소 확인됨</b> (초과배근 저감·D16 이하 스터럽 정착 또는 타설 높이 조정 검토 필요)."
            if anch_ng_cnt > 0
            else "검토된 모든 부재에서 일자 또는 90° 표준갈고리 정착 확보가 가능합니다(부재별 상세는 별첨 참조)."
        )
    )

    notes_src = (
        custom_notes
        if (custom_notes is not None and str(custom_notes).strip())
        else default_horizontal_notes_text(surface_cond, mu, anch_bar_dia, anch_hook_ext)
    )
    notes_html = _format_notes_html(notes_src)

    # 별첨 페이지 생성 (1부재 = A4 1페이지)
    appx_items = [it for it in items if it.get("include_appx", True)]
    appx_sheets: List[str] = []
    n_appx = len(appx_items)
    for p_idx, it in enumerate(appx_items, start=1):
        hj = it["hj_res"]
        an = it["anch_res"]
        lbl = str(it["label"])
        bw = float(it["bw"])
        H = float(it["H"])
        st_txt, pill_cls, _ = _hj_status_meta(hj, an)
        top_a = an["top"]
        bot_a = an["bot"]

        hj_calc_rows = "".join([
            _eng_row("V<sub>n</sub>", f"{hj['Vn_eff_kN']:.1f}", "kN", f"{escape(hj['shear_basis_str'])}  (Vc={hj['Vc_kN']:.1f}, Vs={hj['Vs_kN']:.1f})"),
            _eng_row("α<sub>q</sub>", f"{hj['alpha_q']:.3f}", "-", f"{escape(hj['moment_mode_label'])} · {sec_shape_lbl} (h_joint={hj['h_joint']:.0f} mm, c={hj['c_depth']:.1f} mm)"),
            _eng_row(
                "V<sub>nh,1m</sub>", f"{hj['Vnh_1m_kN']:.1f}", "kN/m",
                cmp_sym="≤" if hj["hj_max_ok"] else "&gt;",
                rhs=f"V<sub>nh,max</sub> = {hj['Vnh_max_1m_kN']:.1f} kN/m",
                res="---> O.K." if hj["hj_max_ok"] else "---> N.G. (압괴상한 초과)",
                row_cls="chk-ok" if hj["hj_max_ok"] else "chk-ng",
            ),
            _eng_row("A<sub>vf,tot</sub>", f"{hj['Avf_total']:.1f}", "mm²/m", f"Vnh,1m×1000 / (fy,vf {hj['fy_vf_eff']:.0f} × μ {mu:g})"),
            _eng_row("A<sub>sv,eq</sub>", f"{hj['Asv_1m_eq']:.1f}", "mm²/m", f"기존 스터럽 {hj['Asv_1m']:.1f}×(fyt/fy) + 영구압축 Avf,P={hj['Avf_P']:.1f} mm²/m"),
            _eng_row(
                "A<sub>vf,req</sub>", f"{hj['Avf_req']:.1f}", "mm²/m",
                cmp_sym="=" if hj["Avf_req"] <= 1e-6 else "&gt;",
                rhs="0.0 mm²/m" if hj["Avf_req"] <= 1e-6 else f"스터럽 권장간격 s ≤ {hj['s_req_practical']} mm",
                res="---> O.K." if hj["hj_ok"] else ("---> N.G. (압괴상한)" if not hj["hj_max_ok"] else "---> N.G. (보강 필요)"),
                row_cls="chk-ok" if hj["hj_ok"] else "chk-ng",
            ),
        ])

        anch_calc_rows = "".join([
            _eng_row("l<sub>d</sub>", f"{an['ld']:.1f}", "mm", f"일자 정착 (계수 {an['ld_coeff']:.2f}, √fck={an['sqrt_fck']:.2f}, ψ_ex={an['excess_factor']:.3f}) → 필요 ld+c = {an['req_h_straight']:.0f} mm"),
            _eng_row("l<sub>dh</sub>", f"{an['ldh']:.1f}", "mm", f"90° 갈고리 (피복보정 {an['cover_07_factor']:.1f}, 끝단 12db={an['hook_90_ext']:.0f} mm) → 필요 ldh+{an['ldh_cover_eff']:.0f} = {an['req_h_hook']:.0f} mm"),
            _eng_row(
                "상부 가용", f"{top_a['hook90']['h_avail']:.1f}", "mm",
                cmp_sym="≥" if top_a["hook90"]["ok"] else "&lt;",
                rhs=f"l<sub>dh</sub>={an['ldh']:.0f} / l<sub>d</sub>={an['ld']:.0f} (일자 가용 {top_a['straight']['h_avail']:.0f} mm)",
                res=f"---> {escape(top_a['status_label'])}",
                row_cls="chk-ok" if _anch_lvl(top_a) == "ok" else ("chk-warn" if _anch_lvl(top_a) == "warn" else "chk-ng"),
            ),
            _eng_row(
                "하부 가용", f"{bot_a['hook90']['h_avail']:.1f}", "mm",
                cmp_sym="≥" if bot_a["hook90"]["ok"] else "&lt;",
                rhs=f"l<sub>dh</sub>={an['ldh']:.0f} / l<sub>d</sub>={an['ld']:.0f} (일자 가용 {bot_a['straight']['h_avail']:.0f} mm)",
                res=f"---> {escape(bot_a['status_label'])}",
                row_cls="chk-ok" if _anch_lvl(bot_a) == "ok" else ("chk-warn" if _anch_lvl(bot_a) == "warn" else "chk-ng"),
            ),
        ])

        if hj["dowel_options"]:
            dowel_rows_html = "".join(
                f"<tr>"
                f"<td style='font-weight:800;'>{escape(opt['보강근 규격'])}</td>"
                f"<td class='num'>{opt['단면적 (mm²/본)']:.2f}</td>"
                f"<td class='num td-ro'>{escape(opt['1m당 최소 본수 (EA/m)'])}</td>"
                f"<td class='num'>{escape(opt['1열(1가닥) 배근 간격'])}</td>"
                f"<td class='num'>{escape(opt['2열(양측 2가닥) 배근 간격'])}</td>"
                f"<td class='num td-ro'>{opt['확보 보강 단면적 (mm²/m)']:.1f}</td>"
                f"</tr>"
                for opt in hj["dowel_options"]
            )
        elif not hj["hj_max_ok"]:
            dowel_rows_html = (
                "<tr><td colspan='6' style='color:#dc2626; font-weight:800; background:#fef2f2;'>"
                "철근 추가 소요 없음 — 콘크리트 압괴 상한 초과 (단면 확대 또는 콘크리트 강도 상향 필요)"
                "</td></tr>"
            )
        else:
            dowel_rows_html = (
                "<tr><td colspan='6' style='color:#15803d; font-weight:700; background:#f0fdf4;'>"
                "기존 스터럽으로 수평전단 안전 (추가 다우얼바 보강 불필요)"
                "</td></tr>"
            )

        appx_sheets.append(
            f"<div class='sheet appendix-sheet'>"
            f"<div class='appx-header'>"
            f"<div><span class='doc-brand'>DAEWOO E&amp;C · 건축기술팀</span><span class='appx-site'>{escape(site_name)}</span></div>"
            f"<div class='appx-heading'>[별첨 {p_idx}/{n_appx}] {escape(lbl)} — 수평이어치기 상세 검토서</div>"
            f"</div>"
            f"<div class='appx-card'>"
            f"<div class='appx-card-hdr'>"
            f"<div class='appx-card-title'><span class='appx-num'>별첨 {p_idx}</span>"
            f"<b>{escape(lbl)}</b> ({bw:.0f}×{H:.0f} mm · h_joint={hj['h_joint']:.0f} mm · {escape(mode_lbl)} · {sec_shape_lbl})</div>"
            f"<span class='appx-pill {pill_cls}'>{escape(st_txt)}</span>"
            f"</div>"
            f"<div class='appx-svg-wrap'>{it.get('hj_svg_html', '')}</div>"
            f"</div>"
            f"<div class='appx-calc-wrap'>"
            f"<fieldset class='appx-eng-fset'><legend class='appx-eng-legend'>1. 수평전단마찰 상세 산정 (KDS 14 20 22)</legend>"
            f"<table class='appx-eng-tbl'>{hj_calc_rows}</table></fieldset>"
            f"<fieldset class='appx-eng-fset'><legend class='appx-eng-legend'>2. 전단마찰보강근 정착길이 상세 산정 (KDS 14 20 52, D{an['bar_dia']})</legend>"
            f"<table class='appx-eng-tbl'>{anch_calc_rows}</table></fieldset>"
            f"</div>"
            f"<div class='report-sec keep-together' style='margin-top:9px;'>"
            f"<div class='sec-title'>■ 현장 보강 대안 (추가 다우얼바 1m당 배근 본수 및 간격표)</div>"
            f"<table><colgroup>"
            f"<col style='width:calc(100% * 16 / 144);'><col style='width:calc(100% * 20 / 144);'>"
            f"<col style='width:calc(100% * 24 / 144);'><col style='width:calc(100% * 30 / 144);'>"
            f"<col style='width:calc(100% * 30 / 144);'><col style='width:calc(100% * 24 / 144);'>"
            f"</colgroup><thead><tr class='r2'>"
            f"<th class='g-c1'>규격</th><th class='g-c2'>단면적 (mm²/본)</th><th class='g-c2'>최소 본수 (EA/m)</th>"
            f"<th class='g-c3'>1열(1가닥) 간격</th><th class='g-c3'>2열(양측 2가닥) 간격</th><th class='g-c3'>확보 단면적 (mm²/m)</th>"
            f"</tr></thead><tbody>{dowel_rows_html}</tbody></table>"
            f"</div>"
            f"</div>"
        )

    sec1_cls = "report-sec keep-together" if total_cnt <= 5 else "report-sec"
    sec2_cls = "report-sec keep-together" if total_cnt <= 5 else "report-sec"
    appx_ref_note = (
        f"<div class='appx-ref'>※ 부재별 단면·전단흐름 분포도, KDS 산정근거 및 다우얼바 대안표는 후면 [별첨 1 ~ {n_appx}] ({n_appx}페이지)를 참조하시기 바랍니다.</div>"
        if n_appx > 0
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서(수평이어치기) - {escape(site_name)} ({total_cnt}개소)</title>
<style>{_common_report_css()}</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(총 {total_cnt}개소 요약·종합의견){f' + 별첨(부재별 상세 검토서) {n_appx}페이지' if n_appx else ''}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>

<div class="sheet cover-sheet">
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:10.0px; color:#64748b; font-weight:600; margin-top:2px;">KDS 14 20 22 · KDS 14 20 52 기준 직접 적용</div>
    </div>
    <div class="doc-title">구 조 검 토 의 견 서</div>
  </div>

  <!-- [144칸 공통 수직 격자] 문서정보: 24 | 48 | 24 | 48 -->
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

  <div class="{sec1_cls}">
    <div class="sec-title">■ 1. 검토 대상 보 부재 제원 및 타설 조건 ({total_cnt}개소)</div>
    <div class="cond-bar">
      <span class="nowrap">• 검토 모드: {escape(mode_lbl)}</span><span class="cond-sep">|</span><span class="nowrap">단면 거동: {sec_shape_lbl}</span><span class="cond-sep">|</span><span class="nowrap">재료: fck={fck:g} / fy={fy:g} / fyt={fyt:g} MPa{cap_txt}</span><span class="cond-sep">|</span><span class="nowrap">마찰계수 μ={mu:g}</span><span class="cond-sep">|</span><span class="nowrap">영구압축 P={P_perm:.1f} kN/m</span><span class="cond-sep">|</span><span class="nowrap">도면: {escape(dxf_filename or '직접 입력')}</span>
    </div>
    <!-- [144칸 공통 수직 격자] 부재구분(6+30=36) | 단면·배근(12+16+16+16=60) | 타설·전단(12+18+18=48) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 6 / 144);">
        <col style="width:calc(100% * 30 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 18 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="2" class="g-c1 g-end">부재 구분</th>
          <th colspan="4" class="g-c2 g-end">단면 · 배근 조건</th>
          <th colspan="3" class="g-c3">타설 높이 · 기준 전단력</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">No</th>
          <th class="g-c1 g-end">부재명 (단면)</th>
          <th class="g-c2">bw×H<br>(mm)</th>
          <th class="g-c2">상부 주근<br>(TOP)</th>
          <th class="g-c2">하부 주근<br>(BOT)</th>
          <th class="g-c2 g-end">기존 스터럽<br>(Asv,1m)</th>
          <th class="g-c3">유효춤<br>d (mm)</th>
          <th class="g-c3">h_하 / h_상<br>(mm · αq)</th>
          <th class="g-c3">기준전단<br>Vn,eff (kN)</th>
        </tr>
      </thead>
      <tbody>{''.join(sec1_rows)}</tbody>
    </table>
  </div>

  <div class="{sec2_cls}">
    <div class="sec-title">■ 2. 부재별 수평전단마찰 및 정착길이 구조검토 결과</div>
    <!-- [144칸 공통 수직 격자] 부재구분(6+30=36) | 수평전단·철근량(16+18+14+12=60) | 정착·최종판정(14+14+20=48) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 6 / 144);">
        <col style="width:calc(100% * 30 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 14 / 144);">
        <col style="width:calc(100% * 20 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="2" class="g-c1 g-end">부재 구분</th>
          <th colspan="4" class="g-c2 g-end">수평전단 · 철근량 검토</th>
          <th colspan="3" class="g-c3">정착(D{anch_bar_dia}) · 최종 판정</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">No</th>
          <th class="g-c1 g-end">부재명 (단면)</th>
          <th class="g-c2">Vnh,1m<br>(kN/m)</th>
          <th class="g-c2">보유 / 필요<br>(mm²/m)</th>
          <th class="g-c2">추가 소요<br>Avf,req</th>
          <th class="g-c2 g-end">권장간격<br>s_req</th>
          <th class="g-c3">상부 구간<br>정착</th>
          <th class="g-c3">하부 구간<br>정착</th>
          <th class="g-c3">최종 판정</th>
        </tr>
      </thead>
      <tbody>{''.join(sec2_rows)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 3. 종합 구조검토 의견 및 시공 시 유의사항</div>
    <table class="opinion-box">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 120 / 144);">
      </colgroup>
      <tr>
        <th class="g-end">종합 판정 요약</th>
        <td><b>총 {total_cnt}개소 검토 결과</b> — [무보강 안전 OK: {ok_cnt}건] &nbsp;/&nbsp; [보강 필요 NG: {rebar_ng_cnt}건] &nbsp;/&nbsp; [압괴상한 초과 NG: {max_ng_cnt}건]</td>
      </tr>
      <tr>
        <th class="g-end">수평전단<br>검토 의견</th>
        <td>{opinion_html}</td>
      </tr>
      <tr>
        <th class="g-end">정착길이<br>검토 의견</th>
        <td>{anch_opinion_html}</td>
      </tr>
    </table>
    {appx_ref_note}

    <div class="notes">
      <b>[시공 및 수평이어치기 관리 필수 유의사항]</b><br>
      {notes_html}
    </div>
  </div>
</div>

{''.join(appx_sheets)}
{_IFRAME_AUTOFIT_SCRIPT}
</body>
</html>"""
