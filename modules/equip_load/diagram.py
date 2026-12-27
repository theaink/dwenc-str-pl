"""골조 장비하중 단면·상하부 배근·J/S 보강 위치·4개 내력비 게이지 SVG 시각화.

- 실제 슬래브 배근 형상 반영: 지점부 [단부 상부근(-M)] + 경간 중앙부 [중앙 하부근(+M)] 분리 도식
- 우측 내력비 게이지: 1차(보·기둥) / 2차-①(중앙 하부휨) / 2차-②(단부 상부휨) / 3차(바퀴 펀칭)
"""

from __future__ import annotations

from html import escape
from typing import Any, Dict, List


def _status_colors(level: str):
    if level == "ok":
        return ("#15803d", "#dcfce7", "#86efac")
    if level == "warn":
        return ("#b45309", "#fef3c7", "#fcd34d")
    if level == "ng":
        return ("#dc2626", "#fee2e2", "#fca5a5")
    return ("#475569", "#f1f5f9", "#cbd5e1")


def _compact_svg(raw: str) -> str:
    """CommonMark 4칸 들여쓰기 코드블록 오인식 방지."""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def render_equipment_svg(
    res: Dict[str, Any],
    zone: Dict[str, Any] | None,
    common: Dict[str, Any],
) -> str:
    """선택된 장비-구역 조합의 구조단면(단부상부근+중앙하부근) · J/S 보강 · 내력비 게이지 SVG."""
    ztype = res.get("struct_type", "-")
    js_mode = str(common.get("js_mode", "보 중앙 J/S"))
    js_spacing = float(common.get("js_spacing", 2.0) or 2.0)
    im = float(common.get("Im", 1.30))

    raw_model = str(res.get("model", ""))
    model_esc = escape(raw_model)
    model_short_esc = escape(raw_model[:15])
    zone_esc = escape(str(res.get("zone", "")))
    cat = str(res.get("category", ""))
    cat_esc = escape(cat)
    final_esc = escape(str(res.get("final_status", "")))
    fg, bg, bd = _status_colors(res.get("final_level", "muted"))

    h_mm = int(round(float(zone["h_mm"]))) if zone else 180
    fck = float(zone["fck"]) if zone else 24.0
    bot_rebar_txt = escape(str(zone.get("rebar_text", "-"))) if zone else "-"
    top_rebar_txt = escape(str(zone.get("top_rebar_text", bot_rebar_txt))) if zone else "-"
    ls = float(zone.get("Ls_m", 0.0)) if zone else 0.0
    lg = float(zone.get("Lg_m", 0.0)) if zone else 0.0
    lavail = float(zone.get("Lavail", 50.0)) if zone else 50.0

    slab_y = 142
    slab_h = 34 if ztype != "기초(내수압포함)" else 46
    slab_x1, slab_x2 = 48, 478
    base_y = 268

    support_svg = ""
    span_dim_svg = ""
    rebar_svg = ""
    eq_cx = 263

    y_top_bar = slab_y + 6
    y_bot_bar = slab_y + slab_h - 6

    if ztype == "기초(내수압포함)":
        eq_cx = 263
        # 매트 슬래브 상·하부 전면 복배근 표현
        rebar_svg = (
            f'<line x1="{slab_x1 + 8}" y1="{y_top_bar}" x2="{slab_x2 - 8}" y2="{y_top_bar}" stroke="#b45309" stroke-width="2.2" stroke-dasharray="8,3"/>'
            f'<line x1="{slab_x1 + 8}" y1="{y_bot_bar}" x2="{slab_x2 - 8}" y2="{y_bot_bar}" stroke="#1e3a8a" stroke-width="2.4" stroke-dasharray="8,3"/>'
        )
        hatch = "".join(
            f'<line x1="{x}" y1="{slab_y + slab_h}" x2="{x - 16}" y2="{slab_y + slab_h + 56}" stroke="#cbd5e1" stroke-width="1.3"/>'
            for x in range(slab_x1 + 14, slab_x2 + 10, 22)
        )
        support_svg = (
            f'<rect x="{slab_x1}" y="{slab_y + slab_h}" width="{slab_x2 - slab_x1}" height="56" fill="#e2e8f0" stroke="#94a3b8" stroke-width="1.2"/>'
            + hatch
            + f'<rect x="128" y="{slab_y + slab_h + 16}" width="270" height="24" rx="6" fill="rgba(255,255,255,0.9)"/>'
            + f'<text x="263" y="{slab_y + slab_h + 32}" text-anchor="middle" font-size="11" font-weight="800" fill="#334155">'
            + f'지반 직접 지지 (허용지내력 {lavail:.0f} kN/㎡ · 45° 하중분산)</text>'
        )

    elif ztype == "RC라멘":
        n_spans = 3 if (ls > 0 and lg / ls >= 2.6) else 2
        gw, gh = 34, 48
        sw, sh = 28, 32

        g_left_cx = slab_x1 + gw / 2.0
        g_right_cx = slab_x2 - gw / 2.0
        total_clear_c2c = g_right_cx - g_left_cx
        sub_centers = [g_left_cx + total_clear_c2c * (k / n_spans) for k in range(1, n_spans)]
        nodes: List[float] = [g_left_cx] + sub_centers + [g_right_cx]
        span_px = total_clear_c2c / n_spans

        first_sub_cx = sub_centers[0]
        eq_cx = int(round((g_left_cx + first_sub_cx) / 2.0))

        # 실제 슬래브 휨배근 표현: 지점부 단부 상부근(주황/적갈색 실선) + 경간 중앙 하부근(네이비 실선)
        ext = span_px * 0.32  # 지점 중심에서 약 0.3L 연장
        # 좌·우 단부 상부근 + 내측 작은보 상부근
        rebar_svg += (
            f'<line x1="{slab_x1 + 5:.1f}" y1="{y_top_bar}" x2="{g_left_cx + ext:.1f}" y2="{y_top_bar}" stroke="#d97706" stroke-width="2.5" stroke-linecap="round"/>'
            f'<line x1="{g_right_cx - ext:.1f}" y1="{y_top_bar}" x2="{slab_x2 - 5:.1f}" y2="{y_top_bar}" stroke="#d97706" stroke-width="2.5" stroke-linecap="round"/>'
        )
        for scx in sub_centers:
            rebar_svg += f'<line x1="{scx - ext:.1f}" y1="{y_top_bar}" x2="{scx + ext:.1f}" y2="{y_top_bar}" stroke="#d97706" stroke-width="2.5" stroke-linecap="round"/>'
        # 각 경간 중앙 하부근
        for k in range(n_spans):
            bx1 = nodes[k] + span_px * 0.14
            bx2 = nodes[k + 1] - span_px * 0.14
            rebar_svg += f'<line x1="{bx1:.1f}" y1="{y_bot_bar}" x2="{bx2:.1f}" y2="{y_bot_bar}" stroke="#1e3a8a" stroke-width="2.6" stroke-linecap="round"/>'

        # 양단 기둥 + 큰보
        col_top = slab_y + slab_h + gh
        support_svg += (
            f'<rect x="{slab_x1 + 5}" y="{col_top}" width="{gw - 10}" height="{base_y - col_top}" fill="#e2e8f0" stroke="#64748b" stroke-width="1.2"/>'
            f'<rect x="{slab_x2 - gw + 5}" y="{col_top}" width="{gw - 10}" height="{base_y - col_top}" fill="#e2e8f0" stroke="#64748b" stroke-width="1.2"/>'
            f'<rect x="{slab_x1}" y="{slab_y + slab_h}" width="{gw}" height="{gh}" fill="#94a3b8" stroke="#1e293b" stroke-width="1.5"/>'
            f'<rect x="{slab_x2 - gw}" y="{slab_y + slab_h}" width="{gw}" height="{gh}" fill="#94a3b8" stroke="#1e293b" stroke-width="1.5"/>'
            f'<text x="{g_left_cx}" y="{slab_y + slab_h + 28}" text-anchor="middle" font-size="10" font-weight="900" fill="#0f172a">큰보</text>'
            f'<text x="{g_right_cx}" y="{slab_y + slab_h + 28}" text-anchor="middle" font-size="10" font-weight="900" fill="#0f172a">큰보</text>'
        )
        for scx in sub_centers:
            sx = scx - sw / 2.0
            support_svg += (
                f'<rect x="{sx:.1f}" y="{slab_y + slab_h}" width="{sw}" height="{sh}" fill="#bae6fd" stroke="#0369a1" stroke-width="1.5"/>'
                f'<text x="{scx:.1f}" y="{slab_y + slab_h + 20}" text-anchor="middle" font-size="9.5" font-weight="900" fill="#0c4a6e">작은보</text>'
            )

        support_svg += f'<line x1="36" y1="{base_y}" x2="490" y2="{base_y}" stroke="#64748b" stroke-width="1.6" stroke-dasharray="6,3"/>'

        if js_mode == "보 중앙 J/S":
            js_top = slab_y + slab_h + sh
            for scx in sub_centers:
                support_svg += (
                    f'<line x1="{scx:.1f}" y1="{js_top}" x2="{scx:.1f}" y2="{base_y}" stroke="#0284c7" stroke-width="5"/>'
                    f'<rect x="{scx - 9:.1f}" y="{js_top}" width="18" height="4.5" fill="#0369a1"/>'
                    f'<rect x="{scx - 9:.1f}" y="{base_y - 4.5}" width="18" height="4.5" fill="#0369a1"/>'
                )
            lbl_cx = (sub_centers[-1] + g_right_cx) / 2.0 if n_spans == 2 else 360
            support_svg += (
                f'<rect x="{lbl_cx - 88:.1f}" y="216" width="176" height="38" rx="6" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.1"/>'
                f'<text x="{lbl_cx:.1f}" y="231" text-anchor="middle" font-size="9.5" font-weight="800" fill="#1d4ed8">작은보 J/S → 1차 하부전달</text>'
                f'<text x="{lbl_cx:.1f}" y="246" text-anchor="middle" font-size="9" font-weight="700" fill="#475569">슬래브(Ls={ls:.1f}m)는 원스팬 거동</text>'
            )
        elif js_mode == "슬래브 직하부 J/S":
            js_top_sub = slab_y + slab_h + sh
            for scx in sub_centers:
                support_svg += (
                    f'<line x1="{scx:.1f}" y1="{js_top_sub}" x2="{scx:.1f}" y2="{base_y}" stroke="#059669" stroke-width="4.5"/>'
                    f'<rect x="{scx - 8:.1f}" y="{js_top_sub}" width="16" height="4" fill="#047857"/>'
                    f'<rect x="{scx - 8:.1f}" y="{base_y - 4}" width="16" height="4" fill="#047857"/>'
                )
            for k in range(len(nodes) - 1):
                mid_sx = (nodes[k] + nodes[k + 1]) / 2.0
                support_svg += (
                    f'<line x1="{mid_sx:.1f}" y1="{slab_y + slab_h}" x2="{mid_sx:.1f}" y2="{base_y}" stroke="#059669" stroke-width="4.5"/>'
                    f'<rect x="{mid_sx - 9:.1f}" y="{slab_y + slab_h}" width="18" height="4.5" fill="#047857"/>'
                    f'<rect x="{mid_sx - 9:.1f}" y="{base_y - 4.5}" width="18" height="4.5" fill="#047857"/>'
                )
            support_svg += (
                f'<rect x="140" y="220" width="246" height="34" rx="6" fill="rgba(236,253,245,0.94)" stroke="#6ee7b7" stroke-width="1.2"/>'
                f'<text x="263" y="234" text-anchor="middle" font-size="9.5" font-weight="800" fill="#047857">슬래브 직하부 + 보 J/S (@{js_spacing:.1f}m)</text>'
                f'<text x="263" y="248" text-anchor="middle" font-size="9" font-weight="700" fill="#065f46">1차 하부전달 + 2차 유효스팬 Leff={res["L_eff"]:.1f}m</text>'
            )
        else:
            support_svg += (
                f'<rect x="155" y="224" width="216" height="28" rx="6" fill="#f8fafc" stroke="#cbd5e1"/>'
                f'<text x="263" y="242" text-anchor="middle" font-size="10" font-weight="800" fill="#475569">'
                f'미보강 (큰보-작은보-큰보 원스팬 거동)</text>'
            )

        if ls > 0:
            span_dim_svg = (
                f'<line x1="{g_left_cx:.1f}" y1="284" x2="{first_sub_cx:.1f}" y2="284" stroke="#0369a1" stroke-width="1.3"/>'
                f'<line x1="{g_left_cx:.1f}" y1="279" x2="{g_left_cx:.1f}" y2="289" stroke="#0369a1" stroke-width="1.3"/>'
                f'<line x1="{first_sub_cx:.1f}" y1="279" x2="{first_sub_cx:.1f}" y2="289" stroke="#0369a1" stroke-width="1.3"/>'
                f'<rect x="{eq_cx - 42}" y="275" width="84" height="16" rx="3" fill="#eff6ff"/>'
                f'<text x="{eq_cx}" y="287" text-anchor="middle" font-size="9.8" font-weight="800" fill="#0369a1">슬래브 Ls={ls:.1f}m</text>'
                f'<line x1="{g_left_cx:.1f}" y1="306" x2="{g_right_cx:.1f}" y2="306" stroke="#1e293b" stroke-width="1.3"/>'
                f'<line x1="{g_left_cx:.1f}" y1="300" x2="{g_left_cx:.1f}" y2="312" stroke="#1e293b" stroke-width="1.3"/>'
                f'<line x1="{g_right_cx:.1f}" y1="300" x2="{g_right_cx:.1f}" y2="312" stroke="#1e293b" stroke-width="1.3"/>'
                f'<rect x="195" y="297" width="136" height="16" rx="3" fill="#ffffff"/>'
                f'<text x="263" y="309" text-anchor="middle" font-size="10" font-weight="900" fill="#0f172a">큰보(기둥) Lg = {lg:.1f}m</text>'
            )

    else:
        # 무량판: 양단 기둥 상부 주열대 단부 상부근 + 중앙부 하부근 표현
        eq_cx = 263
        cw = 38
        c_left_cx = slab_x1 + cw / 2.0
        c_right_cx = slab_x2 - cw / 2.0
        span_px = c_right_cx - c_left_cx
        ext = span_px * 0.30
        rebar_svg = (
            f'<line x1="{slab_x1 + 5}" y1="{y_top_bar}" x2="{c_left_cx + ext:.1f}" y2="{y_top_bar}" stroke="#d97706" stroke-width="2.6" stroke-linecap="round"/>'
            f'<line x1="{c_right_cx - ext:.1f}" y1="{y_top_bar}" x2="{slab_x2 - 5}" y2="{y_top_bar}" stroke="#d97706" stroke-width="2.6" stroke-linecap="round"/>'
            f'<line x1="{c_left_cx + span_px*0.14:.1f}" y1="{y_bot_bar}" x2="{c_right_cx - span_px*0.14:.1f}" y2="{y_bot_bar}" stroke="#1e3a8a" stroke-width="2.6" stroke-linecap="round"/>'
        )
        support_svg += (
            f'<rect x="{slab_x1}" y="{slab_y + slab_h}" width="{cw}" height="{base_y - (slab_y + slab_h)}" fill="#cbd5e1" stroke="#475569" stroke-width="1.4"/>'
            f'<rect x="{slab_x2 - cw}" y="{slab_y + slab_h}" width="{cw}" height="{base_y - (slab_y + slab_h)}" fill="#cbd5e1" stroke="#475569" stroke-width="1.4"/>'
            f'<text x="{c_left_cx}" y="{slab_y + slab_h + 36}" text-anchor="middle" font-size="10" font-weight="800" fill="#1e293b">기둥</text>'
            f'<text x="{c_right_cx}" y="{slab_y + slab_h + 36}" text-anchor="middle" font-size="10" font-weight="800" fill="#1e293b">기둥</text>'
            f'<line x1="36" y1="{base_y}" x2="490" y2="{base_y}" stroke="#64748b" stroke-width="1.6" stroke-dasharray="6,3"/>'
        )
        if js_mode == "보 중앙 J/S":
            for jx in (c_left_cx + 32, c_right_cx - 32):
                support_svg += (
                    f'<line x1="{jx}" y1="{slab_y + slab_h}" x2="{jx}" y2="{base_y}" stroke="#0284c7" stroke-width="4.5"/>'
                    f'<rect x="{jx - 8}" y="{slab_y + slab_h}" width="16" height="4.5" fill="#0369a1"/>'
                    f'<rect x="{jx - 8}" y="{base_y - 4.5}" width="16" height="4.5" fill="#0369a1"/>'
                )
            support_svg += (
                f'<rect x="135" y="216" width="256" height="38" rx="7" fill="#eff6ff" stroke="#93c5fd" stroke-width="1.2"/>'
                f'<text x="263" y="232" text-anchor="middle" font-size="10" font-weight="800" fill="#1d4ed8">주열대 J/S 보강 → 1차 하부전달 OK</text>'
                f'<text x="263" y="247" text-anchor="middle" font-size="9.5" font-weight="700" fill="#475569">중앙부 슬래브는 원스팬 Ls={ls:.1f}m 검토</text>'
            )
        elif js_mode == "슬래브 직하부 J/S":
            for jx in (175, 263, 351):
                support_svg += (
                    f'<line x1="{jx}" y1="{slab_y + slab_h}" x2="{jx}" y2="{base_y}" stroke="#059669" stroke-width="4.5"/>'
                    f'<rect x="{jx - 9}" y="{slab_y + slab_h}" width="18" height="4.5" fill="#047857"/>'
                    f'<rect x="{jx - 9}" y="{base_y - 4.5}" width="18" height="4.5" fill="#047857"/>'
                )
            support_svg += (
                f'<rect x="132" y="216" width="262" height="38" rx="7" fill="rgba(236,253,245,0.94)" stroke="#6ee7b7" stroke-width="1.2"/>'
                f'<text x="263" y="232" text-anchor="middle" font-size="10" font-weight="800" fill="#047857">슬래브 직하부 J/S 보강 (@{js_spacing:.1f}m)</text>'
                f'<text x="263" y="247" text-anchor="middle" font-size="9.5" font-weight="700" fill="#065f46">1차 하부전달 + 2차 유효스팬 Leff={res["L_eff"]:.1f}m</text>'
            )
        else:
            support_svg += (
                f'<rect x="148" y="222" width="230" height="30" rx="7" fill="#f8fafc" stroke="#cbd5e1"/>'
                f'<text x="263" y="241" text-anchor="middle" font-size="10" font-weight="800" fill="#475569">'
                f'무량판 미보강 (기둥 스팬 Ls={ls:.1f}m)</text>'
            )
        if ls > 0:
            span_dim_svg = (
                f'<line x1="{c_left_cx}" y1="296" x2="{c_right_cx}" y2="296" stroke="#1e293b" stroke-width="1.3"/>'
                f'<line x1="{c_left_cx}" y1="290" x2="{c_left_cx}" y2="302" stroke="#1e293b" stroke-width="1.3"/>'
                f'<line x1="{c_right_cx}" y1="290" x2="{c_right_cx}" y2="302" stroke="#1e293b" stroke-width="1.3"/>'
                f'<rect x="190" y="287" width="146" height="17" rx="4" fill="#ffffff"/>'
                f'<text x="263" y="300" text-anchor="middle" font-size="10" font-weight="900" fill="#0f172a">무량판 스팬 Ls={ls:.1f}m / Lg={lg:.1f}m</text>'
            )

    # 장비 실루엣 + 집중하중 화살표 + 펀칭 콘
    half_wheel = 34 if ztype == "RC라멘" else 46
    box_w = 114 if ztype == "RC라멘" else 142
    eq_w1_x = eq_cx - half_wheel
    eq_w2_x = eq_cx + half_wheel
    pd_val = res["total_weight_kN"] * im
    ax_note = escape(str(res.get("axle_desc") or ("2축 전륜집중 (45%)" if cat == "지게차" else "윤하중 분배")))

    punch_cone_svg = (
        f'<line x1="{eq_w1_x - 6}" y1="{slab_y}" x2="{eq_w1_x - 20}" y2="{slab_y + slab_h}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="3,2"/>'
        f'<line x1="{eq_w1_x + 6}" y1="{slab_y}" x2="{eq_w1_x + 20}" y2="{slab_y + slab_h}" stroke="#dc2626" stroke-width="1.5" stroke-dasharray="3,2"/>'
    )
    equip_svg = (
        f'<rect x="{eq_cx - box_w/2:.1f}" y="72" width="{box_w}" height="40" rx="7" fill="#1e3a8a" stroke="#0f172a" stroke-width="1.4"/>'
        f'<text x="{eq_cx}" y="89" text-anchor="middle" font-size="10.5" font-weight="800" fill="#ffffff">{model_short_esc}</text>'
        f'<text x="{eq_cx}" y="104" text-anchor="middle" font-size="9" font-weight="600" fill="#bfdbfe">P={res["total_weight_kN"]:.1f}kN×{im:.2f}</text>'
        f'<circle cx="{eq_w1_x}" cy="119" r="9.5" fill="#334155" stroke="#0f172a" stroke-width="1.5"/>'
        f'<circle cx="{eq_w1_x}" cy="119" r="3.5" fill="#cbd5e1"/>'
        f'<circle cx="{eq_w2_x}" cy="119" r="9.5" fill="#334155" stroke="#0f172a" stroke-width="1.5"/>'
        f'<circle cx="{eq_w2_x}" cy="119" r="3.5" fill="#cbd5e1"/>'
        f'<line x1="{eq_w1_x}" y1="128" x2="{eq_w1_x}" y2="{slab_y - 3}" stroke="#dc2626" stroke-width="2.6"/>'
        f'<polygon points="{eq_w1_x},{slab_y} {eq_w1_x-4.5},{slab_y-6.5} {eq_w1_x+4.5},{slab_y-6.5}" fill="#dc2626"/>'
        f'<line x1="{eq_w2_x}" y1="128" x2="{eq_w2_x}" y2="{slab_y - 3}" stroke="#dc2626" stroke-width="1.9"/>'
        f'<polygon points="{eq_w2_x},{slab_y} {eq_w2_x-4},{slab_y-6} {eq_w2_x+4},{slab_y-6}" fill="#dc2626"/>'
        f'<text x="263" y="56" text-anchor="middle" font-size="10.6" font-weight="800" fill="#dc2626">'
        f'동적 하중 Im·P = {pd_val:.1f} kN ({cat_esc} · {ax_note})</text>'
    )

    # 배근 범례 배지 (상부근 vs 하부근 색상 구분)
    rebar_legend_svg = (
        f'<rect x="50" y="317" width="426" height="20" rx="5" fill="#f8fafc" stroke="#e2e8f0"/>'
        f'<line x1="62" y1="327" x2="80" y2="327" stroke="#1e3a8a" stroke-width="2.6" stroke-linecap="round"/>'
        f'<text x="85" y="331" font-size="9.5" font-weight="800" fill="#1e3a8a">중앙 하부근 {bot_rebar_txt}</text>'
        f'<line x1="212" y1="327" x2="230" y2="327" stroke="#d97706" stroke-width="2.6" stroke-linecap="round"/>'
        f'<text x="235" y="331" font-size="9.5" font-weight="800" fill="#b45309">단부 상부근 {top_rebar_txt}</text>'
        f'<text x="366" y="331" font-size="9.5" font-weight="700" fill="#475569">h={h_mm}mm · fck={fck:.0f}MPa</text>'
    )

    # 우측 4줄 내력비 게이지 (1차 보·기둥 / 2차-① 중앙 하부휨 / 2차-② 단부 상부휨 / 3차 바퀴 펀칭)
    def _bar(y: int, title: str, sub: str, status_txt: str, ratio: float, ok: bool, is_na: bool = False) -> str:
        pct = min(max(ratio * 100.0, 0.0), 130.0)
        bar_w = int(round(pct * 2.5))
        if is_na:
            c_fill, c_txt = "#94a3b8", "#64748b"
            bar_w = 0
        elif ok:
            c_fill, c_txt = "#137fec", "#15803d"
        else:
            c_fill, c_txt = "#dc2626", "#dc2626"
        return (
            f'<text x="536" y="{y}" font-size="11.2" font-weight="800" fill="#0f172a">{escape(title)}</text>'
            f'<text x="866" y="{y}" text-anchor="end" font-size="11.2" font-weight="900" fill="{c_txt}">{escape(status_txt)}</text>'
            f'<text x="536" y="{y + 14}" font-size="9.6" font-weight="600" fill="#64748b">{escape(sub)}</text>'
            f'<rect x="536" y="{y + 19}" width="325" height="12" rx="6" fill="#e2e8f0"/>'
            f'<rect x="536" y="{y + 19}" width="{bar_w}" height="12" rx="6" fill="{c_fill}"/>'
            f'<line x1="{536 + 250}" y1="{y + 16}" x2="{536 + 250}" y2="{y + 34}" stroke="#0f172a" stroke-width="1.5" stroke-dasharray="3,2"/>'
        )

    is_mat = ztype == "기초(내수압포함)"
    s1_na = res["stage1_text"].startswith("OK (J/S")
    if is_mat:
        s1_title = "1차 · 기초 하부 지반 지내력"
        s1_sub = f"접지압 weq = {res['weq_text']} kN/㎡  vs  허용지내력 qa = {lavail:.1f} kN/㎡ (45° 분산)"
    else:
        s1_title = "1차 · 보/기둥 여유하중"
        s1_sub = "J/S 보강으로 보·기둥 하중 하부 직접 전달" if s1_na else f"weq = {res['weq_text']} kN/㎡  vs  여유 Lavail = {lavail:.1f} kN/㎡"

    s2_pos_sub = "지반 지지 기초판 (휨 생략 · 1차 지내력/3차 지압·펀칭)" if is_mat else f"+Mu = {res.get('Mu_pos', 0):.1f}  vs  φMn+(하부 {bot_rebar_txt}) = {res.get('phi_Mn_pos', 0):.1f} kN·m/m"
    s2_neg_sub = "지반 지지 기초판 (휨 생략 · 1차 지내력/3차 지압·펀칭)" if is_mat else f"-Mu = {res.get('Mu_neg', 0):.1f}  vs  φMn-(상부 {top_rebar_txt}) = {res.get('phi_Mn_neg', 0):.1f} kN·m/m"
    is_mat_out = is_mat and (res.get("outrigger") == "검토") and float(res.get("P_out_kN", 0.0) or 0.0) > 0
    if is_mat_out:
        s3_title = "3차 · 기초 아웃리거 지압강도"
        s3_sub = f"요구 fck,req = {float(res.get('bearing_fck_req', 0.0)):.2f} MPa  vs  기초 fck = {fck:.1f} MPa"
        s3_na = False
    elif is_mat:
        s3_title = "3차 · 기초 바퀴 지압·펀칭"
        s3_sub = f"Vu = {res['Vu']:.1f} kN  vs  min(지압 {float(res.get('wheel_bearing_cap', 0.0)):.1f}, 펀칭 {res['phi_Vc']:,.1f}) kN"
        s3_na = False
    else:
        s3_title = "3차 · 바퀴 국부 펀칭전단"
        s3_sub = f"Vu = {res['Vu']:.1f} kN  vs  φVc = {res['phi_Vc']:,.1f} kN"
        s3_na = False

    bars_svg = (
        _bar(82, s1_title, s1_sub, res["stage1_text"], res["stage1_ratio"], res["stage1_ok"], is_na=s1_na)
        + _bar(138, "2차-① · 슬래브 중앙 하부휨 (+M)", s2_pos_sub, res.get("stage2_pos_text", "-"), res.get("ratio_pos", 0.0), res.get("pos_ok", True), is_na=is_mat)
        + _bar(194, "2차-② · 슬래브 단부 상부휨 (-M)", s2_neg_sub, res.get("stage2_neg_text", "-"), res.get("ratio_neg", 0.0), res.get("neg_ok", True), is_na=is_mat)
        + _bar(250, s3_title, s3_sub, res["stage3_text"], res["stage3_ratio"], res["stage3_ok"], is_na=s3_na)
    )

    raw_svg = f"""
<svg viewBox="0 0 900 346" xmlns="http://www.w3.org/2000/svg" style="width:100%; max-width:920px; height:auto; background:#ffffff; border:1px solid #dbe2ea; border-radius:12px;">
  <rect x="0" y="0" width="900" height="40" rx="12" fill="#f8fafc"/>
  <line x1="0" y1="40" x2="900" y2="40" stroke="#e2e8f0" stroke-width="1"/>
  <text x="18" y="25" font-size="13" font-weight="900" fill="#0f172a">검토 모식도: {model_esc}  @  {zone_esc} ({escape(ztype)})</text>
  <rect x="678" y="8" width="206" height="24" rx="12" fill="{bg}" stroke="{bd}" stroke-width="1.2"/>
  <text x="781" y="24" text-anchor="middle" font-size="11.3" font-weight="900" fill="{fg}">{final_esc}</text>
  <rect x="{slab_x1}" y="{slab_y}" width="{slab_x2 - slab_x1}" height="{slab_h}" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.5"/>
  {punch_cone_svg}
  {rebar_svg}
  {equip_svg}
  {support_svg}
  {span_dim_svg}
  {rebar_legend_svg}
  <line x1="512" y1="52" x2="512" y2="334" stroke="#e2e8f0" stroke-width="1.2"/>
  <text x="536" y="60" font-size="12.3" font-weight="900" fill="#0f172a">단계별 내력비 게이지 (검정 점선 = 설계강도 100% 한계)</text>
  <text x="{536 + 250}" y="302" text-anchor="middle" font-size="9.5" font-weight="800" fill="#0f172a">▲ 100% 한계선</text>
  {bars_svg}
  <text x="866" y="328" text-anchor="end" font-size="10" font-weight="600" fill="#64748b">아웃리거: {escape(str(res['outrigger']))} (축하중 {res['P_out_kN']:.1f} kN)</text>
</svg>
"""
    return _compact_svg(raw_svg)
