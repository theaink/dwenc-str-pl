"""CAD 구조도면 스타일 평면 배치도(mm 치수선 SVG) 및 인터랙티브 3D 타워크레인 선회·포락도 뷰어.

- 100% 오프라인 / 폐쇄망 호환 (외부 CDN·라이브러리 미사용)
- 3D 뷰어 내 0°~360° 슬라이더 및 자동 선회는 브라우저 로컬 JS로 60fps 즉시 처리 (Streamlit 재실행 깜빡임 없음)
"""

from __future__ import annotations

from html import escape
import json
import math
from typing import Any, Dict, List, Optional

from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    ComboReactionSummary,
    SingleDesignEvaluation,
)


def _fmt_mm(val_m: float) -> str:
    return f"{int(round(val_m * 1000.0)):,}"


def _dedupe_sorted(vals: List[float], tol: float = 0.02) -> List[float]:
    if not vals:
        return []
    s = sorted(vals)
    out = [s[0]]
    for v in s[1:]:
        if abs(v - out[-1]) > tol:
            out.append(v)
    return out


def build_cad_plan_svg(
    evaluation: SingleDesignEvaluation,
    design_input: AutoDesignInput,
    constants: Optional[DesignConstants] = None,
    unit_sys: Optional[UnitSystem] = None,
    svg_width: int = 560,
    svg_height: int = 560,
    uid: str = "tc_plan",
) -> str:
    """CAD 구조평면도 스타일 SVG 생성 (외곽·내부 2단 mm 치수선, PHC 중공 말뚝 심볼, 마스트 치수, 타이틀바)."""
    _ = constants or load_design_constants()
    _ = unit_sys
    geom = evaluation.geometry
    pile = evaluation.pile
    Bx = float(geom.cap_width_x_m)
    By = float(geom.cap_width_y_m)
    H_cap = float(geom.cap_thickness_m)
    D = float(pile.diameter_m)
    tw = float(pile.thickness_m or (0.08 if D <= 0.52 else 0.09))
    Wmx, Wmy = design_input.crane_loads.effective_mast_dims_m()

    # Canvas geometry with generous architectural margins for 2-tier CAD DIM lines (top & left)
    W = float(svg_width)
    H = float(svg_height)
    pad_l = 86.0
    pad_r = 34.0
    pad_t = 86.0
    pad_b = 76.0
    draw_w = W - pad_l - pad_r
    draw_h = H - pad_t - pad_b
    scale = min(draw_w / max(Bx, 1.0), draw_h / max(By, 1.0))

    cx = pad_l + draw_w * 0.5
    cy = pad_t + draw_h * 0.5

    def tx(x_m: float) -> float:
        return cx + x_m * scale

    def ty(y_m: float) -> float:
        return cy - y_m * scale

    x_left = tx(-0.5 * Bx)
    x_right = tx(0.5 * Bx)
    y_top = ty(0.5 * By)
    y_bot = ty(-0.5 * By)
    cap_w_px = x_right - x_left
    cap_h_px = y_bot - y_top

    parts: List[str] = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(W)} {int(H)}" '
        f'style="width:100%; height:auto; display:block; background:#ffffff; '
        f'border:1px solid #e2e8f0; border-radius:10px; font-family:Pretendard, Malgun Gothic, sans-serif;">'
    )
    parts.append(
        f"<defs>"
        f'<pattern id="{uid}_mast_hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<line x1="0" y1="0" x2="0" y2="7" stroke="#64748b" stroke-width="0.9" stroke-opacity="0.38"/>'
        f"</pattern>"
        f'<pattern id="{uid}_cap_grid" width="18" height="18" patternUnits="userSpaceOnUse">'
        f'<path d="M 18 0 L 0 0 0 18" fill="none" stroke="#dbeafe" stroke-width="0.6"/>'
        f"</pattern>"
        f"</defs>"
    )

    # Subtle background blueprint frame
    parts.append(f'<rect x="0" y="0" width="{W:.0f}" height="{H:.0f}" fill="#ffffff" rx="10"/>')

    # Top title bar
    parts.append(
        f'<text x="16" y="21" font-size="12.5" font-weight="800" fill="#0f172a">'
        f'기초판 · PHC 말뚝 평면 배치도 ({escape(geom.pattern_name)})</text>'
    )
    parts.append(
        f'<text x="{W - 16:.0f}" y="21" text-anchor="end" font-size="10.2" font-weight="700" fill="#64748b">'
        f'UNIT : mm</text>'
    )

    # 1. Foundation cap rectangle + subtle concrete grid
    parts.append(
        f'<rect x="{x_left:.2f}" y="{y_top:.2f}" width="{cap_w_px:.2f}" height="{cap_h_px:.2f}" '
        f'fill="#f8fbff" stroke="#1e3a8a" stroke-width="2.2"/>'
    )
    parts.append(
        f'<rect x="{x_left:.2f}" y="{y_top:.2f}" width="{cap_w_px:.2f}" height="{cap_h_px:.2f}" '
        f'fill="url(#{uid}_cap_grid)" stroke="none"/>'
    )
    # Inner chamfer/rebar cover line hint
    parts.append(
        f'<rect x="{x_left + 4:.2f}" y="{y_top + 4:.2f}" width="{cap_w_px - 8:.2f}" height="{cap_h_px - 8:.2f}" '
        f'fill="none" stroke="#93c5fd" stroke-width="0.8" stroke-dasharray="4,3"/>'
    )

    # 2. Centerlines (C.L.)
    cl_ext = 14.0
    parts.append(
        f'<line x1="{x_left - cl_ext:.1f}" y1="{cy:.2f}" x2="{x_right + cl_ext:.1f}" y2="{cy:.2f}" '
        f'stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="10,4,2,4"/>'
    )
    parts.append(
        f'<line x1="{cx:.2f}" y1="{y_top - cl_ext:.1f}" x2="{cx:.2f}" y2="{y_bot + cl_ext:.1f}" '
        f'stroke="#94a3b8" stroke-width="0.9" stroke-dasharray="10,4,2,4"/>'
    )
    parts.append(
        f'<text x="{x_right + cl_ext + 3:.1f}" y="{cy + 3.5:.1f}" font-size="8.5" font-weight="800" fill="#64748b">C.L</text>'
    )

    # 3. Mast base footprint (hatched rectangle + dimension label)
    mx0 = tx(-0.5 * Wmx)
    my0 = ty(0.5 * Wmy)
    mw_px = Wmx * scale
    mh_px = Wmy * scale
    parts.append(
        f'<rect x="{mx0:.2f}" y="{my0:.2f}" width="{mw_px:.2f}" height="{mh_px:.2f}" '
        f'fill="#e2e8f0" stroke="#334155" stroke-width="1.8"/>'
    )
    parts.append(
        f'<rect x="{mx0:.2f}" y="{my0:.2f}" width="{mw_px:.2f}" height="{mh_px:.2f}" '
        f'fill="url(#{uid}_mast_hatch)" stroke="none"/>'
    )
    # Mast label above center pile inside mast box
    parts.append(
        f'<text x="{cx:.2f}" y="{my0 + 13:.2f}" text-anchor="middle" font-size="9.0" font-weight="800" fill="#1e293b">'
        f'MAST {_fmt_mm(Wmx)}×{_fmt_mm(Wmy)}</text>'
    )

    # 4. Helper for CAD architectural dimension line (tick marks + extension lines + centered text)
    def _draw_h_dim(x1: float, x2: float, y_dim: float, y_ref: float, label: str, bold: bool = False) -> None:
        if abs(x2 - x1) < 2.0:
            return
        col = "#0f172a" if bold else "#334155"
        lw = "1.2" if bold else "0.9"
        fs = "10.3" if bold else "9.0"
        fw = "800" if bold else "700"
        ext_col = "#94a3b8"
        # Extension lines
        parts.append(f'<line x1="{x1:.2f}" y1="{y_ref:.2f}" x2="{x1:.2f}" y2="{y_dim - 5:.2f}" stroke="{ext_col}" stroke-width="0.75"/>')
        parts.append(f'<line x1="{x2:.2f}" y1="{y_ref:.2f}" x2="{x2:.2f}" y2="{y_dim - 5:.2f}" stroke="{ext_col}" stroke-width="0.75"/>')
        # Main dim line
        parts.append(f'<line x1="{x1 - 3:.2f}" y1="{y_dim:.2f}" x2="{x2 + 3:.2f}" y2="{y_dim:.2f}" stroke="{col}" stroke-width="{lw}"/>')
        # 45-deg architectural slash ticks
        for xp in (x1, x2):
            parts.append(f'<line x1="{xp - 3.2:.2f}" y1="{y_dim + 3.2:.2f}" x2="{xp + 3.2:.2f}" y2="{y_dim - 3.2:.2f}" stroke="{col}" stroke-width="1.3"/>')
        xm = 0.5 * (x1 + x2)
        seg_px = abs(x2 - x1)
        if seg_px >= 28.0:
            parts.append(
                f'<text x="{xm:.2f}" y="{y_dim - 4:.2f}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="{col}">{label}</text>'
            )
        else:
            # Slightly offset small edge dim label outward so it never collides
            parts.append(
                f'<text x="{xm:.2f}" y="{y_dim - 4:.2f}" text-anchor="middle" font-size="8.0" font-weight="700" fill="{col}">{label}</text>'
            )

    def _draw_v_dim(y1: float, y2: float, x_dim: float, x_ref: float, label: str, bold: bool = False) -> None:
        if abs(y2 - y1) < 2.0:
            return
        col = "#0f172a" if bold else "#334155"
        lw = "1.2" if bold else "0.9"
        fs = "10.3" if bold else "9.0"
        fw = "800" if bold else "700"
        ext_col = "#94a3b8"
        parts.append(f'<line x1="{x_ref:.2f}" y1="{y1:.2f}" x2="{x_dim - 5:.2f}" y2="{y1:.2f}" stroke="{ext_col}" stroke-width="0.75"/>')
        parts.append(f'<line x1="{x_ref:.2f}" y1="{y2:.2f}" x2="{x_dim - 5:.2f}" y2="{y2:.2f}" stroke="{ext_col}" stroke-width="0.75"/>')
        parts.append(f'<line x1="{x_dim:.2f}" y1="{y1 - 3:.2f}" x2="{x_dim:.2f}" y2="{y2 + 3:.2f}" stroke="{col}" stroke-width="{lw}"/>')
        for yp in (y1, y2):
            parts.append(f'<line x1="{x_dim - 3.2:.2f}" y1="{yp + 3.2:.2f}" x2="{x_dim + 3.2:.2f}" y2="{yp - 3.2:.2f}" stroke="{col}" stroke-width="1.3"/>')
        ym = 0.5 * (y1 + y2)
        parts.append(
            f'<text x="{x_dim - 5:.2f}" y="{ym:.2f}" text-anchor="middle" font-size="{fs}" font-weight="{fw}" fill="{col}" '
            f'transform="rotate(-90 {x_dim - 5:.2f} {ym:.2f})">{label}</text>'
        )

    # Top 2-tier horizontal CAD dimensions (mm)
    xs_unique = _dedupe_sorted([c.x_m for c in geom.coordinates], tol=0.03)
    x_chain = [-0.5 * Bx] + [x for x in xs_unique if -0.5 * Bx + 0.03 < x < 0.5 * Bx - 0.03] + [0.5 * Bx]
    y_dim_inner = y_top - 17.0
    y_dim_outer = y_top - 41.0
    for a, b in zip(x_chain[:-1], x_chain[1:]):
        _draw_h_dim(tx(a), tx(b), y_dim_inner, y_top - 2.0, _fmt_mm(b - a), bold=False)
    _draw_h_dim(x_left, x_right, y_dim_outer, y_dim_inner - 2.0, f"Bx = {_fmt_mm(Bx)}", bold=True)

    # Left 2-tier vertical CAD dimensions (mm)
    ys_unique = _dedupe_sorted([c.y_m for c in geom.coordinates], tol=0.03)
    y_chain = [-0.5 * By] + [y for y in ys_unique if -0.5 * By + 0.03 < y < 0.5 * By - 0.03] + [0.5 * By]
    x_dim_inner = x_left - 18.0
    x_dim_outer = x_left - 44.0
    for a, b in zip(y_chain[:-1], y_chain[1:]):
        # Note SVG y increases downward so top is ty(b), bottom is ty(a)
        _draw_v_dim(ty(b), ty(a), x_dim_inner, x_left - 2.0, _fmt_mm(b - a), bold=False)
    _draw_v_dim(y_top, y_bot, x_dim_outer, x_dim_inner - 2.0, f"By = {_fmt_mm(By)}", bold=True)

    # 5. PHC Hollow Piles (double concentric circle + crisp non-overlapping label)
    r_outer_px = max(0.5 * D * scale, 9.5)
    r_inner_px = max(0.5 * max(D - 2.0 * tw, 0.2 * D) * scale, r_outer_px * 0.56)

    for c in geom.coordinates:
        px = tx(c.x_m)
        py = ty(c.y_m)
        if c.is_center_pile:
            stroke_c = "#0f766e"
            fill_c = "#ccfbf1"
            tag_bg = "#0f766e"
        else:
            stroke_c = "#1d4ed8"
            fill_c = "#dbeafe"
            tag_bg = "#1e3a8a"

        # Outer PHC ring + hollow inner core + center cross
        parts.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{r_outer_px:.2f}" fill="{fill_c}" stroke="{stroke_c}" stroke-width="2.0"/>')
        parts.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{r_inner_px:.2f}" fill="#ffffff" stroke="{stroke_c}" stroke-width="1.0" stroke-dasharray="2.5,1.5"/>')
        parts.append(f'<line x1="{px - 3.5:.2f}" y1="{py:.2f}" x2="{px + 3.5:.2f}" y2="{py:.2f}" stroke="{stroke_c}" stroke-width="0.9"/>')
        parts.append(f'<line x1="{px:.2f}" y1="{py - 3.5:.2f}" x2="{px:.2f}" y2="{py + 3.5:.2f}" stroke="{stroke_c}" stroke-width="0.9"/>')

        # Smart label placement (inward/below center so never clipped by cap edge)
        if c.is_center_pile:
            ly = py + r_outer_px + 13.0
            lx = px
        else:
            ly = (py + r_outer_px + 13.0) if c.y_m >= 0 else (py - r_outer_px - 6.0)
            lx = px

        pill_w = 24.0 if c.id < 10 else 29.0
        parts.append(
            f'<rect x="{lx - pill_w * 0.5:.2f}" y="{ly - 9.5:.2f}" width="{pill_w:.1f}" height="13" rx="3.5" fill="{tag_bg}"/>'
        )
        parts.append(
            f'<text x="{lx:.2f}" y="{ly:.2f}" text-anchor="middle" font-size="8.6" font-weight="800" fill="#ffffff">P{c.id}</text>'
        )

    # 6. Bottom architectural title block & specification legend
    tb_y = H - 56.0
    parts.append(
        f'<rect x="14" y="{tb_y:.1f}" width="{W - 28:.1f}" height="44" rx="7" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.1"/>'
    )
    edge_mm = _fmt_mm(design_input.design_constraints.min_edge_distance_ratio_D * D)
    sp_mm = _fmt_mm(geom.characteristic_spacing_m)
    parts.append(
        f'<text x="24" y="{tb_y + 17:.1f}" font-size="9.6" font-weight="800" fill="#0f172a">'
        f'기초판: {_fmt_mm(Bx)} × {_fmt_mm(By)} × H={_fmt_mm(H_cap)} mm (체적 {evaluation.concrete_volume_m3:.1f} m³)</text>'
    )
    parts.append(
        f'<text x="24" y="{tb_y + 34:.1f}" font-size="9.0" font-weight="700" fill="#334155">'
        f'말뚝: {escape(pile.name)} (Ø{_fmt_mm(D)}, t={_fmt_mm(tw)}) × {geom.n_piles}본  |  '
        f'최소간격 S={sp_mm} mm  |  연단={edge_mm} mm ({design_input.design_constraints.min_edge_distance_ratio_D:.2f}D)</text>'
    )
    # Legend swatches on right side of title block
    lg_x = W - 122.0
    parts.append(f'<circle cx="{lg_x:.1f}" cy="{tb_y + 14:.1f}" r="4.5" fill="#ccfbf1" stroke="#0f766e" stroke-width="1.4"/>')
    parts.append(f'<text x="{lg_x + 8:.1f}" y="{tb_y + 17.5:.1f}" font-size="8.5" font-weight="700" fill="#0f766e">중심말뚝</text>')
    parts.append(f'<circle cx="{lg_x + 56:.1f}" cy="{tb_y + 14:.1f}" r="4.5" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.4"/>')
    parts.append(f'<text x="{lg_x + 64:.1f}" y="{tb_y + 17.5:.1f}" font-size="8.5" font-weight="700" fill="#1d4ed8">외곽말뚝</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def _serialize_combo_angles(
    combo: ComboReactionSummary,
    us: UnitSystem,
    label_ko: str,
) -> Dict[str, Any]:
    """Extract deduplicated 0°..360° per-angle pile axial forces (worst torsion sign) for 3D & Polar viewer."""
    by_angle: Dict[float, Dict[str, Any]] = {}
    for st_ang in combo.angle_states:
        ang = round(float(st_ang.angle_deg) % 360.0, 2)
        ax_user = [round(us.kN_to_force(v), 1) for v in st_ang.axial_forces_kN]
        c_max = max(ax_user) if ax_user else 0.0
        u_max = max(0.0, -min(ax_user)) if ax_user else 0.0
        c_pid = (ax_user.index(c_max) + 1) if ax_user else 1
        u_pid = (ax_user.index(min(ax_user)) + 1) if ax_user else 1
        prev = by_angle.get(ang)
        if prev is None or (u_max > prev["max_uplift"]) or (abs(u_max - prev["max_uplift"]) < 1e-6 and c_max > prev["max_comp"]):
            by_angle[ang] = {
                "angle": ang,
                "axials": ax_user,
                "max_comp": round(c_max, 1),
                "max_uplift": round(u_max, 1),
                "comp_pid": c_pid,
                "uplift_pid": u_pid,
            }

    frames = [by_angle[k] for k in sorted(by_angle.keys())]
    # Find governing angles
    gov_comp_frame = max(frames, key=lambda f: f["max_comp"]) if frames else {"angle": 45.0}
    gov_uplift_frame = max(frames, key=lambda f: f["max_uplift"]) if frames else {"angle": 45.0}
    return {
        "key": combo.combo_name,
        "label": label_ko,
        "frames": frames,
        "gov_comp_angle": float(gov_comp_frame["angle"]),
        "gov_uplift_angle": float(gov_uplift_frame["angle"]),
    }


