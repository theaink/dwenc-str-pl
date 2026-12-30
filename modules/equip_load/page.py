"""[모듈 2] 골조 건설장비 운행 구조검토 — 통합 단일 테이블(입력+판정 일체형) UI."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from core.auth import (
    is_admin_unlocked as check_platform_admin_unlocked,
    lock_admin_mode,
    unlock_admin_mode,
    verify_admin_security_code,
)
from core.layout import ModuleLayout
from core.theme import (
    render_html_preview,
    render_input_panel_header,
    render_page_header,
    render_section_header,
    render_topbar,
)
from modules.common.mini_helper import render_mini_helper
from modules.equip_load.db import (
    delete_custom_model,
    load_equipment_db,
    load_user_prefs,
    mutate_user_prefs,
    save_user_prefs,
    upsert_custom_model,
)
from modules.equip_load.diagram import render_equipment_svg
from modules.equip_load.engine import (
    JS_MODES,
    KS_BAR_AREA_MM2,
    REBAR_DIAS,
    STRUCT_TYPES,
    default_equipment_cases,
    default_zones,
    evaluate_equipment_item,
    evaluate_mat_bearing,
    evaluate_zone,
)
from modules.equip_load.project_io import (
    apply_eq_project_payload_to_session,
    build_eq_project_filename,
    format_eq_project_preview,
    parse_eq_project_json,
    serialize_eq_project_json,
)
from modules.equip_load.report import (
    build_excel_workbook_bytes,
    build_html_opinion_report,
    default_opinion_notes_text,
)


_STEP1_TABLE_COMPONENT = components.declare_component(
    "dw_step1_zone_table",
    path=str(Path(__file__).resolve().parent / "step1_table"),
)

_STEP2_TABLE_COMPONENT = components.declare_component(
    "dw_step2_equip_table",
    path=str(Path(__file__).resolve().parent / "step2_table"),
)


def _init_state() -> None:
    if "eq_zones_live" not in st.session_state:
        st.session_state.eq_zones_live = deepcopy(default_zones())
    else:
        # 기존 세션 구역 데이터 마이그레이션 (상부근·D+ 보정 및 검토여부 항상 활성)
        for z in st.session_state.eq_zones_live:
            z["active"] = "O"
            z.setdefault("top_rebar_dia", z.get("rebar_dia", "D13"))
            z.setdefault("top_rebar_spacing", z.get("rebar_spacing", 200))
            z.setdefault("D_add", 0.0)
    if "eq_zone_ver" not in st.session_state:
        st.session_state.eq_zone_ver = 0
    if "eq_cases_live" not in st.session_state:
        st.session_state.eq_cases_live = deepcopy(default_equipment_cases())
    if "eq_case_ver" not in st.session_state:
        st.session_state.eq_case_ver = 0
    if "eq_project" not in st.session_state:
        st.session_state.eq_project = {
            "site_name": "(현장명 입력)",
            "author": "㈜대우건설 건축기술팀",
            "reviewer": "㈜대우건설 건축기술팀",
            "contact": "T : 02-2288-2788",
            "doc_title": "지하주차장 골조 건설장비 운행 구조안전성 검토",
            "review_date": datetime.now().strftime("%Y-%m-%d"),
        }
    if "eq_common" not in st.session_state:
        st.session_state.eq_common = {
            "Im": 1.30,
            "js_mode": "보 중앙 J/S",
            "js_spacing": 2.0,
            "fck_min": 21.0,
            "outrigger_plate_mm": 600.0,
            "fy": 500.0,
            "finish_load": 0.0,
        }
    if "excel_export_unlocked" not in st.session_state:
        st.session_state.excel_export_unlocked = False


def _commit_zones(new_list: List[Dict[str, Any]], reset_widget: bool = False) -> None:
    """구역 목록 저장. 셀 수정 시에는 표 위젯(열 너비·스크롤·선택)을 그대로 유지하고,
    행 추가/삭제/복원처럼 구조가 바뀔 때만 reset_widget=True 로 표를 새로 만든다.
    구역명 변경·삭제·검토제외(X) 시 STEP 2 장비 목록의 구역 참조도 함께 동기화한다."""
    old_list = st.session_state.get("eq_zones_live", [])
    rename_map: Dict[str, str] = {}
    if len(old_list) == len(new_list):
        for o, n in zip(old_list, new_list):
            onm = str(o.get("name", "")).strip()
            nnm = str(n.get("name", "")).strip()
            if onm and nnm and onm != nnm:
                rename_map[onm] = nnm

    valid_active = {
        str(z.get("name", "")).strip()
        for z in new_list
        if str(z.get("active", "O")).strip().upper() == "O" and str(z.get("name", "")).strip()
    }

    st.session_state.eq_zones_live = deepcopy(new_list)
    if reset_widget:
        st.session_state.eq_zone_ver += 1

    # STEP 2 장비 케이스의 구역명 자동 동기화 (이름 변경 반영 / 삭제·제외 구역은 미선택 처리)
    if "eq_cases_live" in st.session_state:
        cases_changed = False
        synced_cases = []
        for c in st.session_state.eq_cases_live:
            cz = str(c.get("zone", "")).strip()
            nz = rename_map.get(cz, cz)
            if nz not in valid_active:
                nz = ""
            if nz != cz:
                cases_changed = True
                synced_cases.append({**c, "zone": nz})
            else:
                synced_cases.append(c)
        if cases_changed:
            st.session_state.eq_cases_live = synced_cases
            st.session_state.eq_case_ver += 1

    st.rerun()


def _commit_cases(new_list: List[Dict[str, Any]], reset_widget: bool = False) -> None:
    """장비 목록 저장. 셀 수정 시에는 표 위젯(열 너비·스크롤)을 유지한다."""
    st.session_state.eq_cases_live = deepcopy(new_list)
    if reset_widget:
        st.session_state.eq_case_ver += 1
    st.rerun()


def _num_or_default(val: Any, default: float) -> float:
    if val is None or (isinstance(val, float) and pd.isna(val)) or pd.isna(val):
        return default
    try:
        return float(val)
    except Exception:
        return default


def _status_icon_text(text: str, level: str) -> str:
    icon = {
        "ok": "🟢",
        "warn": "🟠",
        "ng": "🔴",
        "muted": "⚪",
    }.get(level, "⚪")
    return f"{icon} {text}"


def _style_status_cell(val: Any) -> str:
    s = str(val or "")
    if "🔴" in s:
        return "background-color: #fef2f2; color: #dc2626; font-weight: 700;"
    if "🟠" in s:
        return "background-color: #fffbeb; color: #b45309; font-weight: 700;"
    if "🟢" in s:
        return "background-color: #ecfdf5; color: #15803d; font-weight: 700;"
    return "background-color: #eef2f7; color: #475569; font-weight: 600;"


def _badge_html(text: str, level: str) -> str:
    safe_txt = escape(str(text or ""))
    cls = {
        "ok": "badge-pass",
        "warn": "badge-warn",
        "ng": "badge-ng",
    }.get(level, "badge-ok")
    if level == "muted":
        return f'<span style="background:var(--color-bg-muted); color:var(--color-text-secondary); padding:3px 9px; border-radius:var(--radius-pill); font-weight:700; font-size:0.76rem;">{safe_txt}</span>'
    return f'<span class="{cls}">{safe_txt}</span>'


def _pick_governing_case_indices(zones_eval: List[Dict[str, Any]], results: List[Dict[str, Any]]) -> set[int]:
    """검토 구역(부재)별로 가장 불리한 지배 케이스 인덱스 1개씩 자동 추출."""
    if not results:
        return set()
    level_rank = {"ng": 3, "warn": 2, "ok": 0, "muted": -1}

    def _score(idx: int) -> tuple:
        r = results[idx]
        lv = level_rank.get(r.get("final_level", "muted"), 0)
        max_ratio = max(
            float(r.get("stage1_ratio", 0.0) or 0.0),
            float(r.get("stage2_ratio", 0.0) or 0.0),
            float(r.get("stage3_ratio", 0.0) or 0.0),
        )
        max_load = max(float(r.get("P_out_kN", 0.0) or 0.0), float(r.get("total_weight_kN", 0.0) or 0.0))
        return (lv, round(max_ratio, 4), round(max_load, 2), -idx)

    gov_idxs: set[int] = set()
    seen_zones: set[str] = set()
    for z in zones_eval:
        zn = str(z.get("name", "")).strip()
        if not zn or not z.get("is_active") or zn in seen_zones:
            continue
        seen_zones.add(zn)
        cand = [i for i, r in enumerate(results) if str(r.get("zone", "")).strip() == zn]
        if cand:
            gov_idxs.add(max(cand, key=_score))

    if not gov_idxs:
        gov_idxs.add(max(range(len(results)), key=_score))
    return gov_idxs


def _build_case_calc_sheet_html(sel_res: Dict[str, Any], sel_zone: Dict[str, Any] | None, cmn: Dict[str, Any]) -> str:
    """구조계산서(beST / MIDAS) 스타일 — 심플 테두리 · 전 행 좌/우 등호·수치 수직 정렬 산정근거 HTML."""
    im = float(cmn["Im"])
    fy = float(cmn["fy"])
    pd_kn = float(sel_res["total_weight_kN"]) * im
    z_name = escape(str(sel_res.get("zone") or "-"))
    z_type = str(sel_res.get("struct_type") or "-")
    z_type_esc = escape(z_type)
    h_mm = float(sel_zone["h_mm"]) if sel_zone else 0.0
    fck = float(sel_zone["fck"]) if sel_zone else 0.0
    ls_m = float(sel_zone["Ls_m"]) if sel_zone else 0.0
    lg_m = float(sel_zone["Lg_m"]) if sel_zone else 0.0
    lavail = float(sel_zone["Lavail"]) if sel_zone else 0.0
    rebar_bot = escape(str(sel_zone.get("rebar_text", "-"))) if sel_zone else "-"
    rebar_top = escape(str(sel_zone.get("top_rebar_text", "-"))) if sel_zone else "-"

    def _pair_row(s1: str, v1: str, u1: str, s2: str, v2: str, u2: str, note: str = "") -> str:
        return (
            f'<tr>'
            f'<td class="c-sym">{s1}</td><td class="c-eq">=</td><td class="c-num">{v1}</td><td class="c-unit">{u1}</td>'
            f'<td class="c-cmp"></td>'
            f'<td class="c-sym">{s2}</td><td class="c-eq">=</td><td class="c-num">{v2}</td><td class="c-unit">{u2}</td>'
            f'<td class="c-note">{note}</td>'
            f'</tr>'
        )

    def _chk_row(cls: str, s1: str, v1: str, u1: str, cmp_op: str, s2: str, v2: str, u2: str, res_txt: str) -> str:
        return (
            f'<tr class="{cls}">'
            f'<td class="c-sym">{s1}</td><td class="c-eq">=</td><td class="c-num">{v1}</td><td class="c-unit">{u1}</td>'
            f'<td class="c-cmp">{cmp_op}</td>'
            f'<td class="c-sym">{s2}</td><td class="c-eq">=</td><td class="c-num">{v2}</td><td class="c-unit">{u2}</td>'
            f'<td class="c-res">---&gt; {res_txt}</td>'
            f'</tr>'
        )

    # 1) 장비 및 슬래브 적용 제원 박스
    box1 = (
        f'<fieldset class="dw-eng-fset">'
        f'<legend class="dw-eng-legend">▪ 적용 하중 및 단면 제원 ▪</legend>'
        f'<div class="dw-eng-sub first">투입 장비 : {escape(str(sel_res["model"]))} ({escape(str(sel_res["category"]))}, {escape(str(sel_res["spec_text"]))})</div>'
        f'<table class="dw-eng-tbl">'
        f'{_pair_row("W<sub>self</sub>", f"{sel_res["self_weight_kN"]:.1f}", "kN,", "W<sub>load</sub>", f"{sel_res["applied_payload_kN"]:.1f}", "kN")}'
        f'{_pair_row("P", f"{sel_res["total_weight_kN"]:.1f}", "kN,", "I<sub>m</sub>·P", f"{pd_kn:.1f}", "kN", f"(I<sub>m</sub> = {im:.2f})")}'
        f'{_pair_row("L<sub>w</sub>", f"{sel_res["Lw_m"]:.2f}", "m,", "B<sub>w</sub>", f"{sel_res["Bw_m"]:.2f}", "m")}'
        f'</table>'
        f'<div class="dw-eng-sub">검토 구역 : {z_name} ({z_type_esc})</div>'
        f'<table class="dw-eng-tbl">'
        f'{_pair_row("h", f"{h_mm:.0f}", "mm,", "f<sub>ck</sub>", f"{fck:.1f}", "MPa", f"(f<sub>y</sub> = {fy:.0f} MPa)")}'
        f'{_pair_row("L<sub>s</sub>", f"{ls_m:.2f}", "m,", "L<sub>g</sub>", f"{lg_m:.2f}", "m", f"(하부 {rebar_bot} / 상부 {rebar_top})")}'
        f'</table>'
        f'</fieldset>'
    )

    # 2) 1차 · 2차 · 3차 구조안전성 검토 박스
    # --- 1차 검토 ---
    if sel_res["weq"] is None and sel_res["stage1_ok"]:
        js_desc = escape(str(cmn["js_mode"]) + (f" ({cmn['js_spacing']:.1f}m 간격)" if cmn["js_mode"] == "슬래브 직하부 J/S" else ""))
        s1_html = (
            f'<table class="dw-eng-tbl"><tr class="chk-ok">'
            f'<td>보강 조건 : {js_desc} 적용 (상부 하중 하부 직전달)</td>'
            f'<td class="c-res">---&gt; O.K.</td>'
            f'</tr></table>'
        )
    elif sel_res["weq"] is not None:
        s1_cls = "chk-ok" if sel_res["stage1_ok"] else "chk-ng"
        s1_cmp = "≤" if sel_res["stage1_ok"] else "&gt;"
        s1_res = "O.K." if sel_res["stage1_ok"] else "N.G."
        s1_pct = sel_res["stage1_ratio"] * 100.0
        s1_pair_note = "(= I<sub>m</sub>·P / A<sub>eq</sub>, 45° 하중분산)" if z_type == "기초(내수압포함)" else "(= I<sub>m</sub>·P / A<sub>eq</sub>)"
        s1_lim_sym = "q<sub>a</sub>" if z_type == "기초(내수압포함)" else "L<sub>avail</sub>"
        s1_html = (
            f'<table class="dw-eng-tbl">'
            f'{_pair_row("A<sub>eq</sub>", f"{sel_res["A_eq"]:.2f}", "㎡,", "w<sub>eq</sub>", f"{sel_res["weq"]:.1f}", "kN/㎡", s1_pair_note)}'
            f'{_chk_row(s1_cls, "w<sub>eq</sub>", f"{sel_res["weq"]:.1f}", "kN/㎡", s1_cmp, s1_lim_sym, f"{lavail:.1f}", "kN/㎡", f"{s1_res} ({s1_pct:.0f}%)")}'
            f'</table>'
        )
    else:
        s1_html = f'<table class="dw-eng-tbl"><tr class="chk-muted"><td>판정 : {escape(str(sel_res["stage1_text"]))}</td></tr></table>'

    # --- 2차 검토 ---
    if z_type == "기초(내수압포함)":
        s2_html = (
            '<table class="dw-eng-tbl"><tr class="chk-muted">'
            '<td>기초(내수압포함) 구역 : 슬래브 휨 검토 생략 (하단 아웃리거 지압강도 검토 적용)</td>'
            '</tr></table>'
        )
    elif sel_res["stage2_text"] in ("-", "구역미검토"):
        s2_html = f'<table class="dw-eng-tbl"><tr class="chk-muted"><td>판정 : {escape(str(sel_res["stage2_text"]))}</td></tr></table>'
    else:
        pos_ok = bool(sel_res.get("pos_ok"))
        neg_ok = bool(sel_res.get("neg_ok"))
        pos_cls = "chk-ok" if pos_ok else "chk-ng"
        neg_cls = "chk-ok" if neg_ok else "chk-ng"
        pos_cmp = "≤" if pos_ok else "&gt;"
        neg_cmp = "≤" if neg_ok else "&gt;"
        pos_res = "O.K." if pos_ok else "N.G."
        neg_res = "O.K." if neg_ok else "N.G."
        r_pos_pct = float(sel_res.get("ratio_pos", 0.0)) * 100.0
        r_neg_pct = float(sel_res.get("ratio_neg", 0.0)) * 100.0
        s2_html = (
            f'<table class="dw-eng-tbl">'
            f'<tr>'
            f'<td class="c-sym">L<sub>eff</sub></td><td class="c-eq">=</td><td class="c-num">{sel_res["L_eff"]:.2f}</td><td class="c-unit">m</td>'
            f'<td class="c-cmp"></td>'
            f'<td colspan="5" class="c-note" style="padding-left:0;">(지배 단면 : {sel_res.get("stage2_gov", "-")})</td>'
            f'</tr>'
            f'{_pair_row("M<sub>D+</sub>", f"{sel_res.get("MD_pos", 0.0):.2f}", "kN·m/m,", "M<sub>eq+</sub>", f"{sel_res.get("Meq_pos", 0.0):.2f}", "kN·m/m", "(중앙 하부 +M)")}'
            f'{_pair_row("M<sub>D-</sub>", f"{sel_res.get("MD_neg", 0.0):.2f}", "kN·m/m,", "M<sub>eq-</sub>", f"{sel_res.get("Meq_neg", 0.0):.2f}", "kN·m/m", "(단부 상부 -M)")}'
            f'{_chk_row(pos_cls, "+M<sub>u</sub>", f"{sel_res.get("Mu_pos", 0.0):.1f}", "kN·m/m", pos_cmp, "φM<sub>n+</sub>", f"{sel_res.get("phi_Mn_pos", 0.0):.1f}", "kN·m/m", f"{pos_res} ({r_pos_pct:.0f}%)")}'
            f'{_chk_row(neg_cls, "-M<sub>u</sub>", f"{sel_res.get("Mu_neg", 0.0):.1f}", "kN·m/m", neg_cmp, "φM<sub>n-</sub>", f"{sel_res.get("phi_Mn_neg", 0.0):.1f}", "kN·m/m", f"{neg_res} ({r_neg_pct:.0f}%)")}'
            f'</table>'
        )

    # --- 3차 검토 ---
    if z_type == "기초(내수압포함)":
        if sel_res.get("outrigger") == "검토" and float(sel_res.get("P_out_kN", 0.0) or 0.0) > 0:
            b_ok = bool(sel_res.get("bearing_ok", True))
            b_cls = "chk-ok" if b_ok else "chk-ng"
            b_cmp = "≤" if b_ok else "&gt;"
            b_req = float(sel_res.get("bearing_fck_req", 0.0))
            b_pu = float(sel_res.get("bearing_Pu", 0.0))
            s3_html = (
                f'<table class="dw-eng-tbl">'
                f'{_pair_row("P<sub>out</sub>", f"{sel_res["P_out_kN"]:.1f}", "kN,", "P<sub>u</sub>", f"{b_pu:.1f}", "kN", "(= 1.6 × P<sub>out</sub>, 아웃리거 지압)")}'
                f'{_chk_row(b_cls, "f<sub>ck,req</sub>", f"{b_req:.2f}", "MPa", b_cmp, "f<sub>ck</sub>", f"{fck:.1f}", "MPa", f"{"O.K." if b_ok else "N.G."} ({sel_res["stage3_text"]})")}'
                f'</table>'
            )
        else:
            s3_ok = bool(sel_res["stage3_ok"])
            s3_cls = "chk-ok" if s3_ok else "chk-ng"
            s3_cmp = "≤" if s3_ok else "&gt;"
            s3_res = "O.K." if s3_ok else "N.G."
            s3_pct = float(sel_res["stage3_ratio"]) * 100.0
            wb_cap = float(sel_res.get("wheel_bearing_cap", 0.0))
            mw_cap = float(sel_res.get("mat_wheel_cap", wb_cap))
            mw_gov = sel_res.get("mat_wheel_gov", "바퀴지압")
            ax_desc_note = sel_res.get("axle_desc", "-")
            s3_extra = " [양생강도 미달]" if sel_res["stage3_text"] == "NG(강도미달)" else ""
            s3_html = (
                f'<table class="dw-eng-tbl">'
                f'{_pair_row("P<sub>w</sub>", f"{sel_res.get("Pw", 0.0):.1f}", "kN,", "V<sub>u</sub>", f"{sel_res["Vu"]:.1f}", "kN", f"({ax_desc_note}, = 1.6·I<sub>m</sub>·P<sub>w</sub>)")}'
                f'{_pair_row("φP<sub>n,w</sub>", f"{wb_cap:.1f}", "kN,", "φV<sub>c</sub>", f"{sel_res["phi_Vc"]:,.1f}", "kN", "(지압 200×200 보수적 1.0 vs 펀칭)")}'
                f'{_chk_row(s3_cls, "V<sub>u</sub>", f"{sel_res["Vu"]:.1f}", "kN", s3_cmp, "φR<sub>n</sub>", f"{mw_cap:,.1f}", "kN", f"{s3_res} ({mw_gov} {s3_pct:.0f}%){s3_extra}")}'
                f'</table>'
            )
    elif sel_res["stage3_text"] in ("-", "구역미검토"):
        s3_html = f'<table class="dw-eng-tbl"><tr class="chk-muted"><td>판정 : {sel_res["stage3_text"]}</td></tr></table>'
    else:
        s3_ok = bool(sel_res["stage3_ok"])
        s3_cls = "chk-ok" if s3_ok else "chk-ng"
        s3_cmp = "≤" if s3_ok else "&gt;"
        s3_res = "O.K." if s3_ok else "N.G."
        s3_pct = float(sel_res["stage3_ratio"]) * 100.0
        s3_extra = " [양생강도 미달]" if sel_res["stage3_text"] == "NG(강도미달)" else ""
        ax_desc_note = sel_res.get("axle_desc", "-")
        lam_s_v = float(sel_zone.get("lambda_s", 1.0)) if sel_zone else 1.0
        lam_note = f", λ<sub>s</sub>={lam_s_v:.3f}" if lam_s_v < 0.999 else ""
        s3_html = (
            f'<table class="dw-eng-tbl">'
            f'{_pair_row("P<sub>w</sub>", f"{sel_res.get("Pw", 0.0):.1f}", "kN,", "V<sub>u</sub>", f"{sel_res["Vu"]:.1f}", "kN", f"({ax_desc_note}, = 1.6·I<sub>m</sub>·P<sub>w</sub>{lam_note})")}'
            f'{_chk_row(s3_cls, "V<sub>u</sub>", f"{sel_res["Vu"]:.1f}", "kN", s3_cmp, "φV<sub>c</sub>", f"{sel_res["phi_Vc"]:,.1f}", "kN", f"{s3_res} ({s3_pct:.0f}%){s3_extra}")}'
            f'</table>'
        )

    f_cls = {"ok": "chk-ok", "warn": "chk-warn", "ng": "chk-ng"}.get(sel_res["final_level"], "chk-muted")
    box2 = (
        f'<fieldset class="dw-eng-fset">'
        f'<legend class="dw-eng-legend">▪ KDS 3단계 단면 안전성 검토 ▪</legend>'
        f'<div class="dw-eng-sub first">{"1차 검토 : 기초 하부 지반 지내력 (45° 하중분산)" if z_type == "기초(내수압포함)" else "1차 검토 : 보·기둥 등가 여유하중"}</div>'
        f'{s1_html}'
        f'<div class="dw-eng-sub">2차 검토 : 슬래브 휨강도 (M<sub>u</sub> = 1.2·M<sub>D</sub> + 1.6·M<sub>eq</sub>)</div>'
        f'{s2_html}'
        f'<div class="dw-eng-sub">{"3차 검토 : 기초 바퀴 지압·펀칭 (아웃리거 전개 시 아웃리거 지압)" if z_type == "기초(내수압포함)" else "3차 검토 : 슬래브 바퀴 펀칭전단"}</div>'
        f'{s3_html}'
        f'<div class="dw-eng-sub">최종 종합 판정</div>'
        f'<table class="dw-eng-tbl"><tr class="{f_cls}">'
        f'<td>판정 결과 : <b>{escape(str(sel_res["final_status"]))}</b></td>'
        f'</tr></table>'
        f'</fieldset>'
    )
    return box1 + box2


def _build_mat_bearing_sheet_html(mat_eval: Dict[str, Any]) -> str:
    """기초(내수압포함) 아웃리거 지압강도 구조계산서 양식 박스 HTML."""
    b_mm = mat_eval["B_mm"]
    p_max = float(mat_eval["P_max"])
    pu = float(mat_eval["Pu"])
    coeff = float(mat_eval["coeff"])
    fck_req = float(mat_eval["fck_req"])
    fck_mat = float(mat_eval["fck_mat"])
    fck_min = float(mat_eval["fck_min"])
    lvl = mat_eval["level"]

    if p_max <= 0:
        chk_row = (
            f'<tr class="chk-muted">'
            f'<td class="c-sym">P<sub>u</sub></td><td class="c-eq">=</td><td class="c-num">0.0</td><td class="c-unit">kN</td>'
            f'<td class="c-cmp"></td>'
            f'<td colspan="5" class="c-res" style="padding-left:0;">---&gt; {escape(str(mat_eval["status"]))}</td>'
            f'</tr>'
        )
    else:
        c_cls = "chk-ok" if lvl == "ok" else "chk-ng"
        gov_req = max(fck_req, fck_min)
        cmp_op = "≤" if fck_mat >= gov_req else "&gt;"
        res_str = "O.K." if lvl == "ok" else "N.G."
        chk_row = (
            f'<tr class="{c_cls}">'
            f'<td class="c-sym">f<sub>ck,req</sub></td><td class="c-eq">=</td><td class="c-num">{fck_req:.2f}</td><td class="c-unit">MPa</td>'
            f'<td class="c-cmp">{cmp_op}</td>'
            f'<td class="c-sym">f<sub>ck</sub></td><td class="c-eq">=</td><td class="c-num">{fck_mat:.1f}</td><td class="c-unit">MPa</td>'
            f'<td class="c-res">---&gt; {res_str} (최소양생 {fck_min:.1f} MPa)</td>'
            f'</tr>'
        )

    return (
        f'<fieldset class="dw-eng-fset">'
        f'<legend class="dw-eng-legend">▪ 기초(내수압포함) 아웃리거 지압강도 검토 (KDS 14 20 20) ▪</legend>'
        f'<div class="dw-eng-sub first">작용 집중하중 및 지압판 제원 (B × B = {b_mm} × {b_mm} mm)</div>'
        f'<table class="dw-eng-tbl">'
        f'<tr>'
        f'<td class="c-sym">P<sub>max</sub></td><td class="c-eq">=</td><td class="c-num">{p_max:.1f}</td><td class="c-unit">kN,</td>'
        f'<td class="c-cmp"></td>'
        f'<td class="c-sym">P<sub>u</sub></td><td class="c-eq">=</td><td class="c-num">{pu:,.1f}</td><td class="c-unit">kN</td>'
        f'<td class="c-note">(= 1.6 × P<sub>max</sub>)</td>'
        f'</tr>'
        f'</table>'
        f'<div class="dw-eng-sub">설계 지압강도 검토 (φP<sub>n</sub> = 0.65 × 0.85 × f<sub>ck</sub> × B² / 1000 = {coeff:,.1f}·f<sub>ck</sub>)</div>'
        f'<table class="dw-eng-tbl">'
        f'{chk_row}'
        f'</table>'
        f'</fieldset>'
    )


def _format_picker_label(item: Dict[str, Any]) -> str:
    """장비 선택 드롭다운에서 [종류·규격] + 장비형식명 + 총중량이 한눈에 보이도록 포맷."""
    star = "★ " if item.get("is_rep") else ""
    cat = item.get("category", "")
    spec_v = float(item.get("spec", 0) or 0)
    unit_v = item.get("unit", "")
    spec_s = f" {spec_v:g}{unit_v}" if spec_v > 0 else ""
    w_kn = float(item.get("weight_kg", 0) or 0) / 100.0
    gw_kn = float(item.get("gross_kg", 0) or 0) / 100.0
    if gw_kn > w_kn:
        tot_kn = gw_kn
    elif cat == "지게차" and str(unit_v).lower() == "ton":
        tot_kn = w_kn + spec_v * 10.0
    else:
        tot_kn = w_kn
    return f"{star}[{cat}{spec_s}] {item['model']}  (총 {tot_kn:.1f}kN)"


def _match_category_group(cat: str, group: str) -> bool:
    if group in ("전체 (★대표 상단)", "★ 대표장비만"):
        return True
    if group == "지게차":
        return cat == "지게차"
    if group == "고소작업대 · 스카이차":
        return cat in ("고소작업대", "고소작업차", "터널용고소작업차")
    if group == "기중기 · 카고크레인":
        return cat in ("기중기", "카고크레인", "타워크레인")
    if group == "펌프카 · 레미콘":
        return cat in ("콘크리트 펌프", "콘크리트 믹서트럭", "콘.뱃칭플랜", "콘크리트 피니셔")
    if group == "굴착기 · 로더":
        return cat in ("굴착기", "굴삭기", "로더", "불도저")
    if group == "덤프 · 기타장비":
        return cat not in (
            "지게차", "고소작업대", "고소작업차", "터널용고소작업차",
            "기중기", "카고크레인", "타워크레인",
            "콘크리트 펌프", "콘크리트 믹서트럭", "콘.뱃칭플랜", "콘크리트 피니셔",
            "굴착기", "굴삭기", "로더", "불도저",
        )
    return True


def _render_step0_conditions() -> None:
    """STEP 0: 8칸 균등 그리드 기준(각 항목 2칸씩, 2행 × 4열 균등 배치)으로 기본정보·공통조건 일괄 입력."""
    proj = st.session_state.eq_project
    cmn = st.session_state.eq_common

    render_section_header(
        "기본정보 및 공통 조건",
        right_badge="현장정보 · J/S 보강 · 공통 강도·하중계수 한 번에 입력",
        step_label="STEP 0",
    )

    with st.container(border=False, key="dw_step_box_0"):
        is_slab_js = st.session_state.get("eq_in_js_mode", cmn["js_mode"]) == "슬래브 직하부 J/S"

        # 1행 (8칸 중 각 2칸씩 균등 4분할): 사업명 | 작성자 | 검토자 | J/S 보강 유무
        r1_1, r1_2, r1_3, r1_4 = st.columns([1, 1, 1, 1], gap="small")
        with r1_1:
            proj["site_name"] = st.text_input("사업명 (현장명)", value=proj["site_name"], key="eq_in_site")
        with r1_2:
            proj["author"] = st.text_input("작성자", value=proj["author"], key="eq_in_author")
        with r1_3:
            proj["reviewer"] = st.text_input("검토자", value=proj["reviewer"], key="eq_in_reviewer")
        with r1_4:
            if is_slab_js:
                j1, j2 = st.columns([1.3, 0.7], gap="small")
                with j1:
                    cmn["js_mode"] = st.selectbox(
                        "J/S 보강 유무",
                        JS_MODES,
                        index=JS_MODES.index(cmn["js_mode"]) if cmn["js_mode"] in JS_MODES else 1,
                        key="eq_in_js_mode",
                        help="• 보 중앙 J/S: 1차 보·기둥 하부전달 / 2차 슬래브 원스팬 유지\n• 슬래브 직하부 J/S: 1차 하부전달 + 2차 스팬 MIN(Ls, 지지간격)",
                    )
                with j2:
                    cmn["js_spacing"] = st.number_input(
                        "J/S 간격(m)",
                        min_value=0.8,
                        max_value=6.0,
                        value=float(cmn["js_spacing"]),
                        step=0.2,
                        format="%.1f",
                        key="eq_in_js_sp",
                    )
            else:
                cmn["js_mode"] = st.selectbox(
                    "J/S 보강 유무",
                    JS_MODES,
                    index=JS_MODES.index(cmn["js_mode"]) if cmn["js_mode"] in JS_MODES else 1,
                    key="eq_in_js_mode",
                    help="• 보 중앙 J/S: 1차 보·기둥 하부전달 / 2차 슬래브 원스팬 유지\n• 슬래브 직하부 J/S: 1차 하부전달 + 2차 스팬 MIN(Ls, 지지간격)",
                )

        # 2행 (8칸 중 각 2칸씩 균등 4분할): 철근강도 | 콘크리트 양생강도 | 충격계수 | 지압판
        r2_1, r2_2, r2_3, r2_4 = st.columns([1, 1, 1, 1], gap="small")
        with r2_1:
            cmn["fy"] = float(
                st.number_input(
                    "철근강도 fy (MPa)",
                    min_value=240.0,
                    max_value=800.0,
                    value=float(cmn.get("fy", 500.0)),
                    step=10.0,
                    format="%.0f",
                    key="eq_in_fy",
                    help="원하는 철근 항복강도(400, 500, 600 등) 직접 입력",
                )
            )
        with r2_2:
            cmn["fck_min"] = st.number_input(
                "콘크리트 양생강도 (MPa)",
                min_value=5.0,
                max_value=40.0,
                value=float(cmn["fck_min"]),
                step=1.0,
                format="%.1f",
                key="eq_in_fck_min",
                help="장비 운행 시 최소 확보 콘크리트 양생강도 (기초 초기재령 5~10 MPa 검토 가능)",
            )
        with r2_3:
            cmn["Im"] = st.number_input(
                "충격계수 Im",
                min_value=1.00,
                max_value=2.00,
                value=float(cmn["Im"]),
                step=0.05,
                format="%.2f",
                key="eq_in_im",
                help="KDS 기본 1.30 / 서행 운행 1.20",
            )
        with r2_4:
            cmn["outrigger_plate_mm"] = st.number_input(
                "지압판 크기 B (mm)",
                min_value=300.0,
                max_value=1500.0,
                value=float(cmn["outrigger_plate_mm"]),
                step=50.0,
                format="%.0f",
                key="eq_in_plate",
                help="아웃리거 하부 강재 지압판 한 변 길이 (mm)",
            )


def render() -> None:
    _init_state()

    pending_eq_proj = st.session_state.pop("_eq_pending_project_payload", None)
    if isinstance(pending_eq_proj, dict):
        apply_eq_project_payload_to_session(pending_eq_proj, st.session_state)
        loaded_site = str((st.session_state.get("eq_project") or {}).get("site_name") or "검토 파일")
        st.toast(f"📂 '{loaded_site}' 검토 조건을 복원했습니다.", icon="✅")

    with st.container():
        ordered_db, equip_map = load_equipment_db()
        rep_count = sum(1 for x in ordered_db if x.get("is_rep"))
        cmn = st.session_state.eq_common
        proj = st.session_state.eq_project

        # 상단 1줄 슬림 헤더 슬롯 (결과 계산 후 OK/NG 요약 1줄 자동 채움)
        header_slot = st.container()

        tab1, tab2, tab3, tab4 = ModuleLayout.tabs([
            "1. 검토 입력 · 판정",
            f"2. 장비 DB 관리 ({len(ordered_db):,}종)",
            "3. 검토의견서 작성",
            "4. 참고기준 · 자재규격",
        ])

        # =====================================================================
        # TAB 1: STEP 0 (기본정보·공통조건) + STEP 1 (구역표) + STEP 2 (장비표) + STEP 3 (SVG)
        # =====================================================================
        with tab1:
            _render_step0_conditions()
            js_badge = cmn["js_mode"] + (f" ({cmn['js_spacing']:.1f}m)" if cmn["js_mode"] == "슬래브 직하부 J/S" else "")

            st.markdown('<div style="height:0.45rem;"></div>', unsafe_allow_html=True)
            # -----------------------------------------------------------------
            # STEP 1: 구역 입력 + 단면내력(Lavail, φMn, φVc) 단일 통합 테이블
            # -----------------------------------------------------------------
            render_section_header(
                "검토조건 설정(부재 및 설계하중)",
                right_badge="✏️ 표시 열 직접 수정 · 즉시 우측 내력 자동 계산",
                step_label="STEP 1",
            )

            with st.container(border=False, key="dw_step_box_1"):
                zones_eval = [evaluate_zone(z, cmn) for z in st.session_state.eq_zones_live]
                z_unified_rows = []
                for z, ze in zip(st.session_state.eq_zones_live, zones_eval):
                    z_unified_rows.append({
                        "_sel": False,
                        "name": z["name"],
                        "struct_type": z["struct_type"],
                        "h_mm": int(round(float(z["h_mm"]))),
                        "fck": float(z["fck"]),
                        "rebar_dia": z["rebar_dia"],
                        "rebar_spacing": int(round(float(z["rebar_spacing"]))),
                        "top_rebar_dia": z.get("top_rebar_dia", z["rebar_dia"]),
                        "top_rebar_spacing": int(round(float(z.get("top_rebar_spacing", z["rebar_spacing"])))),
                        "Ls_m": float(z["Ls_m"]),
                        "Lg_m": float(z["Lg_m"]),
                        "live_load": float(z["live_load"]),
                        "D_rem": float(z["D_rem"]),
                        "D_add": float(z.get("D_add", 0.0)),
                        "out_lavail": f"{ze['Lavail']:.1f}",
                        "out_phimn": f"{ze['phi_Mn_neg']:.1f} / {ze['phi_Mn_pos']:.1f}",
                        "out_phivc": f"{ze['phi_Vc']:,.1f}",
                    })

                # 단일 네이티브 HTML <table> 커스텀 컴포넌트: 1행(대분류) · 2행(세부항목) · 데이터행이 동일 <td> 경계를 공유해 0px 오차 보장
                with st.container(border=False, key="dw_step1_table_wrap"):
                    comp_records = _STEP1_TABLE_COMPONENT(
                        rows=z_unified_rows,
                        struct_types=STRUCT_TYPES,
                        rebar_dias=REBAR_DIAS,
                        ver=int(st.session_state.eq_zone_ver),
                        key=f"eq_zone_unified_{st.session_state.eq_zone_ver}",
                        default=None,
                    )

                active_records = comp_records if isinstance(comp_records, list) and len(comp_records) == len(z_unified_rows) else z_unified_rows

                new_zone_inputs: List[Dict[str, Any]] = []
                sel_zone_idxs: List[int] = []
                need_zone_widget_reset = False
                for idx, rec in enumerate(active_records):
                    if bool(rec.get("_sel", False)):
                        sel_zone_idxs.append(idx)
                    raw_nm = rec.get("name")
                    nm = f"구역 {idx+1}" if (raw_nm is None or pd.isna(raw_nm) or not str(raw_nm).strip()) else str(raw_nm).strip()
                    b_dia = str(rec.get("rebar_dia") or "D13").strip()
                    b_sp = int(round(_num_or_default(rec.get("rebar_spacing"), 200.0)))
                    t_dia = str(rec.get("top_rebar_dia") or b_dia).strip()
                    t_sp = int(round(_num_or_default(rec.get("top_rebar_spacing"), float(b_sp))))
                    new_st = str(rec.get("struct_type") or "RC라멘").strip()
                    new_ll = _num_or_default(rec.get("live_load"), 50.0 if new_st == "기초(내수압포함)" else 5.0)
                    if idx < len(st.session_state.eq_zones_live):
                        prev_z = st.session_state.eq_zones_live[idx]
                        prev_st = str(prev_z.get("struct_type") or "RC라멘").strip()
                        prev_ll = float(prev_z.get("live_load", 5.0) or 0.0)
                        if prev_st != "기초(내수압포함)" and new_st == "기초(내수압포함)" and abs(new_ll - prev_ll) < 1e-6:
                            new_ll = 50.0
                            need_zone_widget_reset = True
                        elif prev_st == "기초(내수압포함)" and new_st != "기초(내수압포함)" and abs(new_ll - 50.0) < 1e-6 and abs(new_ll - prev_ll) < 1e-6:
                            new_ll = 5.0
                            need_zone_widget_reset = True
                    new_zone_inputs.append({
                        "name": nm,
                        "active": "O",
                        "struct_type": new_st,
                        "h_mm": int(round(_num_or_default(rec.get("h_mm"), 180.0))),
                        "fck": _num_or_default(rec.get("fck"), 24.0),
                        "rebar_dia": b_dia,
                        "rebar_spacing": b_sp,
                        "top_rebar_dia": t_dia,
                        "top_rebar_spacing": t_sp,
                        "Ls_m": _num_or_default(rec.get("Ls_m"), 4.2),
                        "Lg_m": _num_or_default(rec.get("Lg_m"), 8.4),
                        "live_load": new_ll,
                        "D_rem": _num_or_default(rec.get("D_rem"), 0.0),
                        "D_add": _num_or_default(rec.get("D_add"), 0.0),
                    })

                if new_zone_inputs != st.session_state.eq_zones_live:
                    _commit_zones(new_zone_inputs, reset_widget=need_zone_widget_reset)

                zb1, zb2, zb_info = st.columns([1.15, 1.35, 4.0])
                with zb1:
                    if st.button("➕ 구역 행 추가", width="stretch", key="eq_zone_add_btn"):
                        nxt = list(st.session_state.eq_zones_live) + [{
                            "name": f"추가 구역 {len(st.session_state.eq_zones_live) + 1}",
                            "active": "O",
                            "struct_type": "RC라멘",
                            "h_mm": 180,
                            "fck": 24.0,
                            "rebar_dia": "D13",
                            "rebar_spacing": 200,
                            "top_rebar_dia": "D13",
                            "top_rebar_spacing": 150,
                            "Ls_m": 4.2,
                            "Lg_m": 8.4,
                            "live_load": 5.0,
                            "D_rem": 0.0,
                            "D_add": 0.0,
                        }]
                        _commit_zones(nxt, reset_widget=True)
                with zb2:
                    zdel_lbl = f"🗑️ 선택 구역 삭제 ({len(sel_zone_idxs)}건)" if sel_zone_idxs else "🗑️ 선택 구역 삭제"
                    if st.button(zdel_lbl, disabled=(len(sel_zone_idxs) == 0), width="stretch", key="eq_zone_del_btn"):
                        rem = [z for i, z in enumerate(st.session_state.eq_zones_live) if i not in set(sel_zone_idxs)]
                        if not rem:
                            st.warning("최소 1개 이상의 구역이 필요합니다.")
                        else:
                            _commit_zones(rem, reset_widget=True)
                with zb_info:
                    st.caption("💡 **흰색 셀** = 직접 입력·수정 (기초 구역은 **활하중 L 칸 = 허용지내력 qa**, 기본 50 kN/㎡ 직접 수정 가능)  |  **연회색 셀(`검토조건·자동`)** = 자동 계산 결과")

                zones_by_name = {z["name"]: z for z in zones_eval if z["name"]}
                low_fck_zones = [z["name"] for z in zones_eval if z["is_active"] and z["fck"] < cmn["fck_min"]]
                if low_fck_zones:
                    st.warning(
                        f"⚠️ **최소 양생강도(fck < {cmn['fck_min']:.1f} MPa) 미달 구역:** {', '.join(low_fck_zones)} — "
                        "장비 운행 전 최소 양생강도 확보가 필요합니다 (STEP 2에서 강도미달 NG 처리)."
                    )
                warn_rebar = sum(1 for z in zones_eval if z.get("rho_warn"))
                if warn_rebar > 0:
                    st.warning(
                        "⚠️ **최소철근비(ρ < 0.0018) 경고 구역 감지:** 도면상 엇갈림 배근(예: `D10@400 + D10@400 → 실간격 @200`)을 "
                        "단일 간격으로 잘못 입력하지 않았는지 확인해 주세요."
                    )

            # -----------------------------------------------------------------
            # STEP 2: 장비 추가 바([종류·규격] 통합 표시) + 단일 통합 3단계 판정 테이블
            # -----------------------------------------------------------------
            st.markdown('<div style="height:0.7rem;"></div>', unsafe_allow_html=True)
            render_section_header(
                "투입장비 설정(장비 및 적재하중 조건)",
                right_badge="한 줄에서 장비·구역 수정 및 1·2·3차 판정 즉시 확인",
                step_label="STEP 2",
            )

            with st.container(border=False, key="dw_step_box_2"):
                # 상단 신규 장비 추가 컨트롤 바 (장비종류 필터 + [종류·규격] 모델명 통합 표시)
                cat_groups = [
                    "전체 (★대표 상단)",
                    "★ 대표장비만",
                    "지게차",
                    "고소작업대 · 스카이차",
                    "기중기 · 카고크레인",
                    "펌프카 · 레미콘",
                    "굴착기 · 로더",
                    "덤프 · 기타장비",
                ]
                active_only_zones = list(
                    dict.fromkeys(z["name"] for z in zones_eval if z["is_active"] and z["name"])
                )
                active_zone_set = set(active_only_zones)

                with st.container(border=False, key="dw_add_bar_eq"):
                    st.markdown('<div class="dw-add-bar-marker">➕ 신규 투입 장비 추가 (선택 후 우측 추가 버튼 클릭)</div>', unsafe_allow_html=True)
                    # 전체 8열 기준: 장비종류(1) | 투입장비 검색(3) | 검토 구역(1) | 아웃리거 검토유무(1) | 장비추가(2)
                    ca1, ca2, ca3, ca4, ca5 = st.columns([1, 3, 1, 1, 2], gap="small", vertical_alignment="bottom")
                    with ca1:
                        sel_group = st.selectbox("장비 종류", cat_groups, index=0, key="eq_cat_group_sel")

                    picker_items = [
                        x for x in ordered_db
                        if (x.get("is_rep") if sel_group == "★ 대표장비만" else _match_category_group(x.get("category", ""), sel_group))
                    ]
                    if not picker_items:
                        picker_items = ordered_db[:30]
                    picker_models = [x["model"] for x in picker_items]
                    picker_label_map = {x["model"]: _format_picker_label(x) for x in picker_items}

                    with ca2:
                        pick_model = st.selectbox(
                            f"투입 장비 검색 ({len(picker_models):,}종)",
                            picker_models,
                            index=0,
                            format_func=lambda m: picker_label_map.get(m, m),
                            key="eq_add_model_sel",
                        )
                    with ca3:
                        pick_zone = st.selectbox(
                            "검토 구역",
                            active_only_zones,
                            index=0 if active_only_zones else None,
                            placeholder="STEP 1 검토 구역 없음",
                            disabled=(not active_only_zones),
                            key="eq_add_zone_sel",
                        )
                    with ca4:
                        pick_out = st.selectbox("아웃리거 검토유무", ["미검토", "검토"], index=0, key="eq_add_out_sel")
                    with ca5:
                        if st.button(
                            "➕ 장비 추가",
                            type="primary",
                            disabled=(not active_only_zones or not pick_zone),
                            width="stretch",
                            key="eq_add_btn",
                        ):
                            nxt_cases = list(st.session_state.eq_cases_live) + [{
                                "model": pick_model,
                                "zone": pick_zone,
                                "payload_override": None,
                                "outrigger": pick_out,
                            }]
                            _commit_cases(nxt_cases, reset_widget=True)

                if not active_only_zones:
                    st.info("STEP 1에 등록된 검토 구역이 없습니다. STEP 1에서 구역을 추가해 주세요.")

                # 단일 통합 3단계 장비 테이블 구성 (입력열 + 자동판정열 1:1 동일 행 매칭!)
                results = [
                    evaluate_equipment_item(c, zones_by_name, equip_map, cmn)
                    for c in st.session_state.eq_cases_live
                ]
                mat_eval = evaluate_mat_bearing(results, zones_eval, cmn)

                all_model_names = [x["model"] for x in ordered_db]
                used_models = [c["model"] for c in st.session_state.eq_cases_live if c.get("model")]
                editor_model_opts = list(dict.fromkeys(all_model_names + used_models))

                editor_zone_opts = active_only_zones

                c_unified_rows = []
                for idx, (c, r) in enumerate(zip(st.session_state.eq_cases_live, results), start=1):
                    s1_lvl = "ok" if r["stage1_ok"] else ("muted" if r["stage1_text"] in ("-", "구역미검토") else "ng")
                    s2_lvl = "muted" if r["stage2_text"] in ("-", "지압검토(하단)", "구역미검토") else ("ok" if r["stage2_ok"] else "ng")
                    s3_lvl = "muted" if r["stage3_text"] in ("-", "지압검토(하단)", "구역미검토") else ("ok" if r["stage3_ok"] else "ng")
                    cat_spec_str = f"{r['category']} ({r['spec_text']})" if r["spec_text"] != "-" else r["category"]
                    s1_disp = r["stage1_text"] if r["weq_text"] == "-" else f"{r['weq_text']} → {r['stage1_text']}"
                    if "·" in str(r["stage2_text"]):
                        s2_disp = f"{'OK' if r['stage2_ok'] else 'NG'} (상{r['ratio_neg'] * 100:.0f}%·하{r['ratio_pos'] * 100:.0f}%)"
                    else:
                        s2_disp = r["stage2_text"]

                    c_unified_rows.append({
                        "_sel": False,
                        "no": idx,
                        "model": c["model"],
                        "cat_spec": cat_spec_str,
                        "zone": c["zone"] if c["zone"] in active_zone_set else "",
                        "payload_override": float(c["payload_override"]) if c.get("payload_override") is not None else None,
                        "weight_disp": f"{r['total_weight_kN']:.1f} ({r['self_weight_kN']:.1f}+{r['applied_payload_kN']:.1f})",
                        "outrigger": c["outrigger"],
                        "s1": _status_icon_text(s1_disp, s1_lvl),
                        "s1_lvl": s1_lvl,
                        "s2": _status_icon_text(s2_disp, s2_lvl),
                        "s2_lvl": s2_lvl,
                        "s3": _status_icon_text(r["stage3_text"], s3_lvl),
                        "s3_lvl": s3_lvl,
                        "final": _status_icon_text(r["final_status"], r["final_level"]),
                        "final_lvl": r["final_level"],
                    })

                if c_unified_rows:
                    with st.container(border=False, key="dw_step2_table_wrap"):
                        comp_case_records = _STEP2_TABLE_COMPONENT(
                            rows=c_unified_rows,
                            models=editor_model_opts,
                            zones=editor_zone_opts,
                            ver=int(st.session_state.eq_case_ver),
                            key=f"eq_case_unified_{st.session_state.eq_case_ver}",
                            default=None,
                        )

                    active_case_records = (
                        comp_case_records
                        if isinstance(comp_case_records, list) and len(comp_case_records) == len(c_unified_rows)
                        else c_unified_rows
                    )

                    new_case_inputs: List[Dict[str, Any]] = []
                    sel_case_idxs: List[int] = []
                    for idx, rec in enumerate(active_case_records):
                        if bool(rec.get("_sel", False)):
                            sel_case_idxs.append(idx)
                        pv = rec.get("payload_override")
                        if pv is None or pv == "" or (isinstance(pv, float) and pd.isna(pv)):
                            pv = None
                        else:
                            try:
                                pv = float(pv)
                            except (TypeError, ValueError):
                                pv = None
                        m_val = str(rec.get("model") or st.session_state.eq_cases_live[idx]["model"]).strip()
                        z_raw = rec.get("zone")
                        z_val = "" if (z_raw is None or (isinstance(z_raw, float) and pd.isna(z_raw))) else str(z_raw).strip()
                        if z_val not in active_zone_set:
                            z_val = ""
                        o_val = str(rec.get("outrigger") or "미검토").strip()
                        new_case_inputs.append({
                            "model": m_val,
                            "zone": z_val,
                            "payload_override": pv,
                            "outrigger": o_val,
                        })

                    if new_case_inputs != st.session_state.eq_cases_live:
                        _commit_cases(new_case_inputs)

                    cb1, cb_info = st.columns([1.45, 5.0])
                    with cb1:
                        cdel_lbl = f"🗑️ 선택 장비 삭제 ({len(sel_case_idxs)}건)" if sel_case_idxs else "🗑️ 선택 장비 삭제"
                        if st.button(cdel_lbl, disabled=(len(sel_case_idxs) == 0), width="stretch", key="eq_case_del_btn"):
                            rem_c = [c for i, c in enumerate(st.session_state.eq_cases_live) if i not in set(sel_case_idxs)]
                            _commit_cases(rem_c, reset_widget=True)
                    with cb_info:
                        has_zero_payload_non_fork = any(
                            r["db_payload_kN"] <= 0 and r["applied_payload_kN"] <= 0 and r["category"] != "지게차"
                            for r in results
                        )
                        extra_payload_tip = (
                            "  |  ⚠️ 기중기·굴착기 등 DB 기본적재가 0 kN(자체중량 기준)인 장비는 인양물·적재물 운행 시 **적재하중 조정** 열에 입력"
                            if has_zero_payload_non_fork
                            else ""
                        )
                        st.caption(f"💡 **흰색 셀** = 직접 입력·수정 (헤더 마우스 오버 시 설명 확인)  |  **음영·색상 셀(`No·종류·총 하중·검토결과`)** = 자동 조회·판정 결과{extra_payload_tip}")
                else:
                    st.info("현재 등록된 검토 장비가 없습니다. 상단 **[➕ 장비 추가]** 버튼으로 검토할 장비를 추가해 주세요.")


            # -----------------------------------------------------------------
            # STEP 3: 검토 결과 (1) 선택장비 단면 개요도 / 2) 산정근거 펼쳐보기)
            # -----------------------------------------------------------------
            st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)
            render_section_header(
                "검토 결과",
                right_badge="선택장비 단면 개요도 · 상세 산정근거",
                step_label="STEP 3",
            )
            with st.container(border=False, key="dw_step_box_3"):
                sel_res: Dict[str, Any] | None = None
                sel_zone: Dict[str, Any] | None = None

                # [소분류 1] 선택장비 단면 개요도
                if results:
                    case_labels = [
                        f"[No.{i+1}] {r['model']} ({r['category']} {r['spec_text']})  @  {r['zone']}  →  {r['final_status']}"
                        for i, r in enumerate(results)
                    ]
                    _cur_idx = st.session_state.get("eq_svg_sel", 0)
                    if not isinstance(_cur_idx, int) or _cur_idx < 0 or _cur_idx >= len(results):
                        _cur_idx = 0
                    _hdr_res = results[_cur_idx]
                    st.markdown(
                        f'<div class="dw-subsec-hdr">'
                        f'<span class="dw-subsec-title">1) 선택장비 단면 개요도</span>'
                        f'{_badge_html(_hdr_res["final_status"], _hdr_res["final_level"])}'
                        f'</div>',
                        unsafe_allow_html=True,
                    )
                    sel_idx = st.selectbox(
                        "상세 모식도를 확인할 검토 케이스 선택",
                        range(len(results)),
                        format_func=lambda i: case_labels[i],
                        key="eq_svg_sel",
                    )
                    sel_res = results[sel_idx]
                    sel_zone = zones_by_name.get(sel_res["zone"])
                    svg_code = render_equipment_svg(sel_res, sel_zone, cmn)
                    st.markdown(f'<div style="text-align:center; margin:0.4rem 0 0.6rem 0;">{svg_code}</div>', unsafe_allow_html=True)
                else:
                    st.markdown(
                        '<div class="dw-subsec-hdr">'
                        '<span class="dw-subsec-title">1) 선택장비 단면 개요도</span>'
                        '</div>',
                        unsafe_allow_html=True,
                    )
                    st.info("STEP 2에서 검토할 장비를 추가하면 단면 개요도와 상세 산정근거가 표시됩니다.")

                # [소분류 2] 산정근거 펼쳐보기 (장비운행 구조검토 / 지압강도 구조검토)
                st.markdown(
                    f'<hr class="dw-subsec-divider" />'
                    f'<div class="dw-subsec-hdr">'
                    f'<span class="dw-subsec-title">2) 산정근거 펼쳐보기</span>'
                    f'{_badge_html(mat_eval["status"], mat_eval["level"])}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                with st.expander("📐 장비운행 구조검토", expanded=False):
                    if sel_res is not None:
                        st.markdown(
                            _build_case_calc_sheet_html(sel_res, sel_zone, cmn),
                            unsafe_allow_html=True,
                        )
                    else:
                        st.info("STEP 2에서 검토할 장비를 추가하면 장비운행 구조검토 산정근거가 표시됩니다.")

                with st.expander("📐 지압강도 구조검토", expanded=False):
                    st.markdown(
                        _build_mat_bearing_sheet_html(mat_eval),
                        unsafe_allow_html=True,
                    )

        # 상단 1줄 콤팩트 헤더 (좌측 모듈명+KDS / 우측 검토 저장·불러오기)
        with header_slot:
            ModuleLayout.header(
                title="슬래브 장비 운행 구조검토",
                kds_caption="KDS 41 10 15 · KDS 14 20 20/22",
                right_actions=lambda: ModuleLayout.project_io_actions(
                    key_prefix="eq",
                    save_json_str=serialize_eq_project_json(st.session_state),
                    save_filename=build_eq_project_filename(st.session_state),
                    save_help="현재 기본정보·공통조건·검토구역·투입장비 목록·의견서 문구를 .json 파일로 저장합니다.",
                    parse_fn=parse_eq_project_json,
                    preview_fn=format_eq_project_preview,
                    pending_session_key="_eq_pending_project_payload",
                ),
                key="equip_load",
            )

        # =====================================================================
        # TAB 2: 대표장비 사용자 지정 & 1,422종 DB 관리
        # =====================================================================
        with tab2:
            render_section_header(
                "대표장비 사용자 지정 (원하는 장비 · 개수만큼 드롭다운 최상단 선배치)",
                right_badge=f"현재 대표지정: ★ {rep_count}종 / 전체 {len(ordered_db):,}종",
            )
            st.info(
                "💡 아래 표에서 **[★ 대표지정]** 체크박스를 선택/해제한 뒤 **'💾 대표장비 설정 저장'**을 누르면, "
                "원하는 장비를 원하는 개수만큼 `Tab 1` 드롭다운 최상단에 영구 반영합니다."
            )

            f_col1, f_col2, f_col3 = st.columns([2.0, 1.3, 1.0])
            with f_col1:
                q_search = st.text_input("장비형식명 · 제작사 검색", placeholder="예: 30D, 지게차, GR-250, KCP, 스카이차...", key="eq_db_search")
            with f_col2:
                all_cats = ["전체 종류"] + sorted({x["category"] for x in ordered_db if x.get("category")})
                q_cat = st.selectbox("장비 종류 필터", all_cats, key="eq_db_cat")
            with f_col3:
                only_rep = st.checkbox("★ 대표장비만 보기", value=False, key="eq_db_only_rep")

            filtered = []
            q_low = q_search.strip().lower()
            for item in ordered_db:
                if only_rep and not item.get("is_rep"):
                    continue
                if q_cat != "전체 종류" and item.get("category") != q_cat:
                    continue
                if q_low and (
                    q_low not in item["model"].lower()
                    and q_low not in item.get("category", "").lower()
                    and q_low not in item.get("maker", "").lower()
                ):
                    continue
                filtered.append(item)

            db_df = pd.DataFrame([
                {
                    "is_rep": bool(x.get("is_rep", False)),
                    "model": x["model"],
                    "category": x.get("category", ""),
                    "maker": x.get("maker", ""),
                    "spec": f"{x.get('spec', 0):g}{x.get('unit', '')}",
                    "weight_kg": int(round(x.get("weight_kg", 0))),
                    "gross_kg": int(round(x.get("gross_kg", 0))),
                    "wheelbase_mm": int(round(x.get("wheelbase_mm", 0))),
                    "track_mm": int(round(x.get("track_mm", 0))),
                    "source": x.get("source", ""),
                }
                for x in filtered
            ])

            edited_db_df = st.data_editor(
                db_df,
                width="stretch",
                hide_index=True,
                height=430,
                key="eq_db_editor",
                disabled=["model", "category", "maker", "spec", "weight_kg", "gross_kg", "wheelbase_mm", "track_mm", "source"],
                column_config={
                    "is_rep": st.column_config.CheckboxColumn("★ 대표지정", width="small"),
                    "model": st.column_config.TextColumn("장비형식명", width="medium"),
                    "category": st.column_config.TextColumn("종류", width="small"),
                    "maker": st.column_config.TextColumn("제작사", width="small"),
                    "spec": st.column_config.TextColumn("규격", width="small"),
                    "weight_kg": st.column_config.NumberColumn("자체중량(kg)", format="%d"),
                    "gross_kg": st.column_config.NumberColumn("총중량(kg)", format="%d"),
                    "wheelbase_mm": st.column_config.NumberColumn("축간거리(mm)", format="%d"),
                    "track_mm": st.column_config.NumberColumn("윤간너비(mm)", format="%d"),
                    "source": st.column_config.TextColumn("출처", width="small"),
                },
            )

            b_save, b_reset, _ = st.columns([1.4, 1.3, 3.0])
            with b_save:
                if st.button("💾 대표장비 설정 저장", type="primary", width="stretch", key="eq_save_rep_btn"):
                    def _save_reps(rep_ovr: Dict[str, bool], _customs: List[Dict[str, Any]]) -> None:
                        for _, row in edited_db_df.iterrows():
                            rep_ovr[str(row["model"])] = bool(row["is_rep"])
                    mutate_user_prefs(_save_reps)
                    st.toast("✅ 대표장비 설정이 저장되어 드롭다운 최상단에 반영되었습니다!", icon="⭐")
                    st.rerun()
            with b_reset:
                if st.button("↩️ 기본 29종으로 초기화", width="stretch", key="eq_reset_rep_btn"):
                    mutate_user_prefs(lambda rep_ovr, _c: rep_ovr.clear())
                    st.toast("↩️ 대표장비 설정을 기본 29종으로 복원했습니다.", icon="🔄")
                    st.rerun()

            with st.expander("➕ 현장 특수장비 신규 추가 (DB에 없는 장비 직접 등록)", expanded=False):
                with st.form("eq_custom_add_form", clear_on_submit=True):
                    cc1, cc2, cc3, cc4 = st.columns(4)
                    c_model = cc1.text_input("장비형식명 *", placeholder="예: 현장특수고소차 20m")
                    c_cat = cc2.selectbox("장비 종류", ["지게차", "고소작업대", "고소작업차", "카고크레인", "기중기", "굴착기", "콘크리트 펌프", "콘크리트 믹서트럭", "덤프트럭", "기타"])
                    c_spec = cc3.number_input("규격 수치", min_value=0.0, value=3.0, step=0.5)
                    c_unit = cc4.selectbox("규격 단위", ["ton", "㎥", "㎥/h", "m"])
                    cc5, cc6, cc7, cc8 = st.columns(4)
                    c_w = cc5.number_input("자체중량 (kg)", min_value=100, value=4500, step=100)
                    c_gw = cc6.number_input("총중량 (적재포함, kg)", min_value=100, value=7500, step=100)
                    c_wb = cc7.number_input("축간거리 Lw (mm)", min_value=500, value=1800, step=50)
                    c_tr = cc8.number_input("윤간너비 Bw (mm)", min_value=500, value=1100, step=50)
                    c_rep = st.checkbox("★ 등록 즉시 대표장비(드롭다운 최상단)로 지정", value=True)
                    if st.form_submit_button("신규 장비 DB 등록", type="primary"):
                        if not c_model.strip():
                            st.error("장비형식명을 입력해 주세요.")
                        elif c_model.strip() in equip_map:
                            st.error("이미 동일한 장비형식명이 DB에 존재합니다.")
                        elif float(c_gw) < float(c_w):
                            st.error("총중량(적재포함)은 자체중량 이상이어야 합니다.")
                        else:
                            upsert_custom_model(
                                {
                                    "model": c_model.strip(),
                                    "category": c_cat,
                                    "sub_category": "사용자 등록",
                                    "maker": "현장직접입력",
                                    "spec": float(c_spec),
                                    "unit": c_unit,
                                    "weight_kg": float(c_w),
                                    "gross_kg": float(c_gw),
                                    "length_mm": float(c_wb / 0.7),
                                    "width_mm": float(c_tr / 0.8),
                                    "wheelbase_mm": float(c_wb),
                                    "track_mm": float(c_tr),
                                    "source": "사용자추가",
                                    "is_rep": bool(c_rep),
                                },
                                set_rep=bool(c_rep),
                            )
                            st.toast(f"✅ '{c_model.strip()}' 신규 장비가 등록되었습니다!", icon="🚜")
                            st.rerun()

            custom_items = [x for x in ordered_db if x.get("is_custom") or x.get("source") == "사용자추가"]
            with st.expander(f"🛠️ 사용자 등록 특수장비 수정 · 삭제 관리 ({len(custom_items)}종)", expanded=False):
                if not custom_items:
                    st.caption("현재 사용자가 직접 추가한 특수장비가 없습니다.")
                else:
                    c_names = [x["model"] for x in custom_items]
                    sel_cm_name = st.selectbox("수정 또는 삭제할 사용자 장비 선택", c_names, key="eq_edit_custom_sel")
                    target_cm = next(x for x in custom_items if x["model"] == sel_cm_name)
                    ec1, ec2, ec3, ec4 = st.columns(4)
                    ed_w = ec1.number_input("자체중량 (kg)", min_value=100, value=int(round(target_cm["weight_kg"])), step=100, key=f"eq_ed_w_{sel_cm_name}")
                    ed_gw = ec2.number_input("총중량 (kg)", min_value=100, value=int(round(target_cm["gross_kg"])), step=100, key=f"eq_ed_gw_{sel_cm_name}")
                    ed_wb = ec3.number_input("축간거리 Lw (mm)", min_value=500, value=max(500, int(round(target_cm["wheelbase_mm"]))), step=50, key=f"eq_ed_wb_{sel_cm_name}")
                    ed_tr = ec4.number_input("윤간너비 Bw (mm)", min_value=500, value=max(500, int(round(target_cm["track_mm"]))), step=50, key=f"eq_ed_tr_{sel_cm_name}")
                    eb1, eb2, _ = st.columns([1.3, 1.3, 2.8])
                    with eb1:
                        if st.button("💾 수정사항 저장", type="primary", width="stretch", key=f"eq_btn_upd_cm_{sel_cm_name}"):
                            if float(ed_gw) < float(ed_w):
                                st.error("총중량은 자체중량 이상이어야 합니다.")
                            else:
                                upsert_custom_model(
                                    {
                                        **target_cm,
                                        "weight_kg": float(ed_w),
                                        "gross_kg": float(ed_gw),
                                        "length_mm": float(ed_wb / 0.7),
                                        "width_mm": float(ed_tr / 0.8),
                                        "wheelbase_mm": float(ed_wb),
                                        "track_mm": float(ed_tr),
                                    }
                                )
                                st.toast(f"✅ '{sel_cm_name}' 제원이 수정되었습니다.", icon="💾")
                                st.rerun()
                    with eb2:
                        if st.button("🗑️ 선택 장비 삭제", width="stretch", key=f"eq_btn_del_cm_{sel_cm_name}"):
                            delete_custom_model(sel_cm_name)
                            st.toast(f"🗑️ '{sel_cm_name}' 장비가 삭제되었습니다.", icon="🗑️")
                            st.rerun()

        # =====================================================================
        # TAB 3: 구조검토의견서(갑지) HTML 출력 & 관리자 모드 (원본 엑셀·보고서 편집)
        # =====================================================================
        with tab3:
            render_section_header(
                "구조검토의견서(갑지) 출력 및 관리자 모드",
                right_badge="의견서 상시출력 · 관리자 모드(원본 다운로드·보고서 편집)",
            )

            is_admin_unlocked = check_platform_admin_unlocked()
            if "eq_report_notes" not in st.session_state:
                st.session_state.eq_report_notes = default_opinion_notes_text(cmn["fck_min"])
            if "eq_report_slab_comment" not in st.session_state:
                st.session_state.eq_report_slab_comment = ""
            if "eq_notes_ver" not in st.session_state:
                st.session_state.eq_notes_ver = 0

            safe_site = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in proj["site_name"]).strip("_") or "현장"
            today_tag = datetime.now().strftime("%Y%m%d")

            # 상단 1줄 액션 바 슬롯 (아래 편집창 변경사항이 같은 리런에서 HTML 다운로드에 즉시 반영되도록 슬롯 분리)
            action_slot = st.container()

            # 관리자 모드 인증 시 보고서 유의사항·의견 편집 패널 표시
            if is_admin_unlocked:
                with st.expander("✏️ 보고서 문구 직접 편집 (관리자 모드 — 유의사항 · 종합의견)", expanded=True):
                    ec1, ec2 = st.columns([1.45, 1.0], gap="medium")
                    with ec1:
                        st.session_state.eq_report_notes = st.text_area(
                            "시공 및 장비 운행 시 필수 유의사항 (한 줄당 1개 항목 · ':' 앞은 굵게 자동 서식)",
                            value=st.session_state.eq_report_notes,
                            height=145,
                            key=f"eq_notes_editor_{st.session_state.eq_notes_ver}",
                        )
                    with ec2:
                        st.session_state.eq_report_slab_comment = st.text_area(
                            "중간층·지붕층 검토 의견 직접 수정 (비워두면 판정 결과에 따라 자동 생성)",
                            value=st.session_state.eq_report_slab_comment,
                            height=145,
                            placeholder="비워두면 기본 자동 의견 문구가 적용됩니다.",
                            key=f"eq_slab_cmt_editor_{st.session_state.eq_notes_ver}",
                        )
                    er1, er2 = st.columns([1.4, 4.6])
                    with er1:
                        if st.button("↩️ 기본 문구로 되돌리기", width="stretch", key="eq_notes_reset_btn"):
                            st.session_state.eq_report_notes = default_opinion_notes_text(cmn["fck_min"])
                            st.session_state.eq_report_slab_comment = ""
                            st.session_state.eq_notes_ver += 1
                            st.rerun()
                    with er2:
                        st.caption("💡 수정한 문구는 아래 **실시간 미리보기**와 상단 **HTML 의견서 다운로드**에 즉시 반영됩니다.")

            # [별첨] 단면 모식도 수록 케이스 자동 선정(구역별 지배 1건씩) + 사용자 추가 체크 UI
            if "eq_appx_extra" not in st.session_state:
                st.session_state.eq_appx_extra = set()
            if "eq_appx_excl" not in st.session_state:
                st.session_state.eq_appx_excl = set()
            if "eq_appx_ver" not in st.session_state:
                st.session_state.eq_appx_ver = 0

            gov_idxs = _pick_governing_case_indices(zones_eval, results)
            appendix_diagrams: List[Dict[str, Any]] = []

            if results:
                case_sigs = [(i, r["model"], r["zone"]) for i, r in enumerate(results)]
                with st.expander(
                    f"📐 [별첨] 단면 모식도 · 상세 산정근거 수록 케이스 선택 (기본: 구역별 지배 {len(gov_idxs)}건 자동 포함 · 추가 체크 가능)",
                    expanded=False,
                ):
                    qb1, qb2, qb3, qb_cap = st.columns([1.25, 1.15, 1.15, 2.85], gap="small")
                    with qb1:
                        if st.button("⭐ 구역별 지배만 (기본)", width="stretch", key="eq_appx_btn_gov"):
                            st.session_state.eq_appx_extra = set()
                            st.session_state.eq_appx_excl = set()
                            st.session_state.eq_appx_ver += 1
                            st.rerun()
                    with qb2:
                        if st.button("✅ 전체 케이스 수록", width="stretch", key="eq_appx_btn_all"):
                            st.session_state.eq_appx_extra = set(case_sigs)
                            st.session_state.eq_appx_excl = set()
                            st.session_state.eq_appx_ver += 1
                            st.rerun()
                    with qb3:
                        if st.button("⬜ 별첨 생략 (갑지만)", width="stretch", key="eq_appx_btn_none"):
                            st.session_state.eq_appx_extra = set()
                            st.session_state.eq_appx_excl = set(case_sigs)
                            st.session_state.eq_appx_ver += 1
                            st.rerun()
                    with qb_cap:
                        st.caption("💡 `★ 구역지배`는 각 부재(구역)에서 가장 불리한 대표 케이스입니다. 추가할 케이스를 체크하세요.")

                    chk_cols = st.columns(2 if len(results) >= 2 else 1, gap="small")
                    next_extra: set[tuple] = set()
                    next_excl: set[tuple] = set()
                    for i, r in enumerate(results):
                        sig = case_sigs[i]
                        is_gov = i in gov_idxs
                        default_on = (sig not in st.session_state.eq_appx_excl) if is_gov else (sig in st.session_state.eq_appx_extra)
                        spec_s = f" {r['spec_text']}" if r["spec_text"] != "-" else ""
                        gov_tag = "  ★ 구역지배" if is_gov else ""
                        lbl = f"[No.{i+1}] {r['model']} ({r['category']}{spec_s}) @ {r['zone'] or '구역미지정'} → {r['final_status']}{gov_tag}"
                        with chk_cols[i % len(chk_cols)]:
                            checked = st.checkbox(
                                lbl,
                                value=default_on,
                                key=f"eq_appx_chk_{st.session_state.eq_appx_ver}_{i}_{r['model']}_{r['zone']}",
                            )
                        if is_gov and not checked:
                            next_excl.add(sig)
                        elif (not is_gov) and checked:
                            next_extra.add(sig)

                        if checked:
                            z_obj = zones_by_name.get(r["zone"])
                            appendix_diagrams.append({
                                "no": i + 1,
                                "model": r["model"],
                                "category": r["category"],
                                "spec_text": r["spec_text"],
                                "zone": r["zone"] or "-",
                                "struct_type": r["struct_type"],
                                "final_status": r["final_status"],
                                "final_level": r["final_level"],
                                "is_governing": is_gov,
                                "svg_html": render_equipment_svg(r, z_obj, cmn),
                                "res": r,
                                "zone_obj": z_obj,
                            })
                    st.session_state.eq_appx_extra = next_extra
                    st.session_state.eq_appx_excl = next_excl

            html_doc = build_html_opinion_report(
                proj,
                cmn,
                zones_eval,
                results,
                mat_eval,
                custom_notes=st.session_state.eq_report_notes,
                custom_slab_comment=st.session_state.eq_report_slab_comment,
                appendix_diagrams=appendix_diagrams,
            )

            with action_slot:
                if not is_admin_unlocked:
                    c_html, c_code, c_go = st.columns([1.45, 1.35, 0.85], gap="small")
                    with c_html:
                        st.download_button(
                            label="🖨️ 구조검토의견서(갑지) HTML 다운로드",
                            data=html_doc.encode("utf-8"),
                            file_name=f"장비하중_구조검토의견서_{safe_site}_{today_tag}.html",
                            mime="text/html",
                            type="primary",
                            width="stretch",
                            key="eq_dl_html_btn",
                        )
                    with c_code:
                        sec_in = st.text_input(
                            "관리자 모드 보안 코드",
                            type="password",
                            label_visibility="collapsed",
                            placeholder="🔒 관리자 모드 보안 코드 (원본 엑셀 · 보고서 편집)",
                            max_chars=24,
                            key="eq_admin_code_input",
                        )
                    with c_go:
                        if st.button("🔓 관리자 모드 전환", width="stretch", key="eq_admin_unlock_btn"):
                            if verify_admin_security_code(sec_in):
                                unlock_admin_mode()
                                st.toast("🔓 관리자 모드 전환 완료 — 원본 엑셀 다운로드 및 보고서 편집이 활성화되었습니다.", icon="✅")
                                st.rerun()
                            else:
                                st.error("관리자 보안 코드가 일치하지 않습니다.")
                else:
                    xlsx_bytes = build_excel_workbook_bytes(proj, cmn, zones_eval, results, mat_eval)
                    c_html, c_xlsx, c_lock = st.columns([1.45, 1.35, 0.85], gap="small")
                    with c_html:
                        st.download_button(
                            label="🖨️ 구조검토의견서(갑지) HTML 다운로드",
                            data=html_doc.encode("utf-8"),
                            file_name=f"장비하중_구조검토의견서_{safe_site}_{today_tag}.html",
                            mime="text/html",
                            type="primary",
                            width="stretch",
                            key="eq_dl_html_btn",
                        )
                    with c_xlsx:
                        st.download_button(
                            label="📥 계산근거 원본 엑셀 (.xlsx)",
                            data=xlsx_bytes,
                            file_name=f"골조_장비하중_구조검토서_{safe_site}_{today_tag}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            type="primary",
                            width="stretch",
                            key="eq_dl_xlsx_btn",
                        )
                    with c_lock:
                        if st.button("🔒 관리자 종료", width="stretch", key="eq_relock_xlsx_btn"):
                            lock_admin_mode()
                            st.rerun()

            st.markdown('<div style="height:0.45rem;"></div>', unsafe_allow_html=True)
            n_appx_pages = len(appendix_diagrams)
            preview_height = min(max(1260 + len(results) * 45 + n_appx_pages * 560, 1500), 2600)
            appx_lbl = f" + 별첨 모식도·산정근거 {n_appx_pages}p" if n_appx_pages else ""
            with st.expander(f"👁️ 구조검토의견서(갑지{appx_lbl}) 실시간 미리보기", expanded=True):
                render_html_preview(html_doc, height=preview_height)

        # =====================================================================
        # TAB 4: KDS 산정기준 및 KS 배근 참고표
        # =====================================================================
        with tab4:
            render_section_header("3단계 구조검토 산정식 및 KDS 설계기준 근거", right_badge="KDS 41 · KDS 14")
            guide_rows = [
                {
                    "검토 단계 / 항목": "등가 여유하중 (Lavail) / 허용지내력 (qa)",
                    "적용 산정식": "공중 슬래브: Lavail = L + 0.75 × Drem | 기초(내수압): 허용지내력 qa (기본 50 kN/㎡, 사용자 수정)",
                    "설계기준 / 출처": "KDS 41 10 15 (1.2D + 1.6L)",
                    "구조역학적 근거": "미시공 잔여 고정하중(Drem)의 하중계수 비(1.2/1.6=0.75) 환산. 기초 구역은 지반 허용지내력(qa)으로 적용.",
                },
                {
                    "검토 단계 / 항목": "1차 판정 (보·기둥 여유 / 기초 지내력)",
                    "적용 산정식": "기초: (Lw+2h)(Bw+2h) 45°분산 ≤ qa | 무량판: Ls·Lg²/(2(Lg-Lw/2)) | RC라멘: MIN(A_girder, (Ls/0.75)·Lg/2)",
                    "설계기준 / 출처": "KDS 41 12 00 [3.4절]",
                    "구조역학적 근거": "공중 슬래브는 보·기둥 등가면적(J/S 시 하부전달 OK), 기초 구역은 두께 45° 하중분산에 의한 지반 접지압을 검증.",
                },
                {
                    "검토 단계 / 항목": "2차 판정 (슬래브 상·하부 휨강도)",
                    "적용 산정식": "중앙 하부(+M): +Mu ≤ φMn+ (MD+=wL²/14, Meq+=0.72M0) | 단부 상부(-M): -Mu ≤ φMn- (MD-=wL²/10, Meq-=MAX(0.385M0, 양스팬걸침))",
                    "설계기준 / 출처": "KDS 14 20 20 · 14 20 70 · 연속판 영향선",
                    "구조역학적 근거": "중앙 하부근(+Mu)과 내부지점 양 스팬 걸침을 포함한 단부 상부근(-Mu) 동시 검토 (무량판 주열대 MD+=0.041wL², MD-=0.085wL², Meq-=1.35Meq+).",
                },
                {
                    "검토 단계 / 항목": "3차 판정 (바퀴 펀칭 / 기초 바퀴지압·펀칭)",
                    "적용 산정식": "Vu = 1.6·Im·Pw ≤ φVc (기초 미전개 시 MIN(지압 0.65×0.85·fck·200², φVc) 적용, λs=√(2/(1+0.004d))≤1)",
                    "설계기준 / 출처": "KDS 14 20 20 · 14 20 22:2022",
                    "구조역학적 근거": "축 구성별 윤하중(20~45%) 및 후판 크기효과계수(λs) 반영. 기초 초기재령(5~10MPa) 운행 시 보수적 바퀴 지압·펀칭 동시 차단.",
                },
                {
                    "검토 단계 / 항목": "아웃리거 · 내수압 지압강도",
                    "적용 산정식": "P_out = 0.7·P | φPn = 0.65×0.85·fck·B² ≥ 1.6·P_out (기초 지압 NG 시 장비 최종판정 즉시 연동)",
                    "설계기준 / 출처": "KSH-GUIDANCE [B-M-9-2025] · KDS 14 20 20",
                    "구조역학적 근거": "기초 구역별 콘크리트 지압강도 개별 검증 및 공중 슬래브 아웃리거 전개 시 하부 J/S 기초까지 설치 필수 조건화.",
                },
            ]
            st.dataframe(pd.DataFrame(guide_rows), width="stretch", hide_index=True)

            st.markdown('<div style="height:0.6rem;"></div>', unsafe_allow_html=True)
            render_section_header(
                f"KS 표준 슬래브 주근 단면적(As) 및 대표 휨강도 φMn 참고표 (fck=24, 현재 fy={cmn['fy']:.0f} MPa 기준)",
                right_badge="KS D 3504",
            )
            ref_specs = [("D10", 200), ("D10", 150), ("D13", 200), ("D13", 150), ("D16", 200), ("D16", 150)]
            ref_rows = []
            for dia_s, sp_v in ref_specs:
                d_int = int(dia_s.replace("D", ""))
                as_v = KS_BAR_AREA_MM2[d_int] * (1000.0 / sp_v)
                row_d: Dict[str, Any] = {"배근 규격": f"{dia_s}@{sp_v}", "단위폭 철근량 As (mm²/m)": f"{as_v:,.0f}"}
                for hh in (150, 180, 250):
                    z_tmp = {"name": "ref", "active": "O", "struct_type": "RC라멘", "h_mm": hh, "fck": 24.0, "rebar_dia": dia_s, "rebar_spacing": sp_v, "Ls_m": 4.0, "Lg_m": 8.0, "live_load": 5.0, "D_rem": 0.0}
                    ev = evaluate_zone(z_tmp, cmn)
                    row_d[f"h={hh}mm φMn (kN·m/m)"] = f"{ev['phi_Mn']:.1f}"
                ref_rows.append(row_d)
            st.dataframe(pd.DataFrame(ref_rows), width="stretch", hide_index=True)

        ng_list = [r["final_status"] for r in results if str(r.get("final_status", "")).startswith("NG")]
        with st.sidebar:
            render_mini_helper("equip_load", title="장비운행 도우미", current_ng_statuses=ng_list)
