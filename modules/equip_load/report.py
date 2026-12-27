"""골조 장비하중 구조검토 — A4 HTML 검토의견서(갑지) & 100% 수식 연동형 엑셀 구조계산서(.xlsx) 생성기.

엑셀 계산서(.xlsx) 구성 (텍스트 하드코딩 없이 전 셀 엑셀 수식 '=' 적용):
- Sheet 1 [1_구조검토의견서(갑지)] : Sheet 2와 100% 수식 연동되는 A4 세로 공식 갑지
- Sheet 2 [2_장비하중_구조검토]   : 노란색 입력셀 + 중간 계산과정(d, As+, As-, Aeq, Leff, MD, Meq, Mu, Pw, Vu) 전 단계 수식 노출
- Sheet 3 [3_케이스별_상세풀이]   : 각 투입 장비별 KDS 적용 산정식(기호식) + 수식 연동 풀이 계산서
- Sheet 4 [4_장비제원_DB]         : 전체 1,422종(+사용자 추가) 장비 DB 내장 (오프라인에서도 드롭다운 변경 시 즉시 재계산)
"""

from __future__ import annotations

import io
from datetime import datetime
from html import escape
from typing import Any, Dict, List

import openpyxl
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from modules.equip_load.db import load_equipment_db


def _safe_excel_str(val: Any) -> str:
    """사용자 입력 문자열의 엑셀 수식 인젝션(=, +, -, @ 시작) 방지."""
    s = str(val if val is not None else "")
    if s.lstrip().startswith(("=", "+", "-", "@")):
        return " " + s
    return s


def _excel_phi_mn_expr(inact_expr: str, as_cell: str, d_cell: str, fck_cell: str, fy_cell: str = "$D$6") -> str:
    """KDS 14 20 10·20 변형률 적합 및 최대철근비(c/d<=3/7) 반영 슬래브 φMn 엑셀 수식 조각."""
    beta1 = f"MAX(0.65,0.8-0.05*MAX(0,{fck_cell}-28)/7)"
    amax = f"({beta1}*(3/7)*{d_cell})"
    araw = f"(({as_cell}*{fy_cell})/(0.85*MAX({fck_cell},0.001)*1000))"
    aeff = f"MIN({araw},{amax})"
    teff = f"MIN({as_cell}*{fy_cell},0.85*{fck_cell}*1000*{aeff})"
    ceff = f"({aeff}/{beta1})"
    epst = f"(0.003*({d_cell}-{ceff})/MAX({ceff},0.000001))"
    phi = f"MIN(0.85,MAX(0.65,0.65+0.2*({epst}-{fy_cell}/200000)/0.003))"
    return (
        f"=IF(OR({inact_expr},{as_cell}<=0,{d_cell}<=0,{fck_cell}<=0,{fy_cell}<=0),0,"
        f"ROUND({phi}*{teff}*({d_cell}-{aeff}/2)/1000000,1))"
    )


def _status_td(text: str, level: str) -> str:
    """별도 내부 박스(셀 밖 돌출 원인) 없이 td 셀 자체에 배경·색상과 2줄(판정 / 사유) 구조 적용."""
    cls = {
        "ok": "st-ok",
        "warn": "st-warn",
        "ng": "st-ng",
        "muted": "st-muted",
    }.get(level, "st-muted")
    raw = str(text or "-").strip()

    if "(" in raw and raw.endswith(")"):
        head, detail = raw.split("(", 1)
        head = head.strip()
        detail = detail[:-1].strip()
        detail = (
            detail.replace("슬래브 상·하부휨 초과", "상·하부휨 초과")
            .replace("슬래브 하부휨 초과", "하부휨 초과")
            .replace("슬래브 상부휨 초과", "상부휨 초과")
        )
        inner = (
            f'<div class="st-head">{escape(head)}</div>'
            f'<div class="st-sub">{escape(detail)}</div>'
        )
    else:
        inner = f'<div class="st-only">{escape(raw)}</div>'

    return f'<td class="{cls}">{inner}</td>'


def _fmt_spec_html(spec_text: str) -> str:
    """짧은 규격(2.9ton, 0.32ton, 160 m³/h 등)은 1줄 고정, 초장문 단위(160.2㎥/min 등)는 숫자 뒤에서만 줄바꿈."""
    s = str(spec_text or "-").strip()
    if len(s) <= 8:
        return f'<span class="nowrap">{escape(s)}</span>'
    idx = 0
    while idx < len(s) and (s[idx].isdigit() or s[idx] in "., "):
        idx += 1
    if 0 < idx < len(s):
        return f'<span class="nowrap">{escape(s[:idx].strip())}</span><wbr><span class="nowrap">{escape(s[idx:].strip())}</span>'
    return escape(s)


def _fmt_cat_html(category: str) -> str:
    """5자 이하 장비종류(지게차, 고소작업대 등)는 1줄 유지, 복합 장문 종류는 자연스러운 어절 경계 부여."""
    c = str(category or "-").strip()
    compound_breaks = {
        "터널용고소작업차": ("터널용", "고소작업차"),
        "도로보수트럭": ("도로보수", "트럭"),
        "노면측정장비": ("노면측정", "장비"),
        "모터그레이더": ("모터", "그레이더"),
        "콘.뱃칭플랜": ("콘.", "뱃칭플랜"),
    }
    if c in compound_breaks:
        p1, p2 = compound_breaks[c]
        return f"{escape(p1)}<wbr>{escape(p2)}"
    if " " not in c and len(c) <= 5:
        return f'<span class="nowrap">{escape(c)}</span>'
    return escape(c)


def default_opinion_notes_text(fck_min: float = 21.0) -> str:
    """검토의견서 하단 [시공 및 장비 운행 시 필수 유의사항] 기본 문구."""
    return "\n".join([
        f"1) 콘크리트 강도 확보: 슬래브 설계기준강도 100% (또는 최소 {fck_min:.0f} MPa 이상) 양생 확인 후 장비 진입할 것.",
        "2) 운행 관리: 충격계수 절감을 위해 시속 5 km 이하 서행 운행(급제동·급선회 금지)하며, 운행 스팬 내 자재 야적 및 장비 2대 이상 동시 진입을 금지할 것.",
        "3) 아웃리거 보강: 아웃리거 전개 또는 장시간 정차 시 기둥·벽체 직상부에 배치하거나, 각 지점 하부에 J/S(30t/본)를 최하층 기초 상부까지 설치할 것.",
        "4) 재검토 조건: 장비 모델 변경, 적재중량 증가, 슬래브 배근·두께·잔여하중 변경 시 반드시 본 시스템으로 재검토할 것.",
    ])