def build_interactive_3d_slew_html(
    evaluation: SingleDesignEvaluation,
    design_input: AutoDesignInput,
    constants: Optional[DesignConstants] = None,
    unit_sys: Optional[UnitSystem] = None,
    widget_id: str = "tc3d",
) -> str:
    """인터랙티브 3D 타워크레인 선회 + 실시간 말뚝 축력 컬러맵 + 360° 포락도 동기화 HTML 위젯 (100% 폐쇄망)."""
    _ = constants or load_design_constants()
    us = unit_sys or UnitSystem(force="KN", dist="M")
    geom = evaluation.geometry
    pile = evaluation.pile
    Wmx, Wmy = design_input.crane_loads.effective_mast_dims_m()

    # Pick governing out-of-service & in-service combos that have angle_states
    combos_payload: List[Dict[str, Any]] = []
    out_combos = [c for c in evaluation.service_combos.values() if c.load_state == "out_of_service" and c.angle_states]
    in_combos = [c for c in evaluation.service_combos.values() if c.load_state == "in_service" and c.angle_states]

    if out_combos:
        gov_out = max(out_combos, key=lambda c: (c.max_uplift_kN, c.max_compression_kN))
        combos_payload.append(_serialize_combo_angles(gov_out, us, "비가동시 (지배)"))
    if in_combos:
        gov_in = max(in_combos, key=lambda c: (c.max_uplift_kN, c.max_compression_kN))
        combos_payload.append(_serialize_combo_angles(gov_in, us, "가동시 (지배)"))

    if not combos_payload:
        # Fallback synthetic frames from polar arrays if angle_states were not stored
        frames = [
            {
                "angle": float(a),
                "axials": [round(us.kN_to_force(c_val), 1)] * geom.n_piles,
                "max_comp": round(us.kN_to_force(c_val), 1),
                "max_uplift": round(us.kN_to_force(u_val), 1),
                "comp_pid": 1,
                "uplift_pid": geom.n_piles,
            }
            for a, c_val, u_val in zip(
                evaluation.polar_angles_deg,
                evaluation.polar_max_comp_kN,
                evaluation.polar_max_uplift_kN,
            )
            if float(a) < 360.0
        ]
        combos_payload.append({
            "key": "envelope",
            "label": "사용하중 포락",
            "frames": frames,
            "gov_comp_angle": 45.0,
            "gov_uplift_angle": 45.0,
        })

    data_obj = {
        "bx": float(geom.cap_width_x_m),
        "by": float(geom.cap_width_y_m),
        "hcap": float(geom.cap_thickness_m),
        "wmx": float(Wmx),
        "wmy": float(Wmy),
        "pileD": float(pile.diameter_m),
        "pileL": float(min(geom.pile_length_m, 7.0)),  # Visualized embedded length for balanced 3D proportions
        "realPileL": float(geom.pile_length_m),
        "pileName": pile.name,
        "piles": [{"id": c.id, "x": float(c.x_m), "y": float(c.y_m), "ctr": bool(c.is_center_pile)} for c in geom.coordinates],
        "forceLabel": us.force_label,
        "allowComp": round(us.kN_to_force(pile.allowable_compression_kN), 1),
        "allowUplift": round(us.kN_to_force(pile.resolved_uplift_kN), 1),
        "combos": combos_payload,
    }
    data_json = json.dumps(data_obj, ensure_ascii=False)
    safe_id = escape(widget_id)

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Pretendard', 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
    background: transparent; color: #0f172a; overflow: hidden;
  }}
  .tc3d-card {{
    background: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px;
    padding: 10px 12px 11px 12px; display: flex; flex-direction: column; gap: 8px;
    height: 100%;
  }}
  .tc3d-head {{
    display: flex; align-items: center; justify-content: space-between; flex-wrap: nowrap; gap: 6px;
    flex-shrink: 0;
  }}
  .tc3d-title {{
    font-size: 12px; font-weight: 800; color: #0f172a; display: flex; align-items: center; gap: 6px;
    white-space: nowrap; min-width: 0;
  }}
  .tc3d-badge {{
    font-size: 10px; font-weight: 800; color: #1d4ed8; background: #eff6ff;
    border: 1px solid #bfdbfe; border-radius: 999px; padding: 2px 8px;
    min-width: 118px; text-align: center; font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }}
  .tc3d-btns {{
    display: flex; align-items: center; gap: 3.5px; flex-wrap: nowrap; flex-shrink: 0;
  }}
  .tc-btn {{
    border: 1px solid #cbd5e1; background: #f8fafc; color: #334155;
    font-size: 10px; font-weight: 700; padding: 3px 6.5px; border-radius: 6px;
    cursor: pointer; transition: all 0.12s ease; white-space: nowrap;
  }}
  .tc-btn:hover {{ background: #e2e8f0; color: #0f172a; }}
  .tc-btn.active {{ background: #137fec; border-color: #137fec; color: #ffffff; }}
  .tc-btn.comp {{ border-color: #93c5fd; color: #1d4ed8; background: #eff6ff; }}
  .tc-btn.uplift {{ border-color: #fca5a5; color: #dc2626; background: #fef2f2; }}
  .tc-btn.play {{ border-color: #86efac; color: #15803d; background: #f0fdf4; }}
  .tc-btn.play.running {{ background: #16a34a; color: #ffffff; border-color: #16a34a; }}

  .tc3d-stage {{
    display: grid; grid-template-columns: 1.28fr 1fr; gap: 10px; align-items: stretch;
    flex: 1; min-height: 0; overflow: hidden;
  }}
  .tc3d-canvas-wrap {{
    position: relative; background: linear-gradient(180deg, #f8fbff 0%, #f1f5f9 100%);
    border: 1px solid #dbeafe; border-radius: 9px; overflow: hidden;
    height: 100%; min-height: 0;
    cursor: grab; user-select: none;
  }}
  .tc3d-canvas-wrap:active {{ cursor: grabbing; }}
  #cv_{safe_id} {{ width: 100%; height: 100%; display: block; }}
  .tc3d-hint {{
    position: absolute; left: 8px; bottom: 7px; font-size: 9.6px; font-weight: 700;
    color: #475569; background: rgba(255,255,255,0.88); padding: 2px 7px;
    border-radius: 5px; border: 1px solid #e2e8f0; pointer-events: none;
  }}
  .tc3d-cbar {{
    position: absolute; right: 10px; top: 10px; width: 146px;
    background: rgba(255,255,255,0.93); border: 1px solid #e2e8f0; border-radius: 7px;
    padding: 6px 8px; pointer-events: none; box-shadow: 0 2px 6px rgba(15,23,42,0.05);
  }}
  .tc3d-cbar-title {{
    font-size: 9.3px; font-weight: 800; color: #1e293b; margin-bottom: 4px;
    display: flex; justify-content: space-between;
  }}
  .tc3d-cbar-grad {{
    height: 9px; border-radius: 99px; border: 1px solid rgba(15,23,42,0.12);
    background: linear-gradient(90deg,
      #b91c1c 0%, #ef4444 18%, #fb923c 34%, #fde047 45%,
      #d1fae5 50%, #67e8f9 62%, #38bdf8 78%, #1d4ed8 100%);
  }}
  .tc3d-cbar-ticks {{
    display: flex; justify-content: space-between; margin-top: 3px;
    font-size: 8.6px; font-weight: 800; color: #475569;
  }}
  .tc3d-cbar-jib {{
    margin-top: 4px; padding-top: 3px; border-top: 1px dashed #e2e8f0;
    font-size: 8.8px; font-weight: 700; color: #9a3412; display: flex; align-items: center; gap: 4px;
  }}
  .dot {{ display: inline-block; width: 8px; height: 8px; border-radius: 50%; vertical-align: middle; }}

  .tc3d-right {{
    display: flex; flex-direction: column; gap: 8px;
    height: 100%; min-height: 0; overflow: hidden;
  }}
  .polar-box {{
    flex: 1; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 9px;
    padding: 5px; display: flex; flex-direction: column; align-items: center; justify-content: center;
    min-height: 0; overflow: hidden;
  }}
  #polar_{safe_id} {{ width: 100%; height: 100%; max-height: 100%; display: block; }}
  .kpi-mini-grid {{
    display: grid; grid-template-columns: 1fr 1fr; gap: 6px; flex-shrink: 0;
  }}
  .kpi-mini {{
    background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 6px 8px;
  }}
  .kpi-mini.comp {{ border-left: 3.5px solid #2563eb; }}
  .kpi-mini.up {{ border-left: 3.5px solid #dc2626; }}
  .kpi-lbl {{ font-size: 9.4px; font-weight: 800; color: #64748b; }}
  .kpi-val {{ font-size: 13.5px; font-weight: 900; color: #0f172a; margin-top: 2px; font-variant-numeric: tabular-nums; }}
  .kpi-sub {{ font-size: 9.4px; font-weight: 700; color: #475569; margin-top: 2px; }}
  .bar-track {{ width: 100%; height: 5px; background: #e2e8f0; border-radius: 99px; margin-top: 4px; overflow: hidden; }}
  .bar-fill {{ height: 100%; border-radius: 99px; transition: width 0.08s linear; }}

  .slider-row {{
    display: flex; align-items: center; gap: 10px; flex-shrink: 0;
    background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 6px 10px;
  }}
  .slider-lbl {{ font-size: 11px; font-weight: 800; color: #1e293b; white-space: nowrap; }}
  .angle-pill {{
    min-width: 54px; text-align: center; font-size: 12px; font-weight: 900;
    color: #ffffff; background: #137fec; border-radius: 6px; padding: 2px 7px;
    font-variant-numeric: tabular-nums;
  }}
  input[type=range] {{ flex: 1; accent-color: #137fec; cursor: pointer; }}
</style>
</head>
<body>
<div class="tc3d-card">
  <div class="tc3d-head">
    <div class="tc3d-title">
      <span>🏗️ 3D 타워 선회 · 말뚝 컨투어 · 포락도</span>
      <span class="tc3d-badge" id="combo_badge_{safe_id}"></span>
    </div>
    <div class="tc3d-btns">
      <span id="combo_tabs_{safe_id}"></span>
      <button class="tc-btn" data-ang="0">0°</button>
      <button class="tc-btn" data-ang="45">45°</button>
      <button class="tc-btn" data-ang="90">90°</button>
      <button class="tc-btn comp" id="btn_gov_comp_{safe_id}">🔵 최대압축각</button>
      <button class="tc-btn uplift" id="btn_gov_up_{safe_id}">🔴 최대인발각</button>
      <button class="tc-btn play" id="btn_play_{safe_id}">▶ 자동 선회</button>
    </div>
  </div>

  <div class="tc3d-stage">
    <div class="tc3d-canvas-wrap" id="wrap_{safe_id}">
      <canvas id="cv_{safe_id}"></canvas>
      <div class="tc3d-cbar">
        <div class="tc3d-cbar-title"><span>축력 컨투어</span><span>허용치 대비</span></div>
        <div class="tc3d-cbar-grad"></div>
        <div class="tc3d-cbar-ticks"><span style="color:#b91c1c;">인발 -100%</span><span>0</span><span style="color:#1d4ed8;">+100% 압축</span></div>
        <div class="tc3d-cbar-jib"><span class="dot" style="background:#f59e0b;"></span>주황 화살표: 타워 지브 방향 (θ)</div>
      </div>
      <div class="tc3d-hint">🖱️ 드래그: 3D 시점 회전 · 더블클릭: 기본 시점 복원</div>
    </div>

    <div class="tc3d-right">
      <div class="polar-box">
        <svg id="polar_{safe_id}" viewBox="0 0 280 250" xmlns="http://www.w3.org/2000/svg"></svg>
      </div>
      <div class="kpi-mini-grid">
        <div class="kpi-mini comp">
          <div class="kpi-lbl">현재 각도 최대 압축</div>
          <div class="kpi-val" id="kv_comp_{safe_id}">-</div>
          <div class="kpi-sub" id="ks_comp_{safe_id}">-</div>
          <div class="bar-track"><div class="bar-fill" id="kb_comp_{safe_id}" style="width:0%; background:#2563eb;"></div></div>
        </div>
        <div class="kpi-mini up">
          <div class="kpi-lbl">현재 각도 최대 인발 (Uplift)</div>
          <div class="kpi-val" id="kv_up_{safe_id}">-</div>
          <div class="kpi-sub" id="ks_up_{safe_id}">-</div>
          <div class="bar-track"><div class="bar-fill" id="kb_up_{safe_id}" style="width:0%; background:#dc2626;"></div></div>
        </div>
      </div>
    </div>
  </div>

  <div class="slider-row">
    <span class="slider-lbl">타워 선회 각도 θ</span>
    <span class="angle-pill" id="ang_pill_{safe_id}">45°</span>
    <input type="range" id="sl_{safe_id}" min="0" max="355" step="5" value="45"/>
    <span style="font-size:10px; font-weight:700; color:#64748b; white-space:nowrap;">0° ~ 360° (5° 간격)</span>
  </div>
</div>

<script>
(function() {{
  const DATA = {data_json};
  const sid = "{safe_id}";
  const cv = document.getElementById("cv_" + sid);
  const ctx = cv.getContext("2d");
  const wrap = document.getElementById("wrap_" + sid);
  const polarSvg = document.getElementById("polar_" + sid);
  const slider = document.getElementById("sl_" + sid);
  const angPill = document.getElementById("ang_pill_" + sid);
  const btnPlay = document.getElementById("btn_play_" + sid);
  const comboBadge = document.getElementById("combo_badge_" + sid);
  const comboTabs = document.getElementById("combo_tabs_" + sid);

  let comboIdx = 0;
  let curAngle = DATA.combos[0].gov_uplift_angle || DATA.combos[0].gov_comp_angle || 45;
  curAngle = Math.round(curAngle / 5) * 5 % 360;
  slider.value = curAngle;

  // 3D Orbit camera state (radians)
  let camYaw = -0.68;
  let camPitch = 0.46;
  let dragging = false, lastX = 0, lastY = 0;
  let playing = false, playTimer = null;

  // Build combo toggle buttons if > 1 combo
  if (DATA.combos.length > 1) {{
    DATA.combos.forEach((cb, idx) => {{
      const b = document.createElement("button");
      b.className = "tc-btn" + (idx === 0 ? " active" : "");
      b.textContent = cb.label;
      b.onclick = () => {{
        comboIdx = idx;
        Array.from(comboTabs.children).forEach((ch, j) => ch.classList.toggle("active", j === idx));
        renderAll();
      }};
      comboTabs.appendChild(b);
    }});
  }}

  document.querySelectorAll(".tc-btn[data-ang]").forEach(btn => {{
    btn.onclick = () => {{
      curAngle = parseInt(btn.getAttribute("data-ang"), 10);
      slider.value = curAngle;
      renderAll();
    }};
  }});

  document.getElementById("btn_gov_comp_" + sid).onclick = () => {{
    const cb = DATA.combos[comboIdx];
    curAngle = Math.round(cb.gov_comp_angle / 5) * 5 % 360;
    slider.value = curAngle;
    renderAll();
  }};
  document.getElementById("btn_gov_up_" + sid).onclick = () => {{
    const cb = DATA.combos[comboIdx];
    curAngle = Math.round(cb.gov_uplift_angle / 5) * 5 % 360;
    slider.value = curAngle;
    renderAll();
  }};

  btnPlay.onclick = () => {{
    playing = !playing;
    btnPlay.classList.toggle("running", playing);
    btnPlay.textContent = playing ? "⏸ 일시정지" : "▶ 자동 선회";
    if (playing) {{
      playTimer = setInterval(() => {{
        curAngle = (curAngle + 5) % 360;
        slider.value = curAngle;
        renderAll();
      }}, 90);
    }} else if (playTimer) {{
      clearInterval(playTimer);
      playTimer = null;
    }}
  }};

  slider.oninput = () => {{
    curAngle = parseInt(slider.value, 10) % 360;
    renderAll();
  }};

  // Mouse orbit interaction
  wrap.addEventListener("mousedown", e => {{ dragging = true; lastX = e.clientX; lastY = e.clientY; }});
  window.addEventListener("mouseup", () => {{ dragging = false; }});
  window.addEventListener("mousemove", e => {{
    if (!dragging) return;
    camYaw += (e.clientX - lastX) * 0.011;
    camPitch = Math.max(0.12, Math.min(1.25, camPitch + (e.clientY - lastY) * 0.009));
    lastX = e.clientX; lastY = e.clientY;
    render3D();
  }});
  wrap.addEventListener("dblclick", () => {{ camYaw = -0.68; camPitch = 0.46; render3D(); }});

  function getFrame(angleDeg) {{
    const frames = DATA.combos[comboIdx].frames;
    let best = frames[0], bestDiff = 999;
    for (let i = 0; i < frames.length; i++) {{
      const d = Math.abs(((frames[i].angle - angleDeg + 540) % 360) - 180);
      if (d < bestDiff) {{ bestDiff = d; best = frames[i]; }}
    }}
    return best;
  }}

  function project3D(x, y, z, W, H, scale) {{
    // Rotate around Z (yaw) then X (pitch)
    const cy = Math.cos(camYaw), sy = Math.sin(camYaw);
    const cp = Math.cos(camPitch), sp = Math.sin(camPitch);
    const x1 = x * cy - y * sy;
    const y1 = x * sy + y * cy;
    const z1 = z;
    const y2 = y1 * cp - z1 * sp;
    const z2 = y1 * sp + z1 * cp;
    const persp = 36.0 / (36.0 + y2 * 0.85);
    return {{
      sx: W * 0.49 + x1 * scale * persp,
      sy: H * 0.54 - z2 * scale * persp,
      depth: y2
    }};
  }}

  function drawPoly(pts, fill, stroke, lw, alpha) {{
    ctx.save();
    ctx.globalAlpha = alpha === undefined ? 1.0 : alpha;
    ctx.beginPath();
    pts.forEach((p, idx) => idx === 0 ? ctx.moveTo(p.sx, p.sy) : ctx.lineTo(p.sx, p.sy));
    ctx.closePath();
    if (fill) {{ ctx.fillStyle = fill; ctx.fill(); }}
    if (stroke) {{ ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1.2; ctx.stroke(); }}
    ctx.restore();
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

  function render3D() {{
    const dpr = window.devicePixelRatio || 1;
    const rect = wrap.getBoundingClientRect();
    const W = Math.max(rect.width, 300);
    const H = Math.max(rect.height, 300);
    if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) {{
      cv.width = Math.round(W * dpr);
      cv.height = Math.round(H * dpr);
    }}
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);

    const frame = getFrame(curAngle);
    const maxDim = Math.max(DATA.bx, DATA.by, 6.0);
    // Conservative 360-deg invariant scale so jib tip (top), counter-jib, and pile tips + labels (bottom) stay 100% inside canvas at every slew angle
    const scale = Math.min(W, H) / (maxDim * 2.55);
    const bx2 = DATA.bx * 0.5, by2 = DATA.by * 0.5, hc = DATA.hcap;

    // 1. Ground reference axes at z = 0 (cap bottom)
    const axLen = maxDim * 0.72;
    const pO = project3D(0, 0, 0, W, H, scale);
    const pX = project3D(axLen, 0, 0, W, H, scale);
    const pY = project3D(0, axLen, 0, W, H, scale);
    ctx.save();
    ctx.strokeStyle = "#cbd5e1"; ctx.lineWidth = 1.1; ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(pO.sx, pO.sy); ctx.lineTo(pX.sx, pX.sy); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(pO.sx, pO.sy); ctx.lineTo(pY.sx, pY.sy); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#64748b"; ctx.font = "700 10px Pretendard, sans-serif";
    ctx.fillText("0° (+X)", pX.sx + 4, pX.sy + 3);
    ctx.fillText("90° (+Y)", pY.sx + 4, pY.sy + 3);
    ctx.restore();

    // Smooth 8-stop diverging FEM contour colormap (t in [-1.0 uplift .. 0.0 neutral .. +1.0 compression])
    const CONTOUR_STOPS = [
      {{ t: -1.00, r: 185, g:  28, b:  28 }}, // Deep crimson (100% uplift)
      {{ t: -0.60, r: 239, g:  68, b:  68 }}, // Coral red (60% uplift)
      {{ t: -0.30, r: 251, g: 146, b:  60 }}, // Warm orange (30% uplift)
      {{ t: -0.10, r: 253, g: 224, b:  71 }}, // Soft amber (10% uplift)
      {{ t:  0.00, r: 209, g: 250, b: 229 }}, // Neutral mint (0 axial)
      {{ t:  0.25, r: 103, g: 232, b: 249 }}, // Soft cyan (25% comp)
      {{ t:  0.60, r:  56, g: 189, b: 248 }}, // Sky blue (60% comp)
      {{ t:  1.00, r:  29, g:  78, b: 216 }}  // Deep cobalt (100% comp)
    ];
    function contourColor(tVal) {{
      const t = Math.max(-1.0, Math.min(1.0, tVal));
      for (let i = 0; i < CONTOUR_STOPS.length - 1; i++) {{
        const a = CONTOUR_STOPS[i], b = CONTOUR_STOPS[i + 1];
        if (t >= a.t && t <= b.t) {{
          const u = (t - a.t) / Math.max(b.t - a.t, 1e-6);
          const r = Math.round(a.r + (b.r - a.r) * u);
          const g = Math.round(a.g + (b.g - a.g) * u);
          const bl = Math.round(a.b + (b.b - a.b) * u);
          return {{ rgb: `rgb(${{r}},${{g}},${{bl}})`, dark: `rgb(${{Math.round(r*0.62)}},${{Math.round(g*0.62)}},${{Math.round(bl*0.62)}})`, lum: 0.299*r + 0.587*g + 0.114*bl }};
        }}
      }}
      const last = CONTOUR_STOPS[CONTOUR_STOPS.length - 1];
      return {{ rgb: `rgb(${{last.r}},${{last.g}},${{last.b}})`, dark: "#1e3a8a", lum: 90 }};
    }}

    // 2. Collect all 3D primitives (piles first, then translucent cap, then tower mast + rotating jib)
    const pL = Math.min(DATA.pileL, maxDim * 0.50);
    const pileDraws = DATA.piles.map((pl, idx) => {{
      const ax = frame.axials[idx] || 0;
      const isUp = ax < -0.5;
      const tNorm = ax < 0
        ? -Math.min(1.0, Math.abs(ax) / Math.max(DATA.allowUplift, 1))
        : Math.min(1.0, ax / Math.max(DATA.allowComp, 1));
      const pTop = project3D(pl.x, pl.y, 0.08, W, H, scale);
      const pBot = project3D(pl.x, pl.y, -pL, W, H, scale);
      const cInfo = contourColor(tNorm);
      return {{ pl, ax, isUp, tNorm, pTop, pBot, col: cInfo.rgb, borderCol: cInfo.dark, lum: cInfo.lum, depth: (pTop.depth + pBot.depth) * 0.5 }};
    }});
    pileDraws.sort((a, b) => b.depth - a.depth);

    // Draw piles (below cap) with smooth contour gradient along pile shaft
    const pileW = Math.max(DATA.pileD * scale * 0.96, 7.2);
    pileDraws.forEach(pd => {{
      ctx.save();
      const grad = ctx.createLinearGradient(pd.pTop.sx, pd.pTop.sy, pd.pBot.sx, pd.pBot.sy);
      grad.addColorStop(0.0, pd.col);
      grad.addColorStop(1.0, pd.borderCol);
      ctx.strokeStyle = grad;
      ctx.lineWidth = pileW;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(pd.pTop.sx, pd.pTop.sy);
      ctx.lineTo(pd.pBot.sx, pd.pBot.sy);
      ctx.stroke();
      // Crisp pile head ring
      ctx.strokeStyle = pd.borderCol;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.arc(pd.pTop.sx, pd.pTop.sy, pileW * 0.52, 0, Math.PI * 2);
      ctx.fillStyle = pd.col; ctx.fill(); ctx.stroke();
      ctx.restore();
    }});

    // 3. Semi-transparent 3D foundation cap (z = 0 to hc)
    const capFaces = buildBoxFaces(
      -bx2, bx2, -by2, by2, 0, hc,
      {{ top: "rgba(219,234,254,0.68)", bot: "rgba(191,219,254,0.45)", side1: "rgba(147,197,253,0.58)", side2: "rgba(96,165,250,0.52)", stroke: "#1e3a8a", lw: 1.4, alpha: 1.0 }},
      W, H, scale
    );
    capFaces.sort((a, b) => b.depth - a.depth);
    capFaces.forEach(f => drawPoly(f.pts, f.fill, f.stroke, f.lw, f.alpha));

    // 4. Tower crane lattice mast (z = hc to hc + mastH)
    const mw2x = DATA.wmx * 0.5, mw2y = DATA.wmy * 0.5;
    const mastH = maxDim * 0.52;
    const mastTopZ = hc + mastH;
    const mastCorners = [
      [-mw2x,-mw2y],[mw2x,-mw2y],[mw2x,mw2y],[-mw2x,mw2y]
    ];
    // Mast base plate
    const mpPts = mastCorners.map(c => project3D(c[0], c[1], hc + 0.02, W, H, scale));
    drawPoly(mpPts, "rgba(148,163,184,0.75)", "#334155", 1.5, 1.0);
    // 4 vertical chords + X bracing
    ctx.save();
    ctx.strokeStyle = "#d97706"; ctx.lineWidth = 2.0;
    const nSegs = 4;
    for (let i = 0; i < 4; i++) {{
      const a = project3D(mastCorners[i][0], mastCorners[i][1], hc, W, H, scale);
      const b = project3D(mastCorners[i][0], mastCorners[i][1], mastTopZ, W, H, scale);
      ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
    }}
    ctx.lineWidth = 1.05; ctx.strokeStyle = "#f59e0b";
    for (let s = 0; s < nSegs; s++) {{
      const za = hc + (mastH * s) / nSegs;
      const zb = hc + (mastH * (s + 1)) / nSegs;
      for (let i = 0; i < 4; i++) {{
        const c1 = mastCorners[i], c2 = mastCorners[(i + 1) % 4];
        const p1a = project3D(c1[0], c1[1], za, W, H, scale);
        const p2b = project3D(c2[0], c2[1], zb, W, H, scale);
        const p2a = project3D(c2[0], c2[1], za, W, H, scale);
        ctx.beginPath(); ctx.moveTo(p1a.sx, p1a.sy); ctx.lineTo(p2b.sx, p2b.sy); ctx.stroke();
        ctx.beginPath(); ctx.moveTo(p1a.sx, p1a.sy); ctx.lineTo(p2a.sx, p2a.sy); ctx.stroke();
      }}
    }}
    ctx.restore();

    // 5. Rotating Jib + Counter-Jib + Overturning Direction Arrow at curAngle (deg)
    const rad = curAngle * Math.PI / 180.0;
    const dx = Math.cos(rad), dy = Math.sin(rad);
    const jibLen = maxDim * 0.76;
    const cJibLen = maxDim * 0.32;
    const jibApexZ = mastTopZ + maxDim * 0.12;
    const pMastTop = project3D(0, 0, mastTopZ, W, H, scale);
    const pApex = project3D(0, 0, jibApexZ, W, H, scale);
    const pJibTip = project3D(dx * jibLen, dy * jibLen, mastTopZ + maxDim * 0.08, W, H, scale);
    const pCounterTip = project3D(-dx * cJibLen, -dy * cJibLen, mastTopZ, W, H, scale);
    const pHookBot = project3D(dx * jibLen * 0.82, dy * jibLen * 0.82, hc + mastH * 0.42, W, H, scale);
    const pHookTop = project3D(dx * jibLen * 0.82, dy * jibLen * 0.82, mastTopZ + maxDim * 0.06, W, H, scale);

    ctx.save();
    // Counter-jib & ballast
    ctx.strokeStyle = "#475569"; ctx.lineWidth = 3.2;
    ctx.beginPath(); ctx.moveTo(pMastTop.sx, pMastTop.sy); ctx.lineTo(pCounterTip.sx, pCounterTip.sy); ctx.stroke();
    ctx.fillStyle = "#334155";
    ctx.beginPath(); ctx.arc(pCounterTip.sx, pCounterTip.sy, 4.5, 0, Math.PI * 2); ctx.fill();
    // Main Jib boom (amber/orange)
    ctx.strokeStyle = "#ea580c"; ctx.lineWidth = 4.0; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(pMastTop.sx, pMastTop.sy); ctx.lineTo(pJibTip.sx, pJibTip.sy); ctx.stroke();
    // Tie rods
    ctx.strokeStyle = "#9a3412"; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.moveTo(pMastTop.sx, pMastTop.sy); ctx.lineTo(pApex.sx, pApex.sy); ctx.lineTo(pJibTip.sx, pJibTip.sy); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(pApex.sx, pApex.sy); ctx.lineTo(pCounterTip.sx, pCounterTip.sy); ctx.stroke();
    // Hoist cable & hook
    ctx.strokeStyle = "#64748b"; ctx.lineWidth = 1.1; ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.moveTo(pHookTop.sx, pHookTop.sy); ctx.lineTo(pHookBot.sx, pHookBot.sy); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = "#ea580c";
    ctx.beginPath(); ctx.arc(pHookBot.sx, pHookBot.sy, 3.2, 0, Math.PI * 2); ctx.fill();

    // Direction arrow on cap top showing θ
    const pDirA = project3D(dx * (mw2x + 0.35), dy * (mw2y + 0.35), hc + 0.05, W, H, scale);
    const pDirB = project3D(dx * (bx2 * 0.92), dy * (by2 * 0.92), hc + 0.05, W, H, scale);
    ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 2.6;
    ctx.beginPath(); ctx.moveTo(pDirA.sx, pDirA.sy); ctx.lineTo(pDirB.sx, pDirB.sy); ctx.stroke();
    ctx.fillStyle = "#f59e0b";
    ctx.beginPath(); ctx.arc(pDirB.sx, pDirB.sy, 4.2, 0, Math.PI * 2); ctx.fill();
    ctx.restore();

    // 6. Floating reaction labels on pile tips (smoothly tinted by contour color)
    pileDraws.forEach(pd => {{
      const txt = `P${{pd.pl.id}} ${{pd.ax >= 0 ? "+" : ""}}${{Math.round(pd.ax)}}`;
      ctx.save();
      ctx.font = "800 9.6px Pretendard, sans-serif";
      const tw = ctx.measureText(txt).width + 9;
      const lx = pd.pBot.sx;
      const ly = pd.pBot.sy + 14;
      ctx.fillStyle = pd.col;
      ctx.strokeStyle = pd.borderCol;
      ctx.lineWidth = 1.1;
      ctx.beginPath();
      ctx.roundRect(lx - tw * 0.5, ly - 9.5, tw, 14.5, 4);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = pd.lum > 168 ? "#0f172a" : "#ffffff";
      ctx.textAlign = "center";
      ctx.fillText(txt, lx, ly + 1);
      ctx.restore();
    }});
  }}

  function renderPolar() {{
    const cb = DATA.combos[comboIdx];
    const frames = cb.frames;
    const frame = getFrame(curAngle);
    const cx = 140, cy = 128, R = 88;
    const rMaxComp = Math.max(DATA.allowComp, ...frames.map(f => f.max_comp), 1.0) * 1.06;
    const rMaxUp = Math.max(DATA.allowUplift, ...frames.map(f => f.max_uplift), 1.0) * 1.15;
    // Draw uplift on a clear 0..0.48R normalized inner scale so 10% uplift is vividly visible!
    const upScaleR = R * 0.46;

    const pt = (angDeg, radius) => {{
      const a = angDeg * Math.PI / 180.0;
      return [cx + radius * Math.cos(a), cy - radius * Math.sin(a)];
    }};

    let s = [];
    // Rings
    [0.25, 0.5, 0.75, 1.0].forEach(f => {{
      s.push(`<circle cx="${{cx}}" cy="${{cy}}" r="${{(R*f).toFixed(1)}}" fill="none" stroke="#e2e8f0" stroke-width="0.9"/>`);
    }});
    // Spokes & degree labels
    [0, 45, 90, 135, 180, 225, 270, 315].forEach(deg => {{
      const [x2, y2] = pt(deg, R);
      const [xl, yl] = pt(deg, R + 15);
      s.push(`<line x1="${{cx}}" y1="${{cy}}" x2="${{x2.toFixed(1)}}" y2="${{y2.toFixed(1)}}" stroke="#e2e8f0" stroke-width="0.8"/>`);
      s.push(`<text x="${{xl.toFixed(1)}}" y="${{(yl + 3.5).toFixed(1)}}" text-anchor="middle" font-size="9.2" font-weight="700" fill="#64748b">${{deg}}°</text>`);
    }});

    // Allowable compression dashed circle
    const rAllowC = (DATA.allowComp / rMaxComp) * R;
    s.push(`<circle cx="${{cx}}" cy="${{cy}}" r="${{rAllowC.toFixed(1)}}" fill="none" stroke="#2563eb" stroke-width="1.2" stroke-dasharray="4,3" stroke-opacity="0.7"/>`);
    // Allowable uplift dashed circle (normalized inner ring)
    const rAllowU = (DATA.allowUplift / rMaxUp) * upScaleR;
    s.push(`<circle cx="${{cx}}" cy="${{cy}}" r="${{rAllowU.toFixed(1)}}" fill="none" stroke="#dc2626" stroke-width="1.1" stroke-dasharray="3,2.5" stroke-opacity="0.75"/>`);

    // Compression envelope polygon
    const compPts = frames.map(f => {{
      const [x, y] = pt(f.angle, (f.max_comp / rMaxComp) * R);
      return `${{x.toFixed(1)}},${{y.toFixed(1)}}`;
    }}).join(" ");
    s.push(`<polygon points="${{compPts}}" fill="rgba(37,99,235,0.16)" stroke="#2563eb" stroke-width="2.0"/>`);

    // Uplift envelope polygon (scaled cleanly on inner ring)
    const upPts = frames.map(f => {{
      const [x, y] = pt(f.angle, (f.max_uplift / rMaxUp) * upScaleR);
      return `${{x.toFixed(1)}},${{y.toFixed(1)}}`;
    }}).join(" ");
    s.push(`<polygon points="${{upPts}}" fill="rgba(220,38,38,0.22)" stroke="#dc2626" stroke-width="1.8"/>`);

    // Live rotating needle synced to 3D crane jib angle!
    const [nx, ny] = pt(curAngle, R + 4);
    const [cxDot, cyDot] = pt(curAngle, (frame.max_comp / rMaxComp) * R);
    const [uxDot, uyDot] = pt(curAngle, (frame.max_uplift / rMaxUp) * upScaleR);
    s.push(`<line x1="${{cx}}" y1="${{cy}}" x2="${{nx.toFixed(1)}}" y2="${{ny.toFixed(1)}}" stroke="#f59e0b" stroke-width="2.3"/>`);
    s.push(`<circle cx="${{cxDot.toFixed(1)}}" cy="${{cyDot.toFixed(1)}}" r="4.5" fill="#2563eb" stroke="#ffffff" stroke-width="1.5"/>`);
    s.push(`<circle cx="${{uxDot.toFixed(1)}}" cy="${{uyDot.toFixed(1)}}" r="4.2" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>`);
    s.push(`<circle cx="${{cx}}" cy="${{cy}}" r="3.2" fill="#0f172a"/>`);

    // Top compact legend inside SVG
    s.push(`<text x="8" y="13" font-size="9.5" font-weight="800" fill="#1d4ed8">■ 압축 포락 (허용 ${{DATA.allowComp.toLocaleString()}})</text>`);
    s.push(`<text x="272" y="13" text-anchor="end" font-size="9.5" font-weight="800" fill="#dc2626">■ 인발 확대표시 (허용 ${{DATA.allowUplift.toLocaleString()}})</text>`);
    s.push(`<text x="140" y="246" text-anchor="middle" font-size="8.8" font-weight="700" fill="#64748b">단위: ${{DATA.forceLabel}} · 점선=허용지지력 · 주황선=현재 지브각(${{curAngle}}°)</text>`);

    polarSvg.innerHTML = s.join("");
  }}

  function renderKPIs() {{
    const cb = DATA.combos[comboIdx];
    const frame = getFrame(curAngle);
    comboBadge.textContent = `${{cb.label}} · θ=${{curAngle}}°`;
    angPill.textContent = `${{curAngle}}°`;

    const cRatio = frame.max_comp / Math.max(DATA.allowComp, 1);
    const uRatio = frame.max_uplift / Math.max(DATA.allowUplift, 1);

    document.getElementById("kv_comp_" + sid).textContent = `${{frame.max_comp.toLocaleString()}} ${{DATA.forceLabel}}`;
    document.getElementById("ks_comp_" + sid).textContent = `지배 말뚝 P${{frame.comp_pid}} · D/C ${{(cRatio*100).toFixed(1)}}%`;
    const kbC = document.getElementById("kb_comp_" + sid);
    kbC.style.width = `${{Math.min(100, cRatio * 100).toFixed(1)}}%`;
    kbC.style.background = cRatio > 0.95 ? "#dc2626" : "#2563eb";

    document.getElementById("kv_up_" + sid).textContent = `${{frame.max_uplift.toLocaleString()}} ${{DATA.forceLabel}}`;
    document.getElementById("ks_up_" + sid).textContent =
      frame.max_uplift > 0.1
        ? `지배 말뚝 P${{frame.uplift_pid}} · D/C ${{(uRatio*100).toFixed(1)}}%`
        : "인발 미발생 (전 말뚝 압축)";
    const kbU = document.getElementById("kb_up_" + sid);
    kbU.style.width = `${{Math.min(100, uRatio * 100).toFixed(1)}}%`;
    kbU.style.background = uRatio > 0.95 ? "#dc2626" : (uRatio > 0.75 ? "#d97706" : "#16a34a");
  }}

  function renderAll() {{
    render3D();
    renderPolar();
    renderKPIs();
  }}

  window.addEventListener("resize", render3D);
  renderAll();
}})();
</script>
</body>
</html>"""


def build_combined_plan_and_3d_html(
    evaluation: SingleDesignEvaluation,
    design_input: AutoDesignInput,
    constants: Optional[DesignConstants] = None,
    unit_sys: Optional[UnitSystem] = None,
    widget_id: str = "tc_pair",
    panel_height_px: int = 580,
) -> str:
    """좌측 CAD 평면도(mm 치수 SVG)와 우측 3D 선회·포락도 뷰어를 동일 높이(상·하단선 100% 일치)로 통합 렌더링."""
    cad_svg = build_cad_plan_svg(
        evaluation=evaluation,
        design_input=design_input,
        constants=constants,
        unit_sys=unit_sys,
        uid=f"{widget_id}_plan",
    )
    right_full = build_interactive_3d_slew_html(
        evaluation=evaluation,
        design_input=design_input,
        constants=constants,
        unit_sys=unit_sys,
        widget_id=f"{widget_id}_3d",
    )
    # Extract <style>...</style> and <body>...</body> from right_full so both live in one unified flex/grid frame
    s_start = right_full.index("<style>") + len("<style>")
    s_end = right_full.index("</style>")
    right_css = right_full[s_start:s_end]

    b_start = right_full.index("<body>") + len("<body>")
    b_end = right_full.index("</body>")
    right_body = right_full[b_start:b_end]

    h_px = max(int(panel_height_px), 480)
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<style>
{right_css}
  html, body {{
    height: {h_px}px;
    margin: 0;
    padding: 0;
    overflow: hidden;
    background: transparent;
  }}
  .tc-unified-grid {{
    display: grid;
    grid-template-columns: 1.0fr 1.56fr;
    gap: 14px;
    align-items: stretch;
    height: {h_px}px;
    width: 100%;
  }}
  .tc-plan-card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 6px;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
  }}
  .tc-plan-card svg {{
    width: 100% !important;
    height: 100% !important;
    max-height: 100% !important;
    border: none !important;
    border-radius: 0 !important;
  }}
  .tc-right-slot {{
    height: 100%;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }}
  .tc-right-slot > .tc3d-card {{
    flex: 1;
    height: 100%;
  }}
  @media (max-width: 960px) {{
    html, body {{ height: auto; overflow: visible; }}
    .tc-unified-grid {{ grid-template-columns: 1fr; height: auto; }}
    .tc-plan-card {{ height: 480px; }}
    .tc-right-slot {{ height: 540px; }}
  }}
</style>
</head>
<body>
<div class="tc-unified-grid">
  <div class="tc-plan-card">{cad_svg}</div>
  <div class="tc-right-slot">{right_body}</div>
</div>
</body>
</html>"""

