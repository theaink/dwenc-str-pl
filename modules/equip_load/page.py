"""[모듈 2] 골조 건설장비 운행 구조검토 — 통합 단일 테이블(입력+판정 일체형) UI."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any, Dict, List

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from core.auth import verify_admin_security_code
from core.theme import (
    render_input_panel_header,
    render_page_header,
    render_section_header,
    render_topbar,
)
from modules.equip_load.db import (
    load_equipment_db,
    load_user_prefs,
    save_user_prefs,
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
from modules.equip_load.report import (
    build_excel_workbook_bytes,
    build_html_opinion_report,
    default_opinion_notes_text,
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
    cls = {
        "ok": "badge-pass",
        "warn": "badge-warn",
        "ng": "badge-ng",
    }.get(level, "badge-ok")
    if level == "muted":
        return f'<span style="background:#f1f5f9; color:#475569; padding:3px 9px; border-radius:999px; font-weight:700; font-size:0.76rem;">{text}</span>'
    return f'<span class="{cls}">{text}</span>'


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
                min_value=15.0,
                max_value=40.0,
                value=float(cmn["fck_min"]),
                step=1.0,
                format="%.1f",
                key="eq_in_fck_min",
                help="장비 운행 시 최소 확보 콘크리트 양생강도",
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

    with st.container():
        ordered_db, equip_map = load_equipment_db()
        rep_count = sum(1 for x in ordered_db if x.get("is_rep"))
        cmn = st.session_state.eq_common
        proj = st.session_state.eq_project

        # 상단 1줄 슬림 헤더 슬롯 (결과 계산 후 OK/NG 요약 1줄 자동 채움)
        header_slot = st.container()

        tab1, tab2, tab3, tab4 = st.tabs([
            "1. 검토 입력 · 판정",
            f"2. 장비 DB 관리 ({len(ordered_db):,}종)",
            "3. 검토의견서 · 관리자 모드",
            "4. KDS 산정기준 · 배근표",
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

                # STEP 1 2행 고정 통합 헤더 정의 (각 열 width >= 50px, 합계 1,024px로 가로스크롤·리사이즈 꼬임 원천 차단)
                # (대분류명, CSS클래스, [(col_key, width_px, 2행표시명, 툴팁), ...])
                step1_groups = [
                    ("", "dw-gh-sel", [
                        ("_sel", 50, "선택", "삭제할 구역 행 선택"),
                    ]),
                    ("구역조건", "dw-gh-zone", [
                        ("name", 95, "구역명", "검토 대상 구역명 (직접 입력)"),
                        ("struct_type", 95, "구조형식", "기초(내수압포함) / RC라멘 / 무량판"),
                    ]),
                    ("슬래브조건", "dw-gh-slab", [
                        ("h_mm", 50, "두께", "슬래브 두께 h (mm)"),
                        ("fck", 54, "콘크리트 강도", "콘크리트 설계기준압축강도 fck (MPa)"),
                        ("rebar_dia", 54, "하부근 직경", "경간 중앙부 하부 주근 직경 (+M 정모멘트 저항)"),
                        ("rebar_spacing", 54, "하부근 간격", "경간 중앙부 하부 주근 간격 (mm)"),
                        ("top_rebar_dia", 54, "상부근 직경", "지점 단부 상부 주근 직경 (-M 부모멘트 저항)"),
                        ("top_rebar_spacing", 54, "상부근 간격", "지점 단부 상부 주근 간격 (mm)"),
                        ("Ls_m", 50, "단변길이", "슬래브 단변 스팬 Ls (m)"),
                        ("Lg_m", 50, "장변길이", "큰보/장변 스팬 Lg (m)"),
                    ]),
                    ("하중조건", "dw-gh-load", [
                        ("live_load", 52, "활하중", "설계 활하중 L (kN/㎡)"),
                        ("D_rem", 58, "잔여고정하중", "미시공 잔여 마감·토피하중 D (kN/㎡) — 총여유하중 Lavail = L + 0.75·D에 가산"),
                        ("D_add", 58, "추가적재하중", "기시공 마감·추가적재하중 D+ (골조단독=0, kN/㎡) — 2차 슬래브 휨 고정하중 wD에 가산"),
                    ]),
                    ("검토조건(자동)", "dw-gh-auto", [
                        ("out_lavail", 58, "총여유하중", "보·기둥 여유하중 Lavail = L + 0.75·D (kN/㎡)"),
                        ("out_phimn", 84, "휨 모멘트(상/하)", "단부 상부(-M) / 중앙 하부(+M) 설계 휨강도 φMn (kN·m/m)"),
                        ("out_phivc", 54, "펀칭", "슬래브 바퀴 펀칭전단강도 φVc (kN)"),
                    ]),
                ]
                col_w = {ck: w for _, _, cols in step1_groups for ck, w, _, _ in cols}

                gh_r1_html = []
                gh_r2_html = []
                num_groups = len(step1_groups)
                for g_idx, (g_label, g_cls, g_cols) in enumerate(step1_groups):
                    is_last_grp = g_idx == num_groups - 1
                    s_g = sum(w for _, w, _, _ in g_cols)
                    k_g = len(g_cols)
                    if is_last_grp:
                        # Glide Data Grid가 floor 잔여 픽셀(0~16px)을 마지막 열에 몰아주는 로직과 100% 일치
                        r1_style = f"flex:1 1 0px; min-width:{s_g}px;"
                    else:
                        r1_style = f"width:calc({s_g}px + {k_g} * var(--dw-grow)); min-width:{s_g}px;"
                    gh_r1_html.append(f'<div class="dw-gh-cell {g_cls}" style="{r1_style}">{g_label}</div>')

                    for c_idx, (_, w_c, c_lbl, c_tip) in enumerate(g_cols):
                        is_grp_end = (c_idx == k_g - 1) and (not is_last_grp)
                        is_last_col = is_last_grp and (c_idx == k_g - 1)
                        if is_last_col:
                            r2_style = f"flex:1 1 0px; min-width:{w_c}px;"
                        else:
                            r2_style = f"width:calc({w_c}px + var(--dw-grow)); min-width:{w_c}px;"
                        end_cls = " dw-gh-gend" if is_grp_end else ""
                        gh_r2_html.append(
                            f'<div class="dw-gh-sub {g_cls}{end_cls}" style="{r2_style}" title="{c_tip}">{c_lbl}</div>'
                        )

                # 키를 고정(구조 변경 시에만 ver 증가)해야 열 너비·스크롤이 수정 중에도 유지된다.
                z_df = pd.DataFrame(z_unified_rows)
                z_styled = z_df.style.set_properties(
                    subset=["out_lavail", "out_phimn", "out_phivc"],
                    **{"background-color": "#eef2f7", "color": "#0f274c", "font-weight": "700"},
                )
                def _cc(cfg: Dict[str, Any]) -> Dict[str, Any]:
                    """모든 STEP 1 데이터 셀을 헤더와 동일하게 가운데 정렬."""
                    cfg["alignment"] = "center"
                    return cfg

                with st.container(border=False, key="dw_step1_table_wrap"):
                    st.markdown(
                        f'<div class="dw-gh-2row"><div class="dw-gh-inner">'
                        f'<div class="dw-gh-r1">{"".join(gh_r1_html)}</div>'
                        f'<div class="dw-gh-r2">{"".join(gh_r2_html)}</div>'
                        f'</div></div>',
                        unsafe_allow_html=True,
                    )
                    edited_z_df = st.data_editor(
                        z_styled,
                        num_rows="fixed",
                        use_container_width=True,
                        hide_index=True,
                        key=f"eq_zone_unified_{st.session_state.eq_zone_ver}",
                        disabled=["out_lavail", "out_phimn", "out_phivc"],
                        column_config={
                            "_sel": _cc(st.column_config.CheckboxColumn("선택", width=col_w["_sel"])),
                            "name": _cc(st.column_config.TextColumn("구역명", width=col_w["name"])),
                            "struct_type": _cc(st.column_config.SelectboxColumn("구조형식", options=STRUCT_TYPES, width=col_w["struct_type"])),
                            "h_mm": _cc(st.column_config.NumberColumn("두께", min_value=100, max_value=2000, step=10, format="%d", width=col_w["h_mm"])),
                            "fck": _cc(st.column_config.NumberColumn("콘크리트 강도", min_value=15.0, max_value=80.0, step=1.0, format="%.1f", width=col_w["fck"])),
                            "rebar_dia": _cc(st.column_config.SelectboxColumn("하부근 직경", options=REBAR_DIAS, width=col_w["rebar_dia"])),
                            "rebar_spacing": _cc(st.column_config.NumberColumn("하부근 간격", min_value=50, max_value=600, step=25, format="%d", width=col_w["rebar_spacing"])),
                            "top_rebar_dia": _cc(st.column_config.SelectboxColumn("상부근 직경", options=REBAR_DIAS, width=col_w["top_rebar_dia"])),
                            "top_rebar_spacing": _cc(st.column_config.NumberColumn("상부근 간격", min_value=50, max_value=600, step=25, format="%d", width=col_w["top_rebar_spacing"])),
                            "Ls_m": _cc(st.column_config.NumberColumn("단변길이", min_value=0.0, max_value=20.0, step=0.1, format="%.1f", width=col_w["Ls_m"])),
                            "Lg_m": _cc(st.column_config.NumberColumn("장변길이", min_value=0.0, max_value=25.0, step=0.1, format="%.1f", width=col_w["Lg_m"])),
                            "live_load": _cc(st.column_config.NumberColumn("활하중", min_value=0.0, max_value=200.0, step=0.5, format="%.1f", width=col_w["live_load"])),
                            "D_rem": _cc(st.column_config.NumberColumn("잔여고정하중", min_value=0.0, max_value=50.0, step=0.5, format="%.1f", width=col_w["D_rem"])),
                            "D_add": _cc(st.column_config.NumberColumn("추가적재하중", min_value=0.0, max_value=50.0, step=0.5, format="%.1f", width=col_w["D_add"])),
                            "out_lavail": _cc(st.column_config.TextColumn("총여유하중", width=col_w["out_lavail"])),
                            "out_phimn": _cc(st.column_config.TextColumn("휨 모멘트(상/하)", width=col_w["out_phimn"])),
                            "out_phivc": _cc(st.column_config.TextColumn("펀칭", width=col_w["out_phivc"])),
                        },
                    )

                new_zone_inputs: List[Dict[str, Any]] = []
                sel_zone_idxs: List[int] = []
                for idx, rec in enumerate(edited_z_df.to_dict("records")):
                    if bool(rec.get("_sel", False)):
                        sel_zone_idxs.append(idx)
                    raw_nm = rec.get("name")
                    nm = f"구역 {idx+1}" if (raw_nm is None or pd.isna(raw_nm) or not str(raw_nm).strip()) else str(raw_nm).strip()
                    b_dia = str(rec.get("rebar_dia") or "D13").strip()
                    b_sp = int(round(_num_or_default(rec.get("rebar_spacing"), 200.0)))
                    t_dia = str(rec.get("top_rebar_dia") or b_dia).strip()
                    t_sp = int(round(_num_or_default(rec.get("top_rebar_spacing"), float(b_sp))))
                    new_zone_inputs.append({
                        "name": nm,
                        "active": "O",
                        "struct_type": str(rec.get("struct_type") or "RC라멘").strip(),
                        "h_mm": int(round(_num_or_default(rec.get("h_mm"), 180.0))),
                        "fck": _num_or_default(rec.get("fck"), 24.0),
                        "rebar_dia": b_dia,
                        "rebar_spacing": b_sp,
                        "top_rebar_dia": t_dia,
                        "top_rebar_spacing": t_sp,
                        "Ls_m": _num_or_default(rec.get("Ls_m"), 4.2),
                        "Lg_m": _num_or_default(rec.get("Lg_m"), 8.4),
                        "live_load": _num_or_default(rec.get("live_load"), 5.0),
                        "D_rem": _num_or_default(rec.get("D_rem"), 0.0),
                        "D_add": _num_or_default(rec.get("D_add"), 0.0),
                    })

                if new_zone_inputs != st.session_state.eq_zones_live:
                    _commit_zones(new_zone_inputs)

                zb1, zb2, zb_info = st.columns([1.15, 1.35, 4.0])
                with zb1:
                    if st.button("➕ 구역 행 추가", use_container_width=True, key="eq_zone_add_btn"):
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
                    if st.button(zdel_lbl, disabled=(len(sel_zone_idxs) == 0), use_container_width=True, key="eq_zone_del_btn"):
                        rem = [z for i, z in enumerate(st.session_state.eq_zones_live) if i not in set(sel_zone_idxs)]
                        if not rem:
                            st.warning("최소 1개 이상의 구역이 필요합니다.")
                        else:
                            _commit_zones(rem, reset_widget=True)
                with zb_info:
                    st.caption("💡 **흰색 셀** = 직접 입력·수정 (헤더 마우스 오버 시 단위 확인)  |  **연회색 셀(`검토조건·자동`)** = 자동 계산 결과 (수정 불가)")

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
                    ca1, ca2, ca3, ca4, ca5 = st.columns([1.25, 2.55, 1.45, 0.85, 0.95])
                    with ca1:
                        sel_group = st.selectbox("장비 종류 필터", cat_groups, index=0, key="eq_cat_group_sel")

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
                            f"투입 장비 검색·선택 ({len(picker_models):,}종)",
                            picker_models,
                            index=0,
                            format_func=lambda m: picker_label_map.get(m, m),
                            key="eq_add_model_sel",
                        )
                    with ca3:
                        pick_zone = st.selectbox(
                            "투입 검토 구역",
                            active_only_zones,
                            index=0 if active_only_zones else None,
                            placeholder="STEP 1 검토 구역 없음",
                            disabled=(not active_only_zones),
                            key="eq_add_zone_sel",
                        )
                    with ca4:
                        pick_out = st.selectbox("아웃리거", ["미검토", "검토"], index=0, key="eq_add_out_sel")
                    with ca5:
                        st.markdown('<div style="height:26px;"></div>', unsafe_allow_html=True)
                        if st.button(
                            "➕ 장비 추가",
                            type="primary",
                            disabled=(not active_only_zones or not pick_zone),
                            use_container_width=True,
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
                    st.info("STEP 1에서 검토 대상(`O`)으로 설정된 구역이 없습니다. STEP 1에 구역을 입력하고 `검토 = O`로 지정하면 선택지가 표시됩니다.")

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
                    s2_disp = r["stage2_text"]

                    c_unified_rows.append({
                        "_sel": False,
                        "no": idx,
                        "model": c["model"],
                        "cat_spec": cat_spec_str,
                        "zone": c["zone"] if c["zone"] in active_zone_set else None,
                        "payload_override": float(c["payload_override"]) if c.get("payload_override") is not None else None,
                        "weight_disp": f"{r['total_weight_kN']:.1f} ({r['self_weight_kN']:.1f}+{r['applied_payload_kN']:.1f})",
                        "outrigger": c["outrigger"],
                        "s1": _status_icon_text(s1_disp, s1_lvl),
                        "s2": _status_icon_text(s2_disp, s2_lvl),
                        "s3": _status_icon_text(r["stage3_text"], s3_lvl),
                        "final": _status_icon_text(r["final_status"], r["final_level"]),
                    })

                if c_unified_rows:
                    c_df = pd.DataFrame(c_unified_rows)
                    # 적재조정 열이 전부 비어 있어도 float 유지 (dtype 변동 → 위젯 재생성 → 열 너비 초기화 방지)
                    c_df["payload_override"] = pd.to_numeric(c_df["payload_override"], errors="coerce").astype("float64")
                    c_styled = (
                        c_df.style
                        .set_properties(
                            subset=["no", "cat_spec", "weight_disp"],
                            **{"background-color": "#eef2f7", "color": "#334155", "font-weight": "600"},
                        )
                        .map(_style_status_cell, subset=["s1", "s2", "s3", "final"])
                    )
                    edited_c_df = st.data_editor(
                        c_styled,
                        num_rows="fixed",
                        use_container_width=True,
                        hide_index=True,
                        key=f"eq_case_unified_{st.session_state.eq_case_ver}",
                        disabled=["no", "cat_spec", "weight_disp", "s1", "s2", "s3", "final"],
                        column_config={
                            "_sel": st.column_config.CheckboxColumn("선택", width=40),
                            "no": st.column_config.NumberColumn("No", width=40, format="%d"),
                            "model": st.column_config.SelectboxColumn("장비형식명 ✏️", options=editor_model_opts, width=160),
                            "cat_spec": st.column_config.TextColumn("종류 · 규격", width=165),
                            "zone": st.column_config.SelectboxColumn("검토 구역 ✏️", options=editor_zone_opts, width=170),
                            "payload_override": st.column_config.NumberColumn(
                                "적재조정(kN) ✏️",
                                width=110,
                                min_value=0.0,
                                max_value=5000.0,
                                step=1.0,
                                format="%.1f",
                                help="비워두면 공식 DB 적재하중이 자동 적용됩니다. 감량 운행 검토 시 직접 숫자를 입력하세요.",
                            ),
                            "weight_disp": st.column_config.TextColumn("총중량 P (자체+적재)", width=150),
                            "outrigger": st.column_config.SelectboxColumn("아웃리거 ✏️", options=["미검토", "검토"], width=90),
                            "s1": st.column_config.TextColumn("1차 (보·기둥)", width=170),
                            "s2": st.column_config.TextColumn("2차 휨 (하부·상부)", width=170),
                            "s3": st.column_config.TextColumn("3차 (펀칭)", width=170),
                            "final": st.column_config.TextColumn("최종 종합 판정", width=170),
                        },
                    )

                    new_case_inputs: List[Dict[str, Any]] = []
                    sel_case_idxs: List[int] = []
                    for idx, rec in enumerate(edited_c_df.to_dict("records")):
                        if bool(rec.get("_sel", False)):
                            sel_case_idxs.append(idx)
                        pv = rec.get("payload_override")
                        if pv is not None and pd.isna(pv):
                            pv = None
                        elif pv is not None:
                            pv = float(pv)
                        m_val = str(rec.get("model") or st.session_state.eq_cases_live[idx]["model"]).strip()
                        z_raw = rec.get("zone")
                        z_val = "" if (z_raw is None or pd.isna(z_raw)) else str(z_raw).strip()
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
                        if st.button(cdel_lbl, disabled=(len(sel_case_idxs) == 0), use_container_width=True, key="eq_case_del_btn"):
                            rem_c = [c for i, c in enumerate(st.session_state.eq_cases_live) if i not in set(sel_case_idxs)]
                            _commit_cases(rem_c, reset_widget=True)
                    with cb_info:
                        st.caption("💡 **흰색 셀(`✏️`)** = 직접 입력·수정  |  **음영 셀(`종류·총중량·1·2·3차·최종`)** = 자동 조회·판정 결과 (수정 불가)")
                else:
                    st.info("현재 등록된 검토 장비가 없습니다. 상단 **[➕ 장비 추가]** 버튼으로 검토할 장비를 추가해 주세요.")


            # -----------------------------------------------------------------
            # STEP 3: 선택 장비 SVG 단면 모식도 + 계산근거 + 내수압 지압검토
            # -----------------------------------------------------------------
            if results:
                st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)
                render_section_header(
                    "검토 장비 개요도",
                    right_badge="실시간 SVG 시각화",
                    step_label="STEP 3",
                )
                with st.container(border=False, key="dw_step_box_3"):
                    case_labels = [
                        f"[No.{i+1}] {r['model']} ({r['category']} {r['spec_text']})  @  {r['zone']}  →  {r['final_status']}"
                        for i, r in enumerate(results)
                    ]
                    sel_idx = st.selectbox(
                        "상세 모식도를 확인할 검토 케이스 선택",
                        range(len(results)),
                        format_func=lambda i: case_labels[i],
                        key="eq_svg_sel",
                    )
                    sel_res = results[sel_idx]
                    sel_zone = zones_by_name.get(sel_res["zone"])
                    svg_code = render_equipment_svg(sel_res, sel_zone, cmn)
                    st.markdown(f'<div style="text-align:center; margin:0.4rem 0 0.8rem 0;">{svg_code}</div>', unsafe_allow_html=True)

                    with st.expander("📐 선택 케이스 KDS 3단계 상세 산정근거 펼쳐보기", expanded=False):
                        _s1_lv = "ok" if sel_res["stage1_ok"] else ("muted" if sel_res["stage1_text"] in ("-", "구역미검토") else "ng")
                        _s2p_txt = sel_res.get("stage2_pos_text", "-")
                        _s2n_txt = sel_res.get("stage2_neg_text", "-")
                        _s2p_lv = "muted" if _s2p_txt in ("-", "지압검토(하단)", "구역미검토") else ("ok" if sel_res.get("pos_ok") else "ng")
                        _s2n_lv = "muted" if _s2n_txt in ("-", "지압검토(하단)", "구역미검토") else ("ok" if sel_res.get("neg_ok") else "ng")
                        _s3_lv = "muted" if sel_res["stage3_text"] in ("-", "지압검토(하단)", "구역미검토") else ("ok" if sel_res["stage3_ok"] else "ng")
                        _rebar_bot = sel_zone.get("rebar_text", "-") if sel_zone else "-"
                        _rebar_top = sel_zone.get("top_rebar_text", "-") if sel_zone else "-"
                        st.markdown(
                            f'<ul class="dw-calc-list">'
                            f'<li><span class="dw-calc-label">• 장비 제원:</span> '
                            f'<span class="dw-val-strong">{sel_res["model"]}</span> ({sel_res["category"]}, {sel_res["spec_text"]}) — '
                            f'자체중량 <span class="dw-val-chip">{sel_res["self_weight_kN"]:.1f} kN</span> + '
                            f'적재 <span class="dw-val-chip">{sel_res["applied_payload_kN"]:.1f} kN</span> = '
                            f'<b>운행 총중량</b> <span class="dw-val-strong">P = {sel_res["total_weight_kN"]:.1f} kN</span>, '
                            f'동적하중 <span class="dw-val-chip">Im·P = {sel_res["total_weight_kN"] * cmn["Im"]:.1f} kN</span>, '
                            f'축간 <span class="dw-val-chip">Lw = {sel_res["Lw_m"]:.2f} m</span>, '
                            f'윤간 <span class="dw-val-chip">Bw = {sel_res["Bw_m"]:.2f} m</span></li>'
                            f'<li><span class="dw-calc-label">• 1차 검토 (보·기둥 여유하중):</span> '
                            f'{_badge_html(sel_res["stage1_text"], _s1_lv)} '
                            f'(등가분담면적 <span class="dw-val-chip">Aeq = {sel_res["A_eq"]:.2f} ㎡</span>, '
                            f'등가 등분포 <span class="dw-val-chip">weq = {sel_res["weq_text"]} kN/㎡</span>)</li>'
                            f'<li><span class="dw-calc-label">• 2차-① 경간 중앙 하부휨 (+M, 정모멘트):</span> '
                            f'유효스팬 <span class="dw-val-chip">Leff = {sel_res["L_eff"]:.2f} m</span> → '
                            f'<span class="dw-val-chip">MD+ = {sel_res.get("MD_pos", 0):.2f}</span>, '
                            f'<span class="dw-val-chip">Meq+ = {sel_res.get("Meq_pos", 0):.2f}</span> → '
                            f'<span class="dw-val-strong">+Mu = {sel_res.get("Mu_pos", 0):.1f} kN·m/m</span> vs '
                            f'중앙 하부근(<span class="dw-val-chip">{_rebar_bot}</span>) '
                            f'<span class="dw-val-strong">φMn+ = {sel_res.get("phi_Mn_pos", 0):.1f} kN·m/m</span> → '
                            f'{_badge_html(_s2p_txt, _s2p_lv)}</li>'
                            f'<li><span class="dw-calc-label">• 2차-② 지점 단부 상부휨 (-M, 부모멘트):</span> '
                            f'<span class="dw-val-chip">MD- = {sel_res.get("MD_neg", 0):.2f}</span>, '
                            f'<span class="dw-val-chip">Meq- = {sel_res.get("Meq_neg", 0):.2f}</span> → '
                            f'<span class="dw-val-strong">-Mu = {sel_res.get("Mu_neg", 0):.1f} kN·m/m</span> vs '
                            f'단부 상부근(<span class="dw-val-chip">{_rebar_top}</span>) '
                            f'<span class="dw-val-strong">φMn- = {sel_res.get("phi_Mn_neg", 0):.1f} kN·m/m</span> → '
                            f'{_badge_html(_s2n_txt, _s2n_lv)} '
                            f'<span style="color:#475569; font-weight:700;">(지배 단면: {sel_res.get("stage2_gov", "-")})</span></li>'
                            f'<li><span class="dw-calc-label">• 3차 검토 (바퀴 펀칭전단):</span> '
                            f'최대 바퀴하중 <span class="dw-val-chip">Pw = {sel_res.get("Pw", 0.0):.1f} kN</span> → '
                            f'계수전단 <span class="dw-val-strong">Vu = 1.6 × Im × Pw = {sel_res["Vu"]:.1f} kN</span> vs '
                            f'<span class="dw-val-strong">φVc = {sel_res["phi_Vc"]:,.1f} kN</span> → '
                            f'{_badge_html(sel_res["stage3_text"], _s3_lv)}</li>'
                            f'<li><span class="dw-calc-label">• 최종 판정:</span> '
                            f'{_badge_html(sel_res["final_status"], sel_res["final_level"])}</li>'
                            f'</ul>',
                            unsafe_allow_html=True,
                        )

            st.markdown(
                f'<div class="status-card" style="margin-top:0.6rem;">'
                f'<h4>기초(내수압포함) 아웃리거 지압강도 자동 검토 (KDS 14 20 20) {_badge_html(mat_eval["status"], mat_eval["level"])}</h4>'
                f'<ul>'
                f'<li><b>최대 아웃리거 축하중 (Pmax):</b> {mat_eval["P_max"]:.1f} kN &nbsp;→&nbsp; <b>계수 집중하중 (Pu = 1.6·Pmax):</b> {mat_eval["Pu"]:,.1f} kN</li>'
                f'<li><b>지압강도 식:</b> φPn = 0.65 × 0.85 × fck × {mat_eval["B_mm"]}² / 1000 = <b>{mat_eval["coeff"]:,.1f}·fck</b> ≥ Pu ({mat_eval["Pu"]:,.1f} kN) &nbsp;→&nbsp; <b>요구강도 fck ≥ {mat_eval["fck_req"]:.2f} MPa</b> (적용 내수압 fck = {mat_eval["fck_mat"]:.1f} MPa)</li>'
                f'</ul></div>',
                unsafe_allow_html=True,
            )

        # 상단 1줄 슬림 헤더 요약 (기존 KPI 카드 4개 대체 — 모든 핵심 수치를 1줄로 간결하게 표시)
        ok_cnt = sum(1 for r in results if r["final_status"].startswith("OK"))
        cond_cnt = sum(1 for r in results if r["final_status"].startswith("조건부"))
        ng_cnt = sum(1 for r in results if r["final_status"].startswith("NG"))
        active_z_cnt = sum(1 for z in zones_eval if z["is_active"])
        mat_chip = f"지압 fck≥{mat_eval['fck_req']:.2f}" if mat_eval["P_max"] > 0 else "지압 미전개"
        with header_slot:
            st.markdown(
                f'<div class="dw-slim-header">'
                f'<div><span class="dw-slim-title">골조 건설장비 운행 구조검토</span>'
                f'<span class="dw-slim-sub">KDS 41 10 15 · KDS 14 20 20/22</span></div>'
                f'<div class="dw-slim-summary">'
                f'<span>구역 {active_z_cnt} · 장비 {len(results)}건</span>'
                f'<span class="dw-sum-sep">|</span>'
                f'<span class="dw-sum-ok">OK {ok_cnt}</span>'
                f'<span class="dw-sum-sep">/</span>'
                f'<span class="dw-sum-warn">조건부 {cond_cnt}</span>'
                f'<span class="dw-sum-sep">/</span>'
                f'<span class="{"dw-sum-ng" if ng_cnt else ""}">NG {ng_cnt}</span>'
                f'<span class="dw-sum-sep">|</span>'
                f'<span>J/S: {js_badge}</span>'
                f'<span class="dw-sum-sep">|</span>'
                f'<span>{mat_chip}</span>'
                f'</div></div>',
                unsafe_allow_html=True,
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
                use_container_width=True,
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
                if st.button("💾 대표장비 설정 저장", type="primary", use_container_width=True, key="eq_save_rep_btn"):
                    prefs = load_user_prefs()
                    rep_ovr = dict(prefs.get("rep_overrides", {}))
                    for _, row in edited_db_df.iterrows():
                        rep_ovr[str(row["model"])] = bool(row["is_rep"])
                    save_user_prefs(rep_ovr, prefs.get("custom_models", []))
                    st.toast("✅ 대표장비 설정이 저장되어 드롭다운 최상단에 반영되었습니다!", icon="⭐")
                    st.rerun()
            with b_reset:
                if st.button("↩️ 기본 29종으로 초기화", use_container_width=True, key="eq_reset_rep_btn"):
                    prefs = load_user_prefs()
                    save_user_prefs({}, prefs.get("custom_models", []))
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
                        else:
                            prefs = load_user_prefs()
                            customs = list(prefs.get("custom_models", []))
                            customs.append({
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
                            })
                            rep_ovr = dict(prefs.get("rep_overrides", {}))
                            rep_ovr[c_model.strip()] = bool(c_rep)
                            save_user_prefs(rep_ovr, customs)
                            st.toast(f"✅ '{c_model.strip()}' 신규 장비가 등록되었습니다!", icon="🚜")
                            st.rerun()

        # =====================================================================
        # TAB 3: 구조검토의견서(갑지) HTML 출력 & 관리자 모드 (원본 엑셀·보고서 편집)
        # =====================================================================
        with tab3:
            render_section_header(
                "구조검토의견서(갑지) 출력 및 관리자 모드",
                right_badge="의견서 상시출력 · 관리자 모드(원본 다운로드·보고서 편집)",
            )

            is_admin_unlocked = bool(
                st.session_state.get("excel_export_unlocked", False)
                or st.session_state.get("precision_unlocked", False)
            )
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
                        if st.button("↩️ 기본 문구로 되돌리기", use_container_width=True, key="eq_notes_reset_btn"):
                            st.session_state.eq_report_notes = default_opinion_notes_text(cmn["fck_min"])
                            st.session_state.eq_report_slab_comment = ""
                            st.session_state.eq_notes_ver += 1
                            st.rerun()
                    with er2:
                        st.caption("💡 수정한 문구는 아래 **실시간 미리보기**와 상단 **HTML 의견서 다운로드**에 즉시 반영됩니다.")

            rep_svg = ""
            if results:
                ng_first = next((r for r in results if r["final_level"] == "ng"), results[0])
                rep_svg = render_equipment_svg(ng_first, zones_by_name.get(ng_first["zone"]), cmn)

            html_doc = build_html_opinion_report(
                proj,
                cmn,
                zones_eval,
                results,
                mat_eval,
                svg_html=rep_svg,
                custom_notes=st.session_state.eq_report_notes,
                custom_slab_comment=st.session_state.eq_report_slab_comment,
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
                            use_container_width=True,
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
                        if st.button("🔓 관리자 모드 전환", use_container_width=True, key="eq_admin_unlock_btn"):
                            if verify_admin_security_code(sec_in):
                                st.session_state.excel_export_unlocked = True
                                st.session_state.precision_unlocked = True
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
                            use_container_width=True,
                            key="eq_dl_html_btn",
                        )
                    with c_xlsx:
                        st.download_button(
                            label="📥 계산근거 원본 엑셀 (.xlsx)",
                            data=xlsx_bytes,
                            file_name=f"골조_장비하중_구조검토서_{safe_site}_{today_tag}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            type="primary",
                            use_container_width=True,
                            key="eq_dl_xlsx_btn",
                        )
                    with c_lock:
                        if st.button("🔒 관리자 종료", use_container_width=True, key="eq_relock_xlsx_btn"):
                            st.session_state.excel_export_unlocked = False
                            st.session_state.precision_unlocked = False
                            st.rerun()

            st.markdown('<div style="height:0.45rem;"></div>', unsafe_allow_html=True)
            preview_height = min(max(1480 + len(results) * 50, 1550), 2400)
            with st.expander("👁️ 구조검토의견서(갑지) 실시간 미리보기", expanded=True):
                components.html(html_doc, height=preview_height, scrolling=True)

        # =====================================================================
        # TAB 4: KDS 산정기준 및 KS 배근 참고표
        # =====================================================================
        with tab4:
            render_section_header("3단계 구조검토 산정식 및 KDS 설계기준 근거", right_badge="KDS 41 · KDS 14")
            guide_rows = [
                {
                    "검토 단계 / 항목": "등가 여유하중 (Lavail)",
                    "적용 산정식": "Lavail = L + 0.75 × Drem (내수압: 지내력 50 kN/㎡)",
                    "설계기준 / 출처": "KDS 41 10 15 (1.2D + 1.6L)",
                    "구조역학적 근거": "미시공 잔여 고정하중(Drem)의 하중계수 1.2와 장비 시공하중 1.6의 비(1.2/1.6=0.75)로 환산.",
                },
                {
                    "검토 단계 / 항목": "1차 판정 (보·기둥 여유)",
                    "적용 산정식": "무량판: Lg³/(2(Lg-Lw/2)) | RC라멘: MIN(A_girder, (Ls/0.75)·Lg/2) | J/S 보강 시: 하부전달 OK",
                    "설계기준 / 출처": "KDS 41 12 00 [3.4절]",
                    "구조역학적 근거": "큰보 휨 등가면적 및 RC라멘 작은보 횡분배(75%)를 반영해 작은보 단독 과하중까지 동시 검증.",
                },
                {
                    "검토 단계 / 항목": "2차 판정 (슬래브 상·하부 휨강도)",
                    "적용 산정식": "중앙 하부(+M): +Mu ≤ φMn+ (MD+=wL²/14, Meq+=0.72M0) | 단부 상부(-M): -Mu ≤ φMn- (MD-=wL²/10, Meq-=0.38M0)",
                    "설계기준 / 출처": "KDS 14 20 20 · 연속판 영향선 엄밀해",
                    "구조역학적 근거": "경간 중앙 하부근(+Mu)과 지점 단부 상부근(-Mu)을 동시 검토하여 불리한 단면으로 판정 (무량판 MD-=0.065wL², Meq-=0.65Meq+).",
                },
                {
                    "검토 단계 / 항목": "3차 판정 (슬래브 바퀴 펀칭)",
                    "적용 산정식": "Vu = 1.6 × Im × Pw ≤ φVc = 0.75×0.33√fck·bo·d (지게차 Pw=0.45P, 일반 0.25P)",
                    "설계기준 / 출처": "KDS 14 20 22 (2방향 펀칭전단)",
                    "구조역학적 근거": "지게차 적재 시 앞바퀴 집중하중(바퀴당 45%)과 접지면 200×200mm 기준 국부 펀칭파괴 차단.",
                },
                {
                    "검토 단계 / 항목": "아웃리거 · 내수압 지압강도",
                    "적용 산정식": "P_out = 0.7·P | φPn = 0.65×0.85·fck·B² ≥ 1.6·P_out",
                    "설계기준 / 출처": "KSH-GUIDANCE [B-M-9-2025] · KDS 14 20 20",
                    "구조역학적 근거": "내수압 슬래브 지압강도 검증, 중간층·지붕층 아웃리거 전개 시 하부 J/S 기초까지 설치 필수 조건화.",
                },
            ]
            st.dataframe(pd.DataFrame(guide_rows), use_container_width=True, hide_index=True)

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
            st.dataframe(pd.DataFrame(ref_rows), use_container_width=True, hide_index=True)
