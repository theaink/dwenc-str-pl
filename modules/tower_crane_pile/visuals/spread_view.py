"""지내력기초(직접기초) CAD 접지압 분포 평면도(mm 치수 SVG) · 360° 접지압 극좌표 포락도 · 인터랙티브 3D 선회 뷰어.

- 100% 오프라인 / 폐쇄망 호환 (외부 CDN·라이브러리 미사용)
- 3D 뷰어 내 0°~360° 슬라이더 및 자동 선회는 브라우저 로컬 JS로 60fps 즉시 처리
"""

from __future__ import annotations

from html import escape
import json
import math
from typing import List, Optional

from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.spread_footing import SpreadComboSummary, SpreadFootingEvaluation
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput


def _fmt_mm(val_m: float) -> str:
    return f"{int(round(val_m * 1000.0)):,}"


def _bearing_heat_color(ratio: float) -> str:
    """접지압 비율 r = q / q_a (0..1+) → 부드러운 기술도면 열지도 색상."""
    if ratio <= 1e-6:
        return "#f1f5f9"
    r = max(0.0, min(1.25, ratio))
    if r <= 0.50:
        t = r / 0.50
        # #e6f4f1 -> #0ea5a4 (soft teal -> vivid teal)
        c0 = (230, 244, 241)
        c1 = (20, 158, 152)
    elif r <= 0.85:
        t = (r - 0.50) / 0.35
        # #149e98 -> #f59e0b (teal -> amber)
        c0 = (20, 158, 152)
        c1 = (245, 158, 11)
    elif r <= 1.00:
        t = (r - 0.85) / 0.15
        # #f59e0b -> #ef4444 (amber -> coral red)
        c0 = (245, 158, 11)
        c1 = (239, 68, 68)
    else:
        t = min(1.0, (r - 1.00) / 0.25)
        c0 = (239, 68, 68)
        c1 = (185, 28, 28)
    rr = int(round(c0[0] + (c1[0] - c0[0]) * t))
    gg = int(round(c0[1] + (c1[1] - c0[1]) * t))
    bb = int(round(c0[2] + (c1[2] - c0[2]) * t))
    return f"#{rr:02x}{gg:02x}{bb:02x}"


def _pick_governing_combo_by_state(
    evaluation: SpreadFootingEvaluation,
    state_key: str,
) -> Optional[SpreadComboSummary]:
    cands = [s for s in evaluation.service_combos.values() if s.load_state == state_key]
    if not cands:
        return None
    return max(cands, key=lambda s: s.max_q_kPa)


