"""골조 건설장비 운행 3단계 구조검토 계산 엔진 (KDS 41 10 15 / 12 00 / KDS 14 20 20·22).

2차 슬래브 휨강도 검토 시 실제 배근과 동일하게:
- 2차-① 경간 중앙부 정모멘트 (+Mu <= φMn+, 중앙 하부근)
- 2차-② 지점 단부 부모멘트   (-Mu <= φMn-, 단부 상부근)
을 동시 검토하여 더 불리한(지배하는) 단면으로 자동 판정합니다.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

KS_BAR_AREA_MM2: Dict[int, float] = {
    10: 71.33,
    13: 126.7,
    16: 198.6,
    19: 286.5,
    22: 387.1,
    25: 506.7,
}

STRUCT_TYPES = ["기초(내수압포함)", "RC라멘", "무량판"]
JS_MODES = ["미보강", "보 중앙 J/S", "슬래브 직하부 J/S"]
REBAR_DIAS = ["D10", "D13", "D16", "D19", "D22", "D25"]

CRAWLER_TRACK_ZERO_CATS = {
    "굴삭기",
    "굴착기",
    "불도저",
    "천공기",
    "항타 및 항발기",
    "항타항발기",
    "아스팔트 피니셔",
    "아.피니셔",
    "콘크리트 피니셔",
    "노면파쇄기",
    "쇄석기",
}


def classify_wheel_load_factor(
    category: str,
    sub_category: str,
    total_p_kn: float,
    track_mm: float,
) -> tuple[float, str]:
    """장비 제원(차종·세부구분·총중량·윤거) 기반 축 구성 및 최대 윤하중 분배율(Pw/P) 산정."""
    cat = str(category or "").strip()
    sub = str(sub_category or "").strip()
    if cat == "지게차":
        return 0.45, "2축 전륜집중 (45%)"
    if cat == "고소작업대":
        return 0.40, "소형2축 편심 (40%)"
    is_crawler = ("크로울러" in sub) or ("크롤러" in sub) or (cat in CRAWLER_TRACK_ZERO_CATS and track_mm <= 0)
    if is_crawler:
        return 0.20, "무한궤도 분산 (20%)"
    if total_p_kn > 300.0:
        return 0.20, "4축+ 다축분산 (20%)"
    if total_p_kn > 180.0:
        return 0.25, "3축 탠덤분산 (25%)"
    return 0.35, "2축 후륜집중 (35%)"


def parse_rebar_dia_mm(dia_val: Any) -> float:
    s = str(dia_val or "").strip().upper().replace("D", "")
    try:
        return float(s)
    except Exception:
        return 0.0


def format_rebar_spec(dia_val: Any, spacing_mm: float) -> str:
    if spacing_mm is None or spacing_mm <= 0:
        return "-"
    s = str(dia_val or "").strip().upper()
    if not s:
        return "-"
    if not s.startswith("D"):
        s = f"D{s}"
    return f"{s}@{int(round(spacing_mm))}"


def calc_bar_area_per_m(dia_val: Any, spacing_mm: float) -> float:
    if spacing_mm is None or spacing_mm <= 0:
        return 0.0
    d_mm = parse_rebar_dia_mm(dia_val)
    if d_mm <= 0:
        return 0.0
    d_int = int(round(d_mm))
    ab = KS_BAR_AREA_MM2.get(d_int, math.pi * (d_mm / 2.0) ** 2)
    return ab * (1000.0 / spacing_mm)


def calc_phi_mn(as_m: float, h_mm: float, fck: float, fy: float) -> float:
    """단위폭(1m) 슬래브 설계휨강도 φMn (kN·m/m, KDS 14 20 10·20 변형률 적합 및 최대철근비 한계 반영)."""
    as_r = round(float(as_m or 0.0), 1)
    if as_r <= 0.0 or h_mm <= 30.0 or fck <= 0.0 or fy <= 0.0:
        return 0.0
    d_eff = h_mm - 30.0
    beta1 = max(0.65, 0.80 - 0.05 * max(0.0, fck - 28.0) / 7.0)
    # KDS 14 20 20 4.1.2(3): 휨부재 최소 허용 순인장변형률 ε_t >= 0.004 -> c_max/d = 3/7
    a_max = beta1 * (3.0 / 7.0) * d_eff
    a_raw = (as_r * fy) / (0.85 * fck * 1000.0)
    a_eff = min(a_raw, a_max)
    t_eff_N = min(as_r * fy, 0.85 * fck * 1000.0 * a_eff)
    c_eff = a_eff / beta1
    eps_t = 0.003 * (d_eff - c_eff) / c_eff if c_eff > 1e-9 else 0.05
    eps_ty = fy / 200000.0
    phi = min(0.85, max(0.65, 0.65 + 0.20 * (eps_t - eps_ty) / 0.003))
    return round(phi * t_eff_N * (d_eff - a_eff / 2.0) / 1_000_000.0, 1)


def evaluate_zone(zone: Dict[str, Any], common: Dict[str, Any]) -> Dict[str, Any]:
    """구역별 여유하중(Lavail), 하부/상부 휨강도(φMn+, φMn-), 펀칭강도(φVc), 최소철근비 판정."""
    name = str(zone.get("name", "")).strip()
    active_flag = str(zone.get("active", "O")).strip().upper()
    is_active = bool(name) and active_flag == "O"

    ztype = str(zone.get("struct_type", "RC라멘")).strip()
    h = float(zone.get("h_mm", 0.0) or 0.0)
    fck = float(zone.get("fck", 0.0) or 0.0)

    # 중앙 하부근
    bot_dia = str(zone.get("rebar_dia", "D13") or "D13").strip()
    bot_spacing = float(zone.get("rebar_spacing", 0.0) or 0.0)

    # 단부 상부근 (미입력 또는 간격<=0 시 하부근과 동일 배근으로 자동 적용)
    raw_top_dia = str(zone.get("top_rebar_dia") or "").strip()
    raw_top_sp = float(zone.get("top_rebar_spacing", 0.0) or 0.0)
    top_dia = raw_top_dia if raw_top_dia else bot_dia
    top_spacing = raw_top_sp if raw_top_sp > 0 else bot_spacing

    ls = max(0.0, float(zone.get("Ls_m", 0.0) or 0.0))
    lg = max(0.0, float(zone.get("Lg_m", 0.0) or 0.0))
    live_load = max(0.0, float(zone.get("live_load", 0.0) or 0.0))
    d_rem = max(0.0, float(zone.get("D_rem", 0.0) or 0.0))
    d_add = max(0.0, float(zone.get("D_add", 0.0) or 0.0))

    fy = float(common.get("fy", 500.0))
    fck_min = float(common.get("fck_min", 21.0))

    if not is_active:
        return {
            **zone,
            "top_rebar_dia": top_dia,
            "top_rebar_spacing": top_spacing,
            "is_active": False,
            "rebar_text": "-",
            "top_rebar_text": "-",
            "rebar_pair_text": "-",
            "span_text": "-",
            "As_mm2_m": 0.0,
            "As_top_mm2_m": 0.0,
            "rho": 0.0,
            "rho_top": 0.0,
            "rho_warn": False,
            "Lavail": 0.0,
            "phi_Mn": 0.0,
            "phi_Mn_pos": 0.0,
            "phi_Mn_neg": 0.0,
            "phi_Vc": 0.0,
            "status": "검토제외",
            "status_level": "muted",
        }

    # 등가 여유하중 Lavail
    if ztype == "기초(내수압포함)":
        lavail = live_load if live_load > 0 else 50.0
    else:
        lavail = live_load + 0.75 * d_rem

    # 중앙 하부 휨강도 φMn+ & 단부 상부 휨강도 φMn-
    as_bot = calc_bar_area_per_m(bot_dia, bot_spacing)
    as_top = calc_bar_area_per_m(top_dia, top_spacing)
    phi_mn_pos = calc_phi_mn(as_bot, h, fck, fy)
    phi_mn_neg = calc_phi_mn(as_top, h, fck, fy)

    # 2방향 펀칭전단강도 φVc (kN), 타이어 접지면 200x200mm (KDS 14 20 22:2022 크기효과계수 λs 및 √fck≤8.4MPa 반영)
    if h > 0:
        d_p = max(h - 30.0, 0.0)
        bo = 4.0 * (200.0 + d_p)
        lambda_s = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * d_p)))
        sqrt_fck_v = min(math.sqrt(max(fck, 0.0)), 8.4)
        phi_vc = round(0.75 * 0.33 * lambda_s * sqrt_fck_v * bo * d_p / 1000.0, 1)
    else:
        lambda_s = 1.0
        phi_vc = 0.0

    # 최소철근비 검토 (하부근·상부근 중 하나라도 ρ < 0.0018 이면 배근간격 확인 경고)
    rho_bot = (as_bot / (1000.0 * h)) if h > 0 else 0.0
    rho_top = (as_top / (1000.0 * h)) if h > 0 else 0.0
    rho_warn = (ztype != "기초(내수압포함)") and (h > 0) and (min(rho_bot, rho_top) < 0.0018)

    if fck < fck_min:
        status = "NG (강도미달)"
        status_level = "ng"
    elif rho_warn:
        status = "OK (⚠배근간격 확인)"
        status_level = "warn"
    else:
        status = "OK (강도확보)"
        status_level = "ok"

    bot_txt = format_rebar_spec(bot_dia, bot_spacing)
    top_txt = format_rebar_spec(top_dia, top_spacing)
    span_text = "-" if ls <= 0 else f"{ls:.1f} / {lg:.1f}"

    return {
        **zone,
        "top_rebar_dia": top_dia,
        "top_rebar_spacing": top_spacing,
        "is_active": True,
        "rebar_text": bot_txt,
        "top_rebar_text": top_txt,
        "rebar_pair_text": f"하 {bot_txt} / 상 {top_txt}",
        "span_text": span_text,
        "As_mm2_m": round(as_bot, 1),
        "As_top_mm2_m": round(as_top, 1),
        "rho": rho_bot,
        "rho_top": rho_top,
        "rho_warn": rho_warn,
        "Lavail": round(lavail, 1),
        "D_add": round(d_add, 1),
        "phi_Mn": phi_mn_pos,
        "phi_Mn_pos": phi_mn_pos,
        "phi_Mn_neg": phi_mn_neg,
        "phi_Vc": phi_vc,
        "lambda_s": round(lambda_s, 3),
        "status": status,
        "status_level": status_level,
    }


def _empty_equip_result(model: str, zone_name: str, outrigger_mode: str, is_unregistered: bool = True, **extra) -> Dict[str, Any]:
    base = {
        "model": model,
        "category": "미등록" if is_unregistered else extra.get("category", "-"),
        "spec_text": extra.get("spec_text", "-"),
        "zone": zone_name,
        "struct_type": extra.get("struct_type", "-"),
        "self_weight_kN": extra.get("self_weight_kN", 0.0),
        "db_payload_kN": extra.get("db_payload_kN", 0.0),
        "applied_payload_kN": extra.get("applied_payload_kN", 0.0),
        "total_weight_kN": extra.get("total_weight_kN", 0.0),
        "Lw_m": extra.get("Lw_m", 0.0),
        "Bw_m": extra.get("Bw_m", 0.0),
        "W_m": extra.get("W_m", 0.0),
        "weq": None,
        "weq_text": "-",
        "stage1_text": "-" if is_unregistered else "구역미검토",
        "stage1_ok": False,
        "stage1_ratio": 0.0,
        "L_eff": 0.0,
        # 중앙부 정모멘트 (+M)
        "MD_pos": 0.0,
        "Meq_pos": 0.0,
        "Mu_pos": 0.0,
        "phi_Mn_pos": 0.0,
        "ratio_pos": 0.0,
        "pos_ok": False,
        "stage2_pos_text": "-" if is_unregistered else "구역미검토",
        # 단부 부모멘트 (-M)
        "MD_neg": 0.0,
        "Meq_neg": 0.0,
        "Mu_neg": 0.0,
        "phi_Mn_neg": 0.0,
        "ratio_neg": 0.0,
        "neg_ok": False,
        "stage2_neg_text": "-" if is_unregistered else "구역미검토",
        # 2차 통합(지배)
        "stage2_gov": "-",
        "Mu": 0.0,
        "MD": 0.0,
        "Meq": 0.0,
        "phi_Mn": 0.0,
        "stage2_text": "-" if is_unregistered else "구역미검토",
        "stage2_ok": False,
        "stage2_ratio": 0.0,
        # 3차 펀칭 / 지압
        "Vu": 0.0,
        "Pw": 0.0,
        "wheel_factor": extra.get("wheel_factor", 0.25),
        "axle_desc": extra.get("axle_desc", "-"),
        "phi_Vc": 0.0,
        "stage3_text": "-" if is_unregistered else "구역미검토",
        "stage3_ok": False,
        "stage3_ratio": 0.0,
        "outrigger": outrigger_mode,
        "P_out_kN": extra.get("P_out_kN", 0.0),
        "bearing_Pu": 0.0,
        "bearing_fck_req": 0.0,
        "bearing_ok": True,
        "wheel_bearing_cap": 0.0,
        "mat_wheel_cap": 0.0,
        "mat_wheel_gov": "-",
        "final_status": "확인필요 (DB미등록)" if is_unregistered else "구역 미검토",
        "final_level": "warn" if is_unregistered else "muted",
        "A_eq": 0.0,
    }
    return base


def evaluate_equipment_item(
    item: Dict[str, Any],
    zones_eval: Dict[str, Dict[str, Any]],
    equip_map: Dict[str, Dict[str, Any]],
    common: Dict[str, Any],
) -> Dict[str, Any]:
    """단일 투입 장비 3단계(1차 보·기둥 / 2차 슬래브 중앙하부+단부상부 휨 / 3차 펀칭) 자동 검토."""
    model = str(item.get("model", "")).strip()
    zone_name = str(item.get("zone", "")).strip()
    payload_override = item.get("payload_override", None)
    outrigger_mode = str(item.get("outrigger", "미검토")).strip()

    im = float(common.get("Im", 1.30))
    js_mode = str(common.get("js_mode", "보 중앙 J/S")).strip()
    js_spacing = max(float(common.get("js_spacing", 2.0) or 2.0), 0.5)
    fck_min = float(common.get("fck_min", 21.0))
    finish_load = float(common.get("finish_load", 0.0) or 0.0)

    db_row = equip_map.get(model)
    if db_row is None:
        return _empty_equip_result(model, zone_name, outrigger_mode, is_unregistered=True)

    category = str(db_row.get("category", "")).strip()
    sub_category = str(db_row.get("sub_category", "")).strip()
    spec_val = float(db_row.get("spec", 0.0) or 0.0)
    unit_val = str(db_row.get("unit", "")).strip()
    spec_text = f"{spec_val:g}{unit_val}" if spec_val > 0 else "-"

    w_kg = float(db_row.get("weight_kg", 0.0) or 0.0)
    gw_kg = float(db_row.get("gross_kg", 0.0) or 0.0)
    self_kn = round(w_kg / 100.0, 2)

    diff_kn = max(0.0, gw_kg / 100.0 - self_kn)
    if diff_kn > 0:
        db_payload_kn = round(diff_kn, 2)
    elif category == "지게차" and unit_val.lower() == "ton":
        db_payload_kn = round(spec_val * 10.0, 2)
    else:
        db_payload_kn = 0.0

    if payload_override is not None and str(payload_override).strip() != "":
        applied_payload_kn = max(0.0, float(payload_override))
    else:
        applied_payload_kn = db_payload_kn

    total_p_kn = round(self_kn + applied_payload_kn, 1)

    len_mm = float(db_row.get("length_mm", 0.0) or 0.0)
    wid_mm = float(db_row.get("width_mm", 0.0) or 0.0)
    wb_mm = float(db_row.get("wheelbase_mm", 0.0) or 0.0)
    tr_mm = float(db_row.get("track_mm", 0.0) or 0.0)

    lw_m = round((wb_mm / 1000.0) if wb_mm > 0 else (len_mm * 0.7 / 1000.0), 3)
    bw_m = round((tr_mm / 1000.0) if tr_mm > 0 else (wid_mm * 0.8 / 1000.0), 3)
    w_m = round(wid_mm / 1000.0, 3)

    p_out_kn = round(total_p_kn * 0.7, 1) if outrigger_mode == "검토" else 0.0
    wheel_factor, axle_desc = classify_wheel_load_factor(category, sub_category, total_p_kn, tr_mm)

    z = zones_eval.get(zone_name)
    if z is None or not z.get("is_active", False):
        return _empty_equip_result(
            model,
            zone_name,
            outrigger_mode,
            is_unregistered=False,
            category=category,
            spec_text=spec_text,
            struct_type=z["struct_type"] if z else "-",
            self_weight_kN=round(self_kn, 1),
            db_payload_kN=round(db_payload_kn, 1),
            applied_payload_kN=round(applied_payload_kn, 1),
            total_weight_kN=total_p_kn,
            Lw_m=lw_m,
            Bw_m=bw_m,
            W_m=w_m,
            P_out_kN=p_out_kn,
            wheel_factor=wheel_factor,
            axle_desc=axle_desc,
        )

    ztype = z["struct_type"]
    h_mm = float(z["h_mm"])
    fck = float(z["fck"])
    ls = float(z["Ls_m"])
    lg = float(z["Lg_m"]) if float(z["Lg_m"]) > 0 else 8.4
    lavail = float(z["Lavail"])
    phi_mn_pos = float(z["phi_Mn_pos"])
    phi_mn_neg = float(z["phi_Mn_neg"])
    phi_vc = float(z["phi_Vc"])
    pd = total_p_kn * im

    # ------------------------------------------------------------------
    # 1차 검토: 보·기둥 등가 여유하중 (또는 내수압 45도 분산 / J/S 하부전달)
    # ------------------------------------------------------------------
    a_eq = 0.0
    weq: Optional[float] = None
    if ztype == "기초(내수압포함)":
        a_eq = max((lw_m + 2.0 * h_mm / 1000.0) * (bw_m + 2.0 * h_mm / 1000.0), 0.1)
        weq = round(pd / a_eq, 1)
        weq_text = f"{weq:.1f}"
        s1_ratio = (weq / lavail) if lavail > 0 else 9.99
        s1_ok = weq <= lavail
        s1_text = f"{'OK' if s1_ok else 'NG'} ({lavail:.1f})"
    elif js_mode in ("보 중앙 J/S", "슬래브 직하부 J/S"):
        weq = None
        weq_text = "-"
        s1_ratio = 0.0
        s1_ok = True
        s1_text = "OK (J/S 하부전달)"
    else:
        a_girder_rc = (lg ** 3) / (2.0 * (lg - min(lw_m, lg) / 2.0))
        if ztype == "RC라멘" and ls > 0:
            a_eq = min(a_girder_rc, (ls / 0.75) * lg / 2.0)
        else:
            b_trib_fp = ls if ls > 0 else lg
            a_eq = (b_trib_fp * (lg ** 2)) / (2.0 * (lg - min(lw_m, lg) / 2.0))
        weq = round(pd / max(a_eq, 0.1), 1)
        weq_text = f"{weq:.1f}"
        s1_ratio = (weq / lavail) if lavail > 0 else 9.99
        s1_ok = weq <= lavail
        s1_text = f"{'OK' if s1_ok else 'NG'} ({lavail:.1f})"

    # ------------------------------------------------------------------
    # 2차 검토: 슬래브 실제 휨강도 — 중앙부 하부근(+Mu) & 단부 상부근(-Mu) 동시 검토
    # ------------------------------------------------------------------
    l_eff = min(ls, js_spacing) if js_mode == "슬래브 직하부 J/S" else ls
    md_pos = meq_pos = mu_pos = 0.0
    md_neg = meq_neg = mu_neg = 0.0

    if ztype == "기초(내수압포함)":
        pos_ok = neg_ok = s2_ok = True
        ratio_pos = ratio_neg = s2_ratio = 0.0
        s2_pos_text = s2_neg_text = s2_text = "지압검토(하단)"
        s2_gov = "-"
    elif ls <= 0.0:
        pos_ok = neg_ok = s2_ok = False
        ratio_pos = ratio_neg = s2_ratio = 0.0
        s2_pos_text = s2_neg_text = s2_text = "구역미검토"
        s2_gov = "-"
    else:
        d_add = float(z.get("D_add", finish_load) or 0.0)
        w_d = 24.0 * h_mm / 1000.0 + d_add
        if ztype == "무량판":
            # 무량판 주열대(폭 0.5L) 정모멘트(+M: 0.35M0×60%) 및 기둥열 단부 부모멘트(-M: 0.65M0×75%, KDS 14 20 70 직접설계법)
            md_pos = round(0.041 * w_d * (l_eff ** 2), 2)
            md_neg = round(0.085 * w_d * (l_eff ** 2), 2)
            a_eff_fp = max((lw_m + 0.28 * l_eff) * (bw_m + 0.28 * l_eff), 0.1)
            q_eff = pd / a_eff_fp
            meq_pos_raw = 0.72 * q_eff * 0.0442 * (l_eff ** 2) * (1.0 if category == "지게차" else 0.9)
            meq_pos = round(meq_pos_raw, 2)
            meq_neg = round(1.35 * meq_pos_raw, 2)
        else:
            # RC라멘 1방향 연속슬래브:
            # 중앙 정모멘트: MD+ = wD·L²/14, Meq+ = 0.72·M_simple / b_eff
            # 단부 부모멘트: MD- = wD·L²/10, Meq- = max(단일스팬 0.385·M_simple, 내부지점 양측스팬 걸침 재하 영향선) / b_eff
            md_pos = round(w_d * (l_eff ** 2) / 14.0, 2)
            md_neg = round(w_d * (l_eff ** 2) / 10.0, 2)
            f_ax = 0.9 if category == "지게차" else 0.5
            m_front = f_ax * pd * l_eff / 4.0
            m_rear = (1.0 - f_ax) * pd * max(0.0, l_eff - lw_m) / 4.0
            b_eff = max(bw_m + 0.85 * l_eff + 0.4, 0.5)
            m_simple_unit = (m_front + m_rear) / b_eff
            x_strad = max(0.0, l_eff - lw_m / 2.0)
            m_strad_unit = (
                (pd * x_strad * (l_eff ** 2 - x_strad ** 2) / (4.0 * (l_eff ** 2))) / b_eff
                if l_eff > 0.0
                else 0.0
            )
            meq_pos = round(0.72 * m_simple_unit, 2)
            meq_neg = round(max(0.385 * m_simple_unit, m_strad_unit), 2)

        mu_pos = round(1.2 * md_pos + 1.6 * meq_pos, 1)
        mu_neg = round(1.2 * md_neg + 1.6 * meq_neg, 1)

        if phi_mn_pos <= 0 or phi_mn_neg <= 0:
            pos_ok = phi_mn_pos > 0 and mu_pos <= phi_mn_pos
            neg_ok = phi_mn_neg > 0 and mu_neg <= phi_mn_neg
            s2_ok = False
            ratio_pos = (mu_pos / phi_mn_pos) if phi_mn_pos > 0 else 9.99
            ratio_neg = (mu_neg / phi_mn_neg) if phi_mn_neg > 0 else 9.99
            s2_ratio = max(ratio_pos, ratio_neg)
            s2_pos_text = "구역미검토" if phi_mn_pos <= 0 else f"{'OK' if pos_ok else 'NG'} ({ratio_pos*100:.0f}%)"
            s2_neg_text = "구역미검토" if phi_mn_neg <= 0 else f"{'OK' if neg_ok else 'NG'} ({ratio_neg*100:.0f}%)"
            s2_text = "구역미검토"
            s2_gov = "중앙하부" if ratio_pos >= ratio_neg else "단부상부"
        else:
            ratio_pos = mu_pos / phi_mn_pos
            ratio_neg = mu_neg / phi_mn_neg
            pos_ok = mu_pos <= phi_mn_pos
            neg_ok = mu_neg <= phi_mn_neg
            s2_ok = pos_ok and neg_ok
            s2_ratio = max(ratio_pos, ratio_neg)
            s2_gov = "중앙하부" if ratio_pos >= ratio_neg else "단부상부"
            s2_pos_text = f"{'OK' if pos_ok else 'NG'} ({ratio_pos * 100:.0f}%)"
            s2_neg_text = f"{'OK' if neg_ok else 'NG'} ({ratio_neg * 100:.0f}%)"
            s2_text = f"{'OK' if s2_ok else 'NG'} (하{ratio_pos * 100:.0f}%·상{ratio_neg * 100:.0f}%)"

    # 지배 모멘트/강도 대표값
    if s2_gov == "단부상부":
        gov_mu, gov_md, gov_meq, gov_phimn = mu_neg, md_neg, meq_neg, phi_mn_neg
    else:
        gov_mu, gov_md, gov_meq, gov_phimn = mu_pos, md_pos, meq_pos, phi_mn_pos

    # ------------------------------------------------------------------
    # 3차 검토: 슬래브 바퀴 펀칭전단 (Vu <= φVc) 및 기초 아웃리거 지압강도 연동
    # ------------------------------------------------------------------
    pw = round(total_p_kn * wheel_factor, 1)
    vu = round(1.6 * im * pw, 1)
    b_plate = max(100.0, float(common.get("outrigger_plate_mm", 600.0) or 600.0))
    bearing_coeff = 0.65 * 0.85 * b_plate * b_plate / 1000.0
    bearing_pu = round(p_out_kn * 1.6, 1) if (ztype == "기초(내수압포함)" and outrigger_mode == "검토" and p_out_kn > 0) else 0.0
    bearing_fck_req = round(bearing_pu / bearing_coeff, 2) if (bearing_pu > 0 and bearing_coeff > 0) else 0.0
    bearing_ok = True if bearing_pu <= 0 else (fck >= bearing_fck_req and fck >= fck_min)

    # 바퀴 국부 지압강도 φPn,wheel (보수적 √(A2/A1)=1.0, 접지면 200x200mm -> 0.65*0.85*fck*40 = 22.1*fck kN)
    wheel_bearing_cap = round(0.65 * 0.85 * max(fck, 0.0) * 200.0 * 200.0 / 1000.0, 1)
    mat_wheel_cap = min(wheel_bearing_cap, phi_vc) if phi_vc > 0 else wheel_bearing_cap
    mat_wheel_gov = "바퀴지압" if (phi_vc <= 0 or wheel_bearing_cap <= phi_vc) else "펀칭"

    if ztype == "기초(내수압포함)":
        if outrigger_mode == "검토" and p_out_kn > 0:
            s3_ok = bearing_ok
            s3_ratio = (bearing_fck_req / fck) if fck > 0 else 9.99
            s3_text = f"{'OK' if bearing_ok else 'NG'} (지압 {s3_ratio * 100:.0f}%)"
        elif mat_wheel_cap <= 0:
            s3_ok = False
            s3_ratio = 9.99
            s3_text = "구역미검토"
        elif fck < fck_min:
            s3_ok = False
            s3_ratio = vu / mat_wheel_cap
            s3_text = "NG(강도미달)"
        else:
            s3_ratio = vu / mat_wheel_cap
            s3_ok = vu <= mat_wheel_cap
            s3_text = f"{'OK' if s3_ok else 'NG'} ({mat_wheel_gov} {s3_ratio * 100:.0f}%)"
    elif phi_vc <= 0:
        s3_ok = False
        s3_ratio = 9.99
        s3_text = "구역미검토"
    elif fck < fck_min:
        s3_ok = False
        s3_ratio = vu / phi_vc
        s3_text = "NG(강도미달)"
    else:
        s3_ratio = vu / phi_vc
        s3_ok = vu <= phi_vc
        s3_text = f"{'OK' if s3_ok else 'NG'} ({s3_ratio * 100:.0f}%)"

    # ------------------------------------------------------------------
    # 최종 종합 판정 (하부휨 vs 상부휨 vs 펀칭 vs 기초지압 vs 지내력 지배 원인 분리)
    # ------------------------------------------------------------------
    if fck < fck_min:
        final_status = "NG (강도미달)"
        final_level = "ng"
    elif ztype == "기초(내수압포함)" and not bearing_ok:
        final_status = "NG (기초 지압초과)"
        final_level = "ng"
    elif not s3_ok:
        if ztype == "기초(내수압포함)":
            final_status = "NG (기초 바퀴지압 초과)" if mat_wheel_gov == "바퀴지압" else "NG (기초 펀칭전단 초과)"
        else:
            final_status = "NG (펀칭전단 초과)"
        final_level = "ng"
    elif not s2_ok:
        if (not pos_ok) and (not neg_ok):
            final_status = "NG (슬래브 상·하부휨 초과)"
        elif not pos_ok:
            final_status = "NG (슬래브 하부휨 초과)"
        else:
            final_status = "NG (슬래브 상부휨 초과)"
        final_level = "ng"
    elif not s1_ok:
        final_status = "NG (지내력 초과)" if ztype == "기초(내수압포함)" else "NG (보·기둥 초과)"
        final_level = "ng"
    elif outrigger_mode == "검토" and ztype != "기초(내수압포함)":
        final_status = "조건부OK (J/S필수)"
        final_level = "warn"
    else:
        final_status = "OK (운행가능)"
        final_level = "ok"

    return {
        "model": model,
        "category": category,
        "spec_text": spec_text,
        "zone": zone_name,
        "struct_type": ztype,
        "self_weight_kN": round(self_kn, 1),
        "db_payload_kN": round(db_payload_kn, 1),
        "applied_payload_kN": round(applied_payload_kn, 1),
        "total_weight_kN": total_p_kn,
        "Lw_m": lw_m,
        "Bw_m": bw_m,
        "W_m": w_m,
        "weq": weq,
        "weq_text": weq_text,
        "stage1_text": s1_text,
        "stage1_ok": s1_ok,
        "stage1_ratio": s1_ratio,
        "L_eff": round(l_eff, 2),
        # 중앙부 정모멘트 (+M)
        "MD_pos": round(md_pos, 2),
        "Meq_pos": round(meq_pos, 2),
        "Mu_pos": mu_pos,
        "phi_Mn_pos": phi_mn_pos,
        "ratio_pos": ratio_pos,
        "pos_ok": pos_ok,
        "stage2_pos_text": s2_pos_text,
        # 단부 부모멘트 (-M)
        "MD_neg": round(md_neg, 2),
        "Meq_neg": round(meq_neg, 2),
        "Mu_neg": mu_neg,
        "phi_Mn_neg": phi_mn_neg,
        "ratio_neg": ratio_neg,
        "neg_ok": neg_ok,
        "stage2_neg_text": s2_neg_text,
        # 2차 통합(지배)
        "stage2_gov": s2_gov,
        "Mu": gov_mu,
        "MD": round(gov_md, 2),
        "Meq": round(gov_meq, 2),
        "phi_Mn": gov_phimn,
        "stage2_text": s2_text,
        "stage2_ok": s2_ok,
        "stage2_ratio": s2_ratio,
        # 3차 펀칭 / 지압
        "Vu": vu,
        "Pw": round(pw, 1),
        "wheel_factor": wheel_factor,
        "axle_desc": axle_desc,
        "phi_Vc": phi_vc,
        "stage3_text": s3_text,
        "stage3_ok": s3_ok,
        "stage3_ratio": s3_ratio,
        "outrigger": outrigger_mode,
        "P_out_kN": p_out_kn,
        "bearing_Pu": bearing_pu,
        "bearing_fck_req": bearing_fck_req,
        "bearing_ok": bearing_ok,
        "wheel_bearing_cap": wheel_bearing_cap,
        "mat_wheel_cap": mat_wheel_cap,
        "mat_wheel_gov": mat_wheel_gov,
        "final_status": final_status,
        "final_level": final_level,
        "A_eq": round(a_eq, 2),
    }


def evaluate_mat_bearing(
    results: List[Dict[str, Any]],
    zones_eval: List[Dict[str, Any]],
    common: Dict[str, Any],
) -> Dict[str, Any]:
    """내수압 슬래브(기초판) 아웃리거 지압강도 검토 (다중 기초구역 개별 fck 지배 케이스 자동 매칭)."""
    active_mats = [z for z in zones_eval if z["is_active"] and z["struct_type"] == "기초(내수압포함)"]
    has_active_mat = len(active_mats) > 0
    mat_fck_by_name = {str(z["name"]).strip(): float(z["fck"]) for z in active_mats}
    default_fck_mat = min(mat_fck_by_name.values()) if mat_fck_by_name else 24.0
    mat_qa_min = min((float(z.get("Lavail", 50.0) or 50.0) for z in active_mats), default=50.0)
    b_plate = max(100.0, float(common.get("outrigger_plate_mm", 600.0) or 600.0))
    fck_min = float(common.get("fck_min", 21.0))
    coeff = 0.65 * 0.85 * b_plate * b_plate / 1000.0

    mat_candidates = []
    for r in results:
        if r["struct_type"] == "기초(내수압포함)" and r["outrigger"] == "검토" and r["P_out_kN"] > 0:
            z_fck = mat_fck_by_name.get(str(r.get("zone", "")).strip(), default_fck_mat)
            p_out = float(r["P_out_kN"])
            pu_i = round(p_out * 1.6, 1)
            req_i = round(pu_i / coeff, 2) if coeff > 0 else 0.0
            ratio_i = (req_i / z_fck) if z_fck > 0 else 999.0
            ok_i = (z_fck >= req_i) and (z_fck >= fck_min)
            mat_candidates.append((0 if not ok_i else 1, -ratio_i, -p_out, p_out, pu_i, req_i, z_fck))

    if mat_candidates:
        mat_candidates.sort()
        _, _, _, p_max, pu, fck_req, fck_mat = mat_candidates[0]
    else:
        p_max, pu, fck_req, fck_mat = 0.0, 0.0, 0.0, default_fck_mat

    if p_max <= 0:
        status = "해당 없음 (아웃리거 미전개)"
        level = "muted"
    elif fck_mat >= fck_req and fck_mat >= fck_min:
        status = "OK (지압·양생강도 충족)"
        level = "ok"
    else:
        status = "NG (강도 부족 / 지압판 확대)"
        level = "ng"

    return {
        "has_active_mat": has_active_mat,
        "P_max": round(p_max, 1),
        "Pu": pu,
        "B_mm": int(round(b_plate)),
        "coeff": round(coeff, 1),
        "fck_req": fck_req,
        "fck_mat": fck_mat,
        "fck_min": fck_min,
        "qa_mat": round(mat_qa_min, 1),
        "status": status,
        "level": level,
    }


def default_zones() -> List[Dict[str, Any]]:
    return [
        {
            "name": "주차장 중간층",
            "active": "O",
            "struct_type": "RC라멘",
            "h_mm": 180,
            "fck": 27.0,
            "rebar_dia": "D13",
            "rebar_spacing": 200,
            "top_rebar_dia": "D13",
            "top_rebar_spacing": 150,
            "Ls_m": 4.2,
            "Lg_m": 8.4,
            "live_load": 6.0,
            "D_rem": 0.0,
            "D_add": 0.0,
        },
    ]


def default_equipment_cases() -> List[Dict[str, Any]]:
    return [
        {"model": "30D-9H", "zone": "주차장 중간층", "payload_override": None, "outrigger": "미검토"},
    ]
