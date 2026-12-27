"""[모듈 2] RC 보 이어치기 단면·종단면·CAD 원본 셀 SVG 시각화 모듈."""

from __future__ import annotations

import itertools
import math
import re
from html import escape
from typing import Any, Dict, List, Optional, Sequence, Tuple

from modules.beam_joint.engine import (
    _plan_add_bars,
    _resolve_beam_layers,
    get_vertical_joint_recommendation,
)

_SVG_UID_COUNTER = itertools.count(1)


def _next_uid(prefix: str, uid_suffix: str = "") -> str:
    if uid_suffix:
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", str(uid_suffix))
        return f"{prefix}_{safe}"
    return f"{prefix}_{next(_SVG_UID_COUNTER)}"


def render_dxf_cell_svg(beam_name: str, selected_section: str, sections_dict: Dict[str, Any]) -> str:
    """설계사별 양식을 그대로 반영하여 실제 CAD 셀 원본을 렌더링 (XML/XSS 안전 이스케이프 적용)."""
    sec_info = sections_dict.get(selected_section) or list(sections_dict.values())[0]
    meta = sec_info.get("cell_meta")
    if not meta:
        return "<div>원본 CAD 셀 좌표 정보가 없습니다.</div>"

    cell_w = max(float(meta.get("width", 5000.0)), 1000.0)
    cell_h = max(float(meta.get("height", 3850.0)), 1000.0)
    label_col_w = max(cell_w * 0.24, 950.0)

    svg_w = 680
    svg_h = 450
    pad_l, pad_r, pad_t, pad_b = 18, 18, 22, 22
    total_cad_w = label_col_w + cell_w
    scale = min((svg_w - pad_l - pad_r) / total_cad_w, (svg_h - pad_t - pad_b) / cell_h)

    ox = pad_l + label_col_w * scale
    oy = svg_h - pad_b

    def tx(dx: float) -> float:
        return ox + dx * scale

    def ty(dy: float) -> float:
        return oy - dy * scale

    lx0 = pad_l
    lx1 = ox
    rx1 = tx(cell_w)
    ly_top = ty(cell_h)
    ly_bot = ty(0)
    left_header_elems = [
        f'<rect x="{lx0:.1f}" y="{ly_top:.1f}" width="{lx1 - lx0:.1f}" height="{ly_bot - ly_top:.1f}" fill="#111827" stroke="#22c55e" stroke-width="1.2"/>',
        f'<rect x="{lx1:.1f}" y="{ly_top:.1f}" width="{rx1 - lx1:.1f}" height="{ly_bot - ly_top:.1f}" fill="none" stroke="#a855f7" stroke-width="1.3"/>',
    ]

    h_lines_dy = meta.get("h_lines_dy", [])
    if not h_lines_dy:
        h_lines_dy = [cell_h * 0.91, cell_h * 0.20, cell_h * 0.13, cell_h * 0.065]
    for r_dy in h_lines_dy:
        if 20 < r_dy < cell_h - 20:
            ry = ty(r_dy)
            left_header_elems.append(
                f'<line x1="{lx0:.1f}" y1="{ry:.1f}" x2="{rx1:.1f}" y2="{ry:.1f}" stroke="#a855f7" stroke-width="0.9" stroke-opacity="0.7"/>'
            )

    lh_cx = (lx0 + lx1) / 2.0
    actual_left_labels = meta.get("left_labels", [])
    if actual_left_labels:
        for lbl in actual_left_labels:
            l_dy = float(lbl["dy"])
            l_txt = str(lbl["text"])
            if 0 <= l_dy <= cell_h:
                l_col = "#4ade80"
                l_fw = "700"
                if re.search(r"상\s*부|TOP", l_txt, re.I):
                    l_col = "#fca5a5"
                elif re.search(r"하\s*부|BOT", l_txt, re.I):
                    l_col = "#93c5fd"
                elif re.search(r"늑\s*근|스터럽|STIRRUP", l_txt, re.I):
                    l_col = "#6ee7b7"
                elif re.search(r"SKIN|보\s*조|복\s*부", l_txt, re.I):
                    l_col = "#f472b6"
                elif re.search(r"^\(?\s*\d{2,4}\s*[xX×*]\s*\d{2,4}\s*\)?$", l_txt.replace(",", "")):
                    l_col = "#fcd34d"
                    l_fw = "800"
                elif l_dy >= cell_h * 0.80 and l_txt not in ["부 호", "부호"]:
                    l_col = "#38bdf8"
                    l_fw = "800"
                left_header_elems.append(
                    f'<text x="{lh_cx:.1f}" y="{ty(l_dy + 15):.1f}" text-anchor="middle" fill="{l_col}" font-size="9.8" font-weight="{l_fw}" font-family="sans-serif">{escape(l_txt)}</text>'
                )
    else:
        default_labels = [
            (cell_h * 0.95, "부 호", "#94a3b8"),
            (cell_h * 0.56, "단면형태", "#94a3b8"),
            (cell_h * 0.49, "및 크기", "#94a3b8"),
            (cell_h * 0.16, "TOP BAR", "#fca5a5"),
            (cell_h * 0.095, "BOT BAR", "#93c5fd"),
            (cell_h * 0.032, "STIRRUP", "#6ee7b7"),
        ]
        for l_dy, l_txt, l_col in default_labels:
            left_header_elems.append(
                f'<text x="{lh_cx:.1f}" y="{ty(l_dy):.1f}" text-anchor="middle" fill="{l_col}" font-size="10.0" font-weight="700" font-family="sans-serif">{escape(l_txt)}</text>'
            )

    sel_dx0, sel_dx1 = sec_info.get("col_dx_range", (0.0, cell_w))
    top_h_candidates = [d for d in h_lines_dy if d > cell_h * 0.82]
    header_zone_bottom_dy = max(top_h_candidates) if top_h_candidates else cell_h
    hl_x = tx(sel_dx0)
    hl_w = max((sel_dx1 - sel_dx0) * scale, 10.0)
    hl_y = ty(header_zone_bottom_dy)
    hl_h = ty(0.0) - hl_y
    highlight_elem = (
        f'<rect x="{hl_x:.1f}" y="{hl_y:.1f}" width="{hl_w:.1f}" height="{hl_h:.1f}" '
        f'fill="rgba(56, 189, 248, 0.08)" stroke="#38bdf8" stroke-width="1.8" stroke-dasharray="5,3"/>'
    )

    inner_div_dx = meta.get("inner_dividers_dx", [])
    line_elems = []
    for dx1, dy1, dx2, dy2, skind in meta.get("cad_lines", []):
        sx1, sy1 = tx(dx1), ty(dy1)
        sx2, sy2 = tx(dx2), ty(dy2)
        is_true_col_wall = abs(dx1 - dx2) < 20 and any(abs(dx1 - dv) < 25 for dv in inner_div_dx)
        is_row_h_line = abs(dy1 - dy2) < 15 and any(abs((dy1 + dy2) / 2.0 - r_dy) < 18 for r_dy in h_lines_dy)
        if is_true_col_wall:
            line_elems.append(f'<line x1="{sx1:.1f}" y1="{sy1:.1f}" x2="{sx2:.1f}" y2="{sy2:.1f}" stroke="#f59e0b" stroke-width="2.2"/>')
        elif is_row_h_line:
            line_elems.append(f'<line x1="{sx1:.1f}" y1="{sy1:.1f}" x2="{sx2:.1f}" y2="{sy2:.1f}" stroke="#a855f7" stroke-width="0.9" stroke-opacity="0.7"/>')
        elif skind == "DIM":
            line_elems.append(f'<line x1="{sx1:.1f}" y1="{sy1:.1f}" x2="{sx2:.1f}" y2="{sy2:.1f}" stroke="#cbd5e1" stroke-width="0.95"/>')
        elif abs(dx1 - dx2) < 15 and cell_h * 0.25 <= min(dy1, dy2) and max(dy1, dy2) <= cell_h * 0.96 and abs(dy2 - dy1) > 200:
            line_elems.append(f'<line x1="{sx1:.1f}" y1="{sy1:.1f}" x2="{sx2:.1f}" y2="{sy2:.1f}" stroke="#facc15" stroke-width="1.15"/>')
        else:
            stroke_c = "#a855f7" if (abs(dx1 - dx2) > cell_w * 0.6) else "#e2e8f0"
            stroke_w = "1.2" if stroke_c == "#e2e8f0" else "1.0"
            line_elems.append(f'<line x1="{sx1:.1f}" y1="{sy1:.1f}" x2="{sx2:.1f}" y2="{sy2:.1f}" stroke="{stroke_c}" stroke-width="{stroke_w}"/>')

    dot_elems = []
    actual_cad_circles = meta.get("cad_circles", [])
    if actual_cad_circles:
        for cdx, cdy, cr in actual_cad_circles:
            r_svg = max(min(cr * scale * 1.15, 3.2), 1.8)
            dot_elems.append(f'<circle cx="{tx(cdx):.1f}" cy="{ty(cdy):.1f}" r="{r_svg:.1f}" fill="#facc15"/>')
    else:
        for _, s_val in sections_dict.items():
            c0, c1 = s_val.get("col_dx_range", (0.0, cell_w))
            col_h_segs = [
                (min(dx1, dx2), max(dx1, dx2), (dy1 + dy2) / 2.0)
                for dx1, dy1, dx2, dy2, _ in meta.get("cad_lines", [])
                if abs(dy1 - dy2) < 12
                and 200 <= abs(dx2 - dx1) <= 1300
                and c0 + 80 <= min(dx1, dx2)
                and max(dx1, dx2) <= c1 - 80
                and cell_h * 0.26 <= (dy1 + dy2) / 2.0 <= cell_h * 0.84
            ]
            if col_h_segs:
                ys_sorted = sorted(col_h_segs, key=lambda item: item[2])
                bot_seg = ys_sorted[0]
                top_seg = ys_sorted[-1]
                bx0, bx1, by_cad = bot_seg[0] + 30, bot_seg[1] - 30, bot_seg[2] + 35
                tx0, tx1, ty_cad = top_seg[0] + 30, top_seg[1] - 30, top_seg[2] - 35
                t_cnt = min(int(s_val.get("top_count", 3)), 12)
                b_cnt = min(int(s_val.get("bot_count", 3)), 12)
                for idx_b in range(t_cnt):
                    px = tx0 + (tx1 - tx0) * idx_b / max(t_cnt - 1, 1) if t_cnt > 1 else (tx0 + tx1) / 2.0
                    dot_elems.append(f'<circle cx="{tx(px):.1f}" cy="{ty(ty_cad):.1f}" r="2.8" fill="#facc15"/>')
                for idx_b in range(b_cnt):
                    px = bx0 + (bx1 - bx0) * idx_b / max(b_cnt - 1, 1) if b_cnt > 1 else (bx0 + bx1) / 2.0
                    dot_elems.append(f'<circle cx="{tx(px):.1f}" cy="{ty(by_cad):.1f}" r="2.8" fill="#facc15"/>')

    text_elems = []
    hdr_dy = float(meta.get("header_dy", cell_h * 0.93))
    max_row_line_dy = max([d for d in h_lines_dy if d < cell_h * 0.65], default=cell_h * 0.36)
    for item in meta.get("cad_texts", []):
        txt = str(item["text"])
        dx, dy = float(item["dx"]), float(item["dy"])
        kind = item["kind"]
        in_sel_col = sel_dx0 - 20 <= dx <= sel_dx1 + 20
        is_sec_zone_label = bool(re.search(r"(END|CENTER|BOTH|ALL|INT|EXT|전\s*단\s*면|단\s*부|중\s*앙)", txt, re.I))

        if is_sec_zone_label and dy >= cell_h * 0.55:
            sx, sy = tx(dx + 15), ty(dy + 20)
            col = "#38bdf8" if in_sel_col else "#e879f9"
            fs, fw, anchor = 11.0, ("800" if in_sel_col else "700"), "start"
        elif abs(dy - hdr_dy) < 160 or dy >= cell_h * 0.90:
            sx, sy = tx(dx + 220), ty(dy + 35)
            col, fs, fw, anchor = "#4ade80", 13.0, "800", "middle"
        elif kind == "DIM":
            sx, sy = tx(dx), ty(dy + 25)
            col, fs, fw, anchor = "#fcd34d", 11.0, "800", "middle"
        elif dy > max_row_line_dy:
            if len(txt) > 10:
                sx, sy = tx(dx), ty(dy + 15)
                col, fs, fw, anchor = "#4ade80", 9.5, "600", "start"
            else:
                sx, sy = tx(dx + 160), ty(dy + 25)
                col = "#38bdf8" if in_sel_col else "#cbd5e1"
                fs, fw, anchor = 11.0, ("800" if in_sel_col else "600"), "middle"
        else:
            sx, sy = tx(dx + 140), ty(dy + 15)
            if "@" in txt:
                col = "#6ee7b7" if in_sel_col else "#cbd5e1"
            elif dy >= max_row_line_dy * 0.72:
                col = "#fca5a5" if in_sel_col else "#e2e8f0"
            elif dy >= max_row_line_dy * 0.50:
                col = "#93c5fd" if in_sel_col else "#e2e8f0"
            else:
                col = "#f472b6" if in_sel_col else "#cbd5e1"
            fs, fw, anchor = 10.5, ("800" if in_sel_col else "600"), "middle"

        text_elems.append(
            f'<text x="{sx:.1f}" y="{sy:.1f}" text-anchor="{anchor}" fill="{col}" font-size="{fs}" font-weight="{fw}" '
            f'font-family="\'Pretendard\', \'Noto Sans KR\', \'Malgun Gothic\', sans-serif">{escape(txt)}</text>'
        )

    b_esc = escape(str(beam_name))
    s_esc = escape(str(selected_section))
    svg_parts = [
        '<div style="background:#090d16; padding:12px; border-radius:12px; border:1px solid #334155; box-shadow:0 8px 20px rgba(0,0,0,0.25);">',
        '<div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px; padding:0 4px;">',
        f'<span style="color:#4ade80; font-size:12.5px; font-weight:700;">📐 DXF 도면 원본 셀 뷰어 — {b_esc} (선택 구간: {s_esc})</span>',
        f'<span style="color:#94a3b8; font-size:11px;">CAD 원본 X: {meta["start_x"]:.0f}~{meta["end_x"]:.0f} / Y: {meta["bottom_y"]:.0f}~{meta["top_y"]:.0f}</span>',
        "</div>",
        f'<svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="auto" xmlns="http://www.w3.org/2000/svg" style="background:#090d16; border-radius:8px;">',
        "".join(left_header_elems),
        highlight_elem,
        "".join(line_elems),
        "".join(dot_elems),
        "".join(text_elems),
        "</svg>",
        '<div style="display:flex; gap:14px; flex-wrap:wrap; margin-top:6px; padding:0 4px; font-size:11px; color:#cbd5e1;">',
        f"<span>🟦 <b>파란 점선박스:</b> 현재 선택된 검토 구간({s_esc})</span>",
        "<span>🟧 <b>주황 실선:</b> 다구간(END/CENTER) 분리벽</span>",
        "<span>🟨 <b>노란 치수/단면:</b> CAD 원본 치수 및 스터럽</span>",
        "</div></div>",
    ]
    return "\n".join(svg_parts)