def build_spread_cad_plan_svg(
    evaluation: SpreadFootingEvaluation,
    design_input: AutoDesignInput,
    constants: Optional[DesignConstants] = None,
    unit_sys: Optional[UnitSystem] = None,
    svg_width: int = 560,
    svg_height: int = 560,
    uid: str = "tc_sp_plan",
) -> str:
    """지내력기초 CAD 평면도 + 지배각 2D 무인장 접지압 컨투어 및 들뜸 영역 해치 SVG 생성."""
    _ = constants or load_design_constants()
    us = unit_sys or UnitSystem()
    s_lbl = us.bearing_label
    geom = evaluation.geometry
    Bx = float(geom.cap_width_x_m)
    By = float(geom.cap_width_y_m)
    H_cap = float(geom.cap_thickness_m)
    Wmx, Wmy = design_input.crane_loads.effective_mast_dims_m()
    xmin_c, xmax_c, ymin_c, ymax_c = geom.cap_bbox_xy_m
    span_bx = max(xmax_c - xmin_c, Bx, 1.0)
    span_by = max(ymax_c - ymin_c, By, 1.0)
    mid_x = 0.5 * (xmin_c + xmax_c)
    mid_y = 0.5 * (ymin_c + ymax_c)
    qa_kPa = max(evaluation.soil.allowable_bearing_kPa, 1e-6)
    q_max_kPa = evaluation.governing_q_max_kPa
    gov_ang = evaluation.governing_q_angle_deg

    W = float(svg_width)
    H = float(svg_height)
    pad_l = 82.0
    pad_r = 34.0
    pad_t = 76.0
    pad_b = 86.0
    draw_w = W - pad_l - pad_r
    draw_h = H - pad_t - pad_b
    scale = min(draw_w / span_bx, draw_h / span_by)

    cx_box = pad_l + draw_w * 0.5
    cy_box = pad_t + draw_h * 0.5

    def tx(x_m: float) -> float:
        return cx_box + (x_m - mid_x) * scale

    def ty(y_m: float) -> float:
        return cy_box - (y_m - mid_y) * scale

    cx = tx(0.0)
    cy = ty(0.0)
    x_left = tx(xmin_c)
    x_right = tx(xmax_c)
    y_top = ty(ymax_c)
    y_bot = ty(ymin_c)
    cap_w_px = x_right - x_left
    cap_h_px = y_bot - y_top
    poly_pts = geom.resolved_cap_polygon_xy_m
    poly_svg_str = " ".join(f"{tx(px):.2f},{ty(py):.2f}" for px, py in poly_pts)

    parts: List[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(W)} {int(H)}" '
        f'style="width:100%; height:auto; display:block; background:#ffffff; '
        f'border:1px solid #e2e8f0; border-radius:10px; font-family:Pretendard, Malgun Gothic, sans-serif;">'
    )
    parts.append(
        f"<defs>"
        f'<pattern id="{uid}_uplift" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
        f'<rect width="8" height="8" fill="#f8fafc"/>'
        f'<line x1="0" y1="0" x2="0" y2="8" stroke="#94a3b8" stroke-width="1.2" stroke-opacity="0.55"/>'
        f"</pattern>"
        f'<pattern id="{uid}_mast" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<line x1="0" y1="0" x2="0" y2="6" stroke="#0f172a" stroke-width="0.9" stroke-opacity="0.32"/>'
        f"</pattern>"
        f'<linearGradient id="{uid}_cbar" x1="0%" y1="0%" x2="100%" y2="0%">'
        f'<stop offset="0%" stop-color="#e6f4f1"/>'
        f'<stop offset="50%" stop-color="#149e98"/>'
        f'<stop offset="85%" stop-color="#f59e0b"/>'
        f'<stop offset="100%" stop-color="#ef4444"/>'
        f"</linearGradient>"
        f'<marker id="{uid}_arr" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M 0 1 L 10 5 L 0 9 z" fill="#ea580c"/>'
        f"</marker>"
        f'<clipPath id="{uid}_cap_clip"><polygon points="{poly_svg_str}"/></clipPath>'
        f"</defs>"
    )
    parts.append(f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#ffffff" rx="10"/>')

    # Header
    parts.append(
        f'<text x="16" y="21" font-size="12.5" font-weight="800" fill="#0f172a">'
        f'지내력기초 CAD 평면도 · 지배각 접지압 분포 (θ={gov_ang:.0f}°)</text>'
    )
    parts.append(
        f'<text x="{W - 16:.0f}" y="21" text-anchor="end" font-size="10.2" font-weight="700" fill="#64748b">'
        f'UNIT: mm / {escape(s_lbl)}</text>'
    )

    # 2D Bearing Pressure Grid Cells (clipped cleanly to exact footing polygon; -1.0 = outside)
    q_grid = evaluation.governing_q_grid_kPa
    parts.append(f'<g clip-path="url(#{uid}_cap_clip)">')
    if q_grid and len(q_grid) > 0:
        n_rows = len(q_grid)
        n_cols = len(q_grid[0])
        cell_w = cap_w_px / n_cols
        cell_h = cap_h_px / n_rows
        for r_idx in range(n_rows):
            py = y_bot - (r_idx + 1) * cell_h
            row_vals = q_grid[r_idx]
            for c_idx in range(n_cols):
                qv = float(row_vals[c_idx])
                if qv < -0.5:
                    continue
                px = x_left + c_idx * cell_w
                if qv <= 1e-4:
                    fill_attr = f"url(#{uid}_uplift)"
                else:
                    fill_attr = _bearing_heat_color(qv / qa_kPa)
                parts.append(
                    f'<rect x="{px:.2f}" y="{py:.2f}" width="{cell_w + 0.6:.2f}" height="{cell_h + 0.6:.2f}" '
                    f'fill="{fill_attr}" stroke="none"/>'
                )
    else:
        parts.append(f'<polygon points="{poly_svg_str}" fill="#e6f4f1"/>')
    parts.append("</g>")

    # Centerlines (through Mast origin 0,0)
    parts.append(
        f'<line x1="{x_left - 14:.1f}" y1="{cy:.1f}" x2="{x_right + 14:.1f}" y2="{cy:.1f}" '
        f'stroke="#475569" stroke-width="0.9" stroke-dasharray="10,4,2,4" stroke-opacity="0.65"/>'
        f'<line x1="{cx:.1f}" y1="{y_top - 14:.1f}" x2="{cx:.1f}" y2="{y_bot + 14:.1f}" '
        f'stroke="#475569" stroke-width="0.9" stroke-dasharray="10,4,2,4" stroke-opacity="0.65"/>'
    )

    # Footing outer polygon frame
    parts.append(
        f'<polygon points="{poly_svg_str}" fill="none" stroke="#0f172a" stroke-width="2.2"/>'
    )

    # Extra building column loads marker if present
    for ec in geom.extra_column_loads:
        ex_px, ey_px = tx(ec.x_m), ty(ec.y_m)
        parts.append(
            f'<rect x="{ex_px - 6:.1f}" y="{ey_px - 6:.1f}" width="12" height="12" '
            f'fill="#fef3c7" stroke="#b45309" stroke-width="1.6"/>'
            f'<text x="{ex_px:.1f}" y="{ey_px - 9:.1f}" text-anchor="middle" font-size="8.6" font-weight="800" fill="#92400e">{escape(ec.label)}</text>'
        )

    # Mast base outline (supports offset + rotation angle)
    mast_corners = geom.mast_corner_coords_xy_m(Wmx, Wmy)
    mast_poly_str = " ".join(f"{tx(px):.2f},{ty(py):.2f}" for px, py in mast_corners)
    mcx = tx(float(geom.mast_offset_x_m))
    mcy = ty(float(geom.mast_offset_y_m))
    mast_sub_txt = f"{_fmt_mm(Wmx)}×{_fmt_mm(Wmy)}"
    if geom.has_mast_ecc_or_rotation:
        mast_sub_txt += f" ({geom.mast_angle_deg:+.0f}°)"
    parts.append(
        f'<polygon points="{mast_poly_str}" '
        f'fill="#ffffff" fill-opacity="0.82" stroke="#0f172a" stroke-width="1.6"/>'
        f'<polygon points="{mast_poly_str}" fill="url(#{uid}_mast)" stroke="none"/>'
    )
    for lx_m, ly_m in mast_corners:
        parts.append(
            f'<circle cx="{tx(lx_m):.2f}" cy="{ty(ly_m):.2f}" r="2.6" fill="#0f172a" stroke="#ffffff" stroke-width="0.9"/>'
        )
    parts.append(
        f'<text x="{mcx:.1f}" y="{mcy - 2:.1f}" text-anchor="middle" font-size="9.5" font-weight="800" fill="#0f172a">MAST</text>'
        f'<text x="{mcx:.1f}" y="{mcy + 10:.1f}" text-anchor="middle" font-size="8.2" font-weight="700" fill="#334155">'
        f'{mast_sub_txt}</text>'
    )

    # Governing slew direction arrow from mast center
    rad = math.radians(gov_ang)
    arr_len = min(cap_w_px, cap_h_px) * 0.36
    ax2 = mcx + math.cos(rad) * arr_len
    ay2 = mcy - math.sin(rad) * arr_len
    parts.append(
        f'<line x1="{mcx:.1f}" y1="{mcy:.1f}" x2="{ax2:.1f}" y2="{ay2:.1f}" '
        f'stroke="#ea580c" stroke-width="2.4" marker-end="url(#{uid}_arr)"/>'
    )

    # Top CAD Dimension (Bx)
    dim_y = y_top - 24.0
    parts.append(
        f'<line x1="{x_left:.1f}" y1="{y_top - 4:.1f}" x2="{x_left:.1f}" y2="{dim_y - 6:.1f}" stroke="#334155" stroke-width="0.9"/>'
        f'<line x1="{x_right:.1f}" y1="{y_top - 4:.1f}" x2="{x_right:.1f}" y2="{dim_y - 6:.1f}" stroke="#334155" stroke-width="0.9"/>'
        f'<line x1="{x_left:.1f}" y1="{dim_y:.1f}" x2="{x_right:.1f}" y2="{dim_y:.1f}" stroke="#0f172a" stroke-width="1.1"/>'
        f'<line x1="{x_left - 4:.1f}" y1="{dim_y + 4:.1f}" x2="{x_left + 4:.1f}" y2="{dim_y - 4:.1f}" stroke="#0f172a" stroke-width="1.4"/>'
        f'<line x1="{x_right - 4:.1f}" y1="{dim_y + 4:.1f}" x2="{x_right + 4:.1f}" y2="{dim_y - 4:.1f}" stroke="#0f172a" stroke-width="1.4"/>'
        f'<text x="{cx_box:.1f}" y="{dim_y - 6:.1f}" text-anchor="middle" font-size="11.0" font-weight="800" fill="#0f172a">'
        f'{"외접 " if geom.is_irregular_cap else ""}Bx = {_fmt_mm(span_bx)}</text>'
    )

    # Left CAD Dimension (By)
    dim_x = x_left - 28.0
    parts.append(
        f'<line x1="{x_left - 4:.1f}" y1="{y_top:.1f}" x2="{dim_x - 6:.1f}" y2="{y_top:.1f}" stroke="#334155" stroke-width="0.9"/>'
        f'<line x1="{x_left - 4:.1f}" y1="{y_bot:.1f}" x2="{dim_x - 6:.1f}" y2="{y_bot:.1f}" stroke="#334155" stroke-width="0.9"/>'
        f'<line x1="{dim_x:.1f}" y1="{y_top:.1f}" x2="{dim_x:.1f}" y2="{y_bot:.1f}" stroke="#0f172a" stroke-width="1.1"/>'
        f'<line x1="{dim_x - 4:.1f}" y1="{y_top + 4:.1f}" x2="{dim_x + 4:.1f}" y2="{y_top - 4:.1f}" stroke="#0f172a" stroke-width="1.4"/>'
        f'<line x1="{dim_x - 4:.1f}" y1="{y_bot + 4:.1f}" x2="{dim_x + 4:.1f}" y2="{y_bot - 4:.1f}" stroke="#0f172a" stroke-width="1.4"/>'
        f'<text x="{dim_x - 9:.1f}" y="{cy_box:.1f}" text-anchor="middle" font-size="11.0" font-weight="800" fill="#0f172a" '
        f'transform="rotate(-90 {dim_x - 9:.1f} {cy_box:.1f})">{"외접 " if geom.is_irregular_cap else ""}By = {_fmt_mm(span_by)}</text>'
    )

    # Bottom Colorbar + Summary Box
    bar_y = y_bot + 18.0
    bar_w = 180.0
    bar_x = 18.0
    qa_disp = us.kPa_to_bearing(qa_kPa)
    qmax_disp = us.kPa_to_bearing(q_max_kPa) if math.isfinite(q_max_kPa) else 0.0
    parts.append(
        f'<rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="10" rx="3" fill="url(#{uid}_cbar)" stroke="#cbd5e1" stroke-width="0.8"/>'
        f'<text x="{bar_x:.1f}" y="{bar_y + 21:.1f}" font-size="8.6" font-weight="700" fill="#475569">0</text>'
        f'<text x="{bar_x + bar_w * 0.5:.1f}" y="{bar_y + 21:.1f}" text-anchor="middle" font-size="8.6" font-weight="700" fill="#475569">0.5·qa</text>'
        f'<text x="{bar_x + bar_w:.1f}" y="{bar_y + 21:.1f}" text-anchor="end" font-size="8.6" font-weight="800" fill="#dc2626">qa ({qa_disp:,.1f})</text>'
    )

    # Uplift hatch legend
    ul_x = bar_x + bar_w + 18.0
    parts.append(
        f'<rect x="{ul_x:.1f}" y="{bar_y:.1f}" width="16" height="10" rx="2" fill="url(#{uid}_uplift)" stroke="#94a3b8" stroke-width="0.9"/>'
        f'<text x="{ul_x + 21:.1f}" y="{bar_y + 8.5:.1f}" font-size="8.8" font-weight="700" fill="#475569">들뜸/비접지 (q=0)</text>'
    )

    # Summary pill line at bottom
    sum_y = H - 22.0
    ct_out_pct = evaluation.governing_out_service_contact_ratio * 100.0
    q_col = "#15803d" if q_max_kPa <= qa_kPa + 1e-6 else "#dc2626"
    parts.append(
        f'<rect x="14" y="{sum_y - 16:.1f}" width="{W - 28:.1f}" height="24" rx="6" fill="#f8fafc" stroke="#cbd5e1" stroke-width="0.9"/>'
        f'<text x="24" y="{sum_y:.1f}" font-size="9.4" font-weight="700" fill="#1e293b">'
        f'기초판 {_fmt_mm(Bx)}×{_fmt_mm(By)}×H{_fmt_mm(H_cap)} mm (체적 {evaluation.concrete_volume_m3:.1f} m³) · '
        f'최대 접지압 <tspan fill="{q_col}" font-weight="900">{qmax_disp:,.1f}</tspan> / {qa_disp:,.1f} {escape(s_lbl)} · '
        f'최소 접지율 {ct_out_pct:.1f}%</text>'
    )

    parts.append("</svg>")
    return "".join(parts)


def build_spread_polar_svg(
    evaluation: SpreadFootingEvaluation,
    unit_sys: Optional[UnitSystem] = None,
    svg_size: int = 380,
) -> str:
    """360° 선회 각도별 최대 접지압 q_max(θ) vs 허용지내력 q_a 극좌표 포락도 (순수 SVG)."""
    us = unit_sys or UnitSystem()
    s_lbl = us.bearing_label
    qa_disp = us.kPa_to_bearing(evaluation.soil.allowable_bearing_kPa)

    out_sum = _pick_governing_combo_by_state(evaluation, "out_of_service")
    in_sum = _pick_governing_combo_by_state(evaluation, "in_service")

    all_vals = [qa_disp]
    if out_sum:
        all_vals.extend(us.kPa_to_bearing(st.q_max_kPa) for st in out_sum.angle_states if math.isfinite(st.q_max_kPa))
    if in_sum:
        all_vals.extend(us.kPa_to_bearing(st.q_max_kPa) for st in in_sum.angle_states if math.isfinite(st.q_max_kPa))
    r_max = max(max(all_vals) * 1.15, qa_disp * 1.2, 1.0)

    W = float(svg_size)
    H = float(svg_size) + 34.0
    cx = W * 0.5
    cy = 48.0 + (W * 0.5 - 38.0)
    R_px = W * 0.5 - 56.0

    def pt(val: float, ang_deg: float) -> tuple[float, float]:
        rr = max(0.0, min(val, r_max)) / r_max * R_px
        rad = math.radians(ang_deg)
        return cx + rr * math.cos(rad), cy - rr * math.sin(rad)

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(W)} {int(H)}" '
        f'style="width:100%; height:auto; display:block; background:#ffffff; '
        f'border:1px solid #e2e8f0; border-radius:10px; font-family:Pretendard, Malgun Gothic, sans-serif;">'
    ]
    parts.append(f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#ffffff" rx="10"/>')

    # Legend top
    parts.append(
        f'<rect x="16" y="13" width="11" height="11" rx="2" fill="#0d6efd"/>'
        f'<text x="32" y="22.5" font-size="10.2" font-weight="800" fill="#0f172a">비가동시 q_max</text>'
        f'<rect x="134" y="13" width="11" height="11" rx="2" fill="#0a4f4d"/>'
        f'<text x="150" y="22.5" font-size="10.2" font-weight="800" fill="#0f172a">가동시 q_max</text>'
        f'<line x1="244" y1="18.5" x2="262" y2="18.5" stroke="#dc2626" stroke-width="2" stroke-dasharray="4,3"/>'
        f'<text x="267" y="22.5" font-size="10.2" font-weight="800" fill="#dc2626">허용 qa ({qa_disp:,.1f})</text>'
    )

    # Polar concentric rings & spokes
    for frac in (0.25, 0.5, 0.75, 1.0):
        rr = R_px * frac
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rr:.1f}" fill="none" stroke="#e2e8f0" stroke-width="0.9"/>'
        )
    for ang in range(0, 360, 45):
        x2, y2 = pt(r_max, float(ang))
        lx, ly = pt(r_max * 1.14, float(ang))
        parts.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#e2e8f0" stroke-width="0.9"/>'
            f'<text x="{lx:.1f}" y="{ly + 3.5:.1f}" text-anchor="middle" font-size="9.5" font-weight="700" fill="#64748b">{ang}°</text>'
        )

    # Allowable qa circle
    r_qa = (qa_disp / r_max) * R_px
    parts.append(
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r_qa:.1f}" fill="none" stroke="#dc2626" stroke-width="1.8" stroke-dasharray="5,4"/>'
    )

    # Out-of-service polygon
    if out_sum and out_sum.angle_states:
        pts_o = [pt(us.kPa_to_bearing(st.q_max_kPa), st.angle_deg) for st in out_sum.angle_states if math.isfinite(st.q_max_kPa)]
        if pts_o:
            d_o = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_o)
            parts.append(
                f'<polygon points="{d_o}" fill="#0d6efd" fill-opacity="0.16" stroke="#0d6efd" stroke-width="2.0"/>'
            )

    # In-service polygon
    if in_sum and in_sum.angle_states:
        pts_i = [pt(us.kPa_to_bearing(st.q_max_kPa), st.angle_deg) for st in in_sum.angle_states if math.isfinite(st.q_max_kPa)]
        if pts_i:
            d_i = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts_i)
            parts.append(
                f'<polygon points="{d_i}" fill="#0a4f4d" fill-opacity="0.16" stroke="#0a4f4d" stroke-width="1.7" stroke-dasharray="4,2"/>'
            )

    # Governing angle marker
    q_gov_disp = us.kPa_to_bearing(evaluation.governing_q_max_kPa) if math.isfinite(evaluation.governing_q_max_kPa) else qa_disp
    gx, gy = pt(q_gov_disp, evaluation.governing_q_angle_deg)
    parts.append(
        f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{gx:.1f}" y2="{gy:.1f}" stroke="#ea580c" stroke-width="2.0"/>'
        f'<circle cx="{gx:.1f}" cy="{gy:.1f}" r="4.5" fill="#ea580c" stroke="#ffffff" stroke-width="1.4"/>'
    )

    # Bottom caption
    parts.append(
        f'<text x="{cx:.1f}" y="{H - 12:.1f}" text-anchor="middle" font-size="9.6" font-weight="700" fill="#334155">'
        f'최대 접지압 {q_gov_disp:,.1f} {escape(s_lbl)} (θ={evaluation.governing_q_angle_deg:.0f}°) / 허용 {qa_disp:,.1f} {escape(s_lbl)}</text>'
    )
    parts.append("</svg>")
    return "".join(parts)


