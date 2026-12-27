"""[모듈 2] RC 보 수직·수평 이어치기 KDS 14 20 구조역학 계산 엔진."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

BAR_LIST: List[int] = [10, 13, 16, 19, 22, 25, 29, 32, 35]

REBAR_AREA: Dict[int, float] = {
    10: 71.33,
    13: 126.7,
    16: 198.6,
    19: 286.5,
    22: 387.1,
    25: 506.7,
    29: 651.4,
    32: 794.2,
    35: 956.6,
}

REBAR_DB: Dict[int, float] = {
    10: 9.53,
    13: 12.7,
    16: 15.9,
    19: 19.1,
    22: 22.2,
    25: 25.4,
    29: 28.6,
    32: 31.8,
    35: 34.9,
}

ROUGHNESS_FACTOR: Dict[str, float] = {
    "조면 확보 (μ=1.0, 표면 거칠기 6mm 이상)": 1.0,
    "조면 미확보 (μ=0.6, 일반 수직이어치기면)": 0.6,
    "일체 타설 콘크리트 (μ=1.4)": 1.4,
}


def _resolve_beam_layers(
    bw: float,
    cover: float,
    main_dia: int,
    st_dia: int,
    n_bars: int,
    dxf_layer_list: Optional[Sequence[int]] = None,
    G_max: float = 25.0,
) -> List[int]:
    """보 주근 다단(1열/2열/3열...) 분할 공통 함수."""
    n_bars = max(int(n_bars), 1)
    if (
        dxf_layer_list
        and isinstance(dxf_layer_list, (list, tuple))
        and len(dxf_layer_list) >= 1
        and sum(int(x) for x in dxf_layer_list) == n_bars
        and int(dxf_layer_list[0]) >= 1
    ):
        return [int(x) for x in dxf_layer_list if int(x) > 0]

    W_usable = float(bw) - 2.0 * float(cover) - 2.0 * float(st_dia)
    db = float(main_dia)
    s_min = max(25.0, db, (4.0 / 3.0) * max(float(G_max), 0.0))
    l1_cap = max(int((max(W_usable, 0.0) + s_min) // (db + s_min)), 1)

    if n_bars <= l1_cap:
        return [n_bars]
    out: List[int] = []
    rem = n_bars
    while rem > 0:
        cnt = min(rem, l1_cap)
        out.append(cnt)
        rem -= cnt
    return out


def _calc_layer_centroid_offset(
    cover: float,
    st_dia: float,
    bar_dia: float,
    layers: Sequence[int],
    v_clear: float = 25.0,
) -> float:
    """다단(1열/2열/3열...) 배근의 도심 거리(압축연단 반대측 외연으로부터 주근 도심까지 거리) 산정."""
    base_y = float(cover) + float(st_dia) + float(bar_dia) / 2.0
    if not layers:
        return base_y
    total_n = sum(max(int(n), 0) for n in layers)
    if total_n <= 0:
        return base_y
    pitch = float(bar_dia) + max(float(v_clear), 25.0)
    weighted_sum = 0.0
    for idx, cnt in enumerate(layers):
        c_i = max(int(cnt), 0)
        weighted_sum += c_i * (base_y + idx * pitch)
    return weighted_sum / float(total_n)


def _calc_row_open_cap(
    n_exist: int,
    W_usable: float,
    main_dia: float,
    s_min: float,
    ref_row_cap: Optional[int] = None,
) -> int:
    """기존 열(n_exist 가닥 고정)의 빈 공간에 최소 순간격 s_min 이상을 유지하며 삽입 가능한 최대 추가 보강근 수."""
    n_exist = int(n_exist)
    db = float(main_dia)
    max_by_smin = max(int((max(W_usable, 0.0) + s_min) // (db + s_min)), 1)
    row_cap = (
        min(max_by_smin, int(ref_row_cap))
        if (ref_row_cap is not None and int(ref_row_cap) >= 2)
        else max_by_smin
    )
    if n_exist <= 0:
        return max_by_smin
    if n_exist == 1:
        return max(row_cap - 1, 0)
    s_row_curr = (W_usable - n_exist * db) / (n_exist - 1)
    per_gap_cap = max(int((s_row_curr - s_min) // (db + s_min)), 0)
    if per_gap_cap <= 0:
        return 0
    return min((n_exist - 1) * per_gap_cap, max(row_cap - n_exist, 0))


def _plan_add_bars(
    active_layers: Sequence[int],
    W_usable: float,
    main_dia: float,
    s_min: float,
    add_ea: int,
) -> Tuple[List[int], List[int], int]:
    """기존 배근의 빈 공간에 최소 순간격(s_min)을 만족하는 만큼 우선 삽입하고 초과분만 안쪽 새 열로 분배."""
    add_ea = max(int(add_ea), 0)
    n_exist_lyrs = len(active_layers)
    add_on_exist = [0] * n_exist_lyrs
    if n_exist_lyrs == 0:
        return [], [], 0

    l1_open_cap = _calc_row_open_cap(active_layers[0], W_usable, main_dia, s_min, ref_row_cap=None)
    if add_ea == 0:
        return add_on_exist, [], l1_open_cap

    rem = add_ea
    for idx, n_ex in enumerate(active_layers):
        ref_cap = None if idx == 0 else active_layers[0]
        cap_i = (
            l1_open_cap
            if idx == 0
            else _calc_row_open_cap(n_ex, W_usable, main_dia, s_min, ref_row_cap=ref_cap)
        )
        take = min(rem, cap_i)
        add_on_exist[idx] = take
        rem -= take
        if rem <= 0:
            break

    add_new: List[int] = []
    if rem > 0:
        db = float(main_dia)
        new_row_cap = max(int((max(W_usable, 0.0) + s_min) // (db + s_min)), 2)
        while rem > 0:
            c = min(rem, new_row_cap)
            add_new.append(c)
            rem -= c

    return add_on_exist, add_new, l1_open_cap


def evaluate_beam_section(
    bw: float,
    H: float,
    cover: float,
    fck: float,
    fy: float,
    fyt: float,
    main_dia: int,
    top_bars: int,
    bot_bars: int,
    st_dia: int,
    st_legs: int,
    st_spacing: float,
    tension_zone: str,
    mu: float,
    calc_method: str,
    clear_span: float = 8000.0,
    joint_x: float = 2000.0,
    actual_vu: float = 150.0,
    top_layers: Optional[Sequence[int]] = None,
    bot_layers: Optional[Sequence[int]] = None,
    G_max: float = 25.0,
    bot_dia: Optional[int] = None,
    top_exact_as: Optional[float] = None,
    bot_exact_as: Optional[float] = None,
) -> Dict[str, Any]:
    """KDS 14 20 22 / 14 20 50 기준 RC 보 수직이어치기 전단 및 전단마찰 상세 검토."""
    fy_eff = min(max(float(fy), 1.0), 500.0)
    fyt_eff = min(max(float(fyt), 1.0), 500.0)
    fck_raw = max(float(fck), 1.0)
    fck_v = min(fck_raw, 70.56)
    mu_val = max(float(mu), 0.1)

    bw = max(float(bw), 100.0)
    H = max(float(H), 150.0)
    cover = max(float(cover), 20.0)
    st_spacing = max(float(st_spacing), 10.0)
    st_legs = max(int(st_legs), 1)
    top_bars = max(int(top_bars), 1)
    bot_bars = max(int(bot_bars), 1)
    G_max = max(float(G_max), 0.0)

    main_dia_int = int(main_dia)
    bot_dia_eff = int(bot_dia) if bot_dia is not None else main_dia_int
    is_top_tens = "상부" in str(tension_zone)
    active_dia = main_dia_int if is_top_tens else bot_dia_eff

    As_unit = REBAR_AREA.get(main_dia_int, 286.5)
    As_bot_unit = REBAR_AREA.get(bot_dia_eff, As_unit)
    As_active_unit = As_unit if is_top_tens else As_bot_unit
    As_st_unit = REBAR_AREA.get(int(st_dia), 71.33)

    # 1. 주근 다단 배치 해석 및 다단 도심 반영 유효춤 d 산정
    W_usable = bw - 2.0 * cover - 2.0 * float(st_dia)
    s_min = max(25.0, float(active_dia), (4.0 / 3.0) * G_max)
    max_bars_single_layer = max(int((max(W_usable, 0.0) + s_min) // (float(active_dia) + s_min)), 1)

    resolved_top_lyrs = _resolve_beam_layers(bw, cover, main_dia_int, st_dia, top_bars, top_layers, G_max=G_max)
    resolved_bot_lyrs = _resolve_beam_layers(bw, cover, bot_dia_eff, st_dia, bot_bars, bot_layers, G_max=G_max)
    active_tension_layers = resolved_top_lyrs if is_top_tens else resolved_bot_lyrs

    centroid_offset = _calc_layer_centroid_offset(cover, st_dia, active_dia, active_tension_layers)
    d = max(H - centroid_offset, 50.0)

    # 기하학적 배근 불가(피복 과대 / 상·하부 철근 간섭 / 유효폭 부족) 경고 플래그
    min_req_H = (
        2.0 * cover
        + 2.0 * float(st_dia)
        + float(main_dia_int)
        + float(bot_dia_eff)
        + 25.0
    )
    geom_narrow_warn = W_usable < float(active_dia) - 1e-6
    geom_shallow_warn = H < min_req_H - 1e-6
    geom_warn = geom_narrow_warn or geom_shallow_warn

    def calc_clear_spacing(n_layer1: int, bar_d: float) -> float:
        if n_layer1 <= 1:
            return W_usable
        return (W_usable - n_layer1 * float(bar_d)) / (n_layer1 - 1)

    n1_top = resolved_top_lyrs[0]
    n1_bot = resolved_bot_lyrs[0]
    n1_tension = active_tension_layers[0]
    clear_top = calc_clear_spacing(n1_top, main_dia_int)
    clear_bot = calc_clear_spacing(n1_bot, bot_dia_eff)
    s_curr = clear_top if is_top_tens else clear_bot

    # 보유 주근 단면적 (이종 직경 병기 시 정밀 면적 우선 반영)
    As_top = float(top_exact_as) if (top_exact_as is not None and top_exact_as > 0) else (top_bars * As_unit)
    As_bot = float(bot_exact_as) if (bot_exact_as is not None and bot_exact_as > 0) else (bot_bars * As_bot_unit)
    As_tension = As_top if is_top_tens else As_bot
    tension_bars = top_bars if is_top_tens else bot_bars

    # 2. 전단강도 (Shear Strength, KDS 14 20 22)
    phi_v = 0.75
    Asv = As_st_unit * st_legs
    Vc = (1.0 / 6.0) * math.sqrt(fck_v) * bw * d / 1000.0  # kN
    Vs = Asv * fyt_eff * d / st_spacing / 1000.0  # kN
    Vs_max = (2.0 / 3.0) * math.sqrt(fck_v) * bw * d / 1000.0  # kN
    phiVn = phi_v * (Vc + min(Vs, Vs_max))

    # 전단철근 최소면적 및 최대간격 엄격 체크 (KDS 14 20 22 4.3.2 / 4.3.3)
    Av_min = max(0.062 * math.sqrt(fck_v) * bw * st_spacing / fyt_eff, 0.35 * bw * st_spacing / fyt_eff)
    s_max = (
        min(d / 2.0, 600.0)
        if Vs <= (1.0 / 3.0) * math.sqrt(fck_v) * bw * d / 1000.0
        else min(d / 4.0, 300.0)
    )
    stirrup_detail_ok = (Asv >= Av_min - 1e-6) and (st_spacing <= s_max + 1e-6)

    # 3. 작용 전단력 Vu 산정
    half_span = max(float(clear_span) / 2.0, 1.0)
    if ("위치 기반" in calc_method) or ("2차 본사" in calc_method):
        reduction_factor = max(0.20, min(1.0, (half_span - float(joint_x)) / half_span))
        Vu = phiVn * reduction_factor
    elif ("실데이터" in calc_method) or ("구조계산서 기반" in calc_method):
        reduction_factor = 1.0
        Vu = max(float(actual_vu), 0.0)
    else:
        reduction_factor = 1.0
        Vu = phiVn

    # 4. 수직이어치기 전단마찰 검토 (KDS 14 20 22 4.6.4: 조면 vs 미조면 상한강도 분리)
    phi_sf = 0.75
    Avf = Vu * 1000.0 / max(phi_sf * fy_eff * mu_val, 1e-6)  # mm²
    Ac = bw * H
    if mu_val < 1.0 - 1e-6:
        # KDS 14 20 22 4.6.4(2): 거칠게 처리하지 않은 이어치기면 상한 min(0.2*fck*Ac, 5.5*Ac)
        Vn_sf_max = phi_sf * min(0.2 * fck_raw * Ac, 5.5 * Ac) / 1000.0
    else:
        # KDS 14 20 22 4.6.4(1): 일체 타설 또는 의도적으로 거칠게 처리한 면 상한
        Vn_sf_max = phi_sf * min(0.2 * fck_raw * Ac, (3.3 + 0.08 * fck_raw) * Ac, 11.0 * Ac) / 1000.0
    sf_max_ok = Vu <= Vn_sf_max + 1e-6

    Ast = As_tension
    Vu_cap = (Ast * phi_sf * fy_eff * mu_val) / 1000.0
    if Vu_cap >= phiVn:
        x_safe = 0.0
    elif Vu_cap < 0.20 * phiVn - 1e-6:
        x_safe = half_span
    else:
        x_safe = half_span * (1.0 - Vu_cap / max(phiVn, 1e-6))

    need_area = Avf - Ast
    if need_area > 0:
        sf_ok = False
        add_area = need_area
        add_ea = math.ceil(add_area / As_active_unit)
    else:
        sf_ok = sf_max_ok
        add_area = 0.0
        add_ea = 0

    # 5. 전단마찰 보강근 기존 1열 사이 고정 삽입 시 주근 순간격 검토 (KDS 14 20 50 4.3.2)
    n_total_layer1 = n1_tension + add_ea
    if add_ea == 0:
        m_max_per_gap = 0
        s_after = s_curr
    elif n1_tension >= 2:
        m_max_per_gap = math.ceil(add_ea / (n1_tension - 1))
        s_after = (s_curr - m_max_per_gap * float(active_dia)) / (m_max_per_gap + 1)
    else:
        m_max_per_gap = add_ea
        s_after = (W_usable - n_total_layer1 * float(active_dia)) / max(add_ea, 1)

    if n1_tension == 1:
        curr_spacing_ok = W_usable >= float(active_dia) - 1e-6
    else:
        curr_spacing_ok = s_curr >= s_min - 1e-6
    after_spacing_ok = (s_after >= s_min - 1e-6) if (n_total_layer1 >= 2) else curr_spacing_ok
    spacing_ok = after_spacing_ok if add_ea > 0 else curr_spacing_ok

    add_on_exist_rows, add_new_rows, l1_open_cap = _plan_add_bars(
        active_tension_layers, W_usable, active_dia, s_min, add_ea
    )
    l1_add_cnt = add_on_exist_rows[0] if add_on_exist_rows else 0

    if add_ea == 0:
        if n1_tension == 1 and curr_spacing_ok:
            spacing_summary_txt = f"현재 1열 단일 주근(1EA) 배근 폭 {W_usable:.1f} mm ≥ 직경 {active_dia} mm (OK)"
        elif curr_spacing_ok:
            spacing_summary_txt = f"현재 1열 순간격 {s_curr:.1f} mm (최소 기준 {s_min:.1f} mm 이상 OK)"
        elif s_curr < 0.0:
            spacing_summary_txt = f"현재 1열 순간격 0 mm 미만({s_curr:.1f} mm, 최소 기준 {s_min:.1f} mm 미만 — 단면폭/2단 배근 확인)"
        else:
            spacing_summary_txt = f"현재 1열 순간격 {s_curr:.1f} mm (최소 기준 {s_min:.1f} mm 미만 — 2단 배근 확인)"
    else:
        if after_spacing_ok:
            spacing_summary_txt = (
                f"보강근(+{add_ea} EA) 기존열 사이 삽입 시 순간격 {s_after:.1f} mm ≥ 최소 {s_min:.1f} mm (1열 추가 배근 가능)"
            )
        elif l1_add_cnt > 0:
            if n1_tension >= 2:
                m_l1_fit = math.ceil(l1_add_cnt / (n1_tension - 1))
                s_l1_fit = (s_curr - m_l1_fit * float(active_dia)) / (m_l1_fit + 1)
            else:
                s_l1_fit = (W_usable - (n1_tension + l1_add_cnt) * float(active_dia)) / max(l1_add_cnt, 1)
            rem_after_l1 = add_ea - l1_add_cnt
            spacing_summary_txt = (
                f"보강근(+{add_ea} EA) 중 1열 최대 {l1_add_cnt}EA 삽입 가능·순간격 {s_l1_fit:.1f} mm ≥ {s_min:.1f} mm "
                f"(초과 {rem_after_l1}EA → 분산 배근 필요)"
            )
        elif s_after < 0.0:
            spacing_summary_txt = (
                f"보강근(+{add_ea} EA) 기존 1열 사이 삽입 시 순간격 0 mm 미만({s_after:.1f} mm) < 최소 {s_min:.1f} mm "
                f"(과밀 → 분산 배근 필요)"
            )
        else:
            spacing_summary_txt = (
                f"보강근(+{add_ea} EA) 기존 1열 사이 삽입 시 순간격 {s_after:.1f} mm < 최소 {s_min:.1f} mm "
                f"(과밀 → 분산 배근 필요)"
            )

    if add_ea == 0:
        add_placement_desc = ""
    elif after_spacing_ok:
        add_placement_desc = "(1열 기존 주근 사이 삽입)"
    else:
        placed_parts = []
        for r_idx, c_val in enumerate(add_on_exist_rows):
            if c_val > 0:
                placed_parts.append(f"{r_idx + 1}열 {c_val}EA")
        for n_idx, c_val in enumerate(add_new_rows):
            if c_val > 0:
                placed_parts.append(f"{len(active_tension_layers) + n_idx + 1}열 {c_val}EA")
        if len(placed_parts) == 1 and sum(add_on_exist_rows) == 0:
            add_placement_desc = f"(기존 주근 안쪽 {len(active_tension_layers) + 1}열 배치 — 예시)"
        elif len(placed_parts) == 1 and len(add_new_rows) == 0:
            target_row = next(i + 1 for i, c in enumerate(add_on_exist_rows) if c > 0)
            add_placement_desc = f"(기존 {target_row}열 남는 공간 배치 — 예시)"
        else:
            add_placement_desc = f"({' + '.join(placed_parts)} 배치 — 예시)"

    dc_sf = Avf / max(Ast, 1.0)
    dc_shear = Vu / max(phiVn, 1.0)

    return {
        "bw": bw,
        "H": H,
        "d": d,
        "centroid_offset": centroid_offset,
        "cover": cover,
        "geom_warn": geom_warn,
        "geom_narrow_warn": geom_narrow_warn,
        "geom_shallow_warn": geom_shallow_warn,
        "min_req_H": min_req_H,
        "fy_eff": fy_eff,
        "fyt_eff": fyt_eff,
        "fck_v": fck_v,
        "active_dia": active_dia,
        "bot_dia": bot_dia_eff,
        "As_unit": As_unit,
        "As_bot_unit": As_bot_unit,
        "As_active_unit": As_active_unit,
        "As_st_unit": As_st_unit,
        "As_top": As_top,
        "As_bot": As_bot,
        "Ast": Ast,
        "tension_bars": tension_bars,
        "Asv": Asv,
        "Av_min": Av_min,
        "Vc": Vc,
        "Vs": Vs,
        "Vs_max": Vs_max,
        "phiVn": phiVn,
        "s_max": s_max,
        "stirrup_detail_ok": stirrup_detail_ok,
        "Vu": Vu,
        "reduction_factor": reduction_factor,
        "Avf": Avf,
        "Vn_sf_max": Vn_sf_max,
        "sf_max_ok": sf_max_ok,
        "Vu_cap": Vu_cap,
        "x_safe": x_safe,
        "sf_ok": sf_ok,
        "add_area": add_area,
        "add_ea": add_ea,
        "dc_sf": dc_sf,
        "dc_shear": dc_shear,
        "G_max": G_max,
        "W_usable": W_usable,
        "n1_top": n1_top,
        "n1_bot": n1_bot,
        "active_tension_layers": active_tension_layers,
        "add_on_exist_rows": add_on_exist_rows,
        "add_new_rows": add_new_rows,
        "l1_open_cap": l1_open_cap,
        "add_placement_desc": add_placement_desc,
        "n1_tension": n1_tension,
        "n_total_layer1": n_total_layer1,
        "m_max_per_gap": m_max_per_gap,
        "s_min": s_min,
        "s_curr": s_curr,
        "s_after": s_after,
        "curr_spacing_ok": curr_spacing_ok,
        "after_spacing_ok": after_spacing_ok,
        "spacing_summary_txt": spacing_summary_txt,
        "clear_top": clear_top,
        "clear_bot": clear_bot,
        "min_clear_spacing": s_min,
        "max_bars_single_layer": max_bars_single_layer,
        "spacing_ok": spacing_ok,
    }


def get_vertical_joint_recommendation(
    H: float,
    clear_span: float,
    x_safe: float,
    joint_x: float,
) -> Dict[str, Any]:
    """사내 추천 수직 이어치기 구간 (D ~ D + 1,000 mm) 및 x_safe 연동 산정."""
    H_val = float(H)
    Ln = max(float(clear_span), 1.0)
    half_span = Ln / 2.0
    x_s = float(x_safe)
    x_cur = float(joint_x)

    rec_start = H_val
    rec_end = min(H_val + 1000.0, half_span)

    if H_val >= half_span:
        return {
            "case": "deep_or_short",
            "rec_start": half_span,
            "rec_end": half_span,
            "in_rec": None,
            "status_label": "별도 검토",
            "headline": (
                f"추천 이어치기 구간 (D ~ D+1,000mm 기준): 보 춤(D={H_val:,.0f} mm) ≥ Ln/2({half_span:,.0f} mm) — "
                f"경간 중앙부(Ln/2 = {half_span:,.0f} mm, 0.50 Ln) 기준 별도 검토 필요"
            ),
        }

    if x_s <= rec_end + 1e-6:
        eff_start = max(x_s, rec_start)
        eff_end = rec_end
        in_rec = eff_start - 1e-6 <= x_cur <= eff_end + 1e-6
        return {
            "case": "normal",
            "rec_start": eff_start,
            "rec_end": eff_end,
            "in_rec": in_rec,
            "status_label": "추천 구간 내" if in_rec else "추천 구간 외",
            "headline": (
                f"추천 이어치기 구간 (D ~ D+1,000mm 기준): "
                f"{eff_start:,.0f} ~ {eff_end:,.0f} mm ({eff_start / Ln:.2f} ~ {eff_end / Ln:.2f} Ln)"
            ),
        }

    if x_s < half_span - 1e-6:
        eff_start = x_s
        eff_end = half_span
        in_rec = eff_start - 1e-6 <= x_cur <= eff_end + 1e-6
        return {
            "case": "need_rebar_in_base",
            "rec_start": eff_start,
            "rec_end": eff_end,
            "in_rec": in_rec,
            "status_label": "추천 구간 내" if in_rec else "추천 구간 외",
            "headline": (
                f"추천 이어치기 구간 (무보강 시공): "
                f"{eff_start:,.0f} ~ {eff_end:,.0f} mm ({eff_start / Ln:.2f} ~ 0.50 Ln) · "
                f"기본 추천 구간({rec_start:,.0f} ~ {rec_end:,.0f} mm) 배치 시 보강근 필요"
            ),
        }

    in_rec = rec_start - 1e-6 <= x_cur <= rec_end + 1e-6
    return {
        "case": "all_rebar",
        "rec_start": rec_start,
        "rec_end": rec_end,
        "in_rec": in_rec,
        "status_label": "추천 구간 내" if in_rec else "추천 구간 외",
        "headline": (
            f"추천 이어치기 구간 (D ~ D+1,000mm 기준): "
            f"{rec_start:,.0f} ~ {rec_end:,.0f} mm ({rec_start / Ln:.2f} ~ {rec_end / Ln:.2f} Ln) — "
            f"전 구간 보강 필요(해당 구간 배치 후 보강근 적용 권장)"
        ),
    }


def evaluate_horizontal_joint_anchorage(
    bar_dia: int,
    fck: float,
    fy: float,
    H: float,
    h_joint: float,
    cover: float,
    use_cover_07: bool = True,
    use_excess_reduction: bool = True,
    Avf_req: float = 0.0,
    Avf_prov: float = 0.0,
    s_prov: Optional[float] = None,
    n_prov: Optional[int] = None,
) -> Dict[str, Any]:
    """KDS 14 20 52 기준 보 수평이어치기 전단마찰보강근 정착길이 산정 (고강도 철근 보정계수 ψ_g 반영)."""
    bar_dia_int = int(bar_dia)
    db = float(REBAR_DB.get(bar_dia_int, float(max(bar_dia_int, 6))))
    ab = float(REBAR_AREA.get(bar_dia_int, math.pi * (db ** 2) / 4.0))
    fck_val = max(float(fck), 1.0)
    fy_val = max(float(fy), 1.0)

    # KDS 14 20 52 표 4.1-2 / 4.1.5: 고강도 철근 강도등급 보정계수 (SD600 과소산정 방지)
    if fy_val <= 400.0 + 1e-6:
        psi_g = 1.0
    elif fy_val <= 500.0 + 1e-6:
        psi_g = 1.0
    elif fy_val <= 550.0 + 1e-6:
        psi_g = 1.15
    else:
        psi_g = 1.30

    H_val = max(float(H), 100.0)
    h_bot = max(0.0, min(H_val, float(h_joint)))
    h_top = max(0.0, H_val - h_bot)
    cover_val = max(float(cover), 0.0)

    sqrt_fck_raw = math.sqrt(fck_val)
    sqrt_fck = min(sqrt_fck_raw, 8.4)
    sqrt_fck_capped = sqrt_fck_raw > 8.4

    Avf_req_val = max(float(Avf_req), 0.0)
    Avf_prov_val = max(float(Avf_prov), 0.0)
    # KDS 14 20 52: fy > 550 MPa 고강도 철근에서는 초과철근 저감 미적용 보수적 제한
    allow_excess = bool(use_excess_reduction) and (fy_val <= 550.0 + 1e-6)
    if allow_excess and Avf_req_val > 0.0 and Avf_prov_val > 0.0:
        excess_factor = min(1.0, Avf_req_val / Avf_prov_val)
        excess_applied = True
    else:
        excess_factor = 1.0
        excess_applied = False

    ld_coeff = 0.72 if bar_dia_int <= 19 else 0.90
    ld_min = 300.0
    ld_base = (ld_coeff * fy_val * psi_g / sqrt_fck) * db
    ld_after_excess = ld_base * excess_factor
    ld = max(ld_after_excess, ld_min)
    ld_min_applied = ld_after_excess < ld_min
    ld_cover_eff = cover_val
    req_h_straight = ld + ld_cover_eff

    cover_07_eligible = bar_dia_int <= 35
    cover_07_applied = bool(use_cover_07) and cover_07_eligible
    cover_07_factor = 0.7 if cover_07_applied else 1.0
    ldh_min = max(8.0 * db, 150.0)
    ldh_basic = (0.24 * fy_val * psi_g / sqrt_fck) * db
    ldh_base = ldh_basic * cover_07_factor
    ldh_after_excess = ldh_base * excess_factor
    ldh = max(ldh_after_excess, ldh_min)
    ldh_min_applied = ldh_after_excess < ldh_min
    ldh_cover_eff = max(cover_val, 50.0) if cover_07_applied else cover_val
    req_h_hook = ldh + ldh_cover_eff

    hook_90_ext = 12.0 * db
    stirrup_eligible = bar_dia_int <= 16
    stirrup_hook_ext = 6.0 * db

    def _eval_method(h_zone: float, l_base: float, l_applied: float, l_min: float, c_eff: float) -> Dict[str, Any]:
        h_avail = h_zone - c_eff
        req_h = l_applied + c_eff
        margin = h_avail - l_applied
        if h_avail >= l_applied:
            return {
                "h_avail": h_avail,
                "c_eff": c_eff,
                "l_base": l_base,
                "l_applied": l_applied,
                "l_min": l_min,
                "req_h": req_h,
                "margin": margin,
                "ok": True,
                "status_code": "OK",
                "status_label": "OK",
                "can_solve_by_excess": True,
                "Avf_need": Avf_req_val,
                "delta_Avf": 0.0,
                "ratio_vs_req": 1.0,
                "ratio_vs_prov": 1.0,
                "add_pct_vs_req": 0.0,
                "add_pct_vs_prov": 0.0,
                "s_need": int(s_prov) if (s_prov is not None and s_prov > 0) else None,
                "n_need": int(n_prov) if (n_prov is not None and n_prov > 0) else None,
                "n_add": 0,
                "excess_msg": f"정착 가능 (여유 +{margin:.1f} mm)",
            }

        if h_avail < l_min or fy_val > 550.0 + 1e-6:
            msg_reason = (
                f"최소 정착길이 하한({l_min:.0f} mm) 미만 — 초과철근 추가 배근으로도 해결 불가"
                if h_avail < l_min
                else "SD600(fy>550 MPa) 고강도 철근은 초과철근 저감 적용 제한"
            )
            return {
                "h_avail": h_avail,
                "c_eff": c_eff,
                "l_base": l_base,
                "l_applied": l_applied,
                "l_min": l_min,
                "req_h": req_h,
                "margin": margin,
                "ok": False,
                "status_code": "NG_BELOW_MIN",
                "status_label": "NG (하한 미만)" if h_avail < l_min else "NG (고강도 제한)",
                "can_solve_by_excess": False,
                "Avf_need": None,
                "delta_Avf": None,
                "ratio_vs_req": None,
                "ratio_vs_prov": None,
                "add_pct_vs_req": None,
                "add_pct_vs_prov": None,
                "s_need": None,
                "n_need": None,
                "n_add": None,
                "excess_msg": msg_reason,
            }

        ratio_vs_req = l_base / max(h_avail, 1e-6)
        add_pct_vs_req = max(0.0, (ratio_vs_req - 1.0) * 100.0)
        if Avf_req_val > 0.0:
            Avf_need = Avf_req_val * ratio_vs_req
            Avf_ref_prov = Avf_prov_val if Avf_prov_val > 0.0 else Avf_req_val
            delta_Avf = max(0.0, Avf_need - Avf_ref_prov)
            ratio_vs_prov = Avf_need / max(Avf_ref_prov, 1e-6)
            add_pct_vs_prov = max(0.0, (ratio_vs_prov - 1.0) * 100.0)
        else:
            Avf_need = 0.0
            delta_Avf = 0.0
            ratio_vs_prov = ratio_vs_req
            add_pct_vs_prov = add_pct_vs_req

        s_need = None
        if s_prov is not None and float(s_prov) > 0.0:
            s_need = max(int(math.floor(float(s_prov) / max(ratio_vs_prov, 1e-6))), 10)
        n_need = None
        n_add = None
        if n_prov is not None and int(n_prov) > 0:
            n_need = int(math.ceil(float(n_prov) * ratio_vs_prov))
            n_add = max(0, n_need - int(n_prov))
        elif Avf_need > 0.0:
            n_base = int(math.ceil(Avf_prov_val / ab)) if Avf_prov_val > 0.0 else int(math.ceil(Avf_req_val / ab))
            n_need = int(math.ceil(Avf_need / ab))
            n_add = max(0, n_need - n_base)

        parts = [f"소요 대비 {ratio_vs_req:.2f}배(+{add_pct_vs_req:.1f}%)"]
        if Avf_need > 0.0:
            parts.append(
                f"필요 {Avf_need:.0f} mm²/m (추가 ΔAvf={delta_Avf:.0f} mm²/m, 현 배근 대비 {ratio_vs_prov:.2f}배/+{add_pct_vs_prov:.1f}%)"
            )
        if s_need is not None and s_prov is not None:
            parts.append(f"간격 @{float(s_prov):.0f}→@{s_need} 이하")
        if n_need is not None:
            parts.append(f"최소 {n_need}EA/m (+{n_add}EA/m)")
        if not bool(use_excess_reduction):
            parts.append("[※ 초과철근 저감 옵션 해제 상태]")

        return {
            "h_avail": h_avail,
            "c_eff": c_eff,
            "l_base": l_base,
            "l_applied": l_applied,
            "l_min": l_min,
            "req_h": req_h,
            "margin": margin,
            "ok": False,
            "status_code": "NG_EXCESS_SOLVABLE",
            "status_label": "NG (초과배근 가능)",
            "can_solve_by_excess": True,
            "Avf_need": Avf_need,
            "delta_Avf": delta_Avf,
            "ratio_vs_req": ratio_vs_req,
            "ratio_vs_prov": ratio_vs_prov,
            "add_pct_vs_req": add_pct_vs_req,
            "add_pct_vs_prov": add_pct_vs_prov,
            "s_need": s_need,
            "n_need": n_need,
            "n_add": n_add,
            "excess_msg": " · ".join(parts),
        }

    def _judge_zone(zone_name: str, h_zone: float) -> Dict[str, Any]:
        st_m = _eval_method(h_zone, ld_base, ld, ld_min, ld_cover_eff)
        hk_m = _eval_method(h_zone, ldh_base, ldh, ldh_min, ldh_cover_eff)
        if st_m["ok"]:
            status_code = "STRAIGHT_OK"
            status_label = "일자 배근 가능"
            badge_cls = "badge-ok"
            guidance = (
                f"{zone_name} 일자 가용 깊이({st_m['h_avail']:.1f} mm) ≥ ld({ld:.1f} mm) — "
                f"일자(직선) 정착 및 90° 표준갈고리 정착 모두 가능합니다."
            )
        elif hk_m["ok"]:
            status_code = "HOOK_REQUIRED"
            status_label = "90° 표준갈고리 필요 (일자 불가)"
            badge_cls = "badge-warn"
            guidance = (
                f"{zone_name} 일자 배근은 {abs(st_m['margin']):.1f} mm 부족하나, 90° 표준갈고리 가용 깊이({hk_m['h_avail']:.1f} mm) ≥ ldh({ldh:.1f} mm)로 "
                f"90° 표준갈고리(구부린 끝 12db={hook_90_ext:.0f}mm 이상 연장) 정착이 가능합니다."
            )
        else:
            status_code = "INSUFFICIENT"
            status_label = "정착 깊이 부족 (90° 갈고리도 NG)"
            badge_cls = "badge-ng"
            if hk_m["can_solve_by_excess"]:
                guidance = (
                    f"{zone_name} 90° 표준갈고리 정착이 {abs(hk_m['margin']):.1f} mm 부족합니다. "
                    f"초과철근 저감 적용 시 [{hk_m['excess_msg']}]로 해결하거나, D16 이하 스터럽 정착·이어치기 위치 조정을 검토하세요."
                )
            else:
                guidance = (
                    f"{zone_name} 90° 갈고리 가용 깊이({hk_m['h_avail']:.1f} mm)가 {hk_m['excess_msg']}. "
                    f"별도 상세 검토 필요"
                )
        return {
            "zone_name": zone_name,
            "h_zone": h_zone,
            "straight": st_m,
            "hook90": hk_m,
            "status_code": status_code,
            "status_label": status_label,
            "badge_cls": badge_cls,
            "guidance": guidance,
        }

    top_z = _judge_zone("상부 구간", h_top)
    bot_z = _judge_zone("하부 구간", h_bot)
    anch_ok = (top_z["status_code"] != "INSUFFICIENT") and (bot_z["status_code"] != "INSUFFICIENT")

    return {
        "bar_dia": bar_dia_int,
        "db": db,
        "ab": ab,
        "fck": fck_val,
        "fy_eff": fy_val,
        "psi_g": psi_g,
        "sqrt_fck_raw": sqrt_fck_raw,
        "sqrt_fck": sqrt_fck,
        "sqrt_fck_capped": sqrt_fck_capped,
        "use_cover_07": cover_07_applied,
        "cover_07_factor": cover_07_factor,
        "use_excess_reduction": bool(use_excess_reduction),
        "excess_applied": excess_applied,
        "excess_factor": excess_factor,
        "Avf_req": Avf_req_val,
        "Avf_prov": Avf_prov_val,
        "s_prov": float(s_prov) if (s_prov is not None and float(s_prov) > 0) else None,
        "n_prov": int(n_prov) if (n_prov is not None and int(n_prov) > 0) else None,
        "ld_coeff": ld_coeff,
        "ld_base": ld_base,
        "ld": ld,
        "ld_min": ld_min,
        "ld_min_applied": ld_min_applied,
        "ld_cover_eff": ld_cover_eff,
        "req_h_straight": req_h_straight,
        "ldh_basic": ldh_basic,
        "ldh_base": ldh_base,
        "ldh": ldh,
        "ldh_min": ldh_min,
        "ldh_min_applied": ldh_min_applied,
        "ldh_cover_eff": ldh_cover_eff,
        "req_h_hook": req_h_hook,
        "hook_90_ext": hook_90_ext,
        "stirrup_eligible": stirrup_eligible,
        "stirrup_hook_ext": stirrup_hook_ext,
        "H": H_val,
        "h_top": h_top,
        "h_bot": h_bot,
        "cover": cover_val,
        "top": top_z,
        "bot": bot_z,
        "anch_ok": anch_ok,
    }


def evaluate_horizontal_joint(
    bw: float,
    H: float,
    cover: float,
    fck: float,
    fy: float,
    fyt: float,
    main_dia: int,
    top_bars: int,
    bot_bars: int,
    st_dia: int,
    st_legs: int,
    st_spacing: float,
    tension_zone: str,
    mu: float,
    P_perm: float = 0.0,
    precision_mode: bool = False,
    h_joint: Optional[float] = None,
    use_actual_vu: bool = False,
    actual_vu_kN: float = 0.0,
    moment_mode: Optional[str] = None,
    bot_dia: Optional[int] = None,
    is_isolated_rect: bool = False,
    top_layers: Optional[Sequence[int]] = None,
    bot_layers: Optional[Sequence[int]] = None,
    anch_bar_dia: Optional[int] = None,
) -> Dict[str, Any]:
    """KDS 기준 RC 보 수평 이어치기 전단마찰 및 정착 통합 검토 엔진."""
    bw = max(float(bw), 100.0)
    H = max(float(H), 150.0)
    cover = max(float(cover), 20.0)
    st_spacing = max(float(st_spacing), 10.0)
    st_legs = max(int(st_legs), 1)
    top_bars = max(int(top_bars), 1)
    bot_bars = max(int(bot_bars), 1)
    P_perm = max(float(P_perm), 0.0)
    fck_raw = max(float(fck), 1.0)
    mu_val = max(float(mu), 0.1)

    h_joint_explicit = h_joint is not None
    if h_joint is None:
        h_joint_val = H * 0.5
    else:
        h_joint_val = max(0.0, min(H, float(h_joint)))

    # KDS 14 20 22 전단철근 및 수평 다우얼바 설계기준항복강도: 스터럽/다우얼 강도 fyt 기준 (최대 500 MPa)
    HJ_MAX_FY = 500.0
    fyt_raw = max(float(fyt), 1.0)
    fy_raw = max(float(fy), 1.0)
    fyt_eff = min(fyt_raw, HJ_MAX_FY)
    fy_vf_eff = fyt_eff
    fyt_capped = fyt_raw > HJ_MAX_FY
    fy_vf_capped = fyt_raw > HJ_MAX_FY

    fck_v = min(fck_raw, 70.56)
    main_dia_int = int(main_dia)
    bot_dia_eff = int(bot_dia) if bot_dia is not None else main_dia_int
    is_top_tens = "상부" in str(tension_zone)
    active_dia = main_dia_int if is_top_tens else bot_dia_eff
    As_unit = REBAR_AREA.get(main_dia_int, 286.5)
    As_bot_unit = REBAR_AREA.get(bot_dia_eff, As_unit)
    As_st_unit = REBAR_AREA.get(int(st_dia), 71.33)

    resolved_top_lyrs = _resolve_beam_layers(bw, cover, main_dia_int, st_dia, top_bars, top_layers)
    resolved_bot_lyrs = _resolve_beam_layers(bw, cover, bot_dia_eff, st_dia, bot_bars, bot_layers)
    active_lyrs = resolved_top_lyrs if is_top_tens else resolved_bot_lyrs
    centroid_offset = _calc_layer_centroid_offset(cover, st_dia, active_dia, active_lyrs)
    d = max(H - centroid_offset, 50.0)
    Asv = As_st_unit * st_legs

    # 1. 공칭전단강도 Vn (N) — KDS 14 20 22
    Vc_N = (1.0 / 6.0) * math.sqrt(fck_v) * bw * d
    Vs_N_raw = (Asv * fyt_eff * d) / st_spacing
    Vs_max_N = (2.0 / 3.0) * math.sqrt(fck_v) * bw * d
    Vs_N = min(Vs_N_raw, Vs_max_N)
    Vn_N = Vc_N + Vs_N

    # KDS 14 20 22 4.6.4: 조면 vs 미조면(μ < 1.0) 콘크리트 압괴 상한강도 분리
    if mu_val < 1.0 - 1e-6:
        Vnh_max_1m = min(0.2 * fck_raw, 5.5) * bw * 1000.0
    else:
        Vnh_max_1m = min(0.2 * fck_raw, 3.3 + 0.08 * fck_raw, 11.0) * bw * 1000.0

    # 피복 영역 내부(h_joint <= cover 또는 h_joint >= H - cover)에 타설면이 위치하면 폐쇄형 스터럽이 관통·정착하지 못함
    h_joint_active = h_joint_val if (precision_mode or h_joint_explicit) else (H * 0.5)
    joint_in_cover_warn = (h_joint_active <= cover + 1e-6) or (h_joint_active >= H - cover - 1e-6)

    Vnh_1m_std = Vn_N * (1000.0 / d)
    Avf_total_std = Vnh_1m_std / max(fy_vf_eff * mu_val, 1e-6)
    Asv_1m_nominal = Asv * (1000.0 / st_spacing)
    Asv_1m = 0.0 if joint_in_cover_warn else Asv_1m_nominal
    st_strength_ratio = fyt_eff / max(fy_vf_eff, 1e-6)
    Asv_1m_eq = Asv_1m * st_strength_ratio
    Avf_P = (P_perm * 1000.0) / max(fy_vf_eff, 1e-6)
    Avf_req_std = max(0.0, Avf_total_std - Asv_1m_eq - Avf_P)

    # [B] 정밀 검토 모드 (모멘트 방향별 압축대 위치 + 타설 높이 h_joint 반영 전단 흐름 Q/I)
    Ec = 8500.0 * ((fck_raw + 4.0) ** (1.0 / 3.0))
    n_mod = 200000.0 / max(Ec, 1.0)

    def _calc_cracked_c(n_tens_bars: int, bar_area: Optional[float] = None) -> Tuple[float, float]:
        as_t = max(int(n_tens_bars), 1) * (As_unit if bar_area is None else bar_area)
        rho_t = as_t / max(bw * d, 1.0)
        k_t = math.sqrt((rho_t * n_mod) ** 2 + 2.0 * rho_t * n_mod) - rho_t * n_mod
        c_t = min(max(k_t * d, 0.20 * d), 0.55 * d)
        return k_t, c_t

    def _calc_alpha_q(y_from_comp: float, c_val: float) -> Tuple[float, bool]:
        if y_from_comp >= c_val:
            return 1.0, False
        aq = max(0.0, min(1.0, 1.0 - (1.0 - y_from_comp / max(c_val, 1e-6)) ** 2))
        return aq, True

    k_pos, c_pos = _calc_cracked_c(bot_bars, As_bot_unit)
    y_top = max(0.0, min(H, H - h_joint_active))
    if bool(is_isolated_rect):
        alpha_q_pos, in_comp_pos = _calc_alpha_q(y_top, c_pos)
    else:
        alpha_q_pos, in_comp_pos = 1.0, False

    k_neg, c_neg = _calc_cracked_c(top_bars, As_unit)
    y_bot = max(0.0, min(H, h_joint_active))
    alpha_q_neg, in_comp_neg = _calc_alpha_q(y_bot, c_neg)

    mm_str = str(moment_mode or "").strip()
    if "포락" in mm_str or "ENVELOPE" in mm_str.upper():
        comp_face = "ENVELOPE"
        moment_mode_label = "양방향 포락 (+M / -M 모멘트 반전 고려)"
        if alpha_q_pos >= alpha_q_neg:
            alpha_q, in_comp_zone = alpha_q_pos, in_comp_pos
            k_cr, c_depth, y_comp, governing_face = k_pos, c_pos, y_top, "TOP"
        else:
            alpha_q, in_comp_zone = alpha_q_neg, in_comp_neg
            k_cr, c_depth, y_comp, governing_face = k_neg, c_neg, y_bot, "BOTTOM"
    elif ("하부 압축" in mm_str) or ("-M" in mm_str) or ("부모멘트" in mm_str) or (mm_str == "" and is_top_tens):
        comp_face = "BOTTOM"
        governing_face = "BOTTOM"
        moment_mode_label = "부모멘트 -M (상부 인장 / 하부 압축)"
        alpha_q, in_comp_zone = alpha_q_neg, in_comp_neg
        k_cr, c_depth, y_comp = k_neg, c_neg, y_bot
    else:
        comp_face = "TOP"
        governing_face = "TOP"
        moment_mode_label = "정모멘트 +M (하부 인장 / 상부 압축)"
        alpha_q, in_comp_zone = alpha_q_pos, in_comp_pos
        k_cr, c_depth, y_comp = k_pos, c_pos, y_top

    if use_actual_vu and actual_vu_kN > 0.0:
        Vn_eff_N = (float(actual_vu_kN) * 1000.0) / 0.75
        shear_basis_str = f"계수전단력 Vu/φ ({actual_vu_kN:.1f}/0.75 = {Vn_eff_N/1000.0:.1f} kN)"
    else:
        Vn_eff_N = Vn_N
        shear_basis_str = f"최대 공칭전단강도 Vn ({Vn_N/1000.0:.1f} kN)"

    Vnh_1m_prec_base = Vn_eff_N * (1000.0 / d)
    Vnh_1m_prec = alpha_q * Vnh_1m_prec_base
    Avf_total_prec = Vnh_1m_prec / max(fy_vf_eff * mu_val, 1e-6)
    Avf_req_prec = max(0.0, Avf_total_prec - Asv_1m_eq - Avf_P)

    delta_Avf_total = max(0.0, Avf_total_std - Avf_total_prec)
    saving_pct_total = (delta_Avf_total / Avf_total_std * 100.0) if Avf_total_std > 1e-6 else 0.0
    delta_Avf_req = max(0.0, Avf_req_std - Avf_req_prec)
    saving_pct_req = (
        (delta_Avf_req / Avf_req_std * 100.0)
        if Avf_req_std > 1e-6
        else (100.0 if (Avf_req_std == 0 and Avf_req_prec == 0) else 0.0)
    )

    Vnh_1m = Vnh_1m_prec if precision_mode else Vnh_1m_std
    Avf_total = Avf_total_prec if precision_mode else Avf_total_std
    Avf_req = Avf_req_prec if precision_mode else Avf_req_std
    alpha_q_active = alpha_q if precision_mode else 1.0
    y_top_active = H - h_joint_active
    hj_max_ok = Vnh_1m <= Vnh_max_1m + 1e-6

    # 정착 적정성 통합 검증: 상·하부 가용 깊이가 최소 정착 조건을 만족하지 못하면 종합 OK 판정 금지
    chk_anch_dia = int(anch_bar_dia) if anch_bar_dia is not None else int(st_dia if Avf_req <= 1e-6 else max(int(st_dia), 13))
    anch_chk = evaluate_horizontal_joint_anchorage(
        bar_dia=chk_anch_dia,
        fck=fck_raw,
        fy=fy_raw,
        H=H,
        h_joint=h_joint_active,
        cover=cover,
        use_cover_07=False,
        use_excess_reduction=False,
        Avf_req=max(Avf_req, max(0.0, Avf_total - Avf_P)),
        Avf_prov=max(Asv_1m_eq, 1.0),
    )
    # D25 최대 규격 기준으로도 최소 90° 갈고리 하한(max(8*25.4, 150) + cover) 확인:
    # 특히 피복 내부이거나 상·하부 정착 불능(anch_chk NG) 시 종합 hj_ok = False
    min_zone_depth_for_any_anch = cover + max(150.0, 8.0 * REBAR_DB.get(25, 25.4))
    anch_depth_ok = (
        (not joint_in_cover_warn)
        and anch_chk["anch_ok"]
        and (h_joint_active >= min_zone_depth_for_any_anch - 1e-6)
        and ((H - h_joint_active) >= min_zone_depth_for_any_anch - 1e-6)
    )
    # 만약 anch_bar_dia가 명시적으로 지정된 경우 해당 규격의 anch_chk 결과를 직접 사용
    if anch_bar_dia is not None:
        anch_ok_combined = (not joint_in_cover_warn) and anch_chk["anch_ok"]
    else:
        anch_ok_combined = anch_depth_ok

    hj_sf_only_ok = (Avf_req <= 1e-6) and hj_max_ok and (not joint_in_cover_warn)
    hj_ok = hj_sf_only_ok and anch_ok_combined
    dc_hj = Avf_total / max(Asv_1m_eq + Avf_P, 1.0)

    Avf_need_for_st = max(0.0, Avf_total - Avf_P)
    s_req = (Asv * st_strength_ratio * 1000.0) / Avf_need_for_st if Avf_need_for_st > 1e-6 else st_spacing
    s_req_practical = max(int(math.floor(s_req / 10.0) * 10), 10) if Avf_need_for_st > 1e-6 else int(st_spacing)

    dowel_options: List[Dict[str, Any]] = []
    if Avf_req > 1e-6:
        for d_dia in [10, 13, 16, 19, 22, 25]:
            ab_d = REBAR_AREA[d_dia]
            ea_1m = max(1, math.ceil(Avf_req / ab_d))
            # 1000 / sp_1leg >= ea_1m 이 항상 성립하도록 ea_1m 기준 내림 처리
            sp_1leg = min(400, max(int(math.floor((1000.0 / ea_1m) / 5.0) * 5), 5))
            if (1000.0 / sp_1leg) < ea_1m - 1e-9:
                sp_1leg = max(1, int(math.floor(1000.0 / ea_1m)))
            sp_2leg = min(400, max(int(math.floor((2000.0 / ea_1m) / 5.0) * 5), 10))
            if (2000.0 / sp_2leg) < ea_1m - 1e-9:
                sp_2leg = max(1, int(math.floor(2000.0 / ea_1m)))
            dowel_options.append({
                "보강근 규격": f"D{d_dia}",
                "단면적 (mm²/본)": round(ab_d, 2),
                "1m당 최소 본수 (EA/m)": f"{ea_1m} EA/m",
                "1열(1가닥) 배근 간격": f"1-D{d_dia} @ {sp_1leg} mm",
                "2열(양측 2가닥) 배근 간격": f"2-D{d_dia} @ {sp_2leg} mm",
                "확보 보강 단면적 (mm²/m)": round(ea_1m * ab_d, 1),
            })

    return {
        "bw": bw,
        "H": H,
        "d": d,
        "cover": cover,
        "fck_v": fck_v,
        "fyt_eff": fyt_eff,
        "fy_vf_eff": fy_vf_eff,
        "fyt_capped": fyt_capped,
        "fy_vf_capped": fy_vf_capped,
        "joint_in_cover_warn": joint_in_cover_warn,
        "Asv": Asv,
        "Asv_1m": Asv_1m,
        "Asv_1m_nominal": Asv_1m_nominal,
        "Asv_1m_eq": Asv_1m_eq,
        "st_strength_ratio": st_strength_ratio,
        "Avf_P": Avf_P,
        "Vnh_max_1m_kN": Vnh_max_1m / 1000.0,
        "hj_max_ok": hj_max_ok,
        "Vc_kN": Vc_N / 1000.0,
        "Vs_kN": Vs_N / 1000.0,
        "Vn_kN": Vn_N / 1000.0,
        "Vn_eff_kN": (Vn_eff_N if precision_mode else Vn_N) / 1000.0,
        "shear_basis_str": shear_basis_str if precision_mode else f"최대 공칭전단강도 Vn ({Vn_N/1000.0:.1f} kN)",
        "c_depth": c_depth,
        "k_cr": k_cr,
        "c_pos": c_pos,
        "c_neg": c_neg,
        "alpha_q_pos": alpha_q_pos,
        "alpha_q_neg": alpha_q_neg,
        "comp_face": comp_face,
        "governing_face": governing_face,
        "moment_mode_label": moment_mode_label,
        "h_joint": h_joint_active,
        "y_top": y_top_active,
        "y_comp": y_comp if precision_mode else (H * 0.5),
        "in_comp_zone": in_comp_zone if precision_mode else False,
        "alpha_q": alpha_q_active,
        "alpha_q_prec": alpha_q,
        "Vnh_1m_kN": Vnh_1m / 1000.0,
        "Vnh_1m_std_kN": Vnh_1m_std / 1000.0,
        "Vnh_1m_prec_kN": Vnh_1m_prec / 1000.0,
        "Avf_total": Avf_total,
        "Avf_total_std": Avf_total_std,
        "Avf_total_prec": Avf_total_prec,
        "Avf_req": Avf_req,
        "Avf_req_std": Avf_req_std,
        "Avf_req_prec": Avf_req_prec,
        "delta_Avf_total": delta_Avf_total,
        "saving_pct_total": saving_pct_total,
        "delta_Avf_req": delta_Avf_req,
        "saving_pct_req": saving_pct_req,
        "hj_sf_only_ok": hj_sf_only_ok,
        "anch_ok": anch_ok_combined,
        "hj_ok": hj_ok,
        "dc_hj": dc_hj,
        "s_req": s_req,
        "s_req_practical": s_req_practical,
        "dowel_options": dowel_options,
        "precision_mode": precision_mode,
        "is_isolated_rect": bool(is_isolated_rect),
    }