def _format_notes_html(notes_text: str) -> str:
    """줄바꿈 텍스트를 안전한 HTML 유의사항 목록으로 변환 (콜론 앞 소제목 자동 굵게 처리)."""
    lines_html: List[str] = []
    for raw in str(notes_text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if ":" in line:
            head, body = line.split(":", 1)
            # 예: "1) 콘크리트 강도 확보" -> "1) <b>콘크리트 강도 확보:</b>"
            if ")" in head[:6]:
                num, title = head.split(")", 1)
                lines_html.append(f"{escape(num)}) <b>{escape(title.strip())}:</b> {escape(body.strip())}")
            else:
                lines_html.append(f"<b>{escape(head.strip())}:</b> {escape(body.strip())}")
        else:
            lines_html.append(escape(line))
    return "<br>\n      ".join(lines_html)


def _build_appendix_calc_html(
    res: Dict[str, Any],
    zone: Dict[str, Any] | None,
    common: Dict[str, Any],
) -> str:
    """별첨 페이지 하단 — beST / MIDAS 스타일 정밀 수직 정렬 KDS 산정근거 박스 HTML."""
    im = float(common.get("Im", 1.30))
    fy = float(common.get("fy", 500.0))
    fck_min = float(common.get("fck_min", 21.0))
    b_plate = int(round(float(common.get("outrigger_plate_mm", 600.0) or 600.0)))
    pd_kn = float(res.get("total_weight_kN", 0.0)) * im
    z_name = escape(str(res.get("zone") or "-"))
    z_type = str(res.get("struct_type") or "-")

    h_mm = float(zone["h_mm"]) if zone else 0.0
    fck = float(zone["fck"]) if zone else 0.0
    ls_m = float(zone["Ls_m"]) if zone else 0.0
    lg_m = float(zone["Lg_m"]) if zone else 0.0
    lavail = float(zone["Lavail"]) if zone else 0.0
    l_load = float(zone.get("live_load", 0.0)) if zone else 0.0
    d_rem = float(zone.get("D_rem", 0.0)) if zone else 0.0
    d_add = float(zone.get("D_add", 0.0)) if zone else 0.0
    w_d = 24.0 * h_mm / 1000.0 + d_add
    d_eff = max(h_mm - 30.0, 0.0)
    b0_mm = 4.0 * (200.0 + d_eff)
    lam_s = float(zone.get("lambda_s", min(1.0, (2.0 / (1.0 + 0.004 * d_eff)) ** 0.5))) if zone else 1.0
    rebar_bot = escape(str(zone.get("rebar_text", "-"))) if zone else "-"
    rebar_top = escape(str(zone.get("top_rebar_text", rebar_bot))) if zone else "-"

    def _pair(s1: str, v1: str, u1: str, s2: str, v2: str, u2: str, note: str = "") -> str:
        return (
            f"<tr>"
            f"<td class='c-sym'>{s1}</td><td class='c-eq'>=</td><td class='c-num'>{v1}</td><td class='c-unit'>{u1}</td>"
            f"<td class='c-cmp'></td>"
            f"<td class='c-sym'>{s2}</td><td class='c-eq'>=</td><td class='c-num'>{v2}</td><td class='c-unit'>{u2}</td>"
            f"<td class='c-note'>{note}</td>"
            f"</tr>"
        )

    def _chk(cls: str, s1: str, v1: str, u1: str, cmp_op: str, s2: str, v2: str, u2: str, res_txt: str) -> str:
        return (
            f"<tr class='{cls}'>"
            f"<td class='c-sym'>{s1}</td><td class='c-eq'>=</td><td class='c-num'>{v1}</td><td class='c-unit'>{u1}</td>"
            f"<td class='c-cmp'>{cmp_op}</td>"
            f"<td class='c-sym'>{s2}</td><td class='c-eq'>=</td><td class='c-num'>{v2}</td><td class='c-unit'>{u2}</td>"
            f"<td class='c-res'>---&gt; {res_txt}</td>"
            f"</tr>"
        )

    out_mode = str(res.get("outrigger", "미검토"))
    p_out = float(res.get("P_out_kN", 0.0))
    out_note = f"(아웃리거 : {escape(out_mode)}, P<sub>out</sub> = {p_out:.1f} kN)" if out_mode == "검토" else "(아웃리거 : 미검토)"

    w_self_s = f"{float(res.get('self_weight_kN', 0.0)):.1f}"
    w_load_s = f"{float(res.get('applied_payload_kN', 0.0)):.1f}"
    w_db_s = f"{float(res.get('db_payload_kN', 0.0)):.1f}"
    p_tot_s = f"{float(res.get('total_weight_kN', 0.0)):.1f}"
    lw_s = f"{float(res.get('Lw_m', 0.0)):.2f}"
    bw_s = f"{float(res.get('Bw_m', 0.0)):.2f}"

    row_eq1 = _pair("W<sub>self</sub>", w_self_s, "kN,", "W<sub>load</sub>", w_load_s, "kN", f"(DB 기본적재 {w_db_s} kN)")
    row_eq2 = _pair("P", p_tot_s, "kN,", "I<sub>m</sub>·P", f"{pd_kn:.1f}", "kN", f"(충격계수 I<sub>m</sub> = {im:.2f})")
    row_eq3 = _pair("L<sub>w</sub>", lw_s, "m,", "B<sub>w</sub>", bw_s, "m", out_note)
    row_zn1 = _pair("h", f"{h_mm:.0f}", "mm,", "f<sub>ck</sub>", f"{fck:.1f}", "MPa", f"(f<sub>y</sub> = {fy:.0f} MPa, 최소양생 {fck_min:.0f} MPa)")
    row_zn2 = _pair("L<sub>s</sub>", f"{ls_m:.2f}", "m,", "L<sub>g</sub>", f"{lg_m:.2f}", "m", f"(단부 상부 {rebar_top} / 중앙 하부 {rebar_bot})")
    row_zn3 = _pair("L", f"{l_load:.1f}", "kN/㎡,", "D<sub>rem</sub>", f"{d_rem:.1f}", "kN/㎡", f"(추가적재 D+ = {d_add:.1f} kN/㎡, w<sub>D</sub> = {w_d:.2f} kN/㎡)")

    box1 = (
        f"<fieldset class='appx-eng-fset'>"
        f"<legend class='appx-eng-legend'>▪ 1. 적용 하중 및 부재 단면 제원 ▪</legend>"
        f"<div class='appx-eng-sub first'>투입 장비 및 동적하중 : {escape(str(res.get('model', '-')))} ({escape(str(res.get('category', '-')))}, {escape(str(res.get('spec_text', '-')))})</div>"
        f"<table class='appx-eng-tbl'>{row_eq1}{row_eq2}{row_eq3}</table>"
        f"<div class='appx-eng-sub'>슬래브 단면 · 배근 · 설계하중 : {z_name} ({escape(z_type)})</div>"
        f"<table class='appx-eng-tbl'>{row_zn1}{row_zn2}{row_zn3}</table>"
        f"</fieldset>"
    )

    # 1차 검토
    if res.get("weq") is None and res.get("stage1_ok"):
        js_desc = str(common.get("js_mode", "보 중앙 J/S"))
        if js_desc == "슬래브 직하부 J/S":
            js_desc += f" ({float(common.get('js_spacing', 2.0)):.1f}m 간격)"
        s1_html = (
            f"<table class='appx-eng-tbl'><tr class='chk-ok'>"
            f"<td>보강 조건 : {escape(js_desc)} 적용 (상부 장비하중 잭서포트 하부 직전달)</td>"
            f"<td class='c-res'>---&gt; O.K.</td>"
            f"</tr></table>"
        )
    elif res.get("weq") is not None:
        s1_ok = bool(res.get("stage1_ok"))
        s1_cls = "chk-ok" if s1_ok else "chk-ng"
        s1_cmp = "≤" if s1_ok else "&gt;"
        s1_res = "O.K." if s1_ok else "N.G."
        s1_pct = float(res.get("stage1_ratio", 0.0)) * 100.0
        aeq_s = f"{float(res.get('A_eq', 0.0)):.2f}"
        weq_s = f"{float(res['weq']):.1f}"
        s1_note_appx = "(= I<sub>m</sub>·P / A<sub>eq</sub>, 45° 하중분산)" if z_type == "기초(내수압포함)" else "(= I<sub>m</sub>·P / A<sub>eq</sub>)"
        s1_lim_appx = "q<sub>a</sub>" if z_type == "기초(내수압포함)" else "L<sub>avail</sub>"
        r_s1_1 = _pair("A<sub>eq</sub>", aeq_s, "㎡,", "w<sub>eq</sub>", weq_s, "kN/㎡", s1_note_appx)
        r_s1_2 = _chk(s1_cls, "w<sub>eq</sub>", weq_s, "kN/㎡", s1_cmp, s1_lim_appx, f"{lavail:.1f}", "kN/㎡", f"{s1_res} ({s1_pct:.0f}%)")
        s1_html = f"<table class='appx-eng-tbl'>{r_s1_1}{r_s1_2}</table>"
    else:
        s1_html = f"<table class='appx-eng-tbl'><tr class='chk-muted'><td>판정 : {escape(str(res.get('stage1_text', '-')))}</td></tr></table>"

    # 2차 검토
    if z_type == "기초(내수압포함)":
        s2_html = (
            "<table class='appx-eng-tbl'><tr class='chk-muted'>"
            "<td>기초(내수압포함) 지반 밀착 부재 : 슬래브 휨 검토 생략 (하단 아웃리거 지압강도 검토 적용)</td>"
            "</tr></table>"
        )
    elif res.get("stage2_text") in ("-", "구역미검토"):
        s2_html = f"<table class='appx-eng-tbl'><tr class='chk-muted'><td>판정 : {escape(str(res.get('stage2_text', '-')))}</td></tr></table>"
    else:
        pos_ok = bool(res.get("pos_ok"))
        neg_ok = bool(res.get("neg_ok"))
        pos_cls = "chk-ok" if pos_ok else "chk-ng"
        neg_cls = "chk-ok" if neg_ok else "chk-ng"
        r_pos_pct = float(res.get("ratio_pos", 0.0)) * 100.0
        r_neg_pct = float(res.get("ratio_neg", 0.0)) * 100.0
        gov_s = escape(str(res.get("stage2_gov", "-")))
        leff_s = f"{float(res.get('L_eff', 0.0)):.2f}"
        mdp_s = f"{float(res.get('MD_pos', 0.0)):.2f}"
        meqp_s = f"{float(res.get('Meq_pos', 0.0)):.2f}"
        mdn_s = f"{float(res.get('MD_neg', 0.0)):.2f}"
        meqn_s = f"{float(res.get('Meq_neg', 0.0)):.2f}"
        mup_s = f"{float(res.get('Mu_pos', 0.0)):.1f}"
        pmnp_s = f"{float(res.get('phi_Mn_pos', 0.0)):.1f}"
        mun_s = f"{float(res.get('Mu_neg', 0.0)):.1f}"
        pmnn_s = f"{float(res.get('phi_Mn_neg', 0.0)):.1f}"
        pos_tag = f"{'O.K.' if pos_ok else 'N.G.'} ({r_pos_pct:.0f}%)"
        neg_tag = f"{'O.K.' if neg_ok else 'N.G.'} ({r_neg_pct:.0f}%)"

        r_s2_1 = _pair("L<sub>eff</sub>", leff_s, "m,", "w<sub>D</sub>", f"{w_d:.2f}", "kN/㎡", f"(지배 단면 : {gov_s})")
        r_s2_2 = _pair("M<sub>D+</sub>", mdp_s, "kN·m/m,", "M<sub>eq+</sub>", meqp_s, "kN·m/m", f"(중앙 하부 +M, {rebar_bot})")
        r_s2_3 = _pair("M<sub>D-</sub>", mdn_s, "kN·m/m,", "M<sub>eq-</sub>", meqn_s, "kN·m/m", f"(단부 상부 -M, {rebar_top})")
        r_s2_4 = _chk(pos_cls, "+M<sub>u</sub>", mup_s, "kN·m/m", "≤" if pos_ok else "&gt;", "φM<sub>n+</sub>", pmnp_s, "kN·m/m", pos_tag)
        r_s2_5 = _chk(neg_cls, "-M<sub>u</sub>", mun_s, "kN·m/m", "≤" if neg_ok else "&gt;", "φM<sub>n-</sub>", pmnn_s, "kN·m/m", neg_tag)
        s2_html = f"<table class='appx-eng-tbl'>{r_s2_1}{r_s2_2}{r_s2_3}{r_s2_4}{r_s2_5}</table>"

    # 3차 검토
    if z_type == "기초(내수압포함)" and out_mode == "검토" and p_out > 0:
        s3_html = (
            "<table class='appx-eng-tbl'><tr class='chk-muted'>"
            "<td>기초(내수압포함) 아웃리거 전개 : 하단 4차 아웃리거 지압강도 검토 적용</td>"
            "</tr></table>"
        )
    elif z_type == "기초(내수압포함)":
        s3_ok = bool(res.get("stage3_ok"))
        s3_cls = "chk-ok" if s3_ok else "chk-ng"
        s3_pct = float(res.get("stage3_ratio", 0.0)) * 100.0
        s3_extra = " [양생강도 미달]" if res.get("stage3_text") == "NG(강도미달)" else ""
        pw_s = f"{float(res.get('Pw', 0.0)):.1f}"
        vu_s = f"{float(res.get('Vu', 0.0)):.1f}"
        wb_s = f"{float(res.get('wheel_bearing_cap', 0.0)):.1f}"
        pvc_s = f"{float(res.get('phi_Vc', 0.0)):,.1f}"
        mw_s = f"{float(res.get('mat_wheel_cap', 0.0)):,.1f}"
        mw_gov = escape(str(res.get("mat_wheel_gov", "바퀴지압")))
        ax_desc_s = escape(str(res.get("axle_desc", "-")))
        s3_tag = f"{'O.K.' if s3_ok else 'N.G.'} ({mw_gov} {s3_pct:.0f}%){s3_extra}"
        r_s3_1 = _pair("P<sub>w</sub>", pw_s, "kN,", "V<sub>u</sub>", vu_s, "kN", f"({ax_desc_s}, 접지면 200×200mm)")
        r_s3_2 = _pair("φP<sub>n,w</sub>", wb_s, "kN,", "φV<sub>c</sub>", pvc_s, "kN", "(지압 보수적 1.0 vs 펀칭)")
        r_s3_3 = _chk(s3_cls, "V<sub>u</sub>", vu_s, "kN", "≤" if s3_ok else "&gt;", "φR<sub>n</sub>", mw_s, "kN", s3_tag)
        s3_html = f"<table class='appx-eng-tbl'>{r_s3_1}{r_s3_2}{r_s3_3}</table>"
    elif res.get("stage3_text") in ("-", "구역미검토"):
        s3_html = f"<table class='appx-eng-tbl'><tr class='chk-muted'><td>판정 : {escape(str(res.get('stage3_text', '-')))}</td></tr></table>"
    else:
        s3_ok = bool(res.get("stage3_ok"))
        s3_cls = "chk-ok" if s3_ok else "chk-ng"
        s3_pct = float(res.get("stage3_ratio", 0.0)) * 100.0
        s3_extra = " [양생강도 미달]" if res.get("stage3_text") == "NG(강도미달)" else ""
        pw_s = f"{float(res.get('Pw', 0.0)):.1f}"
        vu_s = f"{float(res.get('Vu', 0.0)):.1f}"
        pvc_s = f"{float(res.get('phi_Vc', 0.0)):,.1f}"
        ax_desc_s = escape(str(res.get("axle_desc", "-")))
        lams_note = f", λ<sub>s</sub>={lam_s:.3f}" if lam_s < 0.999 else ""
        s3_tag = f"{'O.K.' if s3_ok else 'N.G.'} ({s3_pct:.0f}%){s3_extra}"
        r_s3_1 = _pair("P<sub>w</sub>", pw_s, "kN,", "V<sub>u</sub>", vu_s, "kN", f"({ax_desc_s}, d={d_eff:.0f}mm, b<sub>0</sub>={b0_mm:,.0f}mm{lams_note})")
        r_s3_2 = _chk(s3_cls, "V<sub>u</sub>", vu_s, "kN", "≤" if s3_ok else "&gt;", "φV<sub>c</sub>", pvc_s, "kN", s3_tag)
        s3_html = f"<table class='appx-eng-tbl'>{r_s3_1}{r_s3_2}</table>"

    # 기초 지압강도 또는 아웃리거 전개 케이스일 때 4차 지압/보강 검토 추가
    s4_block = ""
    if z_type == "기초(내수압포함)" or out_mode == "검토":
        coeff = 0.65 * 0.85 * b_plate * b_plate / 1000.0
        if z_type == "기초(내수압포함)" and out_mode == "검토" and p_out > 0:
            pu_out = round(1.6 * p_out, 1)
            fck_req = round(pu_out / coeff, 2) if coeff > 0 else 0.0
            b_ok = (fck >= fck_req) and (fck >= fck_min)
            b_cls = "chk-ok" if b_ok else "chk-ng"
            b_tag = f"{'O.K.' if b_ok else 'N.G.'} (φP<sub>n</sub>={coeff:,.1f}·f<sub>ck</sub>, 최소양생 {fck_min:.0f}MPa)"
            r_s4_1 = _pair("P<sub>out</sub>", f"{p_out:.1f}", "kN,", "P<sub>u</sub>", f"{pu_out:,.1f}", "kN", f"(= 1.6·P<sub>out</sub>, 지압판 {b_plate}×{b_plate} mm)")
            r_s4_2 = _chk(b_cls, "f<sub>ck,req</sub>", f"{fck_req:.2f}", "MPa", "≤" if b_ok else "&gt;", "f<sub>ck</sub>", f"{fck:.1f}", "MPa", b_tag)
            s4_rows = f"<table class='appx-eng-tbl'>{r_s4_1}{r_s4_2}</table>"
        elif z_type == "기초(내수압포함)":
            b_ok = fck >= fck_min
            b_cls = "chk-ok" if b_ok else "chk-ng"
            s4_rows = (
                f"<table class='appx-eng-tbl'><tr class='{b_cls}'>"
                f"<td>아웃리거 미전개 (P<sub>u</sub> = 0.0 kN) · 적용 콘크리트 f<sub>ck</sub> = {fck:.1f} MPa (최소양생 {fck_min:.0f} MPa)</td>"
                f"<td class='c-res'>---&gt; {'O.K.' if b_ok else 'N.G.'}</td>"
                f"</tr></table>"
            )
        else:
            s4_rows = (
                f"<table class='appx-eng-tbl'><tr class='chk-warn'>"
                f"<td>공중 슬래브 아웃리거 전개 (P<sub>out</sub> = {p_out:.1f} kN) : 각 지점 하부 J/S(30t/본) 최하층 기초까지 설치 필수</td>"
                f"<td class='c-res'>---&gt; 조건부 O.K.</td>"
                f"</tr></table>"
            )
        s4_block = f"<div class='appx-eng-sub'>4차 검토 : 아웃리거 지압강도 및 보강 조건 (KDS 14 20 20)</div>{s4_rows}"

    f_cls = {"ok": "chk-ok", "warn": "chk-warn", "ng": "chk-ng"}.get(res.get("final_level", "muted"), "chk-muted")
    box2 = (
        f"<fieldset class='appx-eng-fset'>"
        f"<legend class='appx-eng-legend'>▪ 2. KDS 단계별 구조안전성 상세 산정근거 ▪</legend>"
        f"<div class='appx-eng-sub first'>{'1차 검토 : 기초 하부 지반 지내력 (45° 하중분산, 허용지내력 q<sub>a</sub>)' if z_type == '기초(내수압포함)' else '1차 검토 : 보·기둥 등가 여유하중 (L<sub>avail</sub> = L + 0.75·D<sub>rem</sub>)'}</div>"
        f"{s1_html}"
        f"<div class='appx-eng-sub'>2차 검토 : 슬래브 휨강도 (KDS 14 20 20, M<sub>u</sub> = 1.2·M<sub>D</sub> + 1.6·M<sub>eq</sub>)</div>"
        f"{s2_html}"
        f"<div class='appx-eng-sub'>{'3차 검토 : 기초 바퀴 지압·펀칭 (KDS 14 20 20/22, 보수적 지압 22.1·f<sub>ck</sub> vs φV<sub>c</sub>)' if z_type == '기초(내수압포함)' else '3차 검토 : 슬래브 바퀴 펀칭전단 (KDS 14 20 22, φV<sub>c</sub> = 0.75·0.33·λ<sub>s</sub>·√f<sub>ck</sub>·b<sub>0</sub>·d)'}</div>"
        f"{s3_html}"
        f"{s4_block}"
        f"<div class='appx-eng-sub'>최종 종합 판정</div>"
        f"<table class='appx-eng-tbl'><tr class='{f_cls}'>"
        f"<td>판정 결과 : <b>{escape(str(res.get('final_status', '-')))}</b></td>"
        f"</tr></table>"
        f"</fieldset>"
    )
    return box1 + box2


def build_html_opinion_report(
    project: Dict[str, Any],
    common: Dict[str, Any],
    zones_eval: List[Dict[str, Any]],
    results: List[Dict[str, Any]],
    mat_eval: Dict[str, Any],
    svg_html: str = "",
    custom_notes: str | None = None,
    custom_slab_comment: str | None = None,
    appendix_diagrams: List[Dict[str, Any]] | None = None,
) -> str:
    """A4 세로 인쇄 최적화 공식 구조검토의견서(갑지 + 별첨 단면모식도) HTML 생성.

    - 전 표(문서정보 · 1번 구역표 · 2번 장비표 · 3번 종합의견표)를 144칸 공통 수직 격자에 정렬
      (주요 기준선: 24칸 / 36칸 / 56칸 / 72칸(중앙) / 84칸 / 96칸 / 144칸 일직선 관통)
    - 갑지(1페이지~)는 표와 종합 검토의견·유의사항으로 깔끔하게 완결하고,
      단면 및 내력비 모식도는 별첨 페이지(A4 1장당 최대 3개 도면 자동 분할)로 분리 배치.
    """
    now_str = project.get("review_date") or datetime.now().strftime("%Y-%m-%d")
    js_str = common["js_mode"]
    if js_str == "슬래브 직하부 J/S":
        js_str += f" (간격 {common['js_spacing']:.1f}m)"
    b_plate = int(round(float(common.get("outrigger_plate_mm", 600.0) or 600.0)))

    ok_cnt = sum(1 for r in results if r["final_status"].startswith("OK"))
    cond_cnt = sum(1 for r in results if r["final_status"].startswith("조건부"))
    ng_cnt = sum(1 for r in results if r["final_status"].startswith("NG"))
    chk_cnt = sum(1 for r in results if r["final_status"].startswith("확인필요"))

    # 1번 구역 조건 표 행 생성 (10열 · 상/하 순서 및 3종 하중 L/D/D+ 표기 통일)
    zone_rows_html = []
    for z in zones_eval:
        if z["is_active"]:
            st_disp = escape(z["struct_type"]).replace("(", "<br>(")
            top_rb = escape(z.get("top_rebar_text", z["rebar_text"]))
            bot_rb = escape(z["rebar_text"])
            l_val = float(z.get("live_load", 0.0))
            dr_val = float(z.get("D_rem", 0.0))
            da_val = float(z.get("D_add", 0.0))
            load_disp = f"{l_val:g} / {dr_val:g} / {da_val:g}"
            zone_rows_html.append(
                f"<tr>"
                f"<td style='font-weight:700;'>{escape(z['name']).replace('(', '<br>(')}</td>"
                f"<td class='g-end'>{st_disp}</td>"
                f"<td class='num'>{z['h_mm']:.0f}</td>"
                f"<td class='num'>{z['fck']:.1f}</td>"
                f"<td class='nowrap'><span class='sub-lbl'>상</span> {top_rb}<br><span class='sub-lbl'>하</span> {bot_rb}</td>"
                f"<td class='num'>{escape(z['span_text'])}</td>"
                f"<td class='num g-end'>{escape(load_disp)}</td>"
                f"<td class='num td-ro'>{z['Lavail']:.1f}</td>"
                f"<td class='nowrap td-ro'>{z['phi_Mn_neg']:.1f} / {z['phi_Mn_pos']:.1f}</td>"
                f"<td class='num td-ro'>{z['phi_Vc']:,.1f}</td>"
                f"</tr>"
            )

    # 2번 장비 검토 결과 표 행 생성 (11열 · STEP 2 양식 및 상·하 순서 통일)
    eq_rows_html = []
    for idx, r in enumerate(results, start=1):
        s1_lvl = "ok" if r["stage1_ok"] else ("muted" if r["stage1_text"] in ("-", "구역미검토") else "ng")
        s2_lvl = "muted" if r["stage2_text"] in ("-", "지압검토(하단)", "구역미검토") else ("ok" if r["stage2_ok"] else "ng")
        s3_lvl = "muted" if r["stage3_text"] in ("-", "지압검토(하단)", "구역미검토") else ("ok" if r["stage3_ok"] else "ng")

        def _fmt_stg(txt: str) -> str:
            return "지압검토 (하단참조)" if txt == "지압검토(하단)" else txt

        if "·" in str(r["stage2_text"]):
            s2_txt = f"{'OK' if r['stage2_ok'] else 'NG'} (상{r['ratio_neg'] * 100:.0f}%·하{r['ratio_pos'] * 100:.0f}%)"
        else:
            s2_txt = _fmt_stg(r["stage2_text"])

        zone_disp = escape(r["zone"] or "-").replace("(", "<br>(")
        cat_spec_cell = (
            f"<div class='cs-main'>{_fmt_cat_html(r['category'])}</div>"
            + (f"<div class='cs-sub'>{_fmt_spec_html(r['spec_text'])}</div>" if r["spec_text"] != "-" else "")
        )
        weight_cell = (
            f"<div class='cs-main num'>{r['total_weight_kN']:.1f}</div>"
            f"<div class='cs-sub num'>({r['self_weight_kN']:.1f}+{r['applied_payload_kN']:.1f})</div>"
        )
        if r.get("outrigger") == "검토":
            out_cell = f"<div class='cs-main'>검토</div><div class='cs-sub num'>({r['P_out_kN']:.1f}kN)</div>"
        else:
            out_cell = "<span style='color:#64748b;'>미검토</span>"

        eq_rows_html.append(
            f"<tr>"
            f"<td class='num td-ro'>{idx}</td>"
            f"<td style='font-weight:700;'>{escape(r['model'])}</td>"
            f"<td class='td-ro g-end'>{cat_spec_cell}</td>"
            f"<td>{zone_disp}</td>"
            f"<td class='td-ro'>{weight_cell}</td>"
            f"<td>{out_cell}</td>"
            f"<td class='num td-ro g-end'>{escape(r['weq_text'])}</td>"
            f"{_status_td(_fmt_stg(r['stage1_text']), s1_lvl)}"
            f"{_status_td(s2_txt, s2_lvl)}"
            f"{_status_td(_fmt_stg(r['stage3_text']), s3_lvl)}"
            f"{_status_td(r['final_status'], r['final_level'])}"
            f"</tr>"
        )

    qa_mat_disp = f"{float(mat_eval.get('qa_mat', 50.0)):g}"
    if not mat_eval["has_active_mat"]:
        mat_comment = "• 기초(내수압포함) 구역 해당 없음"
    elif mat_eval["P_max"] > 0:
        mat_comment = (
            f"• 지반 상부 밀착 부재로 하부 허용지내력 {qa_mat_disp} kN/㎡ 이상 확보 조건 (1차 45° 하중분산 검토). "
            f"최대 아웃리거 계수하중 Pu = {mat_eval['Pu']:,.1f} kN (지압판 {mat_eval['B_mm']}×{mat_eval['B_mm']} mm) 기준 "
            f"요구 지압강도 fck ≥ {mat_eval['fck_req']:.2f} MPa (적용 fck={mat_eval['fck_mat']:.1f} MPa) → <b>{escape(mat_eval['status'])}</b>"
        )
    else:
        mat_comment = (
            f"• 지반 상부 밀착 부재로 하부 허용지내력 {qa_mat_disp} kN/㎡ 이상 확보 조건 (1차 45° 하중분산 · 3차 바퀴 지압/펀칭 검토). "
            f"아웃리거 전개 없음 (콘크리트 양생강도 {common['fck_min']:.0f} MPa 이상 확보 조건)"
        )

    slab_ng_cnt = sum(
        1 for r in results
        if r["final_level"] == "ng" and r.get("struct_type") != "기초(내수압포함)"
    )
    if custom_slab_comment and str(custom_slab_comment).strip():
        slab_comment = "<br>".join(
            escape(ln.strip()) for ln in str(custom_slab_comment).splitlines() if ln.strip()
        )
    elif slab_ng_cnt > 0:
        slab_comment = (
            "• <b style='color:#dc2626;'>[주의]</b> 일부 장비가 보·기둥 여유하중, 슬래브 실제 휨강도(단부상부 φMn- / 중앙하부 φMn+), 또는 펀칭전단(φVc) 기준을 초과(NG)합니다. "
            "해당 장비는 적재하중 감량, 운행경로 조정, 또는 하부 J/S 보강(30t/본, 최하층 기초까지 설치) 후 투입해야 합니다."
        )
    else:
        slab_comment = (
            "• 검토된 모든 공중 슬래브 투입 장비가 1차(보·기둥 여유하중), 2차(슬래브 상·하부 실제 휨강도 φMn), "
            "3차(바퀴 펀칭전단 φVc) 기준을 충족합니다. 단, 아웃리거 전개 시 기둥·벽체 직상부 배치 또는 하부 J/S 보강이 필수입니다."
        )

    notes_source = custom_notes if (custom_notes is not None and str(custom_notes).strip()) else default_opinion_notes_text(common["fck_min"])
    notes_body_html = _format_notes_html(notes_source)

    # 별첨 모식도 + 상세 산정근거 목록 정리 (1케이스 = A4 1페이지: 상단 단면모식도 + 하단 KDS 상세 산정근거 완결)
    zones_lookup = {str(z.get("name", "")).strip(): z for z in zones_eval if z.get("name")}
    diag_items: List[Dict[str, Any]] = []
    if appendix_diagrams:
        for d in appendix_diagrams:
            if not d.get("svg_html"):
                continue
            no_1based = int(d.get("no", 1))
            res_obj = d.get("res")
            if res_obj is None and 1 <= no_1based <= len(results):
                res_obj = results[no_1based - 1]
            zone_obj = d.get("zone_obj")
            if zone_obj is None and res_obj is not None:
                zone_obj = zones_lookup.get(str(res_obj.get("zone", "")).strip())
            diag_items.append({**d, "res": res_obj, "zone_obj": zone_obj})
    elif svg_html and results:
        r0 = results[0]
        diag_items = [{
            "no": 1,
            "model": r0["model"],
            "category": r0["category"],
            "spec_text": r0["spec_text"],
            "zone": r0["zone"],
            "struct_type": r0["struct_type"],
            "final_status": r0["final_status"],
            "final_level": r0["final_level"],
            "is_governing": True,
            "svg_html": svg_html,
            "res": r0,
            "zone_obj": zones_lookup.get(str(r0.get("zone", "")).strip()),
        }]

    chk_badge = f" / [확인필요(미등록): {chk_cnt}건]" if chk_cnt > 0 else ""
    appx_ref_note = (
        f"<div class='appx-ref'>※ 구역(부재)별 단면 모식도 및 KDS 단계별 상세 산정근거는 다음 페이지 <b>[별첨 1 ~ {len(diag_items)}] (총 {len(diag_items)}페이지)</b>를 참조하시기 바랍니다.</div>"
        if diag_items
        else ""
    )
    sec2_cls = "report-sec keep-together" if len(results) <= 8 else "report-sec"

    # 별첨 페이지 생성: 1케이스 = A4 1페이지 완결 (상단 단면·내력비 모식도 + 하단 KDS 단계별 상세 산정근거)
    appendix_sheets_html = []
    total_pages = len(diag_items)
    for p_idx, d in enumerate(diag_items, start=1):
        lv = d.get("final_level", "muted")
        pill_cls = {"ok": "p-ok", "warn": "p-warn", "ng": "p-ng"}.get(lv, "p-muted")
        role_tag = (
            "<span class='tag-gov'>★ 구역 지배 케이스</span>"
            if d.get("is_governing")
            else "<span class='tag-extra'>추가 수록 케이스</span>"
        )
        spec_part = (
            f" ({escape(str(d.get('category', '')))} {escape(str(d.get('spec_text', '')))})"
            if d.get("spec_text", "-") != "-"
            else f" ({escape(str(d.get('category', '')))})"
        )
        res_obj = d.get("res")
        calc_sheet_html = (
            f"<div class='appx-calc-wrap'>{_build_appendix_calc_html(res_obj, d.get('zone_obj'), common)}</div>"
            if res_obj is not None
            else ""
        )
        appendix_sheets_html.append(
            f"<div class='sheet appendix-sheet'>"
            f"<div class='appx-header'>"
            f"<div><span class='doc-brand'>DAEWOO E&amp;C · 구조검토의견서 [별첨 {p_idx}/{total_pages}]</span>"
            f"<span class='appx-site'>{escape(project.get('site_name', '(현장명 입력)'))}</span></div>"
            f"<div class='appx-heading'>검토 케이스별 단면 모식도 및 KDS 상세 산정근거 ({p_idx} / {total_pages})</div>"
            f"</div>"
            f"<div class='appx-card'>"
            f"<div class='appx-card-hdr'>"
            f"<div class='appx-card-title'>"
            f"<span class='appx-num'>별첨 {p_idx}</span>"
            f"<b>[No.{d.get('no', p_idx)}] {escape(str(d.get('model', '')))}</b>{spec_part}"
            f"<span class='cond-sep'>@</span>"
            f"<b>{escape(str(d.get('zone', '-')))}</b> ({escape(str(d.get('struct_type', '-')))}) "
            f"{role_tag}"
            f"</div>"
            f"<span class='appx-pill {pill_cls}'>{escape(str(d.get('final_status', '-')))}</span>"
            f"</div>"
            f"<div class='appx-svg-wrap'>{d['svg_html']}</div>"
            f"</div>"
            f"{calc_sheet_html}"
            f"</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>구조검토의견서 - {escape(project.get('site_name', '현장명'))}</title>
<style>
  @page {{ size: A4 portrait; margin: 12mm 12mm; }}
  * {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }}
  body {{
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
    color: #0f172a; background: #eef2f6; margin: 0; padding: 16px;
    font-size: 10.1px; line-height: 1.48; font-variant-numeric: tabular-nums;
  }}
  /* 화면 미리보기 폭을 A4 세로 실측(210mm)과 1:1 일치시켜 인쇄 시 줄바꿈 어긋남 방지 */
  .sheet {{
    width: 210mm; max-width: 100%; margin: 0 auto; background: #ffffff;
    border: 1px solid #cbd5e1; border-radius: 8px; padding: 13mm 12mm;
    box-shadow: 0 6px 20px rgba(15,23,42,0.06);
  }}
  .sheet.appendix-sheet {{
    margin-top: 20px;
    break-before: page;
    page-break-before: always;
  }}
  .print-bar {{
    width: 210mm; max-width: 100%; margin: 0 auto 10px auto; display: flex; justify-content: space-between; align-items: center; gap: 8px;
  }}
  .print-hint {{
    font-size: 11.5px; font-weight: 700; color: #475569;
  }}
  .print-btn {{
    background: #137fec; color: #fff; border: none; border-radius: 8px;
    padding: 8px 16px; font-weight: 800; font-size: 12.5px; cursor: pointer;
  }}
  .doc-header {{
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 2.5px solid #14233c; padding-bottom: 9px; margin-bottom: 14px;
  }}
  .doc-brand {{ font-size: 13px; font-weight: 900; color: #137fec; font-style: italic; letter-spacing: -0.04em; }}
  .doc-title {{ font-size: 21.5px; font-weight: 900; letter-spacing: 0.26em; color: #14233c; }}

  .report-sec {{ margin-top: 20px; }}
  .keep-together {{ break-inside: avoid; page-break-inside: avoid; }}
  .sec-title {{
    font-size: 11.8px; font-weight: 900; color: #14233c;
    border-left: 4px solid #137fec; padding-left: 8px; margin: 0 0 8px 0;
    break-after: avoid; page-break-after: avoid;
  }}
  .cond-bar {{
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 6.5px 10px; font-size: 9.5px; font-weight: 700; color: #334155;
    margin-bottom: 8px; line-height: 1.45;
    break-after: avoid; page-break-after: avoid;
  }}
  .cond-sep {{ color: #94a3b8; margin: 0 5px; font-weight: 500; }}
  .nowrap {{ white-space: nowrap; }}
  .num {{ white-space: nowrap; font-size: 9.6px; }}
  .sub-lbl {{ font-size: 8.5px; font-weight: 700; color: #64748b; }}
  .cs-main {{ font-weight: 700; line-height: 1.22; }}
  .cs-sub {{ font-size: 8.6px; color: #475569; line-height: 1.22; margin-top: 1px; }}

  table {{ width: 100%; border-collapse: collapse; margin: 0; table-layout: fixed; border: 1px solid #94a3b8; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  thead {{ display: table-header-group; }}
  th, td {{
    border: 1px solid #cbd5e1; padding: 6px 3px; text-align: center; vertical-align: middle;
    word-break: keep-all; overflow-wrap: break-word; font-size: 9.5px;
  }}
  th {{
    background: #e5eaf1; color: #1e293b; font-weight: 800; font-size: 9.2px;
    line-height: 1.25; padding: 5.5px 2.5px;
  }}
  /* STEP 1 · 2와 통일된 2행 대분류 무채색~연네이비 헤더 */
  thead tr.r1 th {{ height: 22px; font-size: 9.5px; font-weight: 800; border-bottom: 1px solid #b0becf; }}
  thead tr.r2 th {{ height: 28px; font-size: 9.0px; font-weight: 700; border-bottom: 1.5px solid #94a3b8; border-right-color: #b0becf; }}
  th.g-c1 {{ background: #e5eaf1; color: #1e293b; }}
  th.g-c2 {{ background: #dae3ef; color: #162d4d; }}
  th.g-c3 {{ background: #dfe5ec; color: #0f172a; }}
  .g-end {{ border-right: 1px solid #94a3b8 !important; }}
  td.td-ro {{ background: #f4f7fa; color: #0f274c; font-weight: 700; }}

  .meta-tbl th {{ background: #e5eaf1; color: #1e293b; font-size: 9.7px; }}
  .meta-tbl td {{ text-align: left; padding: 6.5px 9px; font-weight: 600; font-size: 9.9px; }}

  td.st-ok {{ background: #f0fdf4; color: #15803d; padding: 5px 2px; }}
  td.st-warn {{ background: #fffbeb; color: #b45309; padding: 5px 2px; }}
  td.st-ng {{ background: #fef2f2; color: #dc2626; padding: 5px 2px; }}
  td.st-muted {{ background: #f8fafc; color: #64748b; padding: 5px 2px; }}
  .st-head {{ font-size: 9.9px; font-weight: 900; line-height: 1.16; letter-spacing: -0.01em; white-space: nowrap; }}
  .st-sub {{ font-size: 8.2px; font-weight: 700; line-height: 1.22; margin-top: 1.5px; letter-spacing: -0.02em; white-space: nowrap; }}
  .st-only {{ font-size: 9.2px; font-weight: 800; line-height: 1.2; white-space: nowrap; }}

  .opinion-box th {{ background: #e5eaf1; white-space: normal; line-height: 1.35; font-size: 9.5px; }}
  .opinion-box td {{ text-align: left; padding: 7.5px 10px; line-height: 1.58; font-size: 9.8px; }}
  .appx-ref {{
    margin-top: 7px; font-size: 9.3px; color: #1e3a8a; font-weight: 600;
  }}
  .notes {{
    background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px;
    padding: 9.5px 12px; font-size: 9.6px; color: #334155; line-height: 1.65;
    margin-top: 10px;
  }}

  /* 별첨 페이지(단면 및 내력비 모식도 · A4 1장당 3단 배치) */
  .appx-header {{
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 2px solid #14233c; padding-bottom: 7px; margin-bottom: 11px;
  }}
  .appx-site {{ font-size: 10px; font-weight: 700; color: #475569; margin-left: 8px; }}
  .appx-heading {{ font-size: 13.5px; font-weight: 900; color: #14233c; letter-spacing: -0.01em; }}
  .appx-grid {{
    display: flex; flex-direction: column; gap: 10px;
  }}
  .appx-card {{
    border: 1px solid #94a3b8; border-radius: 7px; overflow: hidden; background: #ffffff;
    break-inside: avoid; page-break-inside: avoid;
  }}
  .appx-card-hdr {{
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    background: #f1f5f9; border-bottom: 1px solid #cbd5e1; padding: 5px 10px;
  }}
  .appx-card-title {{ font-size: 9.8px; color: #0f172a; display: flex; align-items: center; flex-wrap: wrap; gap: 4px; }}
  .appx-num {{
    background: #14233c; color: #ffffff; font-size: 8.6px; font-weight: 800;
    padding: 1.5px 6px; border-radius: 4px; margin-right: 3px;
  }}
  .tag-gov {{
    background: #dbeafe; color: #1e3a8a; border: 1px solid #93c5fd;
    font-size: 8.4px; font-weight: 800; padding: 1px 5px; border-radius: 4px; margin-left: 3px;
  }}
  .tag-extra {{
    background: #e2e8f0; color: #334155;
    font-size: 8.4px; font-weight: 700; padding: 1px 5px; border-radius: 4px; margin-left: 3px;
  }}
  .appx-pill {{ font-size: 9.0px; font-weight: 800; padding: 2px 8px; border-radius: 999px; white-space: nowrap; }}
  .p-ok {{ background: #dcfce7; color: #15803d; border: 1px solid #86efac; }}
  .p-warn {{ background: #fef3c7; color: #b45309; border: 1px solid #fcd34d; }}
  .p-ng {{ background: #fee2e2; color: #dc2626; border: 1px solid #fca5a5; }}
  .p-muted {{ background: #f1f5f9; color: #475569; border: 1px solid #cbd5e1; }}
  .appx-svg-wrap {{
    padding: 5px 8px; text-align: center; background: #ffffff;
  }}
  .appx-svg-wrap svg {{
    width: 100% !important; max-width: 100% !important; max-height: 66mm !important;
    height: auto !important; border: none !important; border-radius: 0 !important; display: block; margin: 0 auto;
  }}
  /* 별첨 하단 beST/MIDAS 스타일 KDS 상세 산정근거 시트 */
  .appx-calc-wrap {{ margin-top: 10px; }}
  .appx-eng-fset {{
    border: 1px solid #334155; border-radius: 2px; background: #ffffff;
    padding: 6px 13px 9px 13px; margin: 0 0 9px 0;
    break-inside: avoid; page-break-inside: avoid;
  }}
  .appx-eng-fset:last-child {{ margin-bottom: 0; }}
  .appx-eng-legend {{
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
    font-size: 10.4px; font-weight: 800; color: #0f172a; padding: 0 6px;
  }}
  .appx-eng-sub {{
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif;
    font-size: 9.8px; font-weight: 700; color: #0f172a; margin: 7px 0 2px 0;
  }}
  .appx-eng-sub.first {{ margin-top: 2px; }}
  table.appx-eng-tbl {{
    width: auto !important; table-layout: auto !important; border: none !important;
    border-collapse: collapse; margin: 0 0 2px 12px;
    font-family: 'Consolas', 'D2Coding', 'Pretendard', monospace;
    font-size: 9.5px; line-height: 1.50; color: #111827; font-variant-numeric: tabular-nums;
  }}
  table.appx-eng-tbl td {{
    border: none !important; background: transparent !important;
    padding: 1px 0 !important; vertical-align: baseline; white-space: nowrap; font-size: 9.5px;
  }}
  table.appx-eng-tbl sub {{ font-size: 0.72em; line-height: 0; }}
  table.appx-eng-tbl td.c-sym  {{ width: 52px; min-width: 52px; text-align: left; }}
  table.appx-eng-tbl td.c-eq   {{ width: 18px; min-width: 18px; text-align: center; }}
  table.appx-eng-tbl td.c-num  {{ width: 58px; min-width: 58px; text-align: right; font-weight: 600; }}
  table.appx-eng-tbl td.c-unit {{ width: 62px; min-width: 62px; padding-left: 4px !important; text-align: left; }}
  table.appx-eng-tbl td.c-cmp  {{ width: 30px; min-width: 30px; text-align: center; font-weight: 700; }}
  table.appx-eng-tbl td.c-res  {{ padding-left: 11px !important; text-align: left; font-weight: 700; }}
  table.appx-eng-tbl td.c-note {{
    padding-left: 8px !important; text-align: left; color: #475569;
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif; font-size: 9.0px;
  }}
  table.appx-eng-tbl tr.chk-ok td    {{ color: #1d4ed8; }}
  table.appx-eng-tbl tr.chk-ng td    {{ color: #dc2626; }}
  table.appx-eng-tbl tr.chk-warn td  {{ color: #b45309; }}
  table.appx-eng-tbl tr.chk-muted td {{ color: #475569; }}

  @media print {{
    body {{ background: #fff; padding: 0; }}
    .print-bar {{ display: none; }}
    .sheet {{ width: 100%; border: none; box-shadow: none; padding: 0; border-radius: 0; }}
    .sheet.appendix-sheet {{ margin-top: 0; }}
  }}
</style>
</head>
<body>
<div class="print-bar">
  <span class="print-hint">📄 구성: 갑지(표·종합의견){f' + 별첨(단면모식도·산정근거) {len(appendix_sheets_html)}페이지' if appendix_sheets_html else ''}</span>
  <button class="print-btn" onclick="window.print()">🖨️ A4 세로 인쇄 / PDF 저장</button>
</div>
<div class="sheet cover-sheet">
  <div class="doc-header">
    <div>
      <div class="doc-brand">DAEWOO E&amp;C · 건축기술팀</div>
      <div style="font-size:10.0px; color:#64748b; font-weight:600; margin-top:2px;">KDS 41 10 15 · KDS 14 20 20/22 · KCESI 공식 제원 적용</div>
    </div>
    <div class="doc-title">구 조 검 토 의 견 서</div>
  </div>

  <!-- [144칸 공통 수직 격자] 문서정보: 24 | 48 (누적72=중앙) | 24 (누적96) | 48 (누적144) -->
  <table class="meta-tbl">
    <colgroup>
      <col style="width:calc(100% * 24 / 144);">
      <col style="width:calc(100% * 48 / 144);">
      <col style="width:calc(100% * 24 / 144);">
      <col style="width:calc(100% * 48 / 144);">
    </colgroup>
    <tr>
      <th class="g-end">사 업 명</th><td class="g-end">{escape(project.get('site_name', '(현장명 입력)'))}</td>
      <th class="g-end">검 토 일</th><td>{escape(now_str)}</td>
    </tr>
    <tr>
      <th class="g-end">작 성 자</th><td class="g-end">{escape(project.get('author', '㈜대우건설 건축기술팀'))}</td>
      <th class="g-end">연 락 처</th><td>{escape(project.get('contact', 'T : 02-2288-2788'))}</td>
    </tr>
    <tr>
      <th class="g-end">검 토 자</th><td class="g-end">{escape(project.get('reviewer', '㈜대우건설 건축기술팀'))}</td>
      <th class="g-end">제    목</th><td><b>{escape(project.get('doc_title', '지하주차장 골조 건설장비 운행 구조안전성 검토'))}</b></td>
    </tr>
  </table>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 1. 검토조건 설정 (부재 제원 · 설계하중 · 단면내력)</div>
    <div class="cond-bar">
      <span class="nowrap">• 공통 조건: 철근 fy = {common['fy']:.0f} MPa</span><span class="cond-sep">|</span><span class="nowrap">최소 양생강도 ≥ {common['fck_min']:.0f} MPa</span><span class="cond-sep">|</span><span class="nowrap">충격계수 Im = {common['Im']:.2f}</span><span class="cond-sep">|</span><span class="nowrap">J/S 보강 = {escape(js_str)}</span><span class="cond-sep">|</span><span class="nowrap">지압판 B = {b_plate} mm</span>
    </div>
    <!-- [144칸 공통 수직 격자] 구역조건(24+12=36) | 슬래브·하중조건(10+10+16+12+12=60, 누적96) | 검토조건(16+16+16=48, 누적144) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 10 / 144);">
        <col style="width:calc(100% * 10 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 16 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="2" class="g-c1 g-end">구역조건</th>
          <th colspan="5" class="g-c2 g-end">슬래브 · 하중 조건</th>
          <th colspan="3" class="g-c3">검토조건 (자동 내력)</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">구역명</th>
          <th class="g-c1 g-end">구조형식</th>
          <th class="g-c2">두께 h<br>(mm)</th>
          <th class="g-c2">강도 fck<br>(MPa)</th>
          <th class="g-c2">주근 배근<br>(상 / 하)</th>
          <th class="g-c2">스팬<br>Ls/Lg(m)</th>
          <th class="g-c2 g-end">하중 L/D/D+<br>(kN/㎡)</th>
          <th class="g-c3">총여유하중<br>Lavail</th>
          <th class="g-c3">휨 모멘트(상/하)<br>φMn (kN·m/m)</th>
          <th class="g-c3">펀칭<br>φVc (kN)</th>
        </tr>
      </thead>
      <tbody>{''.join(zone_rows_html)}</tbody>
    </table>
  </div>

  <div class="{sec2_cls}">
    <div class="sec-title">■ 2. 투입 장비별 3단계 구조검토 결과 (보·기둥 여유 + 슬래브 상·하부 휨 + 바퀴 펀칭)</div>
    <!-- [144칸 공통 수직 격자] 장비구분(6+18+12=36) | 운행조건(20+16+12+12=60, 누적96) | 검토결과(12+12+12+12=48, 누적144) -->
    <table>
      <colgroup>
        <col style="width:calc(100% * 6 / 144);">
        <col style="width:calc(100% * 18 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 20 / 144);">
        <col style="width:calc(100% * 16 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
        <col style="width:calc(100% * 12 / 144);">
      </colgroup>
      <thead>
        <tr class="r1">
          <th colspan="3" class="g-c1 g-end">장비구분</th>
          <th colspan="4" class="g-c2 g-end">운행조건</th>
          <th colspan="4" class="g-c3">검토결과</th>
        </tr>
        <tr class="r2">
          <th class="g-c1">No</th>
          <th class="g-c1">장비형식명</th>
          <th class="g-c1 g-end">종류 · 규격</th>
          <th class="g-c2">검토구역</th>
          <th class="g-c2">총 하중(kN)<br>(차체+적재)</th>
          <th class="g-c2">아웃리거<br>(축력)</th>
          <th class="g-c2 g-end">1차 weq<br>(kN/㎡)</th>
          <th class="g-c3">1차<br>(보·지내력)</th>
          <th class="g-c3">2차 (휨 상·하부)</th>
          <th class="g-c3">3차 (펀칭)</th>
          <th class="g-c3">최종판정</th>
        </tr>
      </thead>
      <tbody>{''.join(eq_rows_html)}</tbody>
    </table>
  </div>

  <div class="report-sec keep-together">
    <div class="sec-title">■ 3. 종합 구조검토 의견 및 시공 시 유의사항</div>
    <!-- [144칸 공통 수직 격자] 구분(24) | 내용(120) — 상단 문서정보·1번표·2번표의 24칸 세로선과 정확히 일치 -->
    <table class="opinion-box">
      <colgroup>
        <col style="width:calc(100% * 24 / 144);">
        <col style="width:calc(100% * 120 / 144);">
      </colgroup>
      <tr>
        <th class="g-end">종합 판정 요약</th>
        <td><b>총 {len(results)}건 검토 결과</b> — [운행가능 OK: {ok_cnt}건] &nbsp;/&nbsp; [조건부OK(J/S필수): {cond_cnt}건] &nbsp;/&nbsp; [NG(보강·제한 필요): {ng_cnt}건]{chk_badge}</td>
      </tr>
      <tr>
        <th class="g-end">기초(내수압포함)<br>검토 의견</th>
        <td>{mat_comment}</td>
      </tr>
      <tr>
        <th class="g-end">중간층·지붕층<br>검토 의견</th>
        <td>{slab_comment}</td>
      </tr>
    </table>
    {appx_ref_note}

    <div class="notes">
      <b>[시공 및 장비 운행 시 필수 유의사항]</b><br>
      {notes_body_html}
    </div>
  </div>
</div>
{''.join(appendix_sheets_html)}
</body>
</html>"""


def _ks_bar_area_excel_expr(dia_cell: str) -> str:
    """철근 직경 셀('D13' 또는 13)로부터 KS D 3504 공칭단면적(mm²)을 반환하는 엑셀 수식 조각."""
    d_num = f'VALUE(SUBSTITUTE(UPPER({dia_cell}),"D",""))'
    return (
        f"IF({d_num}=10,71.33,"
        f"IF({d_num}=13,126.7,"
        f"IF({d_num}=16,198.6,"
        f"IF({d_num}=19,286.5,"
        f"IF({d_num}=22,387.1,"
        f"IF({d_num}=25,506.7,PI()*({d_num}/2)^2))))))"
    )


def build_excel_workbook_bytes(
    project: Dict[str, Any],
    common: Dict[str, Any],
    zones_eval: List[Dict[str, Any]],
    results: List[Dict[str, Any]],
    mat_eval: Dict[str, Any],
) -> bytes:
    """전 셀 실시간 엑셀 수식('=')으로 작동하는 4시트 엔지니어링 구조계산서(.xlsx) 생성."""
    ordered_db, _ = load_equipment_db()
    wb = openpyxl.Workbook()

    # 공통 스타일 정의
    thin = Side(style="thin", color="CBD5E1")
    med_navy = Side(style="medium", color="14233C")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_top_navy = Border(left=thin, right=thin, top=med_navy, bottom=thin)

    f_title = Font(name="맑은 고딕", size=14, bold=True, color="FFFFFF")
    f_sub_banner = Font(name="맑은 고딕", size=9, bold=True, color="1E3A8A")
    f_sec = Font(name="맑은 고딕", size=10.5, bold=True, color="14233C")
    f_hdr = Font(name="맑은 고딕", size=9, bold=True, color="1E293B")
    f_hdr_in = Font(name="맑은 고딕", size=9, bold=True, color="78350F")
    f_val = Font(name="맑은 고딕", size=9, color="0F172A")
    f_in = Font(name="맑은 고딕", size=9, bold=True, color="0F172A")
    f_calc = Font(name="맑은 고딕", size=9, color="1E3A8A")
    f_bold = Font(name="맑은 고딕", size=9, bold=True, color="0F172A")
    f_formula_txt = Font(name="Consolas", size=8.5, color="334155")

    fill_navy = PatternFill("solid", fgColor="14233C")
    fill_banner = PatternFill("solid", fgColor="EFF6FF")
    fill_sec = PatternFill("solid", fgColor="E2E8F0")
    fill_hdr = PatternFill("solid", fgColor="F1F5F9")
    fill_hdr_in = PatternFill("solid", fgColor="FEF3C7")
    fill_input = PatternFill("solid", fgColor="FFFBEB")  # 노란색 입력 셀
    fill_calc = PatternFill("solid", fgColor="F8FAFC")   # 파란글씨 수식 셀
    fill_ok = PatternFill("solid", fgColor="DCFCE7")
    fill_warn = PatternFill("solid", fgColor="FEF3C7")
    fill_ng = PatternFill("solid", fgColor="FEE2E2")
    fill_muted = PatternFill("solid", fgColor="F1F5F9")

    font_ok = Font(name="맑은 고딕", size=9, bold=True, color="15803D")
    font_warn = Font(name="맑은 고딕", size=9, bold=True, color="B45309")
    font_ng = Font(name="맑은 고딕", size=9, bold=True, color="DC2626")

    al_c = Alignment(horizontal="center", vertical="center", wrap_text=True)
    al_l = Alignment(horizontal="left", vertical="center", wrap_text=True)
    al_r = Alignment(horizontal="right", vertical="center", wrap_text=True)

    # 시트 생성 순서: 1_갑지, 2_구조검토(메인엔진), 3_상세풀이, 4_장비제원_DB
    ws1 = wb.active
    ws1.title = "1_구조검토의견서(갑지)"
    ws2 = wb.create_sheet("2_장비하중_구조검토")
    ws3 = wb.create_sheet("3_케이스별_상세풀이")
    ws4 = wb.create_sheet("4_장비제원_DB")

    # =========================================================================
    # SHEET 4: 4_장비제원_DB (전체 1,422종 + 예비 20행 — INDEX/MATCH 원천)
    # =========================================================================
    ws4.views.sheetView[0].showGridLines = True
    ws4.merge_cells("A1:N1")
    ws4["A1"] = "건설장비 공식 제원 데이터베이스 (대표장비 상단 배치 · KCESI 2023~2025 공식 제원 + 현장 특장차)"
    ws4["A1"].font = f_title
    ws4["A1"].fill = fill_navy
    ws4["A1"].alignment = al_c
    ws4.row_dimensions[1].height = 28

    db_headers = [
        "장비형식명", "종류", "세부구분", "제작사", "규격", "단위",
        "자체중량(kg)", "총중량(kg)", "기계길이(mm)", "기계너비(mm)",
        "축간거리 Lw(mm)", "윤간너비 Bw(mm)", "출처", "대표지정",
    ]
    for ci, h in enumerate(db_headers, start=1):
        c = ws4.cell(3, ci, h)
        c.font = f_hdr
        c.fill = fill_hdr
        c.alignment = al_c
        c.border = border_all
    ws4.row_dimensions[3].height = 24

    db_start_row = 4
    r_db = db_start_row
    for item in ordered_db:
        ws4.append([
            _safe_excel_str(item.get("model", "")),
            _safe_excel_str(item.get("category", "")),
            _safe_excel_str(item.get("sub_category", "")),
            _safe_excel_str(item.get("maker", "")),
            float(item.get("spec", 0) or 0),
            _safe_excel_str(item.get("unit", "")),
            float(item.get("weight_kg", 0) or 0),
            float(item.get("gross_kg", 0) or 0),
            float(item.get("length_mm", 0) or 0),
            float(item.get("width_mm", 0) or 0),
            float(item.get("wheelbase_mm", 0) or 0),
            float(item.get("track_mm", 0) or 0),
            _safe_excel_str(item.get("source", "")),
            "O" if item.get("is_rep") else "",
        ])
        r_db += 1
    # 하단 사용자 추가용 예비 노란색 20행
    for _ in range(20):
        for ci in range(1, 15):
            cell = ws4.cell(r_db, ci, "")
            cell.fill = fill_input
            cell.border = border_all
        r_db += 1
    db_end_row = r_db - 1

    db_widths = [24, 15, 20, 16, 9, 8, 13, 13, 13, 13, 14, 14, 12, 10]
    for ci, w in enumerate(db_widths, start=1):
        ws4.column_dimensions[get_column_letter(ci)].width = w

    # =========================================================================
    # SHEET 2: 2_장비하중_구조검토 (100% 실시간 수식 계산 엔진)
    # =========================================================================
    ws2.views.sheetView[0].showGridLines = True
    # 총 31열 (A ~ AE): 중간 계산 과정 열을 숨기지 않고 모두 수식으로 투명하게 공개!
    ws2.merge_cells("A1:AA1")
    ws2["A1"] = "골조 건설장비 운행 구조검토 계산서 (전 단계 KDS 수식 연동 · 노란색 셀 수정 시 자동 재계산)"
    ws2["A1"].font = f_title
    ws2["A1"].fill = fill_navy
    ws2["A1"].alignment = al_c
    ws2.row_dimensions[1].height = 30

    ws2.merge_cells("A2:AA2")
    ws2["A2"] = "※ [연노란색 셀]은 입력값이며, [회백색/파란글씨 셀]은 모두 실시간 엑셀 수식(=)입니다. 셀을 클릭하면 적용된 구조역학 산정식과 참조 경로를 즉시 확인할 수 있습니다."
    ws2["A2"].font = f_sub_banner
    ws2["A2"].fill = fill_banner
    ws2["A2"].alignment = al_l
    ws2.row_dimensions[2].height = 20

    # -------------------------------------------------------------------------
    # [Section 1] 공통 구조검토 조건 (Row 4~5) — 먼저 상단에 배치해 수식 참조 직관성 확보
    # -------------------------------------------------------------------------
    ws2.merge_cells("A4:N4")
    ws2["A4"] = "■ 1. 공통 구조검토 조건 입력 (노란색 셀 변경 시 하단 모든 단면내력 · 모멘트 · 판정 자동 갱신)"
    ws2["A4"].font = f_sec
    ws2.row_dimensions[4].height = 20

    # Row 5 헤더 / Row 6 입력값:
    # A6: 충격계수 Im | B6: J/S 보강 방식 | C6: J/S 지지간격(m) | D6: 철근 fy(MPa)
    # E6: 최소강도 fck,min(MPa) | F6: 지압판 B(mm) | G6:N6 J/S 적용효과 자동설명 (마감·추가적재는 구역별 W열 D+로 일원화)
    cmn_headers = [
        ("A", "충격계수\nIm", True),
        ("B", "J/S 보강 방식\n(드롭다운)", True),
        ("C", "J/S 지지간격\nL_js (m)", True),
        ("D", "철근 항복강도\nfy (MPa)", True),
        ("E", "최소 양생강도\nfck,min (MPa)", True),
        ("F", "아웃리거 지압판\nB (mm)", True),
    ]
    for col_let, htxt, _ in cmn_headers:
        ci = openpyxl.utils.column_index_from_string(col_let)
        ch = ws2.cell(5, ci, htxt)
        ch.font = f_hdr_in
        ch.fill = fill_hdr_in
        ch.alignment = al_c
        ch.border = border_all
    ws2.merge_cells("G5:N5")
    ws2["G5"] = "선택된 J/S 보강 모드 구조역학 적용 효과 (수식 자동 안내)"
    ws2["G5"].font = f_hdr
    ws2["G5"].fill = fill_hdr
    ws2["G5"].alignment = al_c
    for ci in range(7, 15):
        ws2.cell(5, ci).border = border_all
    ws2.row_dimensions[5].height = 27

    cmn_vals = [
        ("A6", float(common.get("Im", 1.30)), "0.00"),
        ("B6", str(common.get("js_mode", "보 중앙 J/S")), "@"),
        ("C6", float(common.get("js_spacing", 2.0)), '0.0" m"'),
        ("D6", float(common.get("fy", 500.0)), '0" MPa"'),
        ("E6", float(common.get("fck_min", 21.0)), '0.0" MPa"'),
        ("F6", float(common.get("outrigger_plate_mm", 600.0)), '0" mm"'),
    ]
    for addr, val, num_fmt in cmn_vals:
        c = ws2[addr]
        c.value = val
        c.font = f_in
        c.fill = fill_input
        c.alignment = al_c
        c.border = border_all
        c.number_format = num_fmt

    ws2.merge_cells("G6:N6")
    ws2["G6"] = '=IF(B6="미보강","1차(보·기둥) 원스팬 검토 + 2차(슬래브) 원스팬 Ls 검토",IF(B6="보 중앙 J/S","1차(보·기둥) J/S 하부 직접전달(OK) + 2차(슬래브)는 원스팬 Ls 유지","1차 하부전달(OK) + 2차 유효스팬 Leff = MIN(Ls, "&TEXT(C6,"0.0")&"m) 축소"))'
    ws2["G6"].font = f_calc
    ws2["G6"].fill = fill_calc
    ws2["G6"].alignment = al_c
    for ci in range(7, 15):
        ws2.cell(6, ci).border = border_all
    ws2.row_dimensions[6].height = 23

    dv_js = DataValidation(type="list", formula1='"미보강,보 중앙 J/S,슬래브 직하부 J/S"', allow_blank=False)
    ws2.add_data_validation(dv_js)
    dv_js.add("B6")

    # -------------------------------------------------------------------------
    # [Section 2] 검토 구역별 슬래브 단면 · 상하부 철근량 · 단면내력 산정 (Row 8~)
    # -------------------------------------------------------------------------
    z_sec_row = 8
    ws2.merge_cells(f"A{z_sec_row}:V{z_sec_row}")
    ws2[f"A{z_sec_row}"] = "■ 2. 검토 구역별 슬래브 제원 입력 및 단면내력(As+, As-, φMn+, φMn-, φVc) 산정 수식"
    ws2[f"A{z_sec_row}"].font = f_sec
    ws2.row_dimensions[z_sec_row].height = 20

    z_hdr_row = 9
    # A~M (13개 입력열) + N~V (9개 중간계산·내력 수식열) = 22열
    zone_cols = [
        ("검토 구역명\n(입력)", True),
        ("검토\n(O/X)", True),
        ("구조형식\n(드롭다운)", True),
        ("두께 h\n(mm)", True),
        ("강도 fck\n(MPa)", True),
        ("하부직경\n(중앙+M)", True),
        ("하부간격\n(mm)", True),
        ("상부직경\n(단부-M)", True),
        ("상부간격\n(mm)", True),
        ("단변 Ls\n(m)", True),
        ("큰보 Lg\n(m)", True),
        ("활하중 L\n(kN/㎡)", True),
        ("잔여고정\nDrem", True),
        # 이하 실시간 엑셀 수식 산출 열
        ("유효춤 d\n=h-30(mm)", False),
        ("하부 As+\n(mm²/m)", False),
        ("상부 As-\n(mm²/m)", False),
        ("최소철근비\nρ_min", False),
        ("등가여유 Lavail\n=L+0.75Drem", False),
        ("하부 휨강도\nφMn+ (kN·m/m)", False),
        ("상부 휨강도\nφMn- (kN·m/m)", False),
        ("2방향 펀칭\nφVc (kN)", False),
        ("강도 · 최소배근\n판정 (ρ≥0.0018)", False),
        ("추가적재 D+\n(kN/㎡)", True),
    ]
    for ci, (htxt, is_in) in enumerate(zone_cols, start=1):
        c = ws2.cell(z_hdr_row, ci, htxt)
        c.font = f_hdr_in if is_in else f_hdr
        c.fill = fill_hdr_in if is_in else fill_hdr
        c.alignment = al_c
        c.border = border_all
    ws2.row_dimensions[z_hdr_row].height = 28

    # 최소 5개 구역 슬롯 보장 (여유 빈 슬롯 포함해 엑셀에서도 추가 구역 입력 가능)
    zones_padded = list(zones_eval)
    while len(zones_padded) < 5:
        zones_padded.append({
            "name": "", "active": "X", "struct_type": "RC라멘",
            "h_mm": 0, "fck": 0.0, "rebar_dia": "D13", "rebar_spacing": 200,
            "top_rebar_dia": "D13", "top_rebar_spacing": 150,
            "Ls_m": 0.0, "Lg_m": 0.0, "live_load": 0.0, "D_rem": 0.0, "D_add": 0.0,
        })

    z_start = 10
    z_end = z_start + len(zones_padded) - 1

    dv_ox = DataValidation(type="list", formula1='"O,X"', allow_blank=True)
    dv_st = DataValidation(type="list", formula1='"기초(내수압포함),RC라멘,무량판"', allow_blank=True)
    dv_rb = DataValidation(type="list", formula1='"D10,D13,D16,D19,D22,D25"', allow_blank=True)
    ws2.add_data_validation(dv_ox)
    ws2.add_data_validation(dv_st)
    ws2.add_data_validation(dv_rb)

    for idx, z in enumerate(zones_padded):
        r = z_start + idx
        has_name = bool(str(z.get("name", "")).strip())
        in_vals = [
            _safe_excel_str(z.get("name", "")) if has_name else "",
            _safe_excel_str(z.get("active", "X")) if has_name else "",
            _safe_excel_str(z.get("struct_type", "RC라멘")) if has_name else "",
            int(round(float(z.get("h_mm", 0) or 0))) if has_name else "",
            float(z.get("fck", 0) or 0) if has_name else "",
            _safe_excel_str(z.get("rebar_dia", "D13")) if has_name else "",
            int(round(float(z.get("rebar_spacing", 200) or 200))) if has_name else "",
            _safe_excel_str(z.get("top_rebar_dia", z.get("rebar_dia", "D13"))) if has_name else "",
            int(round(float(z.get("top_rebar_spacing", z.get("rebar_spacing", 200)) or 200))) if has_name else "",
            float(z.get("Ls_m", 0) or 0) if has_name else "",
            float(z.get("Lg_m", 0) or 0) if has_name else "",
            float(z.get("live_load", 0) or 0) if has_name else "",
            float(z.get("D_rem", 0) or 0) if has_name else "",
        ]
        for ci, v in enumerate(in_vals, start=1):
            c = ws2.cell(r, ci, v)
            c.font = f_in
            c.fill = fill_input
            c.alignment = al_l if ci == 1 else al_c
            c.border = border_all

        ws2.cell(r, 4).number_format = "#,##0"
        ws2.cell(r, 5).number_format = "0.0"
        ws2.cell(r, 7).number_format = "#,##0"
        ws2.cell(r, 9).number_format = "#,##0"
        for ci in (10, 11, 12, 13):
            ws2.cell(r, ci).number_format = "0.0"

        # 수식 조각: 비활성 조건
        inact = f'OR(A{r}="",B{r}="",B{r}="X")'
        ab_bot = _ks_bar_area_excel_expr(f"F{r}")
        ab_top = _ks_bar_area_excel_expr(f"H{r}")

        # N: 유효춤 d = IF(D<=30, 0, D-30)
        ws2.cell(r, 14, f"=IF(OR({inact},D{r}<=30),0,D{r}-30)").number_format = "0.0"
        # O: 하부 철근량 As+ (mm²/m) — 셀 O{r}를 φMn+ 수식이 직접 참조하므로 수식이 매우 짧고 명확해짐!
        ws2.cell(r, 15, f"=IF(OR({inact},G{r}<=0),0,ROUND(IFERROR(({ab_bot})*(1000/G{r}),0),1))").number_format = "#,##0.0"
        # P: 상부 철근량 As- (mm²/m) — 미입력 시 하부근 동일 자동 폴백
        ws2.cell(r, 16, f'=IF({inact},0,IF(OR(H{r}="",I{r}<=0),O{r},ROUND(IFERROR(({ab_top})*(1000/I{r}),O{r}),1)))').number_format = "#,##0.0"
        # Q: 최소철근비 ρ_min = MIN(As+, As-) / (1000 * h)
        ws2.cell(r, 17, f"=IF(OR({inact},D{r}<=0),0,MIN(O{r},P{r})/(1000*D{r}))").number_format = "0.000%"
        # R: 등가 여유하중 Lavail = L + 0.75 * Drem (내수압 기본 50)
        ws2.cell(r, 18, f'=IF({inact},0,IF(C{r}="기초(내수압포함)",IF(L{r}>0,L{r},50),MAX(0,L{r})+0.75*MAX(0,M{r})))').number_format = "0.0"
        # S: 중앙 하부 설계휨강도 φMn+ (KDS 14 20 10·20 변형률 적합 & c/d<=3/7 반영)
        ws2.cell(r, 19, _excel_phi_mn_expr(inact, f"O{r}", f"N{r}", f"E{r}")).number_format = "0.0"
        # T: 단부 상부 설계휨강도 φMn- (KDS 14 20 10·20 변형률 적합 & c/d<=3/7 반영)
        ws2.cell(r, 20, _excel_phi_mn_expr(inact, f"P{r}", f"N{r}", f"E{r}")).number_format = "0.0"
        # U: 2방향 펀칭전단강도 φVc = 0.75 * 0.33 * λs * MIN(SQRT(fck),8.4) * 4*(200+d) * d / 1000 (KDS 14 20 22:2022)
        dp_ex = f"MAX(D{r}-30,0)"
        lams_ex = f"MIN(1,SQRT(2/(1+0.004*{dp_ex})))"
        ws2.cell(
            r, 21,
            f"=IF(OR({inact},D{r}<=0),0,ROUND(0.75*0.33*{lams_ex}*MIN(SQRT(MAX(E{r},0)),8.4)*(4*(200+{dp_ex}))*{dp_ex}/1000,1))",
        ).number_format = "#,##0.0"
        # V: 강도 및 최소철근비(ρ>=0.0018) 판정
        ws2.cell(r, 22, f'=IF({inact},"검토제외",IF(E{r}<$E$6,"NG (강도미달)",IF(AND(C{r}<>"기초(내수압포함)",Q{r}<0.0018),"OK (⚠배근간격 확인)","OK (강도확보)")))')

        for ci in range(14, 23):
            c = ws2.cell(r, ci)
            c.font = f_bold if ci == 22 else f_calc
            c.fill = fill_calc
            c.alignment = al_c
            c.border = border_all
        # W(23): 구역별 추가적재하중 D+ (기시공 마감·추가적재, kN/㎡)
        c_dadd = ws2.cell(r, 23, float(z.get("D_add", 0.0) or 0.0) if has_name else "")
        c_dadd.font = f_in
        c_dadd.fill = fill_input
        c_dadd.alignment = al_c
        c_dadd.border = border_all
        c_dadd.number_format = "0.0"
        ws2.row_dimensions[r].height = 21

    dv_ox.add(f"B{z_start}:B{z_end}")
    dv_st.add(f"C{z_start}:C{z_end}")
    dv_rb.add(f"F{z_start}:F{z_end}")
    dv_rb.add(f"H{z_start}:H{z_end}")

    # -------------------------------------------------------------------------
    # [Section 3] 투입 장비별 3단계 상세 수식 검토표 (중간 계산 열 100% 공개!)
    # -------------------------------------------------------------------------
    e_sec_row = z_end + 2
    ws2.merge_cells(f"A{e_sec_row}:AA{e_sec_row}")
    ws2[f"A{e_sec_row}"] = "■ 3. 투입 장비별 3단계 구조검토 상세 계산표 [1차 보·기둥(Aeq, weq) | 2차 슬래브 중앙하부(+Mu) · 단부상부(-Mu) | 3차 바퀴 펀칭(Pw, Vu)]"
    ws2[f"A{e_sec_row}"].font = f_sec
    ws2.merge_cells(f"AB{e_sec_row}:AE{e_sec_row}")
    ws2[f"AB{e_sec_row}"] = "DB 자동조회 치수"
    ws2[f"AB{e_sec_row}"].font = f_hdr
    ws2[f"AB{e_sec_row}"].alignment = al_c
    ws2.row_dimensions[e_sec_row].height = 20

    e_hdr_row = e_sec_row + 1
    equip_cols = [
        ("No", False),
        ("장비형식명\n(드롭다운)", True),
        ("종류\n(DB)", False),
        ("규격\n(DB)", False),
        ("검토 구역\n(드롭다운)", True),
        ("자체중량\nW (kN)", False),
        ("적재조정\n(빈칸=DB)", True),
        ("운행총중량\nP (kN)", False),
        ("동적하중\nPd=Im·P", False),
        # 1차 보·기둥
        ("1차 분담면적\nAeq (㎡)", False),
        ("1차 등분포\nweq (kN/㎡)", False),
        ("1차 판정\n(보·지내력)", False),
        # 2차 슬래브 휨 (중앙 하부 +M / 단부 상부 -M 중간과정 전체 공개!)
        ("유효스팬\nLeff (m)", False),
        ("중앙 고정휨\nMD+", False),
        ("중앙 장비휨\nMeq+", False),
        ("중앙 계수휨\n+Mu", False),
        ("2차-① 중앙하부\n(+Mu / φMn+)", False),
        ("단부 고정휨\nMD-", False),
        ("단부 장비휨\nMeq-", False),
        ("단부 계수휨\n-Mu", False),
        ("2차-② 단부상부\n(-Mu / φMn-)", False),
        # 3차 바퀴 펀칭
        ("최대윤하중\nPw (kN)", False),
        ("계수전단\nVu=1.6Im·Pw", False),
        ("3차 바퀴펀칭\n(Vu / φVc)", False),
        # 아웃리거 & 최종판정
        ("아웃리거\n전개", True),
        ("아웃리거축력\nPout=0.7P", False),
        ("최종 종합 판정\n(지배원인 표시)", False),
        # DB 조회 보조열 (AB ~ AE)
        ("DB적재\n(kN)", False),
        ("축간거리\nLw (m)", False),
        ("윤간너비\nBw (m)", False),
        ("기계너비\nW (m)", False),
    ]
    for ci, (htxt, is_in) in enumerate(equip_cols, start=1):
        c = ws2.cell(e_hdr_row, ci, htxt)
        c.font = f_hdr_in if is_in else f_hdr
        c.fill = fill_hdr_in if is_in else fill_hdr
        c.alignment = al_c
        c.border = border_all
    ws2.row_dimensions[e_hdr_row].height = 29

    # 최소 10개 장비 슬롯 제공 (현재 투입 장비 + 추가 빈 슬롯)
    cases_padded: List[Dict[str, Any]] = []
    for res_item in results:
        ovr = None
        if abs(res_item["applied_payload_kN"] - res_item["db_payload_kN"]) > 0.05:
            ovr = res_item["applied_payload_kN"]
        cases_padded.append({
            "model": res_item["model"],
            "zone": res_item["zone"],
            "ovr": ovr,
            "outrigger": res_item["outrigger"],
        })
    n_active_cases = len(cases_padded)
    while len(cases_padded) < max(10, n_active_cases + 2):
        cases_padded.append({"model": "", "zone": "", "ovr": None, "outrigger": "미검토"})

    e_start = e_hdr_row + 1
    e_end = e_start + len(cases_padded) - 1

    dv_eq = DataValidation(type="list", formula1=f"='4_장비제원_DB'!$A${db_start_row}:$A${db_end_row}", allow_blank=True)
    dv_eq.showErrorMessage = False
    dv_zn = DataValidation(type="list", formula1=f"=$A${z_start}:$A${z_end}", allow_blank=True)
    dv_out = DataValidation(type="list", formula1='"미검토,검토"', allow_blank=True)
    ws2.add_data_validation(dv_eq)
    ws2.add_data_validation(dv_zn)
    ws2.add_data_validation(dv_out)

    db_rng_a = f"'4_장비제원_DB'!$A${db_start_row}:$A${db_end_row}"
    z_rng_a = f"$A${z_start}:$A${z_end}"

    def _z_idx(col_let: str, r_eq: int, fallback: str) -> str:
        return f"IFERROR(INDEX(${col_let}${z_start}:${col_let}${z_end},MATCH(E{r_eq},{z_rng_a},0)),{fallback})"

    for idx, c_in in enumerate(cases_padded):
        r = e_start + idx
        ws2.cell(r, 1, idx + 1)
        ws2.cell(r, 2, _safe_excel_str(c_in["model"]))
        ws2.cell(r, 5, _safe_excel_str(c_in["zone"]))
        ws2.cell(r, 7, c_in["ovr"] if c_in["ovr"] is not None else "")
        ws2.cell(r, 25, _safe_excel_str(c_in["outrigger"]))

        # DB 조회 수식 (C, D, F 및 AB~AE)
        m_db = f"MATCH(B{r},{db_rng_a},0)"
        ws2.cell(r, 3, f'=IF(B{r}="","",IFERROR(INDEX(\'4_장비제원_DB\'!$B${db_start_row}:$B${db_end_row},{m_db}),"미등록"))')
        ws2.cell(r, 4, f'=IF(OR(B{r}="",C{r}="미등록"),"-",IF(INDEX(\'4_장비제원_DB\'!$E${db_start_row}:$E${db_end_row},{m_db})>0,INDEX(\'4_장비제원_DB\'!$E${db_start_row}:$E${db_end_row},{m_db})&INDEX(\'4_장비제원_DB\'!$F${db_start_row}:$F${db_end_row},{m_db}),"-"))')
        ws2.cell(r, 6, f'=IF(OR(B{r}="",C{r}="미등록"),"",ROUND(INDEX(\'4_장비제원_DB\'!$G${db_start_row}:$G${db_end_row},{m_db})/100,2))')

        # AB(28): DB 적재중량 (지게차 GW=W 시 ton×10 자동 보완)
        gw_kn = f"(INDEX('4_장비제원_DB'!$H${db_start_row}:$H${db_end_row},{m_db})/100)"
        unit_db = f"LOWER(INDEX('4_장비제원_DB'!$F${db_start_row}:$F${db_end_row},{m_db}))"
        spec_db = f"INDEX('4_장비제원_DB'!$E${db_start_row}:$E${db_end_row},{m_db})"
        ws2.cell(r, 28, f'=IF(OR(B{r}="",C{r}="미등록"),"",IF({gw_kn}-F{r}>0,ROUND({gw_kn}-F{r},2),IF(AND(C{r}="지게차",{unit_db}="ton"),ROUND({spec_db}*10,2),0)))')
        # AC(29): 축간거리 Lw (m)
        wb_db = f"INDEX('4_장비제원_DB'!$K${db_start_row}:$K${db_end_row},{m_db})"
        len_db = f"INDEX('4_장비제원_DB'!$I${db_start_row}:$I${db_end_row},{m_db})"
        ws2.cell(r, 29, f'=IF(OR(B{r}="",C{r}="미등록"),"",ROUND(IF({wb_db}>0,{wb_db}/1000,{len_db}*0.7/1000),3))')
        # AD(30): 윤간너비 Bw (m)
        tr_db = f"INDEX('4_장비제원_DB'!$L${db_start_row}:$L${db_end_row},{m_db})"
        wid_db = f"INDEX('4_장비제원_DB'!$J${db_start_row}:$J${db_end_row},{m_db})"
        ws2.cell(r, 30, f'=IF(OR(B{r}="",C{r}="미등록"),"",ROUND(IF({tr_db}>0,{tr_db}/1000,{wid_db}*0.8/1000),3))')
        # AE(31): 기계너비 W (m)
        ws2.cell(r, 31, f'=IF(OR(B{r}="",C{r}="미등록"),"",ROUND({wid_db}/1000,3))')

        # H(8): 운행 총중량 P = F + IF(G="", AB, G)
        ws2.cell(r, 8, f'=IF(OR(B{r}="",C{r}="미등록"),"",ROUND(F{r}+IF(G{r}="",AB{r},G{r}),1))')
        # I(9): 동적 총하중 Pd = H * Im($A$6)
        ws2.cell(r, 9, f'=IF(H{r}="","",ROUND(H{r}*$A$6,1))')

        # 구역 참조 표현식 (비활성 구역 'X' 시 Python 엔진과 동일하게 중간값 0 및 '구역미검토' 처리)
        zact = _z_idx("B", r, '"X"')    # 검토 활성 여부 (O/X)
        zinact = f'({zact}<>"O")'
        zt = _z_idx("C", r, '""')       # 구조형식
        zh = _z_idx("D", r, "0")        # 두께 h
        zfck = _z_idx("E", r, "0")      # 강도 fck
        zls = _z_idx("J", r, "0")       # 단변 Ls
        zlg_raw = _z_idx("K", r, "8.4")
        zlg = f"IF({zlg_raw}>0,{zlg_raw},8.4)"
        zlav = _z_idx("R", r, "0")      # 여유 Lavail
        zpm_pos = _z_idx("S", r, "0")   # φMn+
        zpm_neg = _z_idx("T", r, "0")   # φMn-
        zpvc = _z_idx("U", r, "0")      # φVc

        empty_guard = f'OR(B{r}="",E{r}="")'

        # J(10): 1차 유효분담면적 Aeq (㎡) — 무량판은 직사각형 주열대 분담폭 Ls 반영
        a_girder = f"(({zlg}^3)/(2*({zlg}-MIN(AC{r},{zlg})/2)))"
        a_fp_girder = f"((IF({zls}>0,{zls},{zlg})*({zlg}^2))/(2*({zlg}-MIN(AC{r},{zlg})/2)))"
        a_sub = f"IF({zls}>0,MIN({a_girder},({zls}/0.75)*{zlg}/2),{a_girder})"
        a_mat = f"MAX((AC{r}+2*{zh}/1000)*(AD{r}+2*{zh}/1000),0.1)"
        ws2.cell(
            r, 10,
            f'=IF({empty_guard},"",IF(OR(C{r}="미등록",{zinact}),"-",IF(AND({zt}<>"기초(내수압포함)",OR($B$6="보 중앙 J/S",$B$6="슬래브 직하부 J/S")),"-",ROUND(IF({zt}="기초(내수압포함)",{a_mat},IF({zt}="RC라멘",{a_sub},{a_fp_girder})),2))))',
        )
        # K(11): 1차 등분포하중 weq = ROUND(I / J, 1)
        ws2.cell(r, 11, f'=IF({empty_guard},"",IF(OR(C{r}="미등록",{zinact},J{r}="-"),"-",ROUND(I{r}/MAX(J{r},0.1),1)))')
        # L(12): 1차 판정 (보·기둥 — 무활하중 지붕 Lavail=0 에서도 Python 엔진과 100% 동일하게 J/S 또는 NG 판정)
        ws2.cell(
            r, 12,
            f'=IF({empty_guard},"",IF(C{r}="미등록","-",IF({zinact},"구역미검토",IF(AND({zt}<>"기초(내수압포함)",OR($B$6="보 중앙 J/S",$B$6="슬래브 직하부 J/S")),"OK (J/S 하부전달)",IF(K{r}<={zlav},"OK ("&TEXT({zlav},"0.0")&")","NG ("&TEXT({zlav},"0.0")&")")))))',
        )

        # M(13): 2차 유효스팬 Leff (m) — 슬래브 직하부 J/S 시에만 MIN(Ls, $C$6)
        ws2.cell(
            r, 13,
            f'=IF(OR({empty_guard},C{r}="미등록"),"",IF(OR({zinact},{zt}="기초(내수압포함)",{zls}<=0),0,IF($B$6="슬래브 직하부 J/S",MIN({zls},MAX($C$6,0.5)),{zls})))',
        )
        # N(14): 중앙 고정하중 정모멘트 MD+
        zd_add = _z_idx("W", r, "0")
        wd_expr = f"(24*{zh}/1000+MAX(0,{zd_add}))"
        ws2.cell(
            r, 14,
            f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(IF({zt}="무량판",0.041*{wd_expr}*(M{r}^2),{wd_expr}*(M{r}^2)/14),2)))',
        )
        # O(15): 중앙 장비 이동하중 정모멘트 Meq+
        fax = f'IF(C{r}="지게차",0.9,0.5)'
        beff_rc = f"MAX(AD{r}+0.85*M{r}+0.4,0.5)"
        m_unit_rc = f"((({fax}*I{r}*M{r}/4)+((1-{fax})*I{r}*MAX(0,M{r}-AC{r})/4))/{beff_rc})"
        fp_jf = f'IF(C{r}="지게차",1,0.9)'
        m_fp_pos = f"(0.72*(I{r}/MAX((AC{r}+0.28*M{r})*(AD{r}+0.28*M{r}),0.1))*0.0442*(M{r}^2)*{fp_jf})"
        ws2.cell(
            r, 15,
            f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(IF({zt}="무량판",{m_fp_pos},0.72*{m_unit_rc}),2)))',
        )
        # P(16): 중앙 계수 정모멘트 +Mu = ROUND(1.2*N + 1.6*O, 1)
        ws2.cell(r, 16, f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(1.2*N{r}+1.6*O{r},1)))')
        # Q(17): 2차-① 중앙 하부근 판정 (+Mu <= φMn+)
        ws2.cell(
            r, 17,
            f'=IF({empty_guard},"",IF(C{r}="미등록","-",IF({zinact},"구역미검토",IF({zt}="기초(내수압포함)","지압검토(하단)",IF(OR({zls}<=0,{zpm_pos}<=0),"구역미검토",IF(P{r}<={zpm_pos},"OK ("&TEXT(P{r}/{zpm_pos},"0%")&")","NG ("&TEXT(P{r}/{zpm_pos},"0%")&")"))))))',
        )

        # R(18): 단부 고정하중 부모멘트 MD-
        ws2.cell(
            r, 18,
            f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(IF({zt}="무량판",0.085*{wd_expr}*(M{r}^2),{wd_expr}*(M{r}^2)/10),2)))',
        )
        # S(19): 단부 장비 이동하중 부모멘트 Meq-
        xs_rc = f"MAX(0,M{r}-AC{r}/2)"
        m_strad_rc = f"IF(M{r}>0,(I{r}*{xs_rc}*(M{r}^2-({xs_rc}^2))/(4*(M{r}^2)))/{beff_rc},0)"
        ws2.cell(
            r, 19,
            f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(IF({zt}="무량판",1.35*{m_fp_pos},MAX(0.385*{m_unit_rc},{m_strad_rc})),2)))',
        )
        # T(20): 단부 계수 부모멘트 -Mu = ROUND(1.2*R + 1.6*S, 1)
        ws2.cell(r, 20, f'=IF(M{r}="","",IF(OR({zinact},{zt}="기초(내수압포함)",M{r}<=0),0,ROUND(1.2*R{r}+1.6*S{r},1)))')
        # U(21): 2차-② 단부 상부근 판정 (-Mu <= φMn-)
        ws2.cell(
            r, 21,
            f'=IF({empty_guard},"",IF(C{r}="미등록","-",IF({zinact},"구역미검토",IF({zt}="기초(내수압포함)","지압검토(하단)",IF(OR({zls}<=0,{zpm_neg}<=0),"구역미검토",IF(T{r}<={zpm_neg},"OK ("&TEXT(T{r}/{zpm_neg},"0%")&")","NG ("&TEXT(T{r}/{zpm_neg},"0%")&")"))))))',
        )

        # V(22): 최대 윤하중 Pw
        sub_db = f"INDEX('4_장비제원_DB'!$C${db_start_row}:$C${db_end_row},{m_db})"
        crw_cats = (
            f'OR(C{r}="굴삭기",C{r}="굴착기",C{r}="불도저",C{r}="천공기",'
            f'C{r}="항타 및 항발기",C{r}="항타항발기",C{r}="아스팔트 피니셔",'
            f'C{r}="아.피니셔",C{r}="콘크리트 피니셔",C{r}="노면파쇄기",C{r}="쇄석기")'
        )
        is_crw_ex = f'OR(ISNUMBER(SEARCH("크로울러",{sub_db})),ISNUMBER(SEARCH("크롤러",{sub_db})),AND({tr_db}<=0,{crw_cats}))'
        wf_ex = f'IF(C{r}="지게차",0.45,IF(C{r}="고소작업대",0.40,IF({is_crw_ex},0.20,IF(H{r}>300,0.20,IF(H{r}>180,0.25,0.35)))))'
        ws2.cell(r, 22, f'=IF(H{r}="","",IF({zinact},0,ROUND(H{r}*{wf_ex},1)))')
        # W(23): 계수 펀칭전단력 Vu = ROUND(1.6 * $A$6 * V, 1)
        ws2.cell(r, 23, f'=IF(V{r}="","",IF({zinact},0,ROUND(1.6*$A$6*V{r},1)))')
        # X(24): 3차 바퀴 펀칭/지압 판정
        b_coeff_ex = "(0.65*0.85*$F$6*$F$6/1000)"
        fck_req_ex = f"ROUND(ROUND(Z{r}*1.6,1)/{b_coeff_ex},2)"
        wb_cap_ex = f"ROUND(0.65*0.85*MAX({zfck},0)*200*200/1000,1)"
        mw_cap_ex = f"IF({zpvc}>0,MIN({wb_cap_ex},{zpvc}),{wb_cap_ex})"
        mw_gov_ex = f'IF(OR({zpvc}<=0,{wb_cap_ex}<={zpvc}),"바퀴지압","펀칭")'
        mat_wheel_ex = (
            f'IF({mw_cap_ex}<=0,"구역미검토",'
            f'IF({zfck}<$E$6,"NG(강도미달)",'
            f'IF(W{r}<={mw_cap_ex},"OK ("&{mw_gov_ex}&" "&TEXT(W{r}/{mw_cap_ex},"0%")&")",'
            f'"NG ("&{mw_gov_ex}&" "&TEXT(W{r}/{mw_cap_ex},"0%")&")")))'
        )
        mat_s3_ex = (
            f'IF(AND(Y{r}="검토",Z{r}>0),'
            f'IF(AND({zfck}>={fck_req_ex},{zfck}>=$E$6),'
            f'"OK (지압 "&TEXT({fck_req_ex}/MAX({zfck},0.1),"0%")&")",'
            f'"NG (지압 "&TEXT({fck_req_ex}/MAX({zfck},0.1),"0%")&")"),'
            f'{mat_wheel_ex})'
        )
        ws2.cell(
            r, 24,
            f'=IF({empty_guard},"",IF(C{r}="미등록","-",IF({zinact},"구역미검토",IF({zt}="기초(내수압포함)",{mat_s3_ex},IF({zpvc}<=0,"구역미검토",IF({zfck}<$E$6,"NG(강도미달)",IF(W{r}<={zpvc},"OK ("&TEXT(W{r}/{zpvc},"0%")&")","NG ("&TEXT(W{r}/{zpvc},"0%")&")")))))))',
        )

        # Z(26): 아웃리거 축하중 Pout = IF(Y="검토", ROUND(H*0.7, 1), 0)
        ws2.cell(r, 26, f'=IF(B{r}="","",IF(C{r}="미등록",0,IF(Y{r}="검토",ROUND(H{r}*0.7,1),0)))')

        # AA(27): 최종 종합 판정 (기초 지압초과 · 펀칭 · 상하부휨 · 보기둥 지배 원인 정확 표시)
        ws2.cell(
            r, 27,
            f'=IF({empty_guard},"",IF(C{r}="미등록","확인필요 (DB미등록)",IF(L{r}="구역미검토","구역 미검토",IF({zfck}<$E$6,"NG (강도미달)",'
            f'IF(AND({zt}="기초(내수압포함)",Y{r}="검토",Z{r}>0,LEFT(X{r},2)="NG"),"NG (기초 지압초과)",'
            f'IF(AND({zt}="기초(내수압포함)",LEFT(X{r},2)="NG"),IF(ISNUMBER(SEARCH("바퀴지압",X{r})),"NG (기초 바퀴지압 초과)","NG (기초 펀칭전단 초과)"),'
            f'IF(LEFT(X{r},2)="NG","NG (펀칭전단 초과)",'
            f'IF(AND(LEFT(Q{r},2)="NG",LEFT(U{r},2)="NG"),"NG (슬래브 상·하부휨 초과)",'
            f'IF(LEFT(Q{r},2)="NG","NG (슬래브 하부휨 초과)",'
            f'IF(LEFT(U{r},2)="NG","NG (슬래브 상부휨 초과)",'
            f'IF(LEFT(L{r},2)="NG",IF({zt}="기초(내수압포함)","NG (지내력 초과)","NG (보·기둥 초과)"),'
            f'IF(AND(Y{r}="검토",{zt}<>"기초(내수압포함)"),"조건부OK (J/S필수)","OK (운행가능)"))))))))))))',
        )

        # AF(32, 숨김 보조열): 다중 기초구역 아웃리거 지압 지배 케이스 선별 점수 (NG 우선 > fck_req/fck 비율 > Pout)
        ws2.cell(
            r, 32,
            f'=IFERROR(IF(AND(B{r}<>"",E{r}<>"",{zt}="기초(내수압포함)",Y{r}="검토",N(Z{r})>0),'
            f'IF(LEFT(X{r},2)="NG",10000,0)+({fck_req_ex}/MAX({zfck},0.01))+Z{r}/1000000,0),0)',
        )

        # 셀 서식 및 숫자 포맷 적용
        in_col_set = {2, 5, 7, 25}
        for ci in range(1, 32):
            cell = ws2.cell(r, ci)
            cell.border = border_all
            if ci in in_col_set:
                cell.font = f_in
                cell.fill = fill_input
            elif ci == 27:
                cell.font = f_bold
                cell.fill = fill_calc
            else:
                cell.font = f_calc
                cell.fill = fill_calc
            cell.alignment = al_l if ci in (2, 5) else al_c

        for ci in (6, 7, 8, 9, 11, 16, 20, 22, 23, 26, 28):
            ws2.cell(r, ci).number_format = "0.0"
        for ci in (10, 13, 14, 15, 18, 19, 29, 30, 31):
            ws2.cell(r, ci).number_format = "0.00"
        ws2.row_dimensions[r].height = 21

    dv_eq.add(f"B{e_start}:B{e_end}")
    dv_zn.add(f"E{e_start}:E{e_end}")
    dv_out.add(f"Y{e_start}:Y{e_end}")

    # -------------------------------------------------------------------------
    # [Section 4] 내수압 슬래브 아웃리거 지압강도 수식 검토
    # -------------------------------------------------------------------------
    m_sec_row = e_end + 2
    ws2.merge_cells(f"A{m_sec_row}:N{m_sec_row}")
    ws2[f"A{m_sec_row}"] = "■ 4. 내수압 슬래브(기초판) 아웃리거 지압강도 수식 검토 (KDS 14 20 20: φPn = 0.65 × 0.85 × fck × B²)"
    ws2[f"A{m_sec_row}"].font = f_sec
    ws2.row_dimensions[m_sec_row].height = 20

    m_hdr_row = m_sec_row + 1
    m_val_row = m_sec_row + 2
    mat_cols = [
        (1, 2, "최대 아웃리거 축력\nPmax (kN)"),
        (3, 4, "계수 집중하중\nPu = 1.6·Pmax (kN)"),
        (5, 6, "지압판 면적\nB × B (mm)"),
        (7, 8, "요구 최소강도\nfck,req (MPa)"),
        (9, 10, "내수압 적용강도\nfck (MPa)"),
        (11, 14, "내수압 지압강도 최종 판정"),
    ]
    for c1, c2, htxt in mat_cols:
        ws2.merge_cells(start_row=m_hdr_row, start_column=c1, end_row=m_hdr_row, end_column=c2)
        ws2.merge_cells(start_row=m_val_row, start_column=c1, end_row=m_val_row, end_column=c2)
        ch = ws2.cell(m_hdr_row, c1, htxt)
        ch.font = f_hdr; ch.fill = fill_hdr; ch.alignment = al_c
        for rr in (m_hdr_row, m_val_row):
            for cc in range(c1, c2 + 1):
                ws2.cell(rr, cc).border = border_all
                ws2.cell(m_val_row, cc).fill = fill_calc

    # 다중 기초구역 지배 케이스 자동 매칭 (AF 숨김 보조열 기준: NG 우선 → fck_req/fck 최대 → Pout 최대)
    af_rng = f"$AF${e_start}:$AF${e_end}"
    max_af = f"MAX({af_rng})"
    gov_idx_ex = f"MATCH({max_af},{af_rng},0)"
    gov_zone_ex = f"INDEX($E${e_start}:$E${e_end},{gov_idx_ex})"
    min_mat_terms = [
        f'IF(AND(B{zr}="O",C{zr}="기초(내수압포함)",E{zr}>0),E{zr},9999)'
        for zr in range(z_start, z_end + 1)
    ]
    min_mat_ex = f"MIN({','.join(min_mat_terms)})"
    default_fck_ex = f"IF({min_mat_ex}<9999,{min_mat_ex},24)"

    ws2.cell(m_val_row, 1, f"=IF({max_af}<=0,0,INDEX($Z${e_start}:$Z${e_end},{gov_idx_ex}))").number_format = '0.0" kN"'
    ws2.cell(m_val_row, 3, f"=ROUND(A{m_val_row}*1.6,1)").number_format = '0.0" kN"'
    ws2.cell(m_val_row, 5, '=F6&" × "&F6&" mm"')
    ws2.cell(m_val_row, 7, f"=IF(C{m_val_row}=0,0,ROUND(C{m_val_row}/(0.65*0.85*F6*F6/1000),2))").number_format = '0.00" MPa"'
    ws2.cell(
        m_val_row, 9,
        f"=IF({max_af}<=0,{default_fck_ex},IFERROR(INDEX($E${z_start}:$E${z_end},MATCH({gov_zone_ex},$A${z_start}:$A${z_end},0)),{default_fck_ex}))",
    ).number_format = '0.0" MPa"'
    ws2.cell(
        m_val_row, 11,
        f'=IF(A{m_val_row}=0,"해당 없음 (아웃리거 미전개)",IF(AND(I{m_val_row}>=G{m_val_row},I{m_val_row}>=$E$6),"OK (지압·양생강도 충족)","NG (강도 부족 / 지압판 확대)"))',
    )
    for c1, _, _ in mat_cols:
        ws2.cell(m_val_row, c1).font = f_bold
        ws2.cell(m_val_row, c1).alignment = al_c
    ws2.row_dimensions[m_hdr_row].height = 26
    ws2.row_dimensions[m_val_row].height = 23

    # 조건부 서식 (OK=녹색, 조건부/⚠/확인필요=주황, NG=빨강)
    for rng_str, first_cell in [
        (f"V{z_start}:V{z_end}", f"V{z_start}"),
        (f"L{e_start}:L{e_end}", f"L{e_start}"),
        (f"Q{e_start}:Q{e_end}", f"Q{e_start}"),
        (f"U{e_start}:U{e_end}", f"U{e_start}"),
        (f"X{e_start}:X{e_end}", f"X{e_start}"),
        (f"AA{e_start}:AA{e_end}", f"AA{e_start}"),
        (f"K{m_val_row}:N{m_val_row}", f"K{m_val_row}"),
    ]:
        ws2.conditional_formatting.add(rng_str, FormulaRule(formula=[f'OR(ISNUMBER(SEARCH("⚠",{first_cell})),LEFT({first_cell},3)="조건부",LEFT({first_cell},4)="확인필요")'], fill=fill_warn, font=font_warn, stopIfTrue=True))
        ws2.conditional_formatting.add(rng_str, FormulaRule(formula=[f'LEFT({first_cell},2)="OK"'], fill=fill_ok, font=font_ok, stopIfTrue=True))
        ws2.conditional_formatting.add(rng_str, FormulaRule(formula=[f'LEFT({first_cell},2)="NG"'], fill=fill_ng, font=font_ng, stopIfTrue=True))

    s2_widths = [
        6, 22, 13, 10, 20, 10, 10, 11, 11,
        11, 11, 16, 10, 10, 10, 10, 14, 10, 10, 10, 14,
        10, 11, 14, 10, 11, 21, 9, 9, 9, 9,
    ]
    for ci, w in enumerate(s2_widths, start=1):
        ws2.column_dimensions[get_column_letter(ci)].width = w
    ws2.cell(e_hdr_row, 32, "지압지배점수(보조)")
    ws2.column_dimensions["AF"].hidden = True

    ws2.page_setup.orientation = ws2.ORIENTATION_LANDSCAPE
    ws2.page_setup.paperSize = ws2.PAPERSIZE_A3
    ws2.sheet_properties.pageSetUpPr.fitToPage = True
    ws2.page_setup.fitToWidth = 1
    ws2.page_setup.fitToHeight = 0

    # =========================================================================
    # SHEET 1: 1_구조검토의견서(갑지) — Sheet 2와 100% 수식 연동!
    # =========================================================================
    ws1.views.sheetView[0].showGridLines = True
    ws1.merge_cells("A1:K1")
    ws1["A1"] = "구  조  검  토  의  견  서"
    ws1["A1"].font = f_title
    ws1["A1"].fill = fill_navy
    ws1["A1"].alignment = al_c
    ws1.row_dimensions[1].height = 32

    meta1 = [
        ("사 업 명", _safe_excel_str(project.get("site_name", "(현장명 입력)")), "검 토 일", _safe_excel_str(project.get("review_date", datetime.now().strftime("%Y-%m-%d")))),
        ("작 성 자", _safe_excel_str(project.get("author", "㈜대우건설 건축기술팀")), "연 락 처", _safe_excel_str(project.get("contact", "T : 02-2288-2788"))),
        ("검 토 자", _safe_excel_str(project.get("reviewer", "㈜대우건설 건축기술팀")), "제    목", _safe_excel_str(project.get("doc_title", "지하주차장 골조 건설장비 운행 구조안전성 검토"))),
    ]
    for idx, (k1, v1, k2, v2) in enumerate(meta1, start=3):
        ws1.merge_cells(start_row=idx, start_column=1, end_row=idx, end_column=2)
        ws1.merge_cells(start_row=idx, start_column=3, end_row=idx, end_column=6)
        ws1.merge_cells(start_row=idx, start_column=7, end_row=idx, end_column=8)
        ws1.merge_cells(start_row=idx, start_column=9, end_row=idx, end_column=11)
        ws1.cell(idx, 1, k1).font = f_hdr; ws1.cell(idx, 1).fill = fill_hdr; ws1.cell(idx, 1).alignment = al_c
        ws1.cell(idx, 3, v1).font = f_in; ws1.cell(idx, 3).fill = fill_input; ws1.cell(idx, 3).alignment = al_l
        ws1.cell(idx, 7, k2).font = f_hdr; ws1.cell(idx, 7).fill = fill_hdr; ws1.cell(idx, 7).alignment = al_c
        ws1.cell(idx, 9, v2).font = f_in; ws1.cell(idx, 9).fill = fill_input; ws1.cell(idx, 9).alignment = al_l
        for cc in range(1, 12):
            ws1.cell(idx, cc).border = border_all
        ws1.row_dimensions[idx].height = 21

    ws1.merge_cells("A7:K7")
    ws1["A7"] = "■ 1. 검토 구역별 슬래브 단면 · 배근 · 여유하중 조건 (Tab 2 실시간 수식 연동)"
    ws1["A7"].font = f_sec
    ws1.merge_cells("A8:K8")
    ws1["A8"] = (
        '="• 공통 적용 조건: 충격계수 Im = "&TEXT(\'2_장비하중_구조검토\'!A6,"0.00")'
        '&"  |  J/S 보강 = "&\'2_장비하중_구조검토\'!B6'
        '&IF(\'2_장비하중_구조검토\'!B6="슬래브 직하부 J/S"," (간격 "&TEXT(\'2_장비하중_구조검토\'!C6,"0.0")&"m)","")'
        '&"  |  철근 fy = "&TEXT(\'2_장비하중_구조검토\'!D6,"0")&" MPa"'
        '&"  |  최소강도 ≥ "&TEXT(\'2_장비하중_구조검토\'!E6,"0")&" MPa"'
    )
    ws1["A8"].font = f_sub_banner; ws1["A8"].fill = fill_banner; ws1["A8"].alignment = al_l
    ws1.row_dimensions[8].height = 20

    s1_z_hdrs = [
        "검토 구역명", "구조형식", "두께 h\n(mm)", "강도 fck\n(MPa)", "중앙 하부근",
        "단부 상부근", "스팬\nLs/Lg(m)", "여유하중\nLavail", "휨강도 φMn\n하(+) / 상(-)",
        "펀칭 φVc\n(kN)", "강도·배근 판정",
    ]
    for ci, htxt in enumerate(s1_z_hdrs, start=1):
        c = ws1.cell(9, ci, htxt)
        c.font = f_hdr; c.fill = fill_hdr; c.alignment = al_c; c.border = border_all
    ws1.row_dimensions[9].height = 27

    r1 = 10
    for idx in range(len(zones_padded)):
        rz = z_start + idx
        s2 = "'2_장비하중_구조검토'"
        inact1 = f'OR({s2}!A{rz}="",{s2}!B{rz}="",{s2}!B{rz}="X")'
        ws1.cell(r1, 1, f'=IF({s2}!A{rz}="","-",{s2}!A{rz})')
        ws1.cell(r1, 2, f'=IF({inact1},"-",{s2}!C{rz})')
        ws1.cell(r1, 3, f'=IF({inact1},"-",{s2}!D{rz})')
        ws1.cell(r1, 4, f'=IF({inact1},"-",{s2}!E{rz})')
        ws1.cell(r1, 5, f'=IF(OR({inact1},{s2}!G{rz}<=0),"-",{s2}!F{rz}&"@"&{s2}!G{rz})')
        ws1.cell(r1, 6, f'=IF(OR({inact1},{s2}!I{rz}<=0),"-",{s2}!H{rz}&"@"&{s2}!I{rz})')
        ws1.cell(r1, 7, f'=IF(OR({inact1},{s2}!J{rz}<=0),"-",TEXT({s2}!J{rz},"0.0")&" / "&TEXT({s2}!K{rz},"0.0"))')
        ws1.cell(r1, 8, f'=IF({inact1},"-",{s2}!R{rz})').number_format = "0.0"
        ws1.cell(r1, 9, f'=IF({inact1},"-",TEXT({s2}!S{rz},"0.0")&" / "&TEXT({s2}!T{rz},"0.0"))')
        ws1.cell(r1, 10, f'=IF({inact1},"-",{s2}!U{rz})').number_format = "#,##0.0"
        ws1.cell(r1, 11, f"={s2}!V{rz}")
        for ci in range(1, 12):
            c = ws1.cell(r1, ci)
            c.font = f_bold if ci == 11 else f_val
            c.alignment = al_l if ci == 1 else al_c
            c.border = border_all
        ws1.row_dimensions[r1].height = 20
        r1 += 1
    s1_z_end = r1 - 1

    r1 += 1
    ws1.merge_cells(f"A{r1}:K{r1}")
    ws1[f"A{r1}"] = "■ 2. 투입 장비별 3단계 구조검토 결과 (Tab 2 실시간 수식 연동)"
    ws1[f"A{r1}"].font = f_sec
    r1 += 1

    s1_e_hdrs = [
        "장비형식명", "종류", "규격", "검토 구역", "총중량 P\n(kN)", "1차 weq\n(kN/㎡)",
        "1차 판정\n(보·지내력)", "2차-① 중앙하부\n(+Mu/φMn+)", "2차-② 단부상부\n(-Mu/φMn-)",
        "3차 바퀴펀칭\n(Vu/φVc)", "최종 종합 판정",
    ]
    for ci, htxt in enumerate(s1_e_hdrs, start=1):
        c = ws1.cell(r1, ci, htxt)
        c.font = f_hdr; c.fill = fill_hdr; c.alignment = al_c; c.border = border_all
    ws1.row_dimensions[r1].height = 27
    r1 += 1
    s1_e_start = r1

    for idx in range(len(cases_padded)):
        re_row = e_start + idx
        s2 = "'2_장비하중_구조검토'"
        eg = f'{s2}!B{re_row}=""'
        ws1.cell(r1, 1, f'=IF({eg},"-",{s2}!B{re_row})')
        ws1.cell(r1, 2, f'=IF({eg},"-",{s2}!C{re_row})')
        ws1.cell(r1, 3, f'=IF({eg},"-",{s2}!D{re_row})')
        ws1.cell(r1, 4, f'=IF({eg},"-",{s2}!E{re_row})')
        ws1.cell(r1, 5, f'=IF({eg},"-",{s2}!H{re_row})').number_format = "0.0"
        ws1.cell(r1, 6, f'=IF({eg},"-",{s2}!K{re_row})').number_format = "0.0"
        ws1.cell(r1, 7, f'=IF({eg},"-",{s2}!L{re_row})')
        ws1.cell(r1, 8, f'=IF({eg},"-",{s2}!Q{re_row})')
        ws1.cell(r1, 9, f'=IF({eg},"-",{s2}!U{re_row})')
        ws1.cell(r1, 10, f'=IF({eg},"-",{s2}!X{re_row})')
        ws1.cell(r1, 11, f'=IF({eg},"-",{s2}!AA{re_row})')
        for ci in range(1, 12):
            c = ws1.cell(r1, ci)
            c.font = f_bold if ci == 11 else f_val
            c.alignment = al_l if ci in (1, 4) else al_c
            c.border = border_all
        ws1.row_dimensions[r1].height = 20
        r1 += 1
    s1_e_end = r1 - 1

    r1 += 1
    ws1.merge_cells(f"A{r1}:K{r1}")
    ws1[f"A{r1}"] = "■ 3. 종합 구조검토 의견 (수식 자동 집계)"
    ws1[f"A{r1}"].font = f_sec
    r1 += 1

    s2 = "'2_장비하중_구조검토'"
    ws1.merge_cells(f"A{r1}:B{r1}"); ws1.merge_cells(f"C{r1}:K{r1}")
    ws1.cell(r1, 1, "종합 판정 요약").font = f_hdr; ws1.cell(r1, 1).fill = fill_hdr; ws1.cell(r1, 1).alignment = al_c
    ws1.cell(
        r1, 3,
        f'="총 "&COUNTIF({s2}!B{e_start}:B{e_end},"<>")&"건 검토 결과 — '
        f'[운행가능 OK: "&COUNTIF({s2}!AA{e_start}:AA{e_end},"OK*")&"건]  /  '
        f'[조건부OK(J/S필수): "&COUNTIF({s2}!AA{e_start}:AA{e_end},"조건부*")&"건]  /  '
        f'[NG(보강·제한 필요): "&COUNTIF({s2}!AA{e_start}:AA{e_end},"NG*")&"건]"',
    ).font = f_bold
    ws1.cell(r1, 3).alignment = al_l
    for cc in range(1, 12): ws1.cell(r1, cc).border = border_all
    ws1.row_dimensions[r1].height = 22
    r1 += 1

    ws1.merge_cells(f"A{r1}:B{r1}"); ws1.merge_cells(f"C{r1}:K{r1}")
    ws1.cell(r1, 1, "내수압 슬래브\n지압검토 의견").font = f_hdr; ws1.cell(r1, 1).fill = fill_hdr; ws1.cell(r1, 1).alignment = al_c
    min_qa_terms = [
        f'IF(AND({s2}!B{zr}="O",{s2}!C{zr}="기초(내수압포함)",{s2}!R{zr}>0),{s2}!R{zr},99999)'
        for zr in range(z_start, z_end + 1)
    ]
    min_qa_ex = f"MIN({','.join(min_qa_terms)})"
    qa_disp_ex = f'TEXT(IF({min_qa_ex}<99999,{min_qa_ex},50),"0.#")'
    ws1.cell(
        r1, 3,
        f'=IF(COUNTIFS({s2}!$C${z_start}:$C${z_end},"기초(내수압포함)",{s2}!$B${z_start}:$B${z_end},"O")=0,"• 내수압 슬래브 검토 제외",'
        f'"• 지반 상부 밀착 부재(허용지내력 "&{qa_disp_ex}&" kN/㎡ 이상 확보 조건). "&IF({s2}!A{m_val_row}>0,'
        f'"최대 아웃리거 계수하중 Pu="&TEXT({s2}!C{m_val_row},"#,##0.0")&" kN → 요구 지압강도 fck ≥ "&TEXT({s2}!G{m_val_row},"0.00")&" MPa → "&{s2}!K{m_val_row},'
        f'"아웃리거 전개 없음 (양생강도 "&TEXT({s2}!E6,"0")&" MPa 이상 확보 조건)"))',
    ).font = f_val
    ws1.cell(r1, 3).alignment = al_l
    for cc in range(1, 12): ws1.cell(r1, cc).border = border_all
    ws1.row_dimensions[r1].height = 28

    for rng_str, fc in [(f"K10:K{s1_z_end}", "K10"), (f"G{s1_e_start}:K{s1_e_end}", f"G{s1_e_start}")]:
        ws1.conditional_formatting.add(rng_str, FormulaRule(formula=[f'OR(ISNUMBER(SEARCH("⚠",{fc})),LEFT({fc},3)="조건부",LEFT({fc},4)="확인필요")'], fill=fill_warn, font=font_warn, stopIfTrue=True))
        ws1.conditional_formatting.add(rng_str, FormulaRule(formula=[f'LEFT({fc},2)="OK"'], fill=fill_ok, font=font_ok, stopIfTrue=True))
        ws1.conditional_formatting.add(rng_str, FormulaRule(formula=[f'LEFT({fc},2)="NG"'], fill=fill_ng, font=font_ng, stopIfTrue=True))

    s1_widths = [19, 13, 9, 9, 11, 11, 11, 10, 14, 11, 20]
    for ci, w in enumerate(s1_widths, start=1):
        ws1.column_dimensions[get_column_letter(ci)].width = w
    ws1.page_setup.orientation = ws1.ORIENTATION_PORTRAIT
    ws1.page_setup.paperSize = ws1.PAPERSIZE_A4
    ws1.sheet_properties.pageSetUpPr.fitToPage = True
    ws1.page_setup.fitToWidth = 1
    ws1.page_setup.fitToHeight = 1

    # =========================================================================
    # SHEET 3: 3_케이스별_상세풀이 (서술형 구조계산서 — 적용 KDS 식 + 실시간 수식 연동!)
    # =========================================================================
    ws3.views.sheetView[0].showGridLines = True
    ws3.merge_cells("A1:G1")
    ws3["A1"] = "투입 장비별 KDS 구조검토 상세 계산풀이 (Tab 2 실시간 수식 연동)"
    ws3["A1"].font = f_title; ws3["A1"].fill = fill_navy; ws3["A1"].alignment = al_c
    ws3.row_dimensions[1].height = 28

    ws3.merge_cells("A2:G2")
    ws3["A2"] = "※ 각 케이스의 산출값은 모두 '2_장비하중_구조검토' 시트를 참조하는 실시간 수식(=)이며, 우측에는 적용된 KDS 설계기준 산정식(기호식)을 함께 표기했습니다."
    ws3["A2"].font = f_sub_banner; ws3["A2"].fill = fill_banner; ws3["A2"].alignment = al_l
    ws3.row_dimensions[2].height = 20

    r3 = 4
    n_walkthrough = max(n_active_cases, 1)
    for idx in range(n_walkthrough):
        re_row = e_start + idx
        s2 = "'2_장비하중_구조검토'"

        # 케이스 헤더 바
        ws3.merge_cells(f"A{r3}:G{r3}")
        ws3.cell(
            r3, 1,
            f'="[Case {idx+1}]  "&{s2}!B{re_row}&" ("&{s2}!C{re_row}&" · "&{s2}!D{re_row}&")   @   "&{s2}!E{re_row}&"   →   최종판정: "&{s2}!AA{re_row}',
        ).font = f_sec
        ws3.cell(r3, 1).fill = fill_sec
        ws3.cell(r3, 1).alignment = al_l
        for cc in range(1, 8):
            ws3.cell(r3, cc).border = border_top_navy
        ws3.row_dimensions[r3].height = 23
        r3 += 1

        sub_hdrs = ["검토 단계", "세부 산정 항목", "산출값 (수식연동)", "단위", "적용 설계기준 및 기호 산정식 (계산 근거)", "", "단계 판정"]
        ws3.merge_cells(f"E{r3}:F{r3}")
        for ci, htxt in enumerate(sub_hdrs, start=1):
            if ci == 6:
                continue
            c = ws3.cell(r3, ci, htxt)
            c.font = f_hdr; c.fill = fill_hdr; c.alignment = al_c
        for cc in range(1, 8):
            ws3.cell(r3, cc).border = border_all
        ws3.row_dimensions[r3].height = 22
        r3 += 1

        zt_s3 = f"IFERROR(INDEX({s2}!$C${z_start}:$C${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),\"-\")"
        zfck_s3 = f"IFERROR(INDEX({s2}!$E${z_start}:$E${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),0)"
        zlav_s3 = f"IFERROR(INDEX({s2}!$R${z_start}:$R${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),0)"
        zpm_p_s3 = f"IFERROR(INDEX({s2}!$S${z_start}:$S${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),0)"
        zpm_n_s3 = f"IFERROR(INDEX({s2}!$T${z_start}:$T${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),0)"
        zpvc_s3 = f"IFERROR(INDEX({s2}!$U${z_start}:$U${z_end},MATCH({s2}!E{re_row},{s2}!$A${z_start}:$A${z_end},0)),0)"
        is_mat_out_s3 = f'AND({zt_s3}="기초(내수압포함)",{s2}!Y{re_row}="검토",N({s2}!Z{re_row})>0)'
        pu_out_s3 = f"ROUND({s2}!Z{re_row}*1.6,1)"
        fck_req_s3 = f"ROUND({pu_out_s3}/(0.65*0.85*{s2}!$F$6*{s2}!$F$6/1000),2)"
        wb_cap_s3 = f"ROUND(0.65*0.85*MAX({zfck_s3},0)*200*200/1000,1)"

        step_rows = [
            ("0. 하중 산정", "운행 총중량 P = 자체 W + 적재", f"={s2}!H{re_row}", "kN", "P = W_자체 + W_적재 (지게차 빈차 제원 시 정격적재 ton×10 자동 가산)", '="자체 "&TEXT(' + f"{s2}!F{re_row}" + ',"0.0")&"kN"'),
            ("0. 하중 산정", "동적 설계하중 Pd = Im × P", f"={s2}!I{re_row}", "kN", "Pd = Im × P (KDS 41 10 15 충격계수 Im 적용)", f'="Im = "&TEXT({s2}!$A$6,"0.00")'),
            (f'=IF({zt_s3}="기초(내수압포함)","1차 (지반지내력)","1차 (보·기둥)")', "유효 분담면적 Aeq", f"={s2}!J{re_row}", "㎡", "무량판: Ls·Lg²/(2(Lg-Lw/2)) | RC라멘: MIN(A_girder, (Ls/0.75)·Lg/2) | 기초: (Lw+2h)(Bw+2h) 45°분산", f"={zt_s3}"),
            (f'=IF({zt_s3}="기초(내수압포함)","1차 (지반지내력)","1차 (보·기둥)")', f'=IF({zt_s3}="기초(내수압포함)","접지압 weq vs 허용지내력 qa","등가 등분포 weq vs 여유 Lavail")', f"={s2}!K{re_row}", "kN/㎡", f'=IF({zt_s3}="기초(내수압포함)","weq = Pd / Aeq ≤ qa ("&TEXT({zlav_s3},"0.0")&" kN/㎡, 기초 45° 하중분산)","weq = Pd / Aeq ≤ Lavail ("&TEXT({zlav_s3},"0.0")&" kN/㎡, L + 0.75·Drem)")', f"={s2}!L{re_row}"),
            ("2차-① (중앙하부)", "유효스팬 Leff 및 고정휨 MD+", f"={s2}!N{re_row}", "kN·m/m", '="Leff = "&TEXT(' + f"{s2}!M{re_row}" + ',"0.00")&"m  |  RC라멘 MD+ = wD·Leff²/14, 무량판 주열대 MD+ = 0.041·wD·Leff²"', '="Leff="&TEXT(' + f"{s2}!M{re_row}" + ',"0.0")&"m"'),
            ("2차-① (중앙하부)", "장비 이동집중 정모멘트 Meq+", f"={s2}!O{re_row}", "kN·m/m", "RC라멘: 0.72·[f_ax·Pd·Leff/4 + (1-f_ax)·Pd·(Leff-Lw)/4] / (Bw+0.85Leff+0.4)", "연속판 정모멘트"),
            ("2차-① (중앙하부)", "중앙 계수휨 +Mu vs 하부 φMn+", f"={s2}!P{re_row}", "kN·m/m", '="+Mu = 1.2·MD+ + 1.6·Meq+  ≤  φMn+(중앙하부) = "&TEXT(' + zpm_p_s3 + ',"0.0")&" kN·m/m"', f"={s2}!Q{re_row}"),
            ("2차-② (단부상부)", "단부 고정휨 MD- 및 장비휨 Meq-", f"={s2}!S{re_row}", "kN·m/m", "RC라멘: MD-=wD·Leff²/10, Meq-=MAX(0.385M0, 양스팬걸침)/beff | 무량판 주열대: MD-=0.085·wD·Leff², Meq-=1.35·Meq+", '="MD-="&TEXT(' + f"{s2}!R{re_row}" + ',"0.00")'),
            ("2차-② (단부상부)", "단부 계수휨 -Mu vs 상부 φMn-", f"={s2}!T{re_row}", "kN·m/m", '="-Mu = 1.2·MD- + 1.6·Meq-  ≤  φMn-(단부상부) = "&TEXT(' + zpm_n_s3 + ',"0.0")&" kN·m/m"', f"={s2}!U{re_row}"),
            (
                f'=IF({is_mat_out_s3},"3차 (아웃리거지압)",IF({zt_s3}="기초(내수압포함)","3차 (바퀴지압·펀칭)","3차 (바퀴펀칭)"))',
                f'=IF({is_mat_out_s3},"아웃리거 계수하중 Pu 및 지압강도",IF({zt_s3}="기초(내수압포함)","바퀴 계수전단 Vu vs min(지압, 펀칭)","최대 윤하중 Pw 및 계수전단 Vu"))',
                f'=IF({is_mat_out_s3},{pu_out_s3},{s2}!W{re_row})',
                "kN",
                f'=IF({is_mat_out_s3},"Pout(0.7·P) = "&TEXT({s2}!Z{re_row},"0.0")&"kN → Pu = 1.6·Pout, 지압판 B="&{s2}!$F$6&"mm → 요구 fck="&TEXT({fck_req_s3},"0.00")&" ≤ "&TEXT({zfck_s3},"0.0")&"MPa",IF({zt_s3}="기초(내수압포함)","Pw = "&TEXT({s2}!V{re_row},"0.0")&"kN → Vu = 1.6·Im·Pw ≤ min(바퀴지압 22.1·fck="&TEXT({wb_cap_s3},"#,##0.0")&", φVc="&TEXT({zpvc_s3},"#,##0.0")&"kN)","Pw(축구성별 20~45%·P) = "&TEXT({s2}!V{re_row},"0.0")&"kN  →  Vu = 1.6·Im·Pw ≤ φVc ("&TEXT({zpvc_s3},"#,##0.0")&"kN, λs 반영)"))',
                f"={s2}!X{re_row}",
            ),
        ]

        for stg, item_nm, f_val_str, unit_s, desc_formula, judge_f in step_rows:
            ws3.merge_cells(f"E{r3}:F{r3}")
            ws3.cell(r3, 1, stg).font = f_hdr; ws3.cell(r3, 1).alignment = al_c
            ws3.cell(r3, 2, item_nm).font = f_val; ws3.cell(r3, 2).alignment = al_l
            c_v = ws3.cell(r3, 3, f_val_str)
            c_v.font = f_calc; c_v.fill = fill_calc; c_v.alignment = al_r; c_v.number_format = "0.00"
            ws3.cell(r3, 4, unit_s).font = f_val; ws3.cell(r3, 4).alignment = al_c
            c_d = ws3.cell(r3, 5, desc_formula)
            c_d.font = f_formula_txt; c_d.alignment = al_l
            c_j = ws3.cell(r3, 7, judge_f)
            c_j.font = f_bold; c_j.alignment = al_c
            for cc in range(1, 8):
                ws3.cell(r3, cc).border = border_all
            ws3.conditional_formatting.add(f"G{r3}", FormulaRule(formula=[f'LEFT(G{r3},2)="OK"'], fill=fill_ok, font=font_ok, stopIfTrue=True))
            ws3.conditional_formatting.add(f"G{r3}", FormulaRule(formula=[f'LEFT(G{r3},2)="NG"'], fill=fill_ng, font=font_ng, stopIfTrue=True))
            ws3.row_dimensions[r3].height = 20
            r3 += 1
        r3 += 1

    s3_widths = [16, 26, 13, 9, 36, 26, 18]
    for ci, w in enumerate(s3_widths, start=1):
        ws3.column_dimensions[get_column_letter(ci)].width = w
    ws3.page_setup.orientation = ws3.ORIENTATION_LANDSCAPE
    ws3.page_setup.paperSize = ws3.PAPERSIZE_A4
    ws3.sheet_properties.pageSetUpPr.fitToPage = True
    ws3.page_setup.fitToWidth = 1
    ws3.page_setup.fitToHeight = 0

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