def build_spread_combined_plan_and_3d_html(
    evaluation: SpreadFootingEvaluation,
    design_input: AutoDesignInput,
    unit_sys: Optional[UnitSystem] = None,
    constants: Optional[DesignConstants] = None,
) -> str:
    """좌측 CAD 접지압 평면도 + 우측 60fps 인터랙티브 3D 지내력기초 선회·접지압·극좌표 뷰어 HTML."""
    consts = constants or load_design_constants()
    us = unit_sys or UnitSystem()
    s_lbl = us.bearing_label
    geom = evaluation.geometry
    Wmx, Wmy = design_input.crane_loads.effective_mast_dims_m()

    plan_svg = build_spread_cad_plan_svg(
        evaluation=evaluation,
        design_input=design_input,
        constants=consts,
        unit_sys=us,
        svg_width=520,
        svg_height=520,
        uid="tc_sp_comb",
    )

    out_sum = _pick_governing_combo_by_state(evaluation, "out_of_service")
    in_sum = _pick_governing_combo_by_state(evaluation, "in_service")
    qa_disp = us.kPa_to_bearing(evaluation.soil.allowable_bearing_kPa)

    def _serialize_combo(sm: Optional[SpreadComboSummary]) -> list[dict]:
        if sm is None:
            return []
        return [
            {
                "ang": float(st.angle_deg),
                "q_max": round(us.kPa_to_bearing(st.q_max_kPa), 2) if math.isfinite(st.q_max_kPa) else 0.0,
                "ct": round(st.contact_ratio * 100.0, 1),
                "ecc": round(st.ecc_mag_m, 3) if math.isfinite(st.ecc_mag_m) else 0.0,
                "fs_ot": round(st.fs_overturning, 2),
                "a": float(us.kPa_to_bearing(st.plane_a)),
                "bx": float(us.kPa_to_bearing(st.plane_bx)),
                "by": float(us.kPa_to_bearing(st.plane_by)),
            }
            for st in sm.angle_states
        ]

    xmin_b, xmax_b, ymin_b, ymax_b = geom.cap_bbox_xy_m
    payload = {
        "Bx": float(geom.cap_width_x_m),
        "By": float(geom.cap_width_y_m),
        "H": float(geom.cap_thickness_m),
        "Wmx": float(Wmx),
        "Wmy": float(Wmy),
        "mastOx": float(geom.mast_offset_x_m),
        "mastOy": float(geom.mast_offset_y_m),
        "mastAng": float(geom.mast_angle_deg),
        "poly": [[round(px, 4), round(py, 4)] for px, py in geom.resolved_cap_polygon_xy_m],
        "bbox": [round(xmin_b, 4), round(xmax_b, 4), round(ymin_b, 4), round(ymax_b, 4)],
        "isPoly": bool(geom.is_irregular_cap),
        "qa": round(qa_disp, 2),
        "s_lbl": s_lbl,
        "gov_ang": float(evaluation.governing_q_angle_deg),
        "out_states": _serialize_combo(out_sum),
        "in_states": _serialize_combo(in_sum),
    }
    payload_json = json.dumps(payload, ensure_ascii=False)

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{
    margin: 0; padding: 0; background: transparent;
    font-family: 'Pretendard', 'Malgun Gothic', sans-serif; color: #0f172a;
    font-variant-numeric: tabular-nums;
  }}
  .wrap {{
    display: grid; grid-template-columns: 44% 56%; gap: 12px; align-items: stretch;
  }}
  .card {{
    background: #ffffff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 10px;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .plan-box svg {{ width: 100%; height: auto; max-height: 495px; border: none !important; }}
  .ctrl-bar {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px;
    padding-bottom: 8px; border-bottom: 1px solid #eef2f6; margin-bottom: 8px;
  }}
  .ctrl-title {{ font-size: 12px; font-weight: 800; color: #0f172a; display:flex; align-items:center; gap:6px; }}
  .pill-badge {{
    background: #e6f0ef; color: #0a4f4d; font-size: 10.5px; font-weight: 800;
    padding: 2px 8px; border-radius: 999px;
  }}
  .btn-row {{ display: flex; flex-wrap: wrap; gap: 4px; }}
  .cbtn {{
    border: 1px solid #cbd5e1; background: #f8fafc; color: #334155;
    border-radius: 6px; padding: 3px 8px; font-size: 11px; font-weight: 700; cursor: pointer;
  }}
  .cbtn.active {{ background: #0a4f4d; color: #ffffff; border-color: #0a4f4d; }}
  .cbtn.play {{ background: #0d6efd; color: #ffffff; border-color: #0d6efd; }}
  .viz-row {{
    display: grid; grid-template-columns: 58% 42%; gap: 8px; align-items: stretch; flex: 1; min-height: 365px;
  }}
  .cv3d-wrap {{
    position: relative; width: 100%; height: 365px; border-radius: 8px;
    background: #f8fafc; border: 1px solid #e2e8f0; overflow: hidden; cursor: grab;
  }}
  .cv3d-wrap:active {{ cursor: grabbing; }}
  .cv3d-hint {{
    position: absolute; left: 8px; bottom: 7px; pointer-events: none;
    background: rgba(255,255,255,0.88); border: 1px solid #cbd5e1; border-radius: 6px;
    padding: 2px 7px; font-size: 9.8px; font-weight: 700; color: #475569;
  }}
  #cv3d {{ width: 100%; height: 100%; display: block; }}
  #cvPolar {{ width: 100%; height: 365px; display: block; border-radius: 8px; background: #f8fafc; border: 1px solid #e2e8f0; }}
  .slider-row {{
    display: flex; align-items: center; gap: 10px; margin-top: 8px;
    padding-top: 6px; border-top: 1px solid #eef2f6; font-size: 11.5px; font-weight: 700;
  }}
  .slider-row input[type=range] {{ flex: 1; accent-color: #0a4f4d; }}
  .stat-strip {{
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 6px;
  }}
  .stat-chip {{
    background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 7px; padding: 4px 7px; text-align: center;
  }}
  .stat-chip .k {{ font-size: 9.5px; color: #64748b; font-weight: 700; }}
  .stat-chip .v {{ font-size: 12px; color: #0f172a; font-weight: 900; margin-top: 1px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="card plan-box">
    {plan_svg}
  </div>
  <div class="card">
    <div class="ctrl-bar">
      <div class="ctrl-title">
        🏗️ 3D 타워 선회 · 지반 접지압 컨투어
        <span class="pill-badge" id="spModeTag">비가동시 · θ=45°</span>
      </div>
      <div class="btn-row">
        <button class="cbtn active" id="btnOut">비가동시</button>
        <button class="cbtn" id="btnIn">가동시</button>
        <button class="cbtn" id="btn0">0°</button>
        <button class="cbtn" id="btn45">45°</button>
        <button class="cbtn" id="btnGov">최대접지압</button>
        <button class="cbtn play" id="btnPlay">▶ 자동 선회</button>
      </div>
    </div>
    <div class="viz-row">
      <div class="cv3d-wrap" id="wrap3d">
        <canvas id="cv3d"></canvas>
        <div class="cv3d-hint">🖱️ 드래그: 3D 회전 · 휠: 확대/축소 · 더블클릭: 초기화</div>
      </div>
      <canvas id="cvPolar" width="320" height="365"></canvas>
    </div>
    <div class="slider-row">
      <span>선회각 θ</span>
      <input type="range" id="angSlider" min="0" max="355" step="5" value="{int(round(evaluation.governing_q_angle_deg))}">
      <span id="angVal" style="min-width:38px; text-align:right;">{int(round(evaluation.governing_q_angle_deg))}°</span>
    </div>
    <div class="stat-strip">
      <div class="stat-chip"><div class="k">최대 접지압 q_max</div><div class="v" id="stQmax">-</div></div>
      <div class="stat-chip"><div class="k">허용지내력 대비</div><div class="v" id="stRatio">-</div></div>
      <div class="stat-chip"><div class="k">유효접지율</div><div class="v" id="stCt">-</div></div>
      <div class="stat-chip"><div class="k">편심 / 전도 FS</div><div class="v" id="stEcc">-</div></div>
    </div>
  </div>
</div>

<script>
const D = {payload_json};
let mode = "out";
let curAng = D.gov_ang || 45;
let playing = false;
let playTimer = null;

// 3D Orbit camera state (PHC 말뚝기초 뷰어와 동일 조작 로직)
let camYaw = -0.68;
let camPitch = 0.48;
let camZoom = 1.0;
let dragging = false, lastX = 0, lastY = 0;

const wrap3d = document.getElementById("wrap3d");
const cv3d = document.getElementById("cv3d");
const ctx3 = cv3d.getContext("2d");
const cvP = document.getElementById("cvPolar");
const ctxP = cvP.getContext("2d");
const slider = document.getElementById("angSlider");

function getStates() {{
  return (mode === "out" && D.out_states.length) ? D.out_states : D.in_states;
}}

function findState(ang) {{
  const arr = getStates();
  if (!arr.length) return null;
  let best = arr[0], minD = 999;
  for (const s of arr) {{
    let d = Math.abs(((s.ang - ang + 540) % 360) - 180);
    if (d < minD) {{ minD = d; best = s; }}
  }}
  return best;
}}

function heatColor(ratio) {{
  if (ratio <= 1e-4) return "#e2e8f0";
  const r = Math.max(0, Math.min(1.25, ratio));
  let c0, c1, t;
  if (r <= 0.5) {{ c0=[230,244,241]; c1=[20,158,152]; t=r/0.5; }}
  else if (r <= 0.85) {{ c0=[20,158,152]; c1=[245,158,11]; t=(r-0.5)/0.35; }}
  else if (r <= 1.0) {{ c0=[245,158,11]; c1=[239,68,68]; t=(r-0.85)/0.15; }}
  else {{ c0=[239,68,68]; c1=[185,28,28]; t=Math.min(1,(r-1.0)/0.25); }}
  const rr = Math.round(c0[0]+(c1[0]-c0[0])*t);
  const gg = Math.round(c0[1]+(c1[1]-c0[1])*t);
  const bb = Math.round(c0[2]+(c1[2]-c0[2])*t);
  return `rgb(${{rr}},${{gg}},${{bb}})`;
}}

function project3D(x, y, z, W, H, scale) {{
  const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
  const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
  const x1 = x * cy - y * sy;
  const y1 = x * sy + y * cy;
  const z1 = z;
  const y2 = y1 * cp - z1 * sp;
  const z2 = y1 * sp + z1 * cp;
  const persp = 36.0 / (36.0 + y2 * 0.85);
  return {{
    sx: W * 0.50 + x1 * scale * persp,
    sy: H * 0.62 - z2 * scale * persp,
    depth: y2
  }};
}}

function drawPoly3(pts, fill, stroke, lw=1.1, alpha=1.0) {{
  ctx3.save();
  ctx3.globalAlpha = alpha;
  ctx3.beginPath();
  pts.forEach((p, i) => i ? ctx3.lineTo(p.sx, p.sy) : ctx3.moveTo(p.sx, p.sy));
  ctx3.closePath();
  if (fill) {{ ctx3.fillStyle = fill; ctx3.fill(); }}
  if (stroke) {{ ctx3.strokeStyle = stroke; ctx3.lineWidth = lw; ctx3.stroke(); }}
  ctx3.restore();
}}

function buildBoxFaces(x0, x1, y0, y1, z0, z1, colors, W, H, scale) {{
  const v = [
    [x0,y0,z0],[x1,y0,z0],[x1,y1,z0],[x0,y1,z0],
    [x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]
  ].map(p => project3D(p[0], p[1], p[2], W, H, scale));
  const idxFaces = [
    {{ idx:[4,5,6,7], fill:colors.top }},
    {{ idx:[0,1,2,3], fill:colors.bot }},
    {{ idx:[0,1,5,4], fill:colors.side1 }},
    {{ idx:[2,3,7,6], fill:colors.side1 }},
    {{ idx:[1,2,6,5], fill:colors.side2 }},
    {{ idx:[3,0,4,7], fill:colors.side2 }}
  ];
  return idxFaces.map(f => {{
    const pts = f.idx.map(i => v[i]);
    const avgD = pts.reduce((a, p) => a + p.depth, 0) / 4;
    return {{ pts, fill: f.fill, stroke: colors.stroke, lw: colors.lw || 1.1, alpha: colors.alpha || 1.0, depth: avgD }};
  }});
}}

function pointInPoly2D(px, py, poly) {{
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {{
    const xi = poly[i][0], yi = poly[i][1];
    const xj = poly[j][0], yj = poly[j][1];
    if (((yi > py) !== (yj > py)) && (px < (xj - xi) * (py - yi) / (yj - yi) + xi)) {{
      inside = !inside;
    }}
  }}
  return inside;
}}

function buildPolyPrismFaces(poly, z0, z1, colors, W, H, scale) {{
  const n = poly.length;
  const botP = poly.map(p => project3D(p[0], p[1], z0, W, H, scale));
  const topP = poly.map(p => project3D(p[0], p[1], z1, W, H, scale));
  const faces = [];
  const dBot = botP.reduce((a, p) => a + p.depth, 0) / n;
  const dTop = topP.reduce((a, p) => a + p.depth, 0) / n;
  faces.push({{ pts: botP, fill: colors.bot, stroke: colors.stroke, lw: colors.lw, alpha: colors.alpha, depth: dBot }});
  for (let i = 0; i < n; i++) {{
    const ni = (i + 1) % n;
    const pts = [botP[i], botP[ni], topP[ni], topP[i]];
    const dS = (pts[0].depth + pts[1].depth + pts[2].depth + pts[3].depth) / 4;
    faces.push({{
      pts,
      fill: (i % 2 === 0) ? colors.side1 : colors.side2,
      stroke: colors.stroke,
      lw: colors.lw,
      alpha: colors.alpha,
      depth: dS
    }});
  }}
  faces.push({{ pts: topP, fill: colors.top, stroke: colors.stroke, lw: colors.lw + 0.2, alpha: colors.alpha, depth: dTop }});
  return faces;
}}

function draw3D(st) {{
  const dpr = window.devicePixelRatio || 1;
  const rect = wrap3d.getBoundingClientRect();
  const W = Math.max(rect.width, 280);
  const H = Math.max(rect.height, 340);
  if (cv3d.width !== Math.round(W * dpr) || cv3d.height !== Math.round(H * dpr)) {{
    cv3d.width = Math.round(W * dpr);
    cv3d.height = Math.round(H * dpr);
  }}
  ctx3.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx3.clearRect(0, 0, W, H);

  const [xminB, xmaxB, yminB, ymaxB] = D.bbox || [-D.Bx*0.5, D.Bx*0.5, -D.By*0.5, D.By*0.5];
  const spanX = Math.max(xmaxB - xminB, 1.0), spanY = Math.max(ymaxB - yminB, 1.0);
  const hx = spanX * 0.5, hy = spanY * 0.5, hc = D.H;
  const maxDim = Math.max(spanX, spanY, 6.0);
  const scale = (Math.min(W, H) * 0.46 / maxDim) * camZoom;

  // 1. Base ground reference axes (+X / +Y)
  const axLen = maxDim * 0.68;
  const pO = project3D(0, 0, -hc - 0.04, W, H, scale);
  const pX = project3D(axLen, 0, -hc - 0.04, W, H, scale);
  const pY = project3D(0, axLen, -hc - 0.04, W, H, scale);
  ctx3.save();
  ctx3.strokeStyle = "#cbd5e1"; ctx3.lineWidth = 1.0; ctx3.setLineDash([4, 3]);
  ctx3.beginPath(); ctx3.moveTo(pO.sx, pO.sy); ctx3.lineTo(pX.sx, pX.sy); ctx3.stroke();
  ctx3.beginPath(); ctx3.moveTo(pO.sx, pO.sy); ctx3.lineTo(pY.sx, pY.sy); ctx3.stroke();
  ctx3.setLineDash([]);
  ctx3.fillStyle = "#64748b"; ctx3.font = "700 9.5px Pretendard, sans-serif";
  ctx3.fillText("0° (+X)", pX.sx + 4, pX.sy + 3);
  ctx3.fillText("90° (+Y)", pY.sx + 4, pY.sy + 3);
  ctx3.restore();

  // 2. Depth-sorted bearing pressure grid cells on soil base (z = -hc, clipped to polygon)
  const N = D.isPoly ? 16 : 12;
  const dx = spanX / N, dy = spanY / N;
  const soilCells = [];
  const poly = D.poly || [[-hx,-hy],[hx,-hy],[hx,hy],[-hx,hy]];
  for (let iy = 0; iy < N; iy++) {{
    for (let ix = 0; ix < N; ix++) {{
      const x0 = xminB + ix * dx, x1 = x0 + dx;
      const y0 = yminB + iy * dy, y1 = y0 + dy;
      const xm = 0.5 * (x0 + x1), ym = 0.5 * (y0 + y1);
      if (D.isPoly && !pointInPoly2D(xm, ym, poly)) continue;
      const qv = st ? Math.max(0, st.a + st.bx * xm + st.by * ym) : 0;
      const pts = [
        project3D(x0, y0, -hc, W, H, scale),
        project3D(x1, y0, -hc, W, H, scale),
        project3D(x1, y1, -hc, W, H, scale),
        project3D(x0, y1, -hc, W, H, scale)
      ];
      const depth = pts.reduce((a, p) => a + p.depth, 0) / 4;
      soilCells.push({{ pts, fill: heatColor(qv / Math.max(D.qa, 1e-6)), depth }});
    }}
  }}
  soilCells.sort((a, b) => b.depth - a.depth);
  soilCells.forEach(c => drawPoly3(c.pts, c.fill, "rgba(15,23,42,0.09)", 0.5, 0.94));

  // 3. Translucent concrete footing cap prism (supports arbitrary polygon extrusion!)
  const capFaces = buildPolyPrismFaces(poly, -hc, 0, {{
    top: "rgba(226,232,240,0.44)",
    bot: "rgba(148,163,184,0.08)",
    side1: "rgba(148,163,184,0.28)",
    side2: "rgba(100,116,139,0.34)",
    stroke: "#1e293b",
    lw: 1.3,
    alpha: 1.0
  }}, W, H, scale);
  capFaces.sort((a, b) => b.depth - a.depth);
  capFaces.forEach(f => drawPoly3(f.pts, f.fill, f.stroke, f.lw, f.alpha));

  // 4. Mast lattice tower (above z = 0, supports mast offset + rotation)
  const mx = D.Wmx * 0.5, my = D.Wmy * 0.5;
  const mox = D.mastOx || 0.0, moy = D.mastOy || 0.0;
  const mRad = (D.mastAng || 0.0) * Math.PI / 180.0;
  const mCos = Math.cos(mRad), mSin = Math.sin(mRad);
  const mastCorner = (lx, ly) => [mox + lx * mCos - ly * mSin, moy + lx * mSin + ly * mCos];
  const mCorners = [mastCorner(-mx, -my), mastCorner(mx, -my), mastCorner(mx, my), mastCorner(-mx, my)];
  const mastH = maxDim * 0.56;
  const mb = mCorners.map(p => project3D(p[0], p[1], 0, W, H, scale));
  drawPoly3(mb, "rgba(100,116,139,0.35)", "#0f172a", 1.3, 1.0);
  const segs = 4;
  ctx3.save();
  for (let s = 0; s < segs; s++) {{
    const z0 = (s / segs) * mastH, z1 = ((s + 1) / segs) * mastH;
    const bPts = mCorners.map(p => project3D(p[0], p[1], z0, W, H, scale));
    const tPts = mCorners.map(p => project3D(p[0], p[1], z1, W, H, scale));
    ctx3.strokeStyle = "#d97706"; ctx3.lineWidth = 1.5;
    for (let i = 0; i < 4; i++) {{
      const ni = (i + 1) % 4;
      ctx3.beginPath(); ctx3.moveTo(bPts[i].sx, bPts[i].sy); ctx3.lineTo(tPts[i].sx, tPts[i].sy); ctx3.stroke();
      ctx3.beginPath(); ctx3.moveTo(tPts[i].sx, tPts[i].sy); ctx3.lineTo(tPts[ni].sx, tPts[ni].sy); ctx3.stroke();
      ctx3.strokeStyle = "#f59e0b"; ctx3.lineWidth = 1.0;
      ctx3.beginPath(); ctx3.moveTo(bPts[i].sx, bPts[i].sy); ctx3.lineTo(tPts[ni].sx, tPts[ni].sy); ctx3.stroke();
      ctx3.strokeStyle = "#d97706"; ctx3.lineWidth = 1.5;
    }}
  }}
  ctx3.restore();

  // 5. Rotating Jib, Counter-Jib, Tie Rods, Hook & Ground Slew Arrow (anchored at mast center)
  const rad = curAng * Math.PI / 180.0;
  const cdx = Math.cos(rad), cdy = Math.sin(rad);
  const jibLen = maxDim * 0.72;
  const cjLen = maxDim * 0.30;
  const pMastTop = project3D(mox, moy, mastH, W, H, scale);
  const pApex = project3D(mox, moy, mastH + maxDim * 0.12, W, H, scale);
  const pTip = project3D(mox + cdx * jibLen, moy + cdy * jibLen, mastH + maxDim * 0.06, W, H, scale);
  const pBack = project3D(mox - cdx * cjLen, moy - cdy * cjLen, mastH, W, H, scale);
  const pHookTop = project3D(mox + cdx * jibLen * 0.80, moy + cdy * jibLen * 0.80, mastH + maxDim * 0.05, W, H, scale);
  const pHookBot = project3D(mox + cdx * jibLen * 0.80, moy + cdy * jibLen * 0.80, mastH * 0.45, W, H, scale);

  ctx3.save();
  ctx3.strokeStyle = "#475569"; ctx3.lineWidth = 3.0;
  ctx3.beginPath(); ctx3.moveTo(pMastTop.sx, pMastTop.sy); ctx3.lineTo(pBack.sx, pBack.sy); ctx3.stroke();
  ctx3.fillStyle = "#334155"; ctx3.beginPath(); ctx3.arc(pBack.sx, pBack.sy, 4.2, 0, Math.PI * 2); ctx3.fill();

  ctx3.strokeStyle = "#ea580c"; ctx3.lineWidth = 3.6; ctx3.lineCap = "round";
  ctx3.beginPath(); ctx3.moveTo(pMastTop.sx, pMastTop.sy); ctx3.lineTo(pTip.sx, pTip.sy); ctx3.stroke();

  ctx3.strokeStyle = "#9a3412"; ctx3.lineWidth = 1.2;
  ctx3.beginPath(); ctx3.moveTo(pMastTop.sx, pMastTop.sy); ctx3.lineTo(pApex.sx, pApex.sy); ctx3.lineTo(pTip.sx, pTip.sy); ctx3.stroke();
  ctx3.beginPath(); ctx3.moveTo(pApex.sx, pApex.sy); ctx3.lineTo(pBack.sx, pBack.sy); ctx3.stroke();

  ctx3.strokeStyle = "#64748b"; ctx3.lineWidth = 1.1; ctx3.setLineDash([2, 2]);
  ctx3.beginPath(); ctx3.moveTo(pHookTop.sx, pHookTop.sy); ctx3.lineTo(pHookBot.sx, pHookBot.sy); ctx3.stroke();
  ctx3.setLineDash([]);
  ctx3.fillStyle = "#ea580c"; ctx3.beginPath(); ctx3.arc(pHookBot.sx, pHookBot.sy, 3.0, 0, Math.PI * 2); ctx3.fill();

  // Slew direction arrow on cap top (from mast center)
  const a0 = project3D(mox + cdx * (mx + 0.3), moy + cdy * (my + 0.3), 0.05, W, H, scale);
  const a1 = project3D(mox + cdx * Math.min(hx * 0.85, maxDim * 0.42), moy + cdy * Math.min(hy * 0.85, maxDim * 0.42), 0.05, W, H, scale);
  ctx3.strokeStyle = "#f59e0b"; ctx3.lineWidth = 2.6;
  ctx3.beginPath(); ctx3.moveTo(a0.sx, a0.sy); ctx3.lineTo(a1.sx, a1.sy); ctx3.stroke();
  ctx3.fillStyle = "#f59e0b"; ctx3.beginPath(); ctx3.arc(a1.sx, a1.sy, 4.0, 0, Math.PI * 2); ctx3.fill();
  ctx3.restore();
}}

// Mouse / Wheel / Touch orbit camera controls (PHC 말뚝기초 3D 뷰어 동일 조작)
wrap3d.addEventListener("mousedown", (e) => {{
  dragging = true; lastX = e.clientX; lastY = e.clientY;
}});
window.addEventListener("mouseup", () => {{ dragging = false; }});
window.addEventListener("mousemove", (e) => {{
  if (!dragging) return;
  camYaw += (e.clientX - lastX) * 0.011;
  camPitch = Math.max(0.12, Math.min(1.28, camPitch + (e.clientY - lastY) * 0.009));
  lastX = e.clientX; lastY = e.clientY;
  draw3D(findState(curAng));
}});
wrap3d.addEventListener("wheel", (e) => {{
  e.preventDefault();
  camZoom = Math.max(0.60, Math.min(1.85, camZoom * (e.deltaY > 0 ? 0.93 : 1.07)));
  draw3D(findState(curAng));
}}, {{ passive: false }});
wrap3d.addEventListener("dblclick", () => {{
  camYaw = -0.68; camPitch = 0.48; camZoom = 1.0;
  draw3D(findState(curAng));
}});
wrap3d.addEventListener("touchstart", (e) => {{
  if (e.touches.length === 1) {{
    dragging = true; lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
  }}
}}, {{ passive: true }});
window.addEventListener("touchend", () => {{ dragging = false; }});
window.addEventListener("touchmove", (e) => {{
  if (!dragging || e.touches.length !== 1) return;
  camYaw += (e.touches[0].clientX - lastX) * 0.011;
  camPitch = Math.max(0.12, Math.min(1.28, camPitch + (e.touches[0].clientY - lastY) * 0.009));
  lastX = e.touches[0].clientX; lastY = e.touches[0].clientY;
  draw3D(findState(curAng));
}}, {{ passive: true }});
window.addEventListener("resize", () => draw3D(findState(curAng)));

function drawPolar(st) {{
  ctxP.clearRect(0, 0, cvP.width, cvP.height);
  const arr = getStates();
  const cx = cvP.width * 0.5, cy = cvP.height * 0.52;
  const R = Math.min(cvP.width, cvP.height) * 0.36;
  let maxV = D.qa * 1.15;
  for (const s of arr) if (s.q_max * 1.12 > maxV) maxV = s.q_max * 1.12;

  ctxP.fillStyle = "#0f172a"; ctxP.font = "800 11px Pretendard, sans-serif";
  ctxP.textAlign = "center";
  ctxP.fillText(`360° 접지압 포락 (허용 ${{D.qa}} ${{D.s_lbl}})`, cx, 18);

  // Rings
  ctxP.strokeStyle = "#e2e8f0"; ctxP.lineWidth = 1;
  for (const f of [0.25, 0.5, 0.75, 1.0]) {{
    ctxP.beginPath(); ctxP.arc(cx, cy, R*f, 0, Math.PI*2); ctxP.stroke();
  }}
  ctxP.fillStyle = "#64748b"; ctxP.font = "700 9.5px Pretendard, sans-serif";
  for (let a = 0; a < 360; a += 45) {{
    const rad = a * Math.PI / 180;
    ctxP.beginPath(); ctxP.moveTo(cx, cy); ctxP.lineTo(cx + R*Math.cos(rad), cy - R*Math.sin(rad)); ctxP.stroke();
    ctxP.fillText(`${{a}}°`, cx + (R+16)*Math.cos(rad), cy - (R+16)*Math.sin(rad) + 3);
  }}

  // Allowable circle
  const rQa = (D.qa / maxV) * R;
  ctxP.save();
  ctxP.setLineDash([5, 4]); ctxP.strokeStyle = "#dc2626"; ctxP.lineWidth = 1.8;
  ctxP.beginPath(); ctxP.arc(cx, cy, rQa, 0, Math.PI*2); ctxP.stroke();
  ctxP.restore();

  // Polar polygon
  if (arr.length) {{
    ctxP.beginPath();
    arr.forEach((s, i) => {{
      const rr = Math.min(s.q_max, maxV) / maxV * R;
      const rad = s.ang * Math.PI / 180;
      const px = cx + rr * Math.cos(rad), py = cy - rr * Math.sin(rad);
      i ? ctxP.lineTo(px, py) : ctxP.moveTo(px, py);
    }});
    ctxP.closePath();
    ctxP.fillStyle = mode === "out" ? "rgba(13,110,253,0.18)" : "rgba(10,79,77,0.18)";
    ctxP.fill();
    ctxP.strokeStyle = mode === "out" ? "#0d6efd" : "#0a4f4d";
    ctxP.lineWidth = 2.0; ctxP.stroke();
  }}

  if (st) {{
    const rr = Math.min(st.q_max, maxV) / maxV * R;
    const rad = st.ang * Math.PI / 180;
    const px = cx + rr * Math.cos(rad), py = cy - rr * Math.sin(rad);
    ctxP.strokeStyle = "#ea580c"; ctxP.lineWidth = 2;
    ctxP.beginPath(); ctxP.moveTo(cx, cy); ctxP.lineTo(px, py); ctxP.stroke();
    ctxP.fillStyle = "#ea580c"; ctxP.beginPath(); ctxP.arc(px, py, 4.5, 0, Math.PI*2); ctxP.fill();
  }}
}}

function renderAll() {{
  const st = findState(curAng);
  slider.value = Math.round(curAng);
  document.getElementById("angVal").textContent = `${{Math.round(curAng)}}°`;
  document.getElementById("spModeTag").textContent = `${{mode === "out" ? "비가동시" : "가동시"}} · θ=${{Math.round(curAng)}}°`;
  if (st) {{
    const ratio = (st.q_max / Math.max(D.qa, 1e-6));
    document.getElementById("stQmax").textContent = `${{st.q_max.toFixed(1)}} ${{D.s_lbl}}`;
    const rEl = document.getElementById("stRatio");
    rEl.textContent = `${{(ratio * 100).toFixed(1)}}%`;
    rEl.style.color = ratio <= 1.0 ? "#15803d" : "#dc2626";
    document.getElementById("stCt").textContent = `${{st.ct.toFixed(1)}}%`;
    document.getElementById("stEcc").textContent = `${{st.ecc.toFixed(2)}}m (FS ${{st.fs_ot.toFixed(2)}})`;
  }}
  draw3D(st);
  drawPolar(st);
}}

document.getElementById("btnOut").onclick = () => {{
  mode = "out";
  document.getElementById("btnOut").classList.add("active");
  document.getElementById("btnIn").classList.remove("active");
  renderAll();
}};
document.getElementById("btnIn").onclick = () => {{
  mode = "in";
  document.getElementById("btnIn").classList.add("active");
  document.getElementById("btnOut").classList.remove("active");
  renderAll();
}};
document.getElementById("btn0").onclick = () => {{ curAng = 0; renderAll(); }};
document.getElementById("btn45").onclick = () => {{ curAng = 45; renderAll(); }};
document.getElementById("btnGov").onclick = () => {{ curAng = D.gov_ang || 45; renderAll(); }};
slider.oninput = (e) => {{ curAng = Number(e.target.value); renderAll(); }};
document.getElementById("btnPlay").onclick = () => {{
  playing = !playing;
  document.getElementById("btnPlay").textContent = playing ? "⏸ 일시정지" : "▶ 자동 선회";
  if (playing) {{
    playTimer = setInterval(() => {{
      curAng = (curAng + 5) % 360;
      renderAll();
    }}, 90);
  }} else if (playTimer) {{
    clearInterval(playTimer);
    playTimer = null;
  }}
}};

renderAll();
</script>
</body>
</html>"""