def render_beam_svg(
    bw: float,
    H: float,
    cover: float,
    main_dia: int,
    top_bars: int,
    bot_bars: int,
    st_dia: int,
    st_legs: int,
    st_spacing: float,
    tension_zone: str,
    add_ea: int = 0,
    top_layers: Optional[Sequence[int]] = None,
    bot_layers: Optional[Sequence[int]] = None,
    can_fit_layer1: bool = False,
    bot_dia: Optional[int] = None,
    uid_suffix: str = "",
) -> str:
    """보 단면 배근도 SVG (극단 슬림 깊은보·과대 피복에서도 콘크리트 경계 내 완전 수납 및 중첩 방지)."""
    bot_dia_eff = int(bot_dia) if bot_dia is not None else int(main_dia)
    is_top_tension = "상부" in str(tension_zone)
    active_dia = int(main_dia) if is_top_tension else bot_dia_eff

    svg_w, svg_h = 460, 440
    pad_x, pad_y = 75, 55
    draw_w = svg_w - 2 * pad_x
    draw_h = svg_h - 2 * pad_y

    bw_f = max(float(bw), 100.0)
    H_f = max(float(H), 150.0)
    scale = min(draw_w / max(bw_f, 200.0), draw_h / max(H_f, 200.0))
    rect_w = max(bw_f * scale, 24.0)
    rect_h = max(H_f * scale, 32.0)
    x0 = (svg_w - rect_w) / 2.0
    y0 = (svg_h - rect_h) / 2.0

    # 스터럽 테두리가 항상 콘크리트 테두리 내부에 여유 있게 들어오도록 양방향 독립 클램핑
    cov_px_x = min(max(float(cover) * scale, 5.0), rect_w * 0.22)
    cov_px_y = min(max(float(cover) * scale, 5.0), rect_h * 0.22)
    st_x0 = x0 + cov_px_x
    st_y0 = y0 + cov_px_y
    st_w = max(rect_w - 2.0 * cov_px_x, 10.0)
    st_h = max(rect_h - 2.0 * cov_px_y, 12.0)

    W_usable_kds = bw_f - 2.0 * float(cover) - 2.0 * float(st_dia)
    s_min_kds = max(25.0, float(active_dia), (4.0 / 3.0) * 25.0)
    max_single = max(int((max(W_usable_kds, 0.0) + s_min_kds) // (float(active_dia) + s_min_kds)), 2)

    resolved_top_layers = _resolve_beam_layers(bw_f, cover, main_dia, st_dia, top_bars, top_layers)
    resolved_bot_layers = _resolve_beam_layers(bw_f, cover, bot_dia_eff, st_dia, bot_bars, bot_layers)
    add_ea = max(int(add_ea), 0)
    active_layers = resolved_top_layers if is_top_tension else resolved_bot_layers
    opp_layers = resolved_bot_layers if is_top_tension else resolved_top_layers

    add_on_exist, add_new_rows, _ = _plan_add_bars(
        active_layers, W_usable_kds, active_dia, s_min_kds, add_ea
    )

    # 가로·세로 최대 열/단수 기준으로 철근 반지름을 사전 스케일링하여 중첩·돌출 원천 차단
    row_totals = list(opp_layers) + list(add_new_rows)
    for idx_r, base_cnt in enumerate(active_layers):
        extra_r = add_on_exist[idx_r] if idx_r < len(add_on_exist) else 0
        row_totals.append(base_cnt + extra_r)
    max_cols = max([1] + row_totals)
    total_rows = len(resolved_top_layers) + len(resolved_bot_layers) + len(add_new_rows)

    r_px_base = max(min(float(main_dia) * scale * 0.45, 11.0), 4.0)
    pad_inner_x = min(3.5, st_w * 0.10)
    pad_inner_y = min(3.5, st_h * 0.08)
    usable_st_w = max(st_w - 2.0 * pad_inner_x, 4.0)
    usable_st_h = max(st_h - 2.0 * pad_inner_y, 6.0)

    r_max_h = usable_st_w / max(2.45 * max_cols, 2.2)
    r_max_v = usable_st_h / max(2.55 * total_rows + 1.0, 3.0)
    r_px = max(1.0, min(r_px_base, r_max_h, r_max_v))
    row_gap = max(0.6 * r_px, min(4.5, (usable_st_h - 2.0 * total_rows * r_px) / max(total_rows + 1, 2)))

    def _row_x_positions(n_cnt: int, rad: Optional[float] = None) -> List[float]:
        rr = r_px if rad is None else rad
        left_lim = st_x0 + pad_inner_x + rr
        right_lim = st_x0 + st_w - pad_inner_x - rr
        if n_cnt <= 1 or right_lim <= left_lim:
            return [st_x0 + st_w / 2.0]
        return [left_lim + idx * ((right_lim - left_lim) / (n_cnt - 1)) for idx in range(n_cnt)]

    def get_bar_coords(layers: Sequence[int], is_top: bool = True) -> List[Tuple[float, float, int]]:
        coords: List[Tuple[float, float, int]] = []
        y_base = (st_y0 + pad_inner_y + r_px) if is_top else (st_y0 + st_h - pad_inner_y - r_px)
        y_step = (2.0 * r_px + row_gap) if is_top else -(2.0 * r_px + row_gap)
        for l_idx, l_cnt in enumerate(layers):
            cy_l = y_base + l_idx * y_step
            for cx in _row_x_positions(l_cnt):
                coords.append((cx, cy_l, l_idx + 1))
        return coords

    top_coords = get_bar_coords(resolved_top_layers, is_top=True)
    bot_coords = get_bar_coords(resolved_bot_layers, is_top=False)

    def _pick_symmetric_indices(total_slots: int, k: int) -> List[int]:
        if k <= 0 or total_slots <= 0:
            return []
        if k >= total_slots:
            return list(range(total_slots))
        if k == 1:
            return [(total_slots - 1) // 2]
        chosen = set()
        for j in range(k // 2):
            off = int((j + 0.5) * (total_slots - 1) / k)
            chosen.add(off)
            chosen.add(total_slots - 1 - off)
        if k % 2 == 1:
            chosen.add((total_slots - 1) // 2)
        return sorted(chosen)

    add_coords: List[Tuple[float, float]] = []
    r_add = r_px

    if add_ea > 0:
        y_base_act = (st_y0 + pad_inner_y + r_px) if is_top_tension else (st_y0 + st_h - pad_inner_y - r_px)
        y_step_act = (2.0 * r_px + row_gap) if is_top_tension else -(2.0 * r_px + row_gap)
        y_base_opp = (st_y0 + st_h - pad_inner_y - r_px) if is_top_tension else (st_y0 + pad_inner_y + r_px)
        y_step_opp = -(2.0 * r_px + row_gap) if is_top_tension else (2.0 * r_px + row_gap)

        act_inner_y = y_base_act + (len(active_layers) - 1) * y_step_act
        opp_inner_y = y_base_opp + (len(opp_layers) - 1) * y_step_opp

        for row_idx, take_cnt in enumerate(add_on_exist):
            if take_cnt <= 0:
                continue
            y_row = y_base_act + row_idx * y_step_act
            n_ex = active_layers[row_idx]
            exist_xs = _row_x_positions(n_ex)
            if n_ex == 1:
                x_center = exist_xs[0]
                ref_cols = max(active_layers[0] if row_idx > 0 else max_single, take_cnt + 1, 2)
                x_left_edge = st_x0 + pad_inner_x + r_px
                x_right_edge = st_x0 + st_w - pad_inner_x - r_px
                n_left = take_cnt // 2
                n_right = take_cnt - n_left
                for side_n, xa, xb in ((n_left, x_left_edge, x_center), (n_right, x_center, x_right_edge)):
                    if side_n <= 0:
                        continue
                    step = (xb - xa) / (side_n + 1)
                    for t in range(side_n):
                        add_coords.append((xa + (t + 1) * step, y_row))
            else:
                n_gaps = n_ex - 1
                base_per_gap, extra_bars = divmod(take_cnt, n_gaps)
                extra_gaps = set(_pick_symmetric_indices(n_gaps, extra_bars))
                for g_idx in range(n_gaps):
                    k_in_gap = base_per_gap + (1 if g_idx in extra_gaps else 0)
                    if k_in_gap <= 0:
                        continue
                    x_l, x_r = exist_xs[g_idx], exist_xs[g_idx + 1]
                    sub_step = (x_r - x_l) / (k_in_gap + 1)
                    for t in range(k_in_gap):
                        add_coords.append((x_l + (t + 1) * sub_step, y_row))

        if add_new_rows:
            num_add_rows = len(add_new_rows)
            dir_sign = 1.0 if is_top_tension else -1.0
            avail_span = abs(opp_inner_y - act_inner_y)
            step_mag = min(2.0 * r_px + row_gap, avail_span / max(num_add_rows + 1, 2))
            for r_i, cnt_row in enumerate(add_new_rows):
                cy_add = act_inner_y + dir_sign * (r_i + 1) * step_mag
                for cx_add in _row_x_positions(cnt_row, rad=r_add):
                    add_coords.append((cx_add, cy_add))

    # 모든 원 좌표가 콘크리트 내부에 수납되고 원 간 중심거리가 >= 1.92 * r 이 되도록 최종 보정
    all_pts = [(cx, cy) for cx, cy, _ in top_coords] + [(cx, cy) for cx, cy, _ in bot_coords] + list(add_coords)
    if len(all_pts) >= 2:
        min_pair_d = min(
            math.hypot(all_pts[i][0] - all_pts[j][0], all_pts[i][1] - all_pts[j][1])
            for i in range(len(all_pts))
            for j in range(i + 1, len(all_pts))
        )
        if min_pair_d < 1.92 * max(r_px, r_add):
            safe_r = max(0.7, min_pair_d / 1.96)
            r_px = min(r_px, safe_r)
            r_add = min(r_add, safe_r)

    def _clamp_pt(px: float, py: float, rr: float) -> Tuple[float, float]:
        cx_c = min(max(px, x0 + rr + 1.0), x0 + rect_w - rr - 1.0)
        cy_c = min(max(py, y0 + rr + 1.0), y0 + rect_h - rr - 1.0)
        return cx_c, cy_c

    top_color = "#ef4444" if is_top_tension else "#3b82f6"
    bot_color = "#ef4444" if not is_top_tension else "#3b82f6"

    inner_legs_svg = ""
    if int(st_legs) > 2:
        for leg_i in range(1, int(st_legs) - 1):
            lx = st_x0 + leg_i * (st_w / (int(st_legs) - 1))
            inner_legs_svg += (
                f'<line x1="{lx:.1f}" y1="{st_y0:.1f}" x2="{lx:.1f}" y2="{st_y0 + st_h:.1f}" '
                f'stroke="#0284c7" stroke-width="1.8" stroke-dasharray="5,3"/>'
            )

    bars_svg = ""
    for cx, cy, _ in top_coords:
        cx_c, cy_c = _clamp_pt(cx, cy, r_px)
        bars_svg += f'<circle cx="{cx_c:.1f}" cy="{cy_c:.1f}" r="{r_px:.2f}" fill="{top_color}" stroke="#0f172a" stroke-width="1.2"/>'
    for cx, cy, _ in bot_coords:
        cx_c, cy_c = _clamp_pt(cx, cy, r_px)
        bars_svg += f'<circle cx="{cx_c:.1f}" cy="{cy_c:.1f}" r="{r_px:.2f}" fill="{bot_color}" stroke="#0f172a" stroke-width="1.2"/>'
    for cx, cy in add_coords:
        cx_c, cy_c = _clamp_pt(cx, cy, r_add)
        bars_svg += f'<circle cx="{cx_c:.1f}" cy="{cy_c:.1f}" r="{r_add:.2f}" fill="#22c55e" stroke="#14532d" stroke-width="1.5" stroke-dasharray="2,2"/>'

    top_lyr_txt = (
        f" [1열 {resolved_top_layers[0]}+2열 {resolved_top_layers[1]}]"
        if len(resolved_top_layers) == 2
        else (f" [{'+'.join(str(x) for x in resolved_top_layers)}]" if len(resolved_top_layers) > 2 else "")
    )
    bot_lyr_txt = (
        f" [1열 {resolved_bot_layers[0]}+2열 {resolved_bot_layers[1]}]"
        if len(resolved_bot_layers) == 2
        else (f" [{'+'.join(str(x) for x in resolved_bot_layers)}]" if len(resolved_bot_layers) > 2 else "")
    )
    grid_id = _next_uid("grid", uid_suffix)
    st_rx = min(5.0, st_w * 0.2, st_h * 0.2)

    return (
        f'<div style="background:#0f172a; padding:10px; border-radius:12px; border:1px solid #334155;">'
        f'<svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="380" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><pattern id="{grid_id}" width="20" height="20" patternUnits="userSpaceOnUse">'
        f'<path d="M 20 0 L 0 0 0 20" fill="none" stroke="#1e293b" stroke-width="1"/>'
        f"</pattern></defs>"
        f'<rect width="100%" height="100%" fill="url(#{grid_id})" rx="8"/>'
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rect_w:.1f}" height="{rect_h:.1f}" fill="#334155" stroke="#94a3b8" stroke-width="2.5" rx="3"/>'
        f'<rect x="{st_x0:.1f}" y="{st_y0:.1f}" width="{st_w:.1f}" height="{st_h:.1f}" fill="none" stroke="#38bdf8" stroke-width="2.2" rx="{st_rx:.1f}"/>'
        f"{inner_legs_svg}"
        f"{bars_svg}"
        f'<line x1="{x0:.1f}" y1="{y0 + rect_h + 24:.1f}" x2="{x0 + rect_w:.1f}" y2="{y0 + rect_h + 24:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<line x1="{x0:.1f}" y1="{y0 + rect_h + 17:.1f}" x2="{x0:.1f}" y2="{y0 + rect_h + 31:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<line x1="{x0 + rect_w:.1f}" y1="{y0 + rect_h + 17:.1f}" x2="{x0 + rect_w:.1f}" y2="{y0 + rect_h + 31:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<text x="{svg_w / 2:.1f}" y="{y0 + rect_h + 42:.1f}" fill="#f8fafc" font-size="13" font-family="sans-serif" font-weight="bold" text-anchor="middle">bw = {bw_f:.0f} mm</text>'
        f'<line x1="{x0 - 24:.1f}" y1="{y0:.1f}" x2="{x0 - 24:.1f}" y2="{y0 + rect_h:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<line x1="{x0 - 31:.1f}" y1="{y0:.1f}" x2="{x0 - 17:.1f}" y2="{y0:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<line x1="{x0 - 31:.1f}" y1="{y0 + rect_h:.1f}" x2="{x0 - 17:.1f}" y2="{y0 + rect_h:.1f}" stroke="#e2e8f0" stroke-width="1.5"/>'
        f'<text x="{x0 - 36:.1f}" y="{svg_h / 2:.1f}" fill="#f8fafc" font-size="13" font-family="sans-serif" font-weight="bold" text-anchor="middle" transform="rotate(-90, {x0 - 36:.1f}, {svg_h / 2:.1f})">H = {H_f:.0f} mm</text>'
        f'<text x="{svg_w / 2:.1f}" y="{y0 - 14:.1f}" fill="#fca5a5" font-size="12.0" font-family="sans-serif" font-weight="bold" text-anchor="middle">TOP: {int(top_bars)}-D{int(main_dia)}{escape(top_lyr_txt)} {"(인장측)" if is_top_tension else "(압축측)"}</text>'
        f'<text x="{svg_w / 2:.1f}" y="{y0 + rect_h - 8:.1f}" fill="#93c5fd" font-size="11.5" font-family="sans-serif" font-weight="bold" text-anchor="middle">BOT: {int(bot_bars)}-D{bot_dia_eff}{escape(bot_lyr_txt)} {"(인장측)" if not is_top_tension else "(압축측)"}</text>'
        f'<text x="{svg_w - 14}" y="22" fill="#38bdf8" font-size="11.5" font-family="sans-serif" font-weight="bold" text-anchor="end">Stirrup: {int(st_legs)}-D{int(st_dia)}@{float(st_spacing):.0f}</text>'
        f"</svg></div>"
    )


def render_vertical_joint_elevation_svg(
    clear_span: float,
    joint_x: float,
    phiVn: float,
    Vu: float,
    Vu_cap: float,
    x_safe: float,
    reduction_factor: float,
    sf_ok: bool,
    add_ea: int,
    main_dia: int,
    tension_zone: str,
    bw: float = 600.0,
    H: float = 600.0,
    uid_suffix: str = "",
) -> str:
    """보 종단면(입면도) + 전단력 분포도(SFD) 1:1 수직 정렬 SVG."""
    Ln = max(float(clear_span), 1000.0)
    half_L = Ln / 2.0
    jx = max(0.0, min(half_L, float(joint_x)))
    xs = max(0.0, min(half_L, float(x_safe)))
    phiVn_v = max(float(phiVn), 1.0)
    Vu_v = max(0.0, float(Vu))
    Vcap_v = max(0.0, float(Vu_cap))

    svg_w, svg_h = 980, 442
    col_w = 46.0
    x_s0 = 92.0
    x_s1 = 888.0
    span_w = x_s1 - x_s0
    x_mid = (x_s0 + x_s1) / 2.0

    def x_px(x_mm: float) -> float:
        return x_s0 + (max(0.0, min(Ln, float(x_mm))) / Ln) * span_w

    y_col_t, y_col_b = 58.0, 190.0
    y_b0, y_b1 = 86.0, 160.0
    beam_h_px = y_b1 - y_b0
    is_top_tension = "상부" in str(tension_zone)
    top_bar_col = "#ef4444" if is_top_tension else "#3b82f6"
    bot_bar_col = "#3b82f6" if is_top_tension else "#ef4444"

    x_safe_l = x_px(xs)
    x_safe_r = x_px(Ln - xs)
    x_j = x_px(jx)
    joint_col = "#22c55e" if sf_ok else "#f97316"

    vj_rec = get_vertical_joint_recommendation(H=H, clear_span=Ln, x_safe=xs, joint_x=jx)

    safe_w_px = max(0.0, x_safe_r - x_safe_l)
    safe_zone_label = (
        "전 구간 무보강 이어치기 가능 (x_safe = 0 mm)"
        if xs <= 1e-6
        else f"무보강 이어치기 가능 구간 (x ≥ {xs:.0f} mm, {xs / Ln:.2f}Ln)"
    )
    elev_safe_svg = (
        f'<rect x="{x_safe_l:.1f}" y="{y_b0:.1f}" width="{safe_w_px:.1f}" height="{beam_h_px:.1f}" '
        f'fill="rgba(34, 197, 94, 0.16)" stroke="none"/>'
    )
    if xs > 1e-6:
        elev_safe_svg += (
            f'<line x1="{x_safe_l:.1f}" y1="{y_b0 - 6:.1f}" x2="{x_safe_l:.1f}" y2="{y_b1 + 6:.1f}" stroke="#22c55e" stroke-width="1.3" stroke-dasharray="4,3"/>'
            f'<line x1="{x_safe_r:.1f}" y1="{y_b0 - 6:.1f}" x2="{x_safe_r:.1f}" y2="{y_b1 + 6:.1f}" stroke="#22c55e" stroke-width="1.3" stroke-dasharray="4,3"/>'
        )

    y_vtop = 248.0
    y_v0 = 384.0
    sfd_h = y_v0 - y_vtop

    elev_rec_svg = ""
    sfd_rec_svg = ""
    if vj_rec["case"] == "deep_or_short":
        rec_pill_w = 196.0
        rec_pill_x = x_mid - rec_pill_w / 2.0
        elev_rec_svg = (
            f'<line x1="{x_mid:.1f}" y1="{y_b0 - 7:.1f}" x2="{x_mid:.1f}" y2="{y_b1 + 4:.1f}" '
            f'stroke="#facc15" stroke-width="2.0" stroke-dasharray="4,3"/>'
            f'<rect x="{rec_pill_x:.1f}" y="58" width="{rec_pill_w:.1f}" height="18" rx="4" '
            f'fill="rgba(15,23,42,0.94)" stroke="#facc15" stroke-width="1.1"/>'
            f'<text x="{x_mid:.1f}" y="70.5" fill="#fde047" font-size="9.8" font-weight="800" text-anchor="middle">'
            f"★ 추천: 중앙부(Ln/2) 별도 검토</text>"
        )
        sfd_rec_svg = (
            f'<line x1="{x_mid:.1f}" y1="{y_vtop:.1f}" x2="{x_mid:.1f}" y2="{y_v0:.1f}" '
            f'stroke="#facc15" stroke-width="1.4" stroke-dasharray="3,3" stroke-opacity="0.75"/>'
        )
    elif vj_rec["rec_end"] > vj_rec["rec_start"] + 1e-6:
        rec_s = vj_rec["rec_start"]
        rec_e = vj_rec["rec_end"]
        x_rl0 = x_px(rec_s)
        x_rl1 = x_px(rec_e)
        rec_w = max(2.0, x_rl1 - x_rl0)
        x_rl_mid = (x_rl0 + x_rl1) / 2.0

        x_rr0 = x_px(Ln - rec_e)
        x_rr1 = x_px(Ln - rec_s)
        rec_rw = max(0.0, x_rr1 - x_rr0)

        rec_tag_prefix = "★ 추천 구간" if vj_rec["case"] != "all_rebar" else "★ 추천(보강)"
        rec_pill_txt = f"{rec_tag_prefix} {rec_s:,.0f}~{rec_e:,.0f}mm ({rec_s / Ln:.2f}~{rec_e / Ln:.2f}Ln)"
        rec_pill_w = max(210.0, min(286.0, len(rec_pill_txt) * 7.2 + 18.0))
        rec_pill_x = max(x_s0, min(x_s1 - rec_pill_w, x_rl_mid - rec_pill_w / 2.0))

        elev_rec_svg = (
            f'<rect x="{x_rl0:.1f}" y="{y_b0 + 1:.1f}" width="{rec_w:.1f}" height="{beam_h_px - 2:.1f}" '
            f'fill="rgba(250, 204, 21, 0.24)" stroke="#facc15" stroke-width="1.6" stroke-dasharray="4,2"/>'
            f'<line x1="{x_rl0:.1f}" y1="{y_b0 - 6:.1f}" x2="{x_rl1:.1f}" y2="{y_b0 - 6:.1f}" stroke="#facc15" stroke-width="1.8"/>'
            f'<line x1="{x_rl0:.1f}" y1="{y_b0 - 9:.1f}" x2="{x_rl0:.1f}" y2="{y_b0 - 2:.1f}" stroke="#facc15" stroke-width="1.6"/>'
            f'<line x1="{x_rl1:.1f}" y1="{y_b0 - 9:.1f}" x2="{x_rl1:.1f}" y2="{y_b0 - 2:.1f}" stroke="#facc15" stroke-width="1.6"/>'
            f'<rect x="{rec_pill_x:.1f}" y="58" width="{rec_pill_w:.1f}" height="18" rx="4" '
            f'fill="rgba(15,23,42,0.94)" stroke="#facc15" stroke-width="1.1"/>'
            f'<text x="{rec_pill_x + rec_pill_w / 2:.1f}" y="70.5" fill="#fde047" font-size="9.7" font-weight="800" text-anchor="middle">'
            f"{escape(rec_pill_txt)}</text>"
        )
        if rec_rw >= 2.0 and x_rr0 >= x_rl1 - 1.0:
            elev_rec_svg += (
                f'<rect x="{x_rr0:.1f}" y="{y_b0 + 1:.1f}" width="{rec_rw:.1f}" height="{beam_h_px - 2:.1f}" '
                f'fill="rgba(250, 204, 21, 0.11)" stroke="#facc15" stroke-opacity="0.55" stroke-width="1.1" stroke-dasharray="4,3"/>'
            )

        sfd_rec_svg = (
            f'<rect x="{x_rl0:.1f}" y="{y_vtop:.1f}" width="{rec_w:.1f}" height="{sfd_h:.1f}" '
            f'fill="rgba(250, 204, 21, 0.11)" stroke="none"/>'
            f'<line x1="{x_rl0:.1f}" y1="{y_vtop:.1f}" x2="{x_rl0:.1f}" y2="{y_v0:.1f}" '
            f'stroke="#facc15" stroke-width="1.2" stroke-dasharray="3,3" stroke-opacity="0.7"/>'
            f'<line x1="{x_rl1:.1f}" y1="{y_vtop:.1f}" x2="{x_rl1:.1f}" y2="{y_v0:.1f}" '
            f'stroke="#facc15" stroke-width="1.2" stroke-dasharray="3,3" stroke-opacity="0.7"/>'
            f'<rect x="{x_rl0:.1f}" y="{y_v0 - 4.0:.1f}" width="{rec_w:.1f}" height="4.0" fill="#facc15" rx="1"/>'
        )
        if rec_rw >= 2.0 and x_rr0 >= x_rl1 - 1.0:
            sfd_rec_svg += (
                f'<rect x="{x_rr0:.1f}" y="{y_vtop:.1f}" width="{rec_rw:.1f}" height="{sfd_h:.1f}" '
                f'fill="rgba(250, 204, 21, 0.05)" stroke="none"/>'
                f'<rect x="{x_rr0:.1f}" y="{y_v0 - 3.0:.1f}" width="{rec_rw:.1f}" height="3.0" fill="#facc15" fill-opacity="0.45" rx="1"/>'
            )

    if safe_w_px >= 140:
        elev_safe_svg += (
            f'<text x="{x_mid:.1f}" y="{(y_b0 + y_b1) / 2 + 4:.1f}" fill="#86efac" font-size="11.0" font-weight="800" text-anchor="middle">{escape(safe_zone_label)}</text>'
        )

    v_cap_visual = min(Vcap_v, phiVn_v * 1.12)
    v_max_plot = max(phiVn_v, v_cap_visual, 1.0) * 1.08

    def y_v(v_val: float) -> float:
        frac = max(0.0, min(1.0, float(v_val) / v_max_plot))
        return y_v0 - frac * sfd_h

    y_phivn = y_v(phiVn_v)
    y_cap = y_v(v_cap_visual)
    y_vu = y_v(min(Vu_v, v_max_plot))

    x_fl_l = x_px(0.40 * Ln)
    x_fl_r = x_px(0.60 * Ln)
    y_vfloor = y_v(0.20 * phiVn_v)

    sfd_polys = []
    if xs >= half_L - 1e-6:
        sfd_polys.append(
            f'<polygon points="{x_s0:.1f},{y_v0:.1f} {x_s0:.1f},{y_phivn:.1f} {x_fl_l:.1f},{y_vfloor:.1f} {x_fl_r:.1f},{y_vfloor:.1f} {x_s1:.1f},{y_phivn:.1f} {x_s1:.1f},{y_v0:.1f}" '
            f'fill="rgba(239, 68, 68, 0.18)" stroke="none"/>'
        )
    elif xs > 1e-6:
        sfd_polys.append(
            f'<polygon points="{x_s0:.1f},{y_v0:.1f} {x_s0:.1f},{y_phivn:.1f} {x_safe_l:.1f},{y_cap:.1f} {x_safe_l:.1f},{y_v0:.1f}" '
            f'fill="rgba(239, 68, 68, 0.18)" stroke="none"/>'
        )
        sfd_polys.append(
            f'<polygon points="{x_safe_r:.1f},{y_v0:.1f} {x_safe_r:.1f},{y_cap:.1f} {x_s1:.1f},{y_phivn:.1f} {x_s1:.1f},{y_v0:.1f}" '
            f'fill="rgba(239, 68, 68, 0.18)" stroke="none"/>'
        )
        sfd_polys.append(
            f'<polygon points="{x_safe_l:.1f},{y_v0:.1f} {x_safe_l:.1f},{y_cap:.1f} {x_fl_l:.1f},{y_vfloor:.1f} {x_fl_r:.1f},{y_vfloor:.1f} {x_safe_r:.1f},{y_cap:.1f} {x_safe_r:.1f},{y_v0:.1f}" '
            f'fill="rgba(56, 189, 248, 0.20)" stroke="none"/>'
        )
    else:
        sfd_polys.append(
            f'<polygon points="{x_s0:.1f},{y_v0:.1f} {x_s0:.1f},{y_phivn:.1f} {x_fl_l:.1f},{y_vfloor:.1f} {x_fl_r:.1f},{y_vfloor:.1f} {x_s1:.1f},{y_phivn:.1f} {x_s1:.1f},{y_v0:.1f}" '
            f'fill="rgba(34, 197, 94, 0.20)" stroke="none"/>'
        )

    sfd_outline = (
        f'<polyline points="{x_s0:.1f},{y_phivn:.1f} {x_fl_l:.1f},{y_vfloor:.1f} {x_fl_r:.1f},{y_vfloor:.1f} {x_s1:.1f},{y_phivn:.1f}" '
        f'fill="none" stroke="#38bdf8" stroke-width="2.4"/>'
    )

    vcap_lbl = (
        f"전단마찰 내력 Vcap = {Vcap_v:.1f} kN ≥ ΦVn (전 구간 OK)"
        if Vcap_v >= phiVn_v
        else f"전단마찰 내력 Vcap = {Vcap_v:.1f} kN (φ·Ast·fy·μ)"
    )
    cap_line_svg = (
        f'<line x1="{x_s0:.1f}" y1="{y_cap:.1f}" x2="{x_s1:.1f}" y2="{y_cap:.1f}" '
        f'stroke="#22c55e" stroke-width="1.8" stroke-dasharray="6,4"/>'
        f'<rect x="{x_s1 - 265:.1f}" y="{max(y_vtop - 16, y_cap - 21):.1f}" width="260" height="17" rx="4" fill="rgba(15,23,42,0.90)" stroke="#22c55e" stroke-width="0.9"/>'
        f'<text x="{x_s1 - 135:.1f}" y="{max(y_vtop - 16, y_cap - 21) + 12.0:.1f}" fill="#4ade80" font-size="9.8" font-weight="800" text-anchor="middle">{escape(vcap_lbl)}</text>'
    )
    if 1e-6 < xs < half_L - 1e-6:
        cap_line_svg += (
            f'<circle cx="{x_safe_l:.1f}" cy="{y_cap:.1f}" r="4.5" fill="#0f172a" stroke="#22c55e" stroke-width="2.2"/>'
            f'<line x1="{x_safe_l:.1f}" y1="{y_cap:.1f}" x2="{x_safe_l:.1f}" y2="{y_v0:.1f}" stroke="#22c55e" stroke-width="1.2" stroke-dasharray="3,3"/>'
            f'<text x="{x_safe_l:.1f}" y="{y_v0 + 15:.1f}" fill="#4ade80" font-size="9.5" font-weight="800" text-anchor="middle">x_safe={xs:.0f}</text>'
            f'<circle cx="{x_safe_r:.1f}" cy="{y_cap:.1f}" r="4.0" fill="#0f172a" stroke="#22c55e" stroke-width="1.8"/>'
        )

    status_pill_txt = "OK 무보강" if sf_ok else (f"NG +{int(add_ea)}-D{int(main_dia)}" if int(add_ea) > 0 else "NG 상한초과")
    top_pill_w = 248.0
    top_pill_x = max(x_s0, min(x_s1 - top_pill_w, x_j - top_pill_w / 2.0))
    vu_pill_w = 198.0
    vu_pill_x = max(x_s0 + 4.0, min(x_s1 - vu_pill_w - 4.0, x_j + 10.0))
    vu_pill_y = max(y_vtop + 2.0, min(y_v0 - 24.0, y_vu - 22.0))

    joint_link_svg = (
        f'<line x1="{x_j:.1f}" y1="{y_b0 - 10:.1f}" x2="{x_j:.1f}" y2="{y_v0:.1f}" '
        f'stroke="{joint_col}" stroke-width="2.2" stroke-dasharray="6,4"/>'
        f'<line x1="{x_j:.1f}" y1="{y_b0 - 4:.1f}" x2="{x_j:.1f}" y2="{y_b1 + 4:.1f}" '
        f'stroke="{joint_col}" stroke-width="3.4"/>'
        f'<circle cx="{x_j:.1f}" cy="{y_b0 - 4:.1f}" r="3.4" fill="{joint_col}"/>'
        f'<circle cx="{x_j:.1f}" cy="{y_b1 + 4:.1f}" r="3.4" fill="{joint_col}"/>'
        f'<rect x="{top_pill_x:.1f}" y="{y_b1 + 12:.1f}" width="{top_pill_w:.1f}" height="20" rx="5" fill="rgba(15,23,42,0.92)" stroke="{joint_col}" stroke-width="1.2"/>'
        f'<text x="{top_pill_x + top_pill_w / 2:.1f}" y="{y_b1 + 25.5:.1f}" fill="{joint_col}" font-size="10.2" font-weight="800" text-anchor="middle">'
        f"이어치기 x={jx:.0f}mm ({jx / Ln:.2f}Ln) · {escape(status_pill_txt)}</text>"
        f'<circle cx="{x_j:.1f}" cy="{y_vu:.1f}" r="5.5" fill="{joint_col}" stroke="#0f172a" stroke-width="1.8"/>'
        f'<rect x="{vu_pill_x:.1f}" y="{vu_pill_y:.1f}" width="{vu_pill_w:.1f}" height="19" rx="4" fill="rgba(15,23,42,0.92)" stroke="{joint_col}" stroke-width="1.1"/>'
        f'<text x="{vu_pill_x + vu_pill_w / 2:.1f}" y="{vu_pill_y + 13.0:.1f}" fill="{joint_col}" font-size="10.0" font-weight="800" text-anchor="middle">'
        f"Vu(x) = {Vu_v:.1f} kN (감소 {float(reduction_factor):.2f})</text>"
    )

    ticks_svg = ""
    for frac, t_lbl in [
        (0.0, "0 (단부)"),
        (0.25, f"Ln/4 ({Ln * 0.25:.0f})"),
        (0.5, f"Ln/2 ({Ln * 0.5:.0f}, 중앙)"),
        (0.75, f"3Ln/4 ({Ln * 0.75:.0f})"),
        (1.0, f"Ln ({Ln:.0f})"),
    ]:
        tx = x_s0 + frac * span_w
        ticks_svg += (
            f'<line x1="{tx:.1f}" y1="{y_v0:.1f}" x2="{tx:.1f}" y2="{y_v0 + 5:.1f}" stroke="#64748b" stroke-width="1.2"/>'
            f'<text x="{tx:.1f}" y="{y_v0 + 30:.1f}" fill="#94a3b8" font-size="9.8" font-weight="700" text-anchor="middle">{escape(t_lbl)}</text>'
        )

    vgrid_id = _next_uid("vgrid", uid_suffix)
    return (
        f'<div style="background:#0f172a; padding:12px; border-radius:12px; border:1px solid #334155;">'
        f'<svg viewBox="0 0 {svg_w} {svg_h}" width="100%" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><pattern id="{vgrid_id}" width="24" height="24" patternUnits="userSpaceOnUse">'
        f'<path d="M 24 0 L 0 0 0 24" fill="none" stroke="#1e293b" stroke-width="1"/></pattern></defs>'
        f'<rect width="100%" height="100%" fill="url(#{vgrid_id})" rx="8"/>'
        f'<text x="20" y="24" fill="#38bdf8" font-size="12.0" font-weight="800">● 상단: 보 종단면 입면도 (순경간 Ln = {Ln:.0f} mm · 단면 {float(bw):.0f}×{float(H):.0f})</text>'
        f'<text x="{svg_w - 20}" y="24" fill="#94a3b8" font-size="10.8" font-weight="700" text-anchor="end">ΦVn = {phiVn_v:.1f} kN | Vcap = {Vcap_v:.1f} kN | x_safe = {xs:.0f} mm</text>'
        f'<line x1="{x_s0:.1f}" y1="44" x2="{x_s1:.1f}" y2="44" stroke="#cbd5e1" stroke-width="1.3"/>'
        f'<line x1="{x_s0:.1f}" y1="38" x2="{x_s0:.1f}" y2="50" stroke="#cbd5e1" stroke-width="1.3"/>'
        f'<line x1="{x_s1:.1f}" y1="38" x2="{x_s1:.1f}" y2="50" stroke="#cbd5e1" stroke-width="1.3"/>'
        f'<rect x="{x_mid - 72:.1f}" y="34" width="144" height="18" rx="4" fill="#0f172a"/>'
        f'<text x="{x_mid:.1f}" y="47" fill="#f8fafc" font-size="11.0" font-weight="800" text-anchor="middle">순경간 Ln = {Ln:.0f} mm</text>'
        f'<rect x="{x_s0 - col_w:.1f}" y="{y_col_t:.1f}" width="{col_w:.1f}" height="{y_col_b - y_col_t:.1f}" fill="#334155" stroke="#64748b" stroke-width="2" rx="2"/>'
        f'<text x="{x_s0 - col_w / 2:.1f}" y="{(y_col_t + y_col_b) / 2 + 4:.1f}" fill="#cbd5e1" font-size="10.0" font-weight="800" text-anchor="middle">기둥</text>'
        f'<rect x="{x_s1:.1f}" y="{y_col_t:.1f}" width="{col_w:.1f}" height="{y_col_b - y_col_t:.1f}" fill="#334155" stroke="#64748b" stroke-width="2" rx="2"/>'
        f'<text x="{x_s1 + col_w / 2:.1f}" y="{(y_col_t + y_col_b) / 2 + 4:.1f}" fill="#cbd5e1" font-size="10.0" font-weight="800" text-anchor="middle">기둥</text>'
        f'<rect x="{x_s0:.1f}" y="{y_b0:.1f}" width="{span_w:.1f}" height="{beam_h_px:.1f}" fill="#1e293b" stroke="#94a3b8" stroke-width="2.2"/>'
        f"{elev_safe_svg}"
        f"{elev_rec_svg}"
        f'<line x1="{x_s0 - 18:.1f}" y1="{y_b0 + 11:.1f}" x2="{x_s1 + 18:.1f}" y2="{y_b0 + 11:.1f}" stroke="{top_bar_col}" stroke-width="2.8"/>'
        f'<line x1="{x_s0 - 18:.1f}" y1="{y_b1 - 11:.1f}" x2="{x_s1 + 18:.1f}" y2="{y_b1 - 11:.1f}" stroke="{bot_bar_col}" stroke-width="2.8"/>'
        f'<line x1="20" y1="210" x2="{svg_w - 20}" y2="210" stroke="#334155" stroke-width="1" stroke-dasharray="4,4"/>'
        f'<text x="20" y="232" fill="#38bdf8" font-size="12.0" font-weight="800">● 하단: 전단력 분포도 SFD (|V(x)| = ΦVn · max(0.20, |1 - 2x/Ln|))</text>'
        f'<line x1="{x_s0:.1f}" y1="{y_vtop - 6:.1f}" x2="{x_s0:.1f}" y2="{y_v0:.1f}" stroke="#64748b" stroke-width="1.3"/>'
        f'<line x1="{x_s0:.1f}" y1="{y_v0:.1f}" x2="{x_s1:.1f}" y2="{y_v0:.1f}" stroke="#94a3b8" stroke-width="1.5"/>'
        f'<text x="{x_s0 - 8:.1f}" y="{y_phivn + 4:.1f}" fill="#7dd3fc" font-size="10.0" font-weight="800" text-anchor="end">ΦVn {phiVn_v:.0f}</text>'
        f'<text x="{x_s0 - 8:.1f}" y="{y_v0 + 4:.1f}" fill="#94a3b8" font-size="9.5" font-weight="700" text-anchor="end">0 kN</text>'
        f'<text x="{x_s1 + 8:.1f}" y="{y_phivn + 4:.1f}" fill="#7dd3fc" font-size="10.0" font-weight="800" text-anchor="start">ΦVn {phiVn_v:.0f}</text>'
        f'{"".join(sfd_polys)}'
        f"{sfd_rec_svg}"
        f"{sfd_outline}"
        f"{cap_line_svg}"
        f"{joint_link_svg}"
        f"{ticks_svg}"
        f"</svg></div>"
    )


def render_horizontal_joint_svg(
    bw: float,
    H: float,
    cover: float,
    main_dia: int,
    top_bars: int,
    bot_bars: int,
    st_dia: int,
    st_legs: int,
    st_spacing: float,
    tension_zone: str,
    hj_res: Dict[str, Any],
    top_layers: Optional[Sequence[int]] = None,
    bot_layers: Optional[Sequence[int]] = None,
    bot_dia: Optional[int] = None,
    uid_suffix: str = "",
) -> str:
    """수평 이어치기 단면도 + 우측 전단흐름(Q/I) 분포도 SVG (콘크리트 내 스터럽·철근 완전 수납)."""
    svg_w, svg_h = 560, 440
    pad_l, pad_r, pad_t, pad_b = 70, 175, 58, 56
    draw_w = svg_w - pad_l - pad_r
    draw_h = svg_h - pad_t - pad_b

    bw_f = max(float(bw), 100.0)
    H_f = max(float(H), 150.0)
    scale = min(draw_w / max(bw_f, 200.0), draw_h / max(H_f, 200.0))
    rect_w = max(bw_f * scale, 24.0)
    rect_h = max(H_f * scale, 32.0)
    x0 = pad_l + (draw_w - rect_w) / 2.0
    y0 = pad_t + (draw_h - rect_h) / 2.0

    cov_px_x = min(max(float(cover) * scale, 5.0), rect_w * 0.22)
    cov_px_y = min(max(float(cover) * scale, 5.0), rect_h * 0.22)
    st_x0 = x0 + cov_px_x
    st_y0 = y0 + cov_px_y
    st_w = max(rect_w - 2.0 * cov_px_x, 10.0)
    st_h = max(rect_h - 2.0 * cov_px_y, 12.0)

    bot_dia_eff = int(bot_dia) if bot_dia is not None else int(main_dia)
    resolved_top = _resolve_beam_layers(bw_f, cover, main_dia, st_dia, top_bars, top_layers)
    resolved_bot = _resolve_beam_layers(bw_f, cover, bot_dia_eff, st_dia, bot_bars, bot_layers)
    max_in_row = max([1] + resolved_top + resolved_bot)
    total_rows = len(resolved_top) + len(resolved_bot)

    pad_inner_x = min(3.2, st_w * 0.10)
    pad_inner_y = min(3.2, st_h * 0.08)
    r_px_base = max(min(float(main_dia) * scale * 0.42, 10.0), 3.8)
    r_max_h = max(st_w - 2.0 * pad_inner_x, 4.0) / max(2.45 * max_in_row, 2.2)
    r_max_v = max(st_h - 2.0 * pad_inner_y, 6.0) / max(2.55 * total_rows + 1.0, 3.0)
    r_px = max(1.0, min(r_px_base, r_max_h, r_max_v))
    row_gap = max(0.5 * r_px, min(4.2, (st_h - 2.0 * pad_inner_y - 2.0 * total_rows * r_px) / max(total_rows + 1, 2)))

    def get_bar_coords(layers: Sequence[int], is_top: bool = True) -> List[Tuple[float, float]]:
        coords: List[Tuple[float, float]] = []
        y_base = (st_y0 + pad_inner_y + r_px) if is_top else (st_y0 + st_h - pad_inner_y - r_px)
        y_step = (2.0 * r_px + row_gap) if is_top else -(2.0 * r_px + row_gap)
        left_lim = st_x0 + pad_inner_x + r_px
        right_lim = st_x0 + st_w - pad_inner_x - r_px
        for l_idx, l_cnt in enumerate(layers):
            cy_l = min(max(y_base + l_idx * y_step, y0 + r_px + 1.0), y0 + rect_h - r_px - 1.0)
            for idx in range(l_cnt):
                cx = (
                    (st_x0 + st_w / 2.0)
                    if (l_cnt == 1 or right_lim <= left_lim)
                    else (left_lim + idx * ((right_lim - left_lim) / (l_cnt - 1)))
                )
                cx = min(max(cx, x0 + r_px + 1.0), x0 + rect_w - r_px - 1.0)
                coords.append((cx, cy_l))
        return coords

    top_coords = get_bar_coords(resolved_top, True)
    bot_coords = get_bar_coords(resolved_bot, False)
    c_depth = float(hj_res["c_depth"])
    c_pos = float(hj_res.get("c_pos", c_depth))
    c_neg = float(hj_res.get("c_neg", c_depth))
    h_joint = float(hj_res["h_joint"])
    y_comp = float(hj_res.get("y_comp", hj_res["y_top"]))
    alpha_q = float(hj_res["alpha_q"])
    is_prec = bool(hj_res["precision_mode"])
    is_rect = bool(hj_res.get("is_isolated_rect", False))
    comp_face = str(hj_res.get("comp_face", "TOP")) if is_prec else ("BOTTOM" if "상부" in str(tension_zone) else "TOP")

    if comp_face == "ENVELOPE":
        top_color = "#f97316"
        bot_color = "#f97316"
    elif comp_face == "BOTTOM":
        top_color = "#ef4444"
        bot_color = "#3b82f6"
    else:
        top_color = "#3b82f6"
        bot_color = "#ef4444"

    inner_legs_svg = ""
    if int(st_legs) > 2:
        for leg_i in range(1, int(st_legs) - 1):
            lx = st_x0 + leg_i * (st_w / (int(st_legs) - 1))
            inner_legs_svg += (
                f'<line x1="{lx:.1f}" y1="{st_y0:.1f}" x2="{lx:.1f}" y2="{st_y0 + st_h:.1f}" '
                f'stroke="#0284c7" stroke-width="1.8" stroke-dasharray="5,3"/>'
            )

    bars_svg = ""
    for cx, cy in top_coords:
        bars_svg += f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_px:.2f}" fill="{top_color}" stroke="#0f172a" stroke-width="1.1"/>'
    for cx, cy in bot_coords:
        bars_svg += f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_px:.2f}" fill="{bot_color}" stroke="#0f172a" stroke-width="1.1"/>'

    c_pos_px = min(c_pos * scale, rect_h)
    c_neg_px = min(c_neg * scale, rect_h)
    y_joint = y0 + rect_h - h_joint * scale
    y_joint = max(y0 + 2.0, min(y0 + rect_h - 2.0, y_joint))

    comp_zone_svg = ""
    if is_prec:
        if comp_face == "TOP":
            if is_rect:
                y_na = y0 + c_pos_px
                comp_zone_svg = (
                    f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rect_w:.1f}" height="{c_pos_px:.1f}" '
                    f'fill="rgba(56, 189, 248, 0.20)" stroke="none"/>'
                    f'<line x1="{x0 - 8:.1f}" y1="{y_na:.1f}" x2="{x0 + rect_w + 8:.1f}" y2="{y_na:.1f}" '
                    f'stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="4,3"/>'
                    f'<text x="{x0 + rect_w - 6:.1f}" y="{y_na - 5:.1f}" fill="#7dd3fc" font-size="9.2" font-weight="700" text-anchor="end">독립보 상부압축 c={c_pos:.0f}mm (+M)</text>'
                )
            else:
                comp_zone_svg = (
                    f'<text x="{x0 + rect_w - 6:.1f}" y="{y0 + 14:.1f}" fill="#7dd3fc" font-size="9.0" font-weight="700" text-anchor="end">T형보 상부플랜지 (+M, αq=1.00)</text>'
                )
        elif comp_face == "BOTTOM":
            y_na = y0 + rect_h - c_neg_px
            comp_zone_svg = (
                f'<rect x="{x0:.1f}" y="{y_na:.1f}" width="{rect_w:.1f}" height="{c_neg_px:.1f}" '
                f'fill="rgba(56, 189, 248, 0.20)" stroke="none"/>'
                f'<line x1="{x0 - 8:.1f}" y1="{y_na:.1f}" x2="{x0 + rect_w + 8:.1f}" y2="{y_na:.1f}" '
                f'stroke="#38bdf8" stroke-width="1.3" stroke-dasharray="4,3"/>'
                f'<text x="{x0 + rect_w - 6:.1f}" y="{y_na + 13:.1f}" fill="#7dd3fc" font-size="9.2" font-weight="700" text-anchor="end">하부 압축대 c={c_neg:.0f}mm (-M)</text>'
            )
        else:
            y_na_bot = y0 + rect_h - c_neg_px
            if is_rect:
                y_na_top = y0 + c_pos_px
                top_env_svg = (
                    f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rect_w:.1f}" height="{c_pos_px:.1f}" fill="rgba(56, 189, 248, 0.12)" stroke="none"/>'
                    f'<line x1="{x0 - 6:.1f}" y1="{y_na_top:.1f}" x2="{x0 + rect_w + 6:.1f}" y2="{y_na_top:.1f}" stroke="#38bdf8" stroke-width="1.1" stroke-dasharray="3,3"/>'
                    f'<text x="{x0 + rect_w - 6:.1f}" y="{y_na_top - 4:.1f}" fill="#7dd3fc" font-size="8.6" font-weight="700" text-anchor="end">+M c={c_pos:.0f}</text>'
                )
            else:
                top_env_svg = (
                    f'<text x="{x0 + rect_w - 6:.1f}" y="{y0 + 14:.1f}" fill="#7dd3fc" font-size="8.6" font-weight="700" text-anchor="end">T형보 상부플랜지 (+M, αq=1.00)</text>'
                )
            comp_zone_svg = (
                f"{top_env_svg}"
                f'<rect x="{x0:.1f}" y="{y_na_bot:.1f}" width="{rect_w:.1f}" height="{c_neg_px:.1f}" fill="rgba(56, 189, 248, 0.12)" stroke="none"/>'
                f'<line x1="{x0 - 6:.1f}" y1="{y_na_bot:.1f}" x2="{x0 + rect_w + 6:.1f}" y2="{y_na_bot:.1f}" stroke="#38bdf8" stroke-width="1.1" stroke-dasharray="3,3"/>'
                f'<text x="{x0 + rect_w - 6:.1f}" y="{y_na_bot + 12:.1f}" fill="#7dd3fc" font-size="8.6" font-weight="700" text-anchor="end">-M c={c_neg:.0f}</text>'
            )

    joint_col = "#22c55e" if hj_res["hj_ok"] else "#f59e0b"
    lbl_y = (y_joint - 18.0) if (y_joint - y0 > 24.0) else (y_joint + 6.0)
    joint_svg = (
        f'<line x1="{x0 - 18:.1f}" y1="{y_joint:.1f}" x2="{x0 + rect_w + 18:.1f}" y2="{y_joint:.1f}" '
        f'stroke="{joint_col}" stroke-width="2.8" stroke-dasharray="7,4"/>'
        f'<circle cx="{x0 - 18:.1f}" cy="{y_joint:.1f}" r="3.2" fill="{joint_col}"/>'
        f'<circle cx="{x0 + rect_w + 18:.1f}" cy="{y_joint:.1f}" r="3.2" fill="{joint_col}"/>'
        f'<rect x="{x0 + rect_w / 2 - 74:.1f}" y="{lbl_y:.1f}" width="148" height="16" rx="4" fill="rgba(15,23,42,0.88)" stroke="{joint_col}" stroke-width="1"/>'
        f'<text x="{x0 + rect_w / 2:.1f}" y="{lbl_y + 11.5:.1f}" fill="{joint_col}" font-size="9.8" font-weight="800" text-anchor="middle">'
        f"수평 이어치기 (h={h_joint:.0f}mm)</text>"
    )

    qx0 = x0 + rect_w + 46.0
    qw = 88.0
    q_panel_svg = [
        f'<line x1="{qx0:.1f}" y1="{y0:.1f}" x2="{qx0:.1f}" y2="{y0 + rect_h:.1f}" stroke="#64748b" stroke-width="1.2"/>',
        f'<text x="{qx0 + qw / 2:.1f}" y="{y0 - 14:.1f}" fill="#cbd5e1" font-size="10.5" font-weight="800" text-anchor="middle">전단흐름 분포 (q)</text>',
    ]
    if is_prec:
        steps = 28
        poly_pts = [f"{qx0:.1f},{y0:.1f}"]
        for i_s in range(0, steps + 1):
            frac_h = i_s / steps
            yy = y0 + frac_h * rect_h
            y_from_top_mm = frac_h * H_f
            y_from_bot_mm = H_f - y_from_top_mm
            aq_p = (
                (1.0 if y_from_top_mm >= c_pos else max(0.0, min(1.0, 1.0 - (1.0 - y_from_top_mm / max(c_pos, 1e-6)) ** 2)))
                if is_rect
                else 1.0
            )
            aq_n = 1.0 if y_from_bot_mm >= c_neg else max(0.0, min(1.0, 1.0 - (1.0 - y_from_bot_mm / max(c_neg, 1e-6)) ** 2))
            aq_s = aq_p if comp_face == "TOP" else (aq_n if comp_face == "BOTTOM" else max(aq_p, aq_n))
            xx = qx0 + aq_s * qw
            poly_pts.append(f"{xx:.1f},{yy:.1f}")
        poly_pts.append(f"{qx0:.1f},{y0 + rect_h:.1f}")
        q_panel_svg.append(
            f'<polygon points="{" ".join(poly_pts)}" fill="rgba(56,189,248,0.16)" stroke="#38bdf8" stroke-width="1.8"/>'
        )
        qx_j = qx0 + alpha_q * qw
        y_ref_txt = (
            (f"상단 y={y_comp:.0f}mm (+M 독립보)" if is_rect else "T형보 플랜지 (+M)")
            if comp_face == "TOP"
            else (f"하단 y={y_comp:.0f}mm (-M)" if comp_face == "BOTTOM" else "포락 max(+M,-M)")
        )
        q_panel_svg.append(
            f'<line x1="{qx0:.1f}" y1="{y_joint:.1f}" x2="{qx_j:.1f}" y2="{y_joint:.1f}" stroke="{joint_col}" stroke-width="2.4"/>'
            f'<circle cx="{qx_j:.1f}" cy="{y_joint:.1f}" r="4.0" fill="{joint_col}" stroke="#0f172a" stroke-width="1.2"/>'
            f'<text x="{qx0 + qw / 2:.1f}" y="{y0 + rect_h + 18:.1f}" fill="{joint_col}" font-size="11.0" font-weight="800" text-anchor="middle">αq = {alpha_q:.2f}</text>'
            f'<text x="{qx0 + qw / 2:.1f}" y="{y0 + rect_h + 33:.1f}" fill="#94a3b8" font-size="9.2" font-weight="600" text-anchor="middle">{escape(y_ref_txt)}</text>'
        )
    else:
        q_panel_svg.append(
            f'<rect x="{qx0:.1f}" y="{y0:.1f}" width="{qw:.1f}" height="{rect_h:.1f}" fill="rgba(245,158,11,0.14)" stroke="#f59e0b" stroke-width="1.8" stroke-dasharray="4,2"/>'
            f'<line x1="{qx0:.1f}" y1="{y_joint:.1f}" x2="{qx0 + qw:.1f}" y2="{y_joint:.1f}" stroke="{joint_col}" stroke-width="2.4"/>'
            f'<circle cx="{qx0 + qw:.1f}" cy="{y_joint:.1f}" r="4.0" fill="{joint_col}" stroke="#0f172a" stroke-width="1.2"/>'
            f'<text x="{qx0 + qw / 2:.1f}" y="{y0 + rect_h + 18:.1f}" fill="#fbbf24" font-size="11.0" font-weight="800" text-anchor="middle">균일 αq = 1.00</text>'
            f'<text x="{qx0 + qw / 2:.1f}" y="{y0 + rect_h + 33:.1f}" fill="#94a3b8" font-size="9.5" font-weight="600" text-anchor="middle">(보수적 표준)</text>'
        )

    mode_badge_txt = (
        f"정밀 ({'+M 상부압축' if comp_face == 'TOP' else ('-M 하부압축' if comp_face == 'BOTTOM' else '±M 양방향 포락')})"
        if is_prec
        else "일반 검토 (표준)"
    )
    mode_badge_col = "#38bdf8" if is_prec else "#fbbf24"
    hgrid_id = _next_uid("hgrid", uid_suffix)
    st_rx = min(4.5, st_w * 0.2, st_h * 0.2)

    return (
        f'<div style="background:#0f172a; padding:10px; border-radius:12px; border:1px solid #334155;">'
        f'<svg viewBox="0 0 {svg_w} {svg_h}" width="100%" height="380" xmlns="http://www.w3.org/2000/svg">'
        f'<defs><pattern id="{hgrid_id}" width="20" height="20" patternUnits="userSpaceOnUse">'
        f'<path d="M 20 0 L 0 0 0 20" fill="none" stroke="#1e293b" stroke-width="1"/>'
        f"</pattern></defs>"
        f'<rect width="100%" height="100%" fill="url(#{hgrid_id})" rx="8"/>'
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{rect_w:.1f}" height="{rect_h:.1f}" fill="#334155" stroke="#94a3b8" stroke-width="2.3" rx="3"/>'
        f"{comp_zone_svg}"
        f'<rect x="{st_x0:.1f}" y="{st_y0:.1f}" width="{st_w:.1f}" height="{st_h:.1f}" fill="none" stroke="#38bdf8" stroke-width="2.1" rx="{st_rx:.1f}"/>'
        f"{inner_legs_svg}"
        f"{bars_svg}"
        f"{joint_svg}"
        f'{"".join(q_panel_svg)}'
        f'<line x1="{x0:.1f}" y1="{y0 + rect_h + 22:.1f}" x2="{x0 + rect_w:.1f}" y2="{y0 + rect_h + 22:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<line x1="{x0:.1f}" y1="{y0 + rect_h + 16:.1f}" x2="{x0:.1f}" y2="{y0 + rect_h + 28:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<line x1="{x0 + rect_w:.1f}" y1="{y0 + rect_h + 16:.1f}" x2="{x0 + rect_w:.1f}" y2="{y0 + rect_h + 28:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<text x="{x0 + rect_w / 2:.1f}" y="{y0 + rect_h + 40:.1f}" fill="#f8fafc" font-size="12.5" font-family="sans-serif" font-weight="bold" text-anchor="middle">bw = {bw_f:.0f} mm</text>'
        f'<line x1="{x0 - 26:.1f}" y1="{y0:.1f}" x2="{x0 - 26:.1f}" y2="{y0 + rect_h:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<line x1="{x0 - 32:.1f}" y1="{y0:.1f}" x2="{x0 - 20:.1f}" y2="{y0:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<line x1="{x0 - 32:.1f}" y1="{y0 + rect_h:.1f}" x2="{x0 - 20:.1f}" y2="{y0 + rect_h:.1f}" stroke="#e2e8f0" stroke-width="1.4"/>'
        f'<text x="{x0 - 38:.1f}" y="{y0 + rect_h / 2:.1f}" fill="#f8fafc" font-size="12.5" font-family="sans-serif" font-weight="bold" text-anchor="middle" transform="rotate(-90, {x0 - 38:.1f}, {y0 + rect_h / 2:.1f})">H = {H_f:.0f} mm</text>'
        f'<text x="{x0 + rect_w / 2:.1f}" y="{y0 - 14:.1f}" fill="#e2e8f0" font-size="11.5" font-family="sans-serif" font-weight="bold" text-anchor="middle">Stirrup: {int(st_legs)}-D{int(st_dia)}@{float(st_spacing):.0f}</text>'
        f'<text x="16" y="22" fill="{mode_badge_col}" font-size="11.5" font-family="sans-serif" font-weight="800">● {escape(mode_badge_txt)}</text>'
        f'<text x="{svg_w - 16}" y="22" fill="#94a3b8" font-size="10.5" font-family="sans-serif" font-weight="700" text-anchor="end">Vnh = {hj_res["Vnh_1m_kN"]:.1f} kN/m | Avf,req = {hj_res["Avf_req"]:.0f} mm²/m</text>'
        f"</svg></div>"
    )
