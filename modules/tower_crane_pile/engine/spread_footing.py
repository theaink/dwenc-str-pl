"""지내력기초(직접기초 / Spread Footing) 360° 무인장 접지압 해석 · 안정성(전도/활동) · KDS 14 20 단면설계 · 자동 최적화 엔진.

적용 기준:
- KDS 11 50 05 (얕은기초 설계기준): 허용지내력(할증 없음 1.0×qa), 전도 안정성(가동 FS≥2.0·e≤B/4, 비가동 FS≥1.5·e≤B/3),
  유효접지율(가동≥75%, 비가동≥50%), 활동 안정성(FS≥1.5, 전면 수동토압 미고려 보수).
- KDS 14 20 20 / 22 / 50 / 70: 2방향 뚫림전단(4.11.2), 1방향 전단(4.2-1), 휨설계(표 4.1-2),
  불균형모멘트 휨전달(4.11.7), 중앙 주열대 75% 휨집중(4.1.3.4), 흙 접합 피복두께 80mm(d = H - 0.10m).
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field

from modules.tower_crane_pile.engine.analyzer import (
    _extract_provided_as_per_m,
    _kds_flexural_capacity_per_m_kNm,
    _kds_two_way_vc_MPa,
    _resolve_fy_for_spec,
    _resolve_fy_small_MPa,
    _resolved_ultimate_load_factors,
    _solve_flexural_reinforcement,
    generate_slewing_angles_deg,
)
from modules.tower_crane_pile.engine.constants import DesignConstants, LoadFactorSet, load_design_constants
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    CheckItemResult,
    CraneLoadCase,
    ExtraColumnLoad,
    PileCapDesignResult,
    point_in_polygon,
    polygon_area_and_centroid,
    polygon_slice_width_at_x,
    polygon_slice_width_at_y,
)


class SpreadSoilConfig(BaseModel):
    """지내력기초 지반 허용지지력 및 저면 마찰계수 설정 (SI: kN/m²)."""

    soil_label: str = "풍화토 (300 kN/m²)"
    allowable_bearing_kPa: float = Field(default=300.0, gt=0.0)
    friction_coeff_mu: float = Field(default=0.50, gt=0.0, le=1.5)
    apply_buoyancy: bool = False
    groundwater_depth_from_cap_top_m: float = Field(default=999.0, ge=0.0)


class SpreadFootingGeometry(BaseModel):
    """지내력기초(직접기초) 기초판 기하 제원 (직사각형·비정형 다각형 및 마스트 편심·회전 지원)."""

    cap_width_x_m: float = Field(..., gt=0.5)
    cap_width_y_m: float = Field(..., gt=0.5)
    cap_thickness_m: float = Field(..., gt=0.3)
    cap_polygon_xy_m: list[tuple[float, float]] | None = None
    extra_column_loads: list[ExtraColumnLoad] = Field(default_factory=list)
    mast_offset_x_m: float = Field(default=0.0, description="마스트 중심 X 편심 좌표 (m, 기초판 기준)")
    mast_offset_y_m: float = Field(default=0.0, description="마스트 중심 Y 편심 좌표 (m, 기초판 기준)")
    mast_angle_deg: float = Field(default=0.0, description="마스트 반시계 회전각 (deg, 기초판 X축 대비)")

    @property
    def is_irregular_cap(self) -> bool:
        return self.cap_polygon_xy_m is not None and len(self.cap_polygon_xy_m) >= 3

    @property
    def has_mast_ecc_or_rotation(self) -> bool:
        return (
            abs(float(self.mast_offset_x_m)) > 1e-6
            or abs(float(self.mast_offset_y_m)) > 1e-6
            or abs(float(self.mast_angle_deg) % 360.0) > 1e-6
        )

    def mast_corner_coords_xy_m(self, mast_wx_m: float, mast_wy_m: float) -> list[tuple[float, float]]:
        """편심(mast_offset_x/y) 및 회전각(mast_angle_deg)이 반영된 마스트 4개 모서리(픽싱앵글) 좌표 반환."""
        hx = 0.5 * max(float(mast_wx_m), 0.0)
        hy = 0.5 * max(float(mast_wy_m), 0.0)
        rad = math.radians(float(self.mast_angle_deg))
        c_a = math.cos(rad)
        s_a = math.sin(rad)
        ox = float(self.mast_offset_x_m)
        oy = float(self.mast_offset_y_m)
        return [
            (round(ox + lx * c_a - ly * s_a, 6), round(oy + lx * s_a + ly * c_a, 6))
            for lx, ly in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))
        ]

    def mast_bbox_xy_m(self, mast_wx_m: float, mast_wy_m: float) -> tuple[float, float, float, float]:
        """회전·편심된 마스트 외접 경계 (min_x, max_x, min_y, max_y) 반환."""
        corners = self.mast_corner_coords_xy_m(mast_wx_m, mast_wy_m)
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        return min(xs), max(xs), min(ys), max(ys)

    @property
    def resolved_cap_polygon_xy_m(self) -> list[tuple[float, float]]:
        if self.is_irregular_cap and self.cap_polygon_xy_m is not None:
            return [(float(p[0]), float(p[1])) for p in self.cap_polygon_xy_m]
        hx = 0.5 * self.cap_width_x_m
        hy = 0.5 * self.cap_width_y_m
        return [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]

    @property
    def cap_bbox_xy_m(self) -> tuple[float, float, float, float]:
        poly = self.resolved_cap_polygon_xy_m
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        return min(xs), max(xs), min(ys), max(ys)

    @property
    def cap_area_m2(self) -> float:
        if self.is_irregular_cap and self.cap_polygon_xy_m is not None:
            area, _, _ = polygon_area_and_centroid(self.cap_polygon_xy_m)
            if area > 1e-6:
                return area
        return self.cap_width_x_m * self.cap_width_y_m

    @property
    def cap_centroid_xy_m(self) -> tuple[float, float]:
        if self.is_irregular_cap and self.cap_polygon_xy_m is not None:
            area, cx, cy = polygon_area_and_centroid(self.cap_polygon_xy_m)
            if area > 1e-6:
                return cx, cy
        return 0.0, 0.0

    @property
    def concrete_volume_m3(self) -> float:
        return self.cap_area_m2 * self.cap_thickness_m


class NoTensionGridResult(BaseModel):
    """단일 하중 상태의 2D 무인장 접지압 평형 해."""

    q_max_kPa: float
    q_min_kPa: float
    contact_ratio: float
    plane_a: float
    plane_bx: float
    plane_by: float
    is_full_contact: bool
    is_unstable: bool = False
    residual_rel: float = 0.0
    q_grid_kPa: list[list[float]] = Field(default_factory=list)


class SpreadAngleState(BaseModel):
    """단일 선회각(θ)에서의 접지압 · 편심 · 전도/활동 안전율 상태."""

    angle_deg: float
    q_max_kPa: float
    q_min_kPa: float
    contact_ratio: float
    ecc_x_m: float
    ecc_y_m: float
    ecc_mag_m: float
    ecc_ratio: float
    fs_overturning: float
    fs_sliding: float
    is_full_contact: bool
    is_unstable: bool = False
    plane_a: float = 0.0
    plane_bx: float = 0.0
    plane_by: float = 0.0


class SpreadComboSummary(BaseModel):
    """하중조합별 360° 지내력기초 포락 요약."""

    combo_name: str
    load_state: Literal["in_service", "out_of_service"]
    is_ultimate: bool
    P_crane_factored_kN: float
    W_cap_factored_kN: float
    U_buoy_factored_kN: float
    P_total_kN: float
    H_factored_kN: float
    M_crane_factored_kNm: float
    M_total_kNm: float
    max_q_kPa: float
    max_q_angle_deg: float
    min_contact_ratio: float
    min_contact_angle_deg: float
    max_ecc_m: float
    max_ecc_ratio: float
    max_ecc_angle_deg: float
    min_fs_overturning: float
    min_fs_sliding: float
    all_angles_full_contact: bool
    has_unstable_angle: bool = False
    angle_states: list[SpreadAngleState] = Field(default_factory=list)


class SpreadFootingEvaluation(BaseModel):
    """단일 지내력기초 설계안의 전체 360° 지반안정성 + KDS 14 20 RC 단면검토 결과."""

    rank: int | None = None
    soil: SpreadSoilConfig
    geometry: SpreadFootingGeometry
    concrete_volume_m3: float
    governing_q_max_kPa: float
    governing_q_angle_deg: float
    governing_q_combo: str
    governing_in_service_ecc_m: float
    governing_in_service_ecc_ratio: float
    governing_in_service_fs_ot: float
    governing_in_service_contact_ratio: float
    governing_in_service_full_compression: bool
    governing_out_service_ecc_m: float
    governing_out_service_ecc_ratio: float
    governing_out_service_fs_ot: float
    governing_out_service_contact_ratio: float
    governing_fs_sliding: float
    governing_q_grid_kPa: list[list[float]] = Field(default_factory=list)
    grid_divisions: int = 24
    service_combos: dict[str, SpreadComboSummary]
    ultimate_combos: dict[str, SpreadComboSummary]
    cap_result: PileCapDesignResult
    checks: list[CheckItemResult]
    is_all_ok: bool
    max_dc_ratio: float
    failed_reasons: list[str]
    summary_text: str


class SpreadOptimizationResult(BaseModel):
    """지내력기초 자동 최적화 결과 (표준규격 우선 + 최소 체적 Top 3)."""

    total_candidates_explored: int
    geometry_filtered_count: int
    structural_evaluated_count: int
    passed_count: int
    top_designs: list[SpreadFootingEvaluation]
    bottleneck_summary: str
    relaxation_recommendations: list[str]


def _build_rect_grid(Bx: float, By: float, n_div: int) -> tuple[np.ndarray, np.ndarray, float, np.ndarray, np.ndarray]:
    """직사각형 기초판 [-Bx/2, Bx/2] x [-By/2, By/2]의 균일 격자 좌표 (1D 평탄화) 반환."""
    dx = Bx / n_div
    dy = By / n_div
    xs_1d = -0.5 * Bx + (np.arange(n_div, dtype=float) + 0.5) * dx
    ys_1d = -0.5 * By + (np.arange(n_div, dtype=float) + 0.5) * dy
    XX, YY = np.meshgrid(xs_1d, ys_1d, indexing="xy")  # shape (n_div, n_div): row=y, col=x
    return XX.ravel(), YY.ravel(), dx * dy, xs_1d, ys_1d


def _build_footing_grid(
    geometry: SpreadFootingGeometry,
    n_div: int,
) -> tuple[np.ndarray, np.ndarray, float, np.ndarray, list[tuple[float, float]]]:
    """직사각형 또는 비정형 다각형 기초판의 내부 활성 셀 격자 (X_in, Y_in, dA, in_mask_2d, poly_verts) 반환."""
    poly = geometry.resolved_cap_polygon_xy_m
    xmin, xmax, ymin, ymax = geometry.cap_bbox_xy_m
    span_x = max(xmax - xmin, 0.5)
    span_y = max(ymax - ymin, 0.5)
    dx = span_x / n_div
    dy = span_y / n_div
    xs_1d = xmin + (np.arange(n_div, dtype=float) + 0.5) * dx
    ys_1d = ymin + (np.arange(n_div, dtype=float) + 0.5) * dy
    XX, YY = np.meshgrid(xs_1d, ys_1d, indexing="xy")

    if not geometry.is_irregular_cap:
        in_mask = np.ones((n_div, n_div), dtype=bool)
        return XX.ravel(), YY.ravel(), dx * dy, in_mask, poly

    in_mask = np.zeros((n_div, n_div), dtype=bool)
    for r in range(n_div):
        yv = float(ys_1d[r])
        for c in range(n_div):
            if point_in_polygon(float(xs_1d[c]), yv, poly):
                in_mask[r, c] = True
    n_in = int(np.count_nonzero(in_mask))
    if n_in < 3:
        in_mask[:, :] = True
        n_in = in_mask.size
    # 내부 활성 셀 총면적이 정확한 다각형 면적과 일치하도록 셀 면적 보정
    dA_eff = geometry.cap_area_m2 / float(n_in)
    return XX[in_mask].ravel(), YY[in_mask].ravel(), dA_eff, in_mask, poly


def solve_polygon_no_tension_bearing(
    X_in: np.ndarray,
    Y_in: np.ndarray,
    dA: float,
    poly_verts: list[tuple[float, float]],
    P_kN: float,
    Mx_kNm: float,
    My_kNm: float,
    n_div: int = 24,
    in_mask: np.ndarray | None = None,
    return_2d_grid: bool = False,
) -> NoTensionGridResult:
    """임의 다각형(비정형/직사각형 공용) 강체 기초판의 2D 무인장 접지압 평형 해 산정.

    평형 방정식 (원점 = 마스트 중심 기준):
        Σ q_k · dA = P_kN
        Σ q_k · x_k · dA = Mx_kNm
        Σ q_k · y_k · dA = My_kNm
    """
    A_tot = float(X_in.size) * dA
    if P_kN <= 1e-6 or A_tot <= 1e-6 or X_in.size < 3:
        empty_grid = [[-1.0] * n_div for _ in range(n_div)] if return_2d_grid else []
        return NoTensionGridResult(
            q_max_kPa=float("inf"),
            q_min_kPa=0.0,
            contact_ratio=0.0,
            plane_a=0.0,
            plane_bx=0.0,
            plane_by=0.0,
            is_full_contact=False,
            is_unstable=True,
            residual_rel=1.0,
            q_grid_kPa=empty_grid,
        )

    xc = float(np.mean(X_in))
    yc = float(np.mean(Y_in))
    dx_c = X_in - xc
    dy_c = Y_in - yc

    # 도심 기준 모멘트 환산
    Mx_c = Mx_kNm - P_kN * xc
    My_c = My_kNm - P_kN * yc

    # 1) 선형 탄성 전면접촉 해 (일반 비대칭 단면 2×2 관성모멘트 행렬 Ixx, Ixy, Iyy)
    I_xx = float(np.sum(dx_c * dx_c)) * dA
    I_xy = float(np.sum(dx_c * dy_c)) * dA
    I_yy = float(np.sum(dy_c * dy_c)) * dA
    det_I = I_xx * I_yy - I_xy * I_xy
    if det_I <= 1e-12:
        bx_lin = 0.0
        by_lin = 0.0
    else:
        bx_lin = (I_yy * Mx_c - I_xy * My_c) / det_I
        by_lin = (-I_xy * Mx_c + I_xx * My_c) / det_I
    a_c_lin = P_kN / A_tot
    a_orig_lin = a_c_lin - bx_lin * xc - by_lin * yc

    q_verts_lin = [a_orig_lin + bx_lin * vx + by_lin * vy for vx, vy in poly_verts]
    q_min_lin = min(q_verts_lin)
    q_max_lin = max(q_verts_lin)

    def _pack_grid(q_flat: np.ndarray) -> list[list[float]]:
        if not return_2d_grid:
            return []
        if in_mask is not None and in_mask.shape == (n_div, n_div):
            grid_2d = np.full((n_div, n_div), -1.0, dtype=float)
            grid_2d[in_mask] = np.round(q_flat, 3)
            return grid_2d.tolist()
        if q_flat.size == n_div * n_div:
            return np.round(q_flat.reshape((n_div, n_div)), 3).tolist()
        return []

    if q_min_lin >= -1e-9:
        q_flat = np.maximum(0.0, a_orig_lin + bx_lin * X_in + by_lin * Y_in)
        return NoTensionGridResult(
            q_max_kPa=max(0.0, float(q_max_lin)),
            q_min_kPa=max(0.0, float(q_min_lin)),
            contact_ratio=1.0,
            plane_a=float(a_orig_lin),
            plane_bx=float(bx_lin),
            plane_by=float(by_lin),
            is_full_contact=True,
            is_unstable=False,
            residual_rel=0.0,
            q_grid_kPa=_pack_grid(q_flat),
        )

    # 2) 무인장 쌍대 볼록 최적화 (정규화 도심좌표 U, V)
    rx = max(float(np.max(np.abs(dx_c))), 0.25)
    ry = max(float(np.max(np.abs(dy_c))), 0.25)
    U = dx_c / rx
    V = dy_c / ry
    target = np.array([P_kN, Mx_c / rx, My_c / ry], dtype=float)
    scale_ref = max(P_kN, abs(target[1]), abs(target[2]), 1.0)

    # 합력 작용점이 내부 셀 외접 경계 밖이면 즉시 전도 불안정
    u_r = (Mx_c / P_kN) / rx
    v_r = (My_c / P_kN) / ry
    if u_r > float(np.max(U)) * 0.998 or u_r < float(np.min(U)) * 0.998 or v_r > float(np.max(V)) * 0.998 or v_r < float(np.min(V)) * 0.998:
        return NoTensionGridResult(
            q_max_kPa=float("inf"),
            q_min_kPa=0.0,
            contact_ratio=0.0,
            plane_a=0.0,
            plane_bx=0.0,
            plane_by=0.0,
            is_full_contact=False,
            is_unstable=True,
            residual_rel=1.0,
            q_grid_kPa=[[-1.0] * n_div for _ in range(n_div)] if return_2d_grid else [],
        )

    theta = np.array([a_c_lin, bx_lin * rx, by_lin * ry], dtype=float)
    q_cur = np.maximum(0.0, theta[0] + theta[1] * U + theta[2] * V)
    if int(np.count_nonzero(q_cur > 0.0)) < 6:
        theta = np.array([2.0 * a_c_lin, 2.0 * a_c_lin * u_r, 2.0 * a_c_lin * v_r], dtype=float)

    def _eval_obj_grad(th: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
        q_raw = th[0] + th[1] * U + th[2] * V
        act = q_raw > 0.0
        q_pos = np.where(act, q_raw, 0.0)
        phi_val = 0.5 * float(np.sum(q_pos * q_pos)) * dA - float(np.dot(th, target))
        g0 = float(np.sum(q_pos)) * dA - target[0]
        g1 = float(np.sum(q_pos * U)) * dA - target[1]
        g2 = float(np.sum(q_pos * V)) * dA - target[2]
        return phi_val, np.array([g0, g1, g2], dtype=float), act, q_pos

    phi_val, grad, act, q_pos = _eval_obj_grad(theta)
    rel_err = float(np.linalg.norm(grad)) / scale_ref

    for _ in range(45):
        if rel_err < 1e-7:
            break
        n_act = int(np.count_nonzero(act))
        if n_act < 3:
            theta[0] += max(abs(a_c_lin), 1.0)
            phi_val, grad, act, q_pos = _eval_obj_grad(theta)
            rel_err = float(np.linalg.norm(grad)) / scale_ref
            continue

        ua = U[act]
        va = V[act]
        s0 = float(n_act) * dA
        su = float(np.sum(ua)) * dA
        sv = float(np.sum(va)) * dA
        suu = float(np.sum(ua * ua)) * dA
        suv = float(np.sum(ua * va)) * dA
        svv = float(np.sum(va * va)) * dA
        H = np.array([[s0, su, sv], [su, suu, suv], [sv, suv, svv]], dtype=float)
        reg = 1e-10 * max(s0, 1.0)
        H[0, 0] += reg
        H[1, 1] += reg
        H[2, 2] += reg

        try:
            step = -np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            step = -grad / max(s0, 1.0)

        dir_deriv = float(np.dot(grad, step))
        if dir_deriv >= 0.0:
            step = -grad / max(s0, 1.0)
            dir_deriv = float(np.dot(grad, step))

        alpha = 1.0
        accepted = False
        for _ls in range(18):
            th_try = theta + alpha * step
            phi_try, grad_try, act_try, q_try = _eval_obj_grad(th_try)
            if phi_try <= phi_val + 1e-4 * alpha * dir_deriv:
                theta, phi_val, grad, act, q_pos = th_try, phi_try, grad_try, act_try, q_try
                rel_err = float(np.linalg.norm(grad)) / scale_ref
                accepted = True
                break
            alpha *= 0.5
        if not accepted:
            break

    bx_sol = float(theta[1] / rx)
    by_sol = float(theta[2] / ry)
    a_orig = float(theta[0] - bx_sol * xc - by_sol * yc)

    q_verts = [a_orig + bx_sol * vx + by_sol * vy for vx, vy in poly_verts]
    q_max_val = max(0.0, max(q_verts))
    q_min_val = max(0.0, min(q_verts))
    contact_ratio = float(np.count_nonzero(q_pos > 1e-6)) / float(q_pos.size)
    unstable = (rel_err > 2e-2) or (contact_ratio <= 1e-4) or (not math.isfinite(q_max_val))

    return NoTensionGridResult(
        q_max_kPa=float("inf") if unstable else float(q_max_val),
        q_min_kPa=float(q_min_val),
        contact_ratio=0.0 if unstable else float(contact_ratio),
        plane_a=a_orig,
        plane_bx=bx_sol,
        plane_by=by_sol,
        is_full_contact=bool(contact_ratio >= 1.0 - 1e-6),
        is_unstable=unstable,
        residual_rel=float(rel_err),
        q_grid_kPa=_pack_grid(q_pos),
    )


def solve_no_tension_bearing_grid(
    Bx: float,
    By: float,
    P_kN: float,
    Mx_kNm: float,
    My_kNm: float,
    n_div: int = 24,
    precomputed_grid: tuple[np.ndarray, np.ndarray, float] | None = None,
    return_2d_grid: bool = False,
) -> NoTensionGridResult:
    """강체 직사각형 기초판의 2D 무인장 접지압 평형 해(q(x,y) = max(0, a + bx*x + by*y)) 산정.

    평형 방정식:
        Σ q_k · dA = P_kN
        Σ q_k · x_k · dA = Mx_kNm  (X축 편심 모멘트: +x 측 압축 증가)
        Σ q_k · y_k · dA = My_kNm  (Y축 편심 모멘트: +y 측 압축 증가)

    - 전 단면 압축(최소 모서리 응력 ≥ 0) 시 해석적 선형 폐형식 즉시 반환 (오차 0).
    - 부분 들뜸(무인장) 시 볼록 쌍대포텐셜 Φ(a, bx, by)에 대한 감쇠 Newton-Raphson 적용.
    """
    A = Bx * By
    if P_kN <= 1e-6 or A <= 1e-6:
        empty_grid = [[0.0] * n_div for _ in range(n_div)] if return_2d_grid else []
        return NoTensionGridResult(
            q_max_kPa=float("inf"),
            q_min_kPa=0.0,
            contact_ratio=0.0,
            plane_a=0.0,
            plane_bx=0.0,
            plane_by=0.0,
            is_full_contact=False,
            is_unstable=True,
            residual_rel=1.0,
            q_grid_kPa=empty_grid,
        )

    ex = abs(Mx_kNm) / P_kN
    ey = abs(My_kNm) / P_kN
    hx = 0.5 * Bx
    hy = 0.5 * By

    # 1) 선형 탄성 전면접촉 해 검사 (exact closed-form)
    Iy = (By * (Bx**3)) / 12.0  # X 편심 저항 단면2차모멘트 ∫ x² dA
    Ix = (Bx * (By**3)) / 12.0  # Y 편심 저항 단면2차모멘트 ∫ y² dA
    a_lin = P_kN / A
    bx_lin = Mx_kNm / Iy
    by_lin = My_kNm / Ix
    q_min_corner = a_lin - abs(bx_lin) * hx - abs(by_lin) * hy
    q_max_corner = a_lin + abs(bx_lin) * hx + abs(by_lin) * hy

    if precomputed_grid is not None:
        X, Y, dA = precomputed_grid
    else:
        X, Y, dA, _, _ = _build_rect_grid(Bx, By, n_div)

    if q_min_corner >= -1e-9:
        q_2d: list[list[float]] = []
        if return_2d_grid:
            q_flat = np.maximum(0.0, a_lin + bx_lin * X + by_lin * Y)
            q_2d = np.round(q_flat.reshape((n_div, n_div)), 3).tolist()
        return NoTensionGridResult(
            q_max_kPa=max(0.0, float(q_max_corner)),
            q_min_kPa=max(0.0, float(q_min_corner)),
            contact_ratio=1.0,
            plane_a=float(a_lin),
            plane_bx=float(bx_lin),
            plane_by=float(by_lin),
            is_full_contact=True,
            is_unstable=False,
            residual_rel=0.0,
            q_grid_kPa=q_2d,
        )

    # 전도 한계(합력 작용점이 격자 최외곽 셀 바깥) 즉시 판정
    x_max_cell = hx * (1.0 - 1.0 / n_div)
    y_max_cell = hy * (1.0 - 1.0 / n_div)
    if ex >= x_max_cell * 0.995 or ey >= y_max_cell * 0.995:
        empty_grid = [[0.0] * n_div for _ in range(n_div)] if return_2d_grid else []
        return NoTensionGridResult(
            q_max_kPa=float("inf"),
            q_min_kPa=0.0,
            contact_ratio=0.0,
            plane_a=0.0,
            plane_bx=0.0,
            plane_by=0.0,
            is_full_contact=False,
            is_unstable=True,
            residual_rel=1.0,
            q_grid_kPa=empty_grid,
        )

    # 2) 무인장 쌍대 볼록 최적화: min Φ(a, bx, by) = 0.5*Σ max(0, a+bx*x+by*y)² dA - (a*P + bx*Mx + by*My)
    # 정규화 좌표 (u = x/hx ∈ [-1,1], v = y/hy ∈ [-1,1])로 조건수 개선
    U = X / hx
    V = Y / hy
    target = np.array([P_kN, Mx_kNm / hx, My_kNm / hy], dtype=float)
    scale_ref = max(P_kN, abs(target[1]), abs(target[2]), 1.0)

    # 초기값: 선형 해에서 합력 작용점 (u0, v0)이 양(+)의 접지압 영역에 확실히 포함되도록 설정
    theta = np.array([a_lin, bx_lin * hx, by_lin * hy], dtype=float)
    q_cur = np.maximum(0.0, theta[0] + theta[1] * U + theta[2] * V)
    if int(np.count_nonzero(q_cur > 0.0)) < 6:
        u0 = (Mx_kNm / P_kN) / hx
        v0 = (My_kNm / P_kN) / hy
        theta = np.array([2.0 * a_lin, 2.0 * a_lin * u0, 2.0 * a_lin * v0], dtype=float)

    def _eval_obj_grad(th: np.ndarray) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
        q_raw = th[0] + th[1] * U + th[2] * V
        act = q_raw > 0.0
        q_pos = np.where(act, q_raw, 0.0)
        phi_val = 0.5 * float(np.sum(q_pos * q_pos)) * dA - float(np.dot(th, target))
        g0 = float(np.sum(q_pos)) * dA - target[0]
        g1 = float(np.sum(q_pos * U)) * dA - target[1]
        g2 = float(np.sum(q_pos * V)) * dA - target[2]
        return phi_val, np.array([g0, g1, g2], dtype=float), act, q_pos

    phi_val, grad, act, q_pos = _eval_obj_grad(theta)
    rel_err = float(np.linalg.norm(grad)) / scale_ref

    for _ in range(45):
        if rel_err < 1e-7:
            break
        n_act = int(np.count_nonzero(act))
        if n_act < 3:
            # 활성 셀이 부족하면 상수항을 살짝 올려 전체 압축 방향으로 복귀
            theta[0] += max(abs(a_lin), 1.0)
            phi_val, grad, act, q_pos = _eval_obj_grad(theta)
            rel_err = float(np.linalg.norm(grad)) / scale_ref
            continue

        ua = U[act]
        va = V[act]
        s0 = float(n_act) * dA
        su = float(np.sum(ua)) * dA
        sv = float(np.sum(va)) * dA
        suu = float(np.sum(ua * ua)) * dA
        suv = float(np.sum(ua * va)) * dA
        svv = float(np.sum(va * va)) * dA
        H = np.array(
            [
                [s0, su, sv],
                [su, suu, suv],
                [sv, suv, svv],
            ],
            dtype=float,
        )
        reg = 1e-10 * max(s0, 1.0)
        H[0, 0] += reg
        H[1, 1] += reg
        H[2, 2] += reg

        try:
            step = -np.linalg.solve(H, grad)
        except np.linalg.LinAlgError:
            step = -grad / max(s0, 1.0)

        # Armijo 백트래킹 선탐색
        dir_deriv = float(np.dot(grad, step))
        if dir_deriv >= 0.0:
            step = -grad / max(s0, 1.0)
            dir_deriv = float(np.dot(grad, step))

        alpha = 1.0
        accepted = False
        for _ls in range(18):
            th_try = theta + alpha * step
            phi_try, grad_try, act_try, q_try = _eval_obj_grad(th_try)
            if phi_try <= phi_val + 1e-4 * alpha * dir_deriv:
                theta, phi_val, grad, act, q_pos = th_try, phi_try, grad_try, act_try, q_try
                rel_err = float(np.linalg.norm(grad)) / scale_ref
                accepted = True
                break
            alpha *= 0.5
        if not accepted:
            break

    a_sol = float(theta[0])
    bx_sol = float(theta[1] / hx)
    by_sol = float(theta[2] / hy)

    # 모서리 4점 최대 접지압 (평면 해의 정확한 꼭짓점 극치)
    q_corners = [
        a_sol + bx_sol * sx * hx + by_sol * sy * hy
        for sx in (-1.0, 1.0)
        for sy in (-1.0, 1.0)
    ]
    q_max_val = max(0.0, max(q_corners))
    q_min_val = max(0.0, min(q_corners))
    contact_ratio = float(np.count_nonzero(q_pos > 1e-6)) / float(q_pos.size)
    unstable = (rel_err > 2e-2) or (contact_ratio <= 1e-4) or (not math.isfinite(q_max_val))

    q_2d_out: list[list[float]] = []
    if return_2d_grid:
        q_2d_out = np.round(q_pos.reshape((n_div, n_div)), 3).tolist()

    return NoTensionGridResult(
        q_max_kPa=float("inf") if unstable else float(q_max_val),
        q_min_kPa=float(q_min_val),
        contact_ratio=0.0 if unstable else float(contact_ratio),
        plane_a=a_sol,
        plane_bx=bx_sol,
        plane_by=by_sol,
        is_full_contact=bool(contact_ratio >= 1.0 - 1e-6),
        is_unstable=unstable,
        residual_rel=float(rel_err),
        q_grid_kPa=q_2d_out,
    )


def compute_spread_cap_weight_and_buoyancy(
    geometry: SpreadFootingGeometry,
    soil: SpreadSoilConfig,
    constants: DesignConstants,
) -> tuple[float, float]:
    """직접기초 콘크리트 자중 W_cap (kN) 및 부력 U_buoy (kN) 산정."""
    W_cap = geometry.concrete_volume_m3 * constants.material_constants.gamma_concrete_kN_m3
    if not soil.apply_buoyancy:
        return W_cap, 0.0
    submerged_h = max(0.0, geometry.cap_thickness_m - soil.groundwater_depth_from_cap_top_m)
    U_buoy = geometry.cap_area_m2 * submerged_h * constants.material_constants.gamma_water_kN_m3
    return W_cap, U_buoy


def _resolve_crane_factors(
    factors: LoadFactorSet,
    load_state: str,
    is_ultimate: bool,
    is_input_factored: bool,
    constants: DesignConstants,
) -> tuple[float, float, float, float]:
    if not is_input_factored:
        return factors.crane_P, factors.crane_H, factors.crane_M, factors.crane_T
    if is_ultimate:
        return 1.0, 1.0, 1.0, 1.0
    div = (
        constants.factored_input_conversion.out_of_service_divisor
        if load_state == "out_of_service"
        else constants.factored_input_conversion.in_service_divisor
    )
    return (
        factors.crane_P / div,
        factors.crane_H / div,
        factors.crane_M / div,
        factors.crane_T / div,
    )


def _compute_spread_combo_summary(
    combo_name: str,
    load_state: Literal["in_service", "out_of_service"],
    is_ultimate: bool,
    factors: LoadFactorSet,
    crane_case: CraneLoadCase,
    is_input_factored: bool,
    geometry: SpreadFootingGeometry,
    soil: SpreadSoilConfig,
    constants: DesignConstants,
    angles_deg: list[float],
    precomputed_grid: tuple[np.ndarray, np.ndarray, float],
    n_div: int,
    store_angle_states: bool = True,
    poly_verts: list[tuple[float, float]] | None = None,
) -> tuple[SpreadComboSummary, np.ndarray]:
    """단일 하중조합의 360° 접지압 · 편심 · 전도/활동 안전율 계산 및 (각도별 q_grid 행렬) 반환."""
    W_cap, U_buoy = compute_spread_cap_weight_and_buoyancy(geometry, soil, constants)
    f_P, f_H, f_M, _ = _resolve_crane_factors(factors, load_state, is_ultimate, is_input_factored, constants)

    P_crane_f = f_P * crane_case.P_vertical_kN
    W_cap_f = factors.dead_cap * W_cap
    U_buoy_f = factors.buoyancy * U_buoy

    # 비정형 다각형 기초판 자중(부력 차감)은 실제 다각형 도심 (xc_cap, yc_cap)에 작용
    xc_cap, yc_cap = geometry.cap_centroid_xy_m
    W_net_f = W_cap_f - U_buoy_f
    Mx_cap_f = W_net_f * xc_cap
    My_cap_f = W_net_f * yc_cap

    # 마스트 편심 위치 (ox_m, oy_m)에 작용하는 크레인 축하중의 편심 모멘트
    ox_m = float(geometry.mast_offset_x_m)
    oy_m = float(geometry.mast_offset_y_m)
    Mx_crane_ecc = P_crane_f * ox_m
    My_crane_ecc = P_crane_f * oy_m

    include_extra_cols = (factors.dead_cap >= 1.0 - 1e-6) and bool(geometry.extra_column_loads)
    col_factor = factors.dead_cap if is_ultimate else 1.0
    P_extra_f = 0.0
    Mx_extra_f = 0.0
    My_extra_f = 0.0
    if include_extra_cols:
        for ec in geometry.extra_column_loads:
            p_c = col_factor * max(0.0, float(ec.P_service_kN))
            P_extra_f += p_c
            Mx_extra_f += p_c * float(ec.x_m)
            My_extra_f += p_c * float(ec.y_m)

    P_total = P_crane_f + W_net_f + P_extra_f
    H_f = f_H * abs(crane_case.H_horizontal_kN)
    M_crane_f = f_M * abs(crane_case.M_overturning_kNm)
    include_h_moment = constants.analysis_options.include_H_times_Hcap_moment
    M_total = M_crane_f + (H_f * geometry.cap_thickness_m if include_h_moment else 0.0)

    Bx = geometry.cap_width_x_m
    By = geometry.cap_width_y_m
    B_min = min(Bx, By)
    xmin_c, xmax_c, ymin_c, ymax_c = geometry.cap_bbox_xy_m
    is_poly = geometry.is_irregular_cap
    verts = poly_verts if poly_verts is not None else geometry.resolved_cap_polygon_xy_m
    X, Y, dA = precomputed_grid
    n_angles = len(angles_deg)
    q_mat = np.zeros((n_angles, X.size), dtype=float)

    angle_states: list[SpreadAngleState] = []
    max_q = -1.0
    max_q_ang = 0.0
    min_contact = 2.0
    min_contact_ang = 0.0
    max_ecc = -1.0
    max_ecc_ratio = -1.0
    max_ecc_ang = 0.0
    min_fs_ot = 999.0
    has_unstable = False
    all_full = True

    fs_sl = (soil.friction_coeff_mu * max(0.0, P_total)) / H_f if H_f > 1e-6 else 999.0

    for idx, ang in enumerate(angles_deg):
        rad = math.radians(ang)
        Mx = M_total * math.cos(rad) + Mx_cap_f + Mx_crane_ecc + Mx_extra_f
        My = M_total * math.sin(rad) + My_cap_f + My_crane_ecc + My_extra_f

        if is_poly:
            res = solve_polygon_no_tension_bearing(
                X_in=X,
                Y_in=Y,
                dA=dA,
                poly_verts=verts,
                P_kN=P_total,
                Mx_kNm=Mx,
                My_kNm=My,
                n_div=n_div,
                return_2d_grid=False,
            )
        else:
            res = solve_no_tension_bearing_grid(
                Bx=Bx,
                By=By,
                P_kN=P_total,
                Mx_kNm=Mx,
                My_kNm=My,
                n_div=n_div,
                precomputed_grid=precomputed_grid,
                return_2d_grid=False,
            )
        if not res.is_unstable:
            q_mat[idx, :] = np.maximum(0.0, res.plane_a + res.plane_bx * X + res.plane_by * Y)
        else:
            has_unstable = True

        if not res.is_full_contact:
            all_full = False

        if P_total > 1e-6:
            # 기초 도심 기준 편심 (직사각형은 xc_cap=yc_cap=0)
            ex = Mx / P_total - xc_cap
            ey = My / P_total - yc_cap
            e_mag = math.hypot(ex, ey)
            if is_poly:
                arm_x = max(0.25, (xmax_c - xc_cap) if ex >= 0.0 else (xc_cap - xmin_c))
                arm_y = max(0.25, (ymax_c - yc_cap) if ey >= 0.0 else (yc_cap - ymin_c))
                B_eff_min = 2.0 * min(arm_x, arm_y)
                e_ratio = max(e_mag / max(B_eff_min, 0.5), abs(ex) / (2.0 * arm_x), abs(ey) / (2.0 * arm_y))
            else:
                e_ratio = max(e_mag / B_min, abs(ex) / Bx, abs(ey) / By)
            fs_ot = (0.5 / e_ratio) if e_ratio > 1e-9 else 999.0
        else:
            ex = ey = e_mag = float("inf")
            e_ratio = float("inf")
            fs_ot = 0.0

        if res.q_max_kPa > max_q:
            max_q = res.q_max_kPa
            max_q_ang = ang
        if res.contact_ratio < min_contact:
            min_contact = res.contact_ratio
            min_contact_ang = ang
        if e_ratio > max_ecc_ratio:
            max_ecc_ratio = e_ratio
            max_ecc = e_mag
            max_ecc_ang = ang
        if fs_ot < min_fs_ot:
            min_fs_ot = fs_ot

        if store_angle_states:
            angle_states.append(
                SpreadAngleState(
                    angle_deg=ang,
                    q_max_kPa=res.q_max_kPa,
                    q_min_kPa=res.q_min_kPa,
                    contact_ratio=res.contact_ratio,
                    ecc_x_m=ex,
                    ecc_y_m=ey,
                    ecc_mag_m=e_mag,
                    ecc_ratio=e_ratio,
                    fs_overturning=min(fs_ot, 999.0),
                    fs_sliding=min(fs_sl, 999.0),
                    is_full_contact=res.is_full_contact,
                    is_unstable=res.is_unstable,
                    plane_a=res.plane_a,
                    plane_bx=res.plane_bx,
                    plane_by=res.plane_by,
                )
            )

    summary = SpreadComboSummary(
        combo_name=combo_name,
        load_state=load_state,
        is_ultimate=is_ultimate,
        P_crane_factored_kN=P_crane_f,
        W_cap_factored_kN=W_cap_f,
        U_buoy_factored_kN=U_buoy_f,
        P_total_kN=P_total,
        H_factored_kN=H_f,
        M_crane_factored_kNm=M_crane_f,
        M_total_kNm=M_total,
        max_q_kPa=max_q if max_q >= 0.0 else 0.0,
        max_q_angle_deg=max_q_ang,
        min_contact_ratio=min_contact if min_contact <= 1.0 else 0.0,
        min_contact_angle_deg=min_contact_ang,
        max_ecc_m=max_ecc if max_ecc >= 0.0 else 0.0,
        max_ecc_ratio=max_ecc_ratio if max_ecc_ratio >= 0.0 else 0.0,
        max_ecc_angle_deg=max_ecc_ang,
        min_fs_overturning=min(min_fs_ot, 999.0),
        min_fs_sliding=min(fs_sl, 999.0),
        all_angles_full_contact=all_full,
        has_unstable_angle=has_unstable,
        angle_states=angle_states,
    )
    return summary, q_mat


def evaluate_spread_cap_kds(
    design_input: AutoDesignInput,
    geometry: SpreadFootingGeometry,
    service_combos: dict[str, SpreadComboSummary],
    service_q_mats: dict[str, np.ndarray],
    ultimate_combos: dict[str, SpreadComboSummary],
    ultimate_q_mats: dict[str, np.ndarray],
    precomputed_grid: tuple[np.ndarray, np.ndarray, float],
    angles_deg: list[float],
    constants: DesignConstants,
) -> PileCapDesignResult:
    """직접기초 콘크리트 기초판 KDS 14 20 20 / 22 / 50 / 70 단면 검토 (2방향 뚫림 · 1방향 전단 · 상하부 휨배근)."""
    pcd = constants.pile_cap_design
    sfd = constants.spread_footing_design
    phi_v = constants.strength_reduction_factors.shear_and_punching
    phi_b = constants.strength_reduction_factors.flexure_tension_controlled
    fck = design_input.design_constraints.fck_MPa
    fy = design_input.design_constraints.fy_MPa
    fy_small = _resolve_fy_small_MPa(fy, design_input.design_constraints.fy_small_MPa, constants)
    mx_m, my_m = design_input.crane_loads.effective_mast_dims_m()
    W_m = max(mx_m, my_m)
    Bx = geometry.cap_width_x_m
    By = geometry.cap_width_y_m
    H_cap = geometry.cap_thickness_m
    cap_area = geometry.cap_area_m2

    bot_cov_mm = (
        float(design_input.design_constraints.bottom_cover_mm)
        if design_input.design_constraints.bottom_cover_mm is not None
        else float(sfd.default_bottom_cover_mm)
    )
    top_cov_mm = (
        float(design_input.design_constraints.top_cover_mm)
        if design_input.design_constraints.top_cover_mm is not None
        else float(sfd.default_top_cover_mm)
    )
    d_bot = max(0.10, H_cap - bot_cov_mm / 1000.0)
    d_top = max(0.10, H_cap - top_cov_mm / 1000.0)

    use_size_eff = design_input.design_constraints.apply_shear_size_effect_lambda_s
    if use_size_eff is None:
        use_size_eff = pcd.apply_shear_size_effect_lambda_s
    lambda_s = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * (d_bot * 1000.0)))) if use_size_eff else 1.0

    X, Y, dA = precomputed_grid
    rad_arr = np.radians(np.asarray(angles_deg, dtype=float))
    ox_m = float(geometry.mast_offset_x_m)
    oy_m = float(geometry.mast_offset_y_m)
    rad_m = math.radians(float(geometry.mast_angle_deg))
    cos_m, sin_m = math.cos(rad_m), math.sin(rad_m)

    # 1) 2방향 뚫림전단 위험단면 (편심·회전된 마스트 외곽 d/2)
    c1 = min(Bx, mx_m + d_bot)
    c2 = min(By, my_m + d_bot)
    b0_mast = 2.0 * (c1 + c2)
    J_cx = (d_bot * (c1**3)) / 6.0 + (c1 * (d_bot**3)) / 6.0 + (c2 * d_bot * (c1**2)) / 2.0
    J_cy = (d_bot * (c2**3)) / 6.0 + (c2 * (d_bot**3)) / 6.0 + (c1 * d_bot * (c2**2)) / 2.0
    dX_m = X - ox_m
    dY_m = Y - oy_m
    Xl = dX_m * cos_m + dY_m * sin_m
    Yl = -dX_m * sin_m + dY_m * cos_m
    inside_punch = (np.abs(Xl) <= 0.5 * c1) & (np.abs(Yl) <= 0.5 * c2)

    # 2) 1방향 전단 위험단면 (편심 마스트 등가 외곽면에서 d 거리 — 비정형 다각형 시 실제 단면 절단폭 보수 적용)
    x_face_pos = ox_m + 0.5 * mx_m
    x_face_neg = ox_m - 0.5 * mx_m
    y_face_pos = oy_m + 0.5 * my_m
    y_face_neg = oy_m - 0.5 * my_m
    x_crit_pos = x_face_pos + d_bot
    x_crit_neg = x_face_neg - d_bot
    y_crit_pos = y_face_pos + d_bot
    y_crit_neg = y_face_neg - d_bot
    m_1w_px = (X >= x_crit_pos).astype(float) * dA
    m_1w_nx = (X <= x_crit_neg).astype(float) * dA
    m_1w_py = (Y >= y_crit_pos).astype(float) * dA
    m_1w_ny = (Y <= y_crit_neg).astype(float) * dA

    if geometry.is_irregular_cap:
        cap_poly = geometry.resolved_cap_polygon_xy_m
        pos_sx = [w for w in (polygon_slice_width_at_x(cap_poly, x_crit_pos), polygon_slice_width_at_x(cap_poly, x_crit_neg)) if w > 1e-3]
        pos_sy = [w for w in (polygon_slice_width_at_y(cap_poly, y_crit_pos), polygon_slice_width_at_y(cap_poly, y_crit_neg)) if w > 1e-3]
        pos_fx = [w for w in (polygon_slice_width_at_x(cap_poly, x_face_pos), polygon_slice_width_at_x(cap_poly, x_face_neg)) if w > 1e-3]
        pos_fy = [w for w in (polygon_slice_width_at_y(cap_poly, y_face_pos), polygon_slice_width_at_y(cap_poly, y_face_neg)) if w > 1e-3]
        eff_By_1way = min(By, min(pos_sx)) if pos_sx else By
        eff_Bx_1way = min(Bx, min(pos_sy)) if pos_sy else Bx
        eff_By_flex = min(By, max(my_m, min(pos_fx))) if pos_fx else By
        eff_Bx_flex = min(Bx, max(mx_m, min(pos_fy))) if pos_fy else Bx
    else:
        eff_By_1way = By
        eff_Bx_1way = Bx
        eff_By_flex = By
        eff_Bx_flex = Bx

    lam = constants.material_constants.concrete_lambda
    vc_1way_MPa = pcd.one_way_shear_coeff * lam * math.sqrt(fck) * lambda_s
    phi_Vc_1way_x = phi_v * vc_1way_MPa * eff_By_1way * d_bot * 1000.0
    phi_Vc_1way_y = phi_v * vc_1way_MPa * eff_Bx_1way * d_bot * 1000.0

    # 3) 휨모멘트 위험단면 (편심 마스트 등가 외곽면: KDS 14 20 70 4.2.2.1)
    arm_px = np.maximum(0.0, X - x_face_pos) * dA
    arm_nx = np.maximum(0.0, x_face_neg - X) * dA
    arm_py = np.maximum(0.0, Y - y_face_pos) * dA
    arm_ny = np.maximum(0.0, y_face_neg - Y) * dA

    max_mast_vu_MPa = 0.0
    mast_combo_gov = "-"
    max_Vu_1way_x = 0.0
    max_Vu_1way_y = 0.0
    max_1way_dc = -1.0
    one_way_combo_gov = "-"
    Mu_bot_x = 0.0
    Mu_bot_y = 0.0
    Mu_top_x = 0.0
    Mu_top_y = 0.0
    flex_bot_combo = "-"
    flex_top_combo = "-"

    for c_name, summary in ultimate_combos.items():
        q_gross_mat = ultimate_q_mats[c_name]
        w_self_u = (summary.W_cap_factored_kN - summary.U_buoy_factored_kN) / max(cap_area, 1e-6)

        # 0.9D + 1.3W 등 극한 조합에서 편심이 B/2 근접(불안정) 시 사용하중 분포에 하중계수 비례 확대 적용
        if summary.has_unstable_angle:
            svc_match_key = next(
                (k for k, s in service_combos.items() if s.load_state == summary.load_state),
                None,
            )
            if svc_match_key is not None and not service_combos[svc_match_key].has_unstable_angle:
                svc_sum = service_combos[svc_match_key]
                scale_m = summary.M_total_kNm / max(svc_sum.M_total_kNm, 1e-6)
                q_gross_mat = service_q_mats[svc_match_key] * scale_m

        # 순 상향 지반반력 = 계수 총접지압 - 계수 기초판 자중(부력 차감)
        q_net_mat = q_gross_mat - w_self_u

        # (a) 2방향 뚫림전단 (회전된 마스트 주축 기준 분해)
        upward_inside = np.sum(q_net_mat[:, inside_punch], axis=1) * dA
        Vu_punch_vec = np.maximum(0.0, summary.P_crane_factored_kN - upward_inside)
        Mux_vec = np.abs(summary.M_crane_factored_kNm * np.cos(rad_arr - rad_m))
        Muy_vec = np.abs(summary.M_crane_factored_kNm * np.sin(rad_arr - rad_m))
        vu_mast_vec = (
            (Vu_punch_vec / 1000.0) / max(b0_mast * d_bot, 1e-6)
            + pcd.unbalanced_moment_gamma_v * (Mux_vec / 1000.0) * (0.5 * c1) / max(J_cx, 1e-6)
            + pcd.unbalanced_moment_gamma_v * (Muy_vec / 1000.0) * (0.5 * c2) / max(J_cy, 1e-6)
        )
        idx_mv = int(np.argmax(vu_mast_vec))
        if float(vu_mast_vec[idx_mv]) > max_mast_vu_MPa:
            max_mast_vu_MPa = float(vu_mast_vec[idx_mv])
            mast_combo_gov = f"{c_name} ({angles_deg[idx_mv]:.0f}°)"

        # (b) 1방향 전단 (상향 지반반력 및 들뜸부 자중 전단 모두 절대값 포락)
        vx_vec = np.maximum(np.abs(q_net_mat @ m_1w_px), np.abs(q_net_mat @ m_1w_nx))
        vy_vec = np.maximum(np.abs(q_net_mat @ m_1w_py), np.abs(q_net_mat @ m_1w_ny))
        max_Vu_1way_x = max(max_Vu_1way_x, float(np.max(vx_vec)))
        max_Vu_1way_y = max(max_Vu_1way_y, float(np.max(vy_vec)))
        dc_1w_vec = np.maximum(vx_vec / max(phi_Vc_1way_x, 1e-6), vy_vec / max(phi_Vc_1way_y, 1e-6))
        idx_1w = int(np.argmax(dc_1w_vec))
        if float(dc_1w_vec[idx_1w]) > max_1way_dc:
            max_1way_dc = float(dc_1w_vec[idx_1w])
            one_way_combo_gov = f"{c_name} ({angles_deg[idx_1w]:.0f}°)"

        # (c) 휨모멘트 (양수: 하부 인장, 음수: 들뜸 자중에 의한 상부 인장)
        m_px = q_net_mat @ arm_px
        m_nx = q_net_mat @ arm_nx
        m_py = q_net_mat @ arm_py
        m_ny = q_net_mat @ arm_ny

        bot_env = np.maximum.reduce([m_px, m_nx, m_py, m_ny])
        idx_bot = int(np.argmax(bot_env))
        if float(bot_env[idx_bot]) > max(Mu_bot_x, Mu_bot_y):
            flex_bot_combo = f"{c_name} ({angles_deg[idx_bot]:.0f}°)"
        Mu_bot_x = max(Mu_bot_x, float(np.max(m_px)), float(np.max(m_nx)))
        Mu_bot_y = max(Mu_bot_y, float(np.max(m_py)), float(np.max(m_ny)))

        top_env = np.maximum.reduce([-m_px, -m_nx, -m_py, -m_ny])
        idx_top = int(np.argmax(top_env))
        if float(top_env[idx_top]) > max(Mu_top_x, Mu_top_y):
            flex_top_combo = f"{c_name} ({angles_deg[idx_top]:.0f}°)"
        Mu_top_x = max(Mu_top_x, float(np.max(-m_px)), float(np.max(-m_nx)))
        Mu_top_y = max(Mu_top_y, float(np.max(-m_py)), float(np.max(-m_ny)))

    if max_Vu_1way_x / max(phi_Vc_1way_x, 1e-6) >= max_Vu_1way_y / max(phi_Vc_1way_y, 1e-6):
        one_way_gov_Vu, one_way_gov_phi_Vc = max_Vu_1way_x, phi_Vc_1way_x
    else:
        one_way_gov_Vu, one_way_gov_phi_Vc = max_Vu_1way_y, phi_Vc_1way_y

    # 4) 상·하부 주철근 산정 (D10·D13 -> SD500, D16 이상 -> SD600 규격별 자동 구분)
    phi_Mn_bot_x, As_req_bot_x, As_min_x, As_des_bot_x, spec_bot_x, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_bot_x,
        width_m=eff_By_flex,
        d_m=d_bot,
        cap_thickness_m=H_cap,
        fck_MPa=fck,
        fy_MPa=fy,
        constants=constants,
        is_top_face=False,
        fy_small_MPa=fy_small,
    )
    phi_Mn_bot_y, As_req_bot_y, As_min_y, As_des_bot_y, spec_bot_y, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_bot_y,
        width_m=eff_Bx_flex,
        d_m=d_bot,
        cap_thickness_m=H_cap,
        fck_MPa=fck,
        fy_MPa=fy,
        constants=constants,
        is_top_face=False,
        fy_small_MPa=fy_small,
    )
    top_mode = design_input.design_constraints.top_rebar_mode
    phi_Mn_top_x, As_req_top_x, As_min_top_x, As_des_top_x, spec_top_x, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_top_x,
        width_m=eff_By_flex,
        d_m=d_top,
        cap_thickness_m=H_cap,
        fck_MPa=fck,
        fy_MPa=fy,
        constants=constants,
        is_top_face=True,
        top_rebar_mode=top_mode,
        fy_small_MPa=fy_small,
    )
    phi_Mn_top_y, As_req_top_y, As_min_top_y, As_des_top_y, spec_top_y, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_top_y,
        width_m=eff_Bx_flex,
        d_m=d_top,
        cap_thickness_m=H_cap,
        fck_MPa=fck,
        fy_MPa=fy,
        constants=constants,
        is_top_face=True,
        top_rebar_mode=top_mode,
        fy_small_MPa=fy_small,
    )

    as_prov_bot_x = _extract_provided_as_per_m(spec_bot_x, As_des_bot_x / max(eff_By_flex, 1e-6))
    as_prov_bot_y = _extract_provided_as_per_m(spec_bot_y, As_des_bot_y / max(eff_Bx_flex, 1e-6))
    as_prov_top_x = _extract_provided_as_per_m(spec_top_x, As_des_top_x / max(eff_By_flex, 1e-6))
    as_prov_top_y = _extract_provided_as_per_m(spec_top_y, As_des_top_y / max(eff_Bx_flex, 1e-6))

    # KDS 14 20 22 (4.11.2(2)) 실제 배근 평균 인장철근비 ρ 반영 2방향 뚫림전단 강도
    rho_bot_avg = 0.5 * (as_prov_bot_x + as_prov_bot_y) / max(1000.0 * d_bot * 1000.0, 1e-6)
    vc_mast = _kds_two_way_vc_MPa(
        fck_MPa=fck,
        beta_ratio=max(c1, c2) / max(min(c1, c2), 1e-6),
        alpha_s=pcd.kds22_alpha_s_interior,
        d_m=d_bot,
        b0_m=b0_mast,
        constants=constants,
        rho_avg=rho_bot_avg,
    )
    phi_vc_mast = phi_v * vc_mast

    # KDS 14 20 22 (4.11.7) 마스트 유효폭 불균형모멘트 휨 전달 검토
    gamma_f = max(0.0, 1.0 - pcd.unbalanced_moment_gamma_v)
    b_eff_x = min(By, my_m + 3.0 * H_cap)
    b_eff_y = min(Bx, mx_m + 3.0 * H_cap)
    max_Mu_unbal = 0.0
    unbal_combo = "-"
    for c_name, summary in ultimate_combos.items():
        if summary.M_crane_factored_kNm > max_Mu_unbal:
            max_Mu_unbal = summary.M_crane_factored_kNm
            unbal_combo = c_name
    unbal_Muf_kNm = gamma_f * max_Mu_unbal

    fy_bot_x = _resolve_fy_for_spec(spec_bot_x, fy, fy_small, constants)
    fy_bot_y = _resolve_fy_for_spec(spec_bot_y, fy, fy_small, constants)
    fy_top_x = _resolve_fy_for_spec(spec_top_x, fy, fy_small, constants)
    fy_top_y = _resolve_fy_for_spec(spec_top_y, fy, fy_small, constants)
    phi_Mn_bot_x_per_m = _kds_flexural_capacity_per_m_kNm(as_prov_bot_x, d_bot, fck, fy_bot_x, phi_b)
    phi_Mn_bot_y_per_m = _kds_flexural_capacity_per_m_kNm(as_prov_bot_y, d_bot, fck, fy_bot_y, phi_b)
    phi_Mn_top_x_per_m = _kds_flexural_capacity_per_m_kNm(as_prov_top_x, d_top, fck, fy_top_x, phi_b)
    phi_Mn_top_y_per_m = _kds_flexural_capacity_per_m_kNm(as_prov_top_y, d_top, fck, fy_top_y, phi_b)

    phi_Mn_eff_x = (phi_Mn_bot_x_per_m + phi_Mn_top_x_per_m) * b_eff_x
    phi_Mn_eff_y = (phi_Mn_bot_y_per_m + phi_Mn_top_y_per_m) * b_eff_y
    if phi_Mn_eff_x <= phi_Mn_eff_y:
        unbal_phi_Mn_eff = phi_Mn_eff_x
        unbal_b_eff = b_eff_x
    else:
        unbal_phi_Mn_eff = phi_Mn_eff_y
        unbal_b_eff = b_eff_y
    unbal_transfer_dc = unbal_Muf_kNm / max(unbal_phi_Mn_eff, 1e-6) if unbal_Muf_kNm > 1e-6 else 0.0

    # KDS 14 20 70 (4.1.3.4 표 4.1-2) 중앙 주열대 75% 휨집중 검토
    cs_width_x = 0.5 * By
    cs_width_y = 0.5 * Bx
    cs_mu_x_per_m = (0.75 * Mu_bot_x) / max(cs_width_x, 1e-6)
    cs_mu_y_per_m = (0.75 * Mu_bot_y) / max(cs_width_y, 1e-6)
    cs_dc_x = cs_mu_x_per_m / max(phi_Mn_bot_x_per_m, 1e-6) if cs_mu_x_per_m > 1e-6 else 0.0
    cs_dc_y = cs_mu_y_per_m / max(phi_Mn_bot_y_per_m, 1e-6) if cs_mu_y_per_m > 1e-6 else 0.0
    if cs_dc_x >= cs_dc_y:
        col_strip_width_m = cs_width_x
        col_strip_Mu_per_m = cs_mu_x_per_m
        col_strip_phi_Mn_per_m = phi_Mn_bot_x_per_m
        col_strip_dc = cs_dc_x
    else:
        col_strip_width_m = cs_width_y
        col_strip_Mu_per_m = cs_mu_y_per_m
        col_strip_phi_Mn_per_m = phi_Mn_bot_y_per_m
        col_strip_dc = cs_dc_y

    fem_reasons: list[str] = []
    if col_strip_dc > 1.0:
        fem_reasons.append(
            f"중앙 주열대 75% 휨집중 초과 (D/C={col_strip_dc:.2f} > 1.0) — 중앙부 하부 ADD 보강 및 2차 판요소(FEM) 검증 권장"
        )

    B_max = max(Bx, By)
    return PileCapDesignResult(
        d_bot_m=d_bot,
        d_top_m=d_top,
        mast_b0_m=b0_mast,
        mast_punching_vu_MPa=max_mast_vu_MPa,
        mast_punching_phi_vc_MPa=phi_vc_mast,
        mast_punching_combo=mast_combo_gov,
        pile_b0_m=0.0,
        pile_punching_Vu_kN=0.0,
        pile_punching_phi_Vc_kN=1.0,
        pile_punching_combo="-",
        one_way_Vu_x_kN=max_Vu_1way_x,
        one_way_phi_Vc_x_kN=phi_Vc_1way_x,
        one_way_Vu_y_kN=max_Vu_1way_y,
        one_way_phi_Vc_y_kN=phi_Vc_1way_y,
        one_way_governing_Vu_kN=one_way_gov_Vu,
        one_way_governing_phi_Vc_kN=one_way_gov_phi_Vc,
        one_way_combo=one_way_combo_gov,
        Mu_bot_x_kNm=Mu_bot_x,
        Mu_bot_y_kNm=Mu_bot_y,
        phi_Mn_max_bot_x_kNm=phi_Mn_bot_x,
        phi_Mn_max_bot_y_kNm=phi_Mn_bot_y,
        As_req_bot_x_mm2=As_req_bot_x,
        As_req_bot_y_mm2=As_req_bot_y,
        As_min_face_x_mm2=As_min_x,
        As_min_face_y_mm2=As_min_y,
        As_design_bot_x_mm2=As_des_bot_x,
        As_design_bot_y_mm2=As_des_bot_y,
        rebar_spec_bot_x=spec_bot_x,
        rebar_spec_bot_y=spec_bot_y,
        Mu_top_x_kNm=Mu_top_x,
        Mu_top_y_kNm=Mu_top_y,
        phi_Mn_max_top_x_kNm=phi_Mn_top_x,
        phi_Mn_max_top_y_kNm=phi_Mn_top_y,
        As_req_top_x_mm2=As_req_top_x,
        As_req_top_y_mm2=As_req_top_y,
        As_design_top_x_mm2=As_des_top_x,
        As_design_top_y_mm2=As_des_top_y,
        rebar_spec_top_x=spec_top_x,
        rebar_spec_top_y=spec_top_y,
        flexure_bot_combo=flex_bot_combo,
        flexure_top_combo=flex_top_combo,
        As_min_top_x_mm2=As_min_top_x,
        As_min_top_y_mm2=As_min_top_y,
        unbal_gamma_f=gamma_f,
        unbal_b_eff_m=unbal_b_eff,
        unbal_Muf_kNm=unbal_Muf_kNm,
        unbal_phi_Mn_eff_kNm=unbal_phi_Mn_eff,
        unbal_transfer_dc=unbal_transfer_dc,
        unbal_combo=unbal_combo,
        col_strip_width_m=col_strip_width_m,
        col_strip_Mu_per_m_kNm=col_strip_Mu_per_m,
        col_strip_phi_Mn_per_m_kNm=col_strip_phi_Mn_per_m,
        col_strip_dc=col_strip_dc,
        cap_to_mast_ratio=B_max / max(W_m, 1e-6),
        cap_slenderness_ratio=B_max / max(H_cap, 1e-6),
        fem_2nd_check_reasons=fem_reasons,
    )


def evaluate_spread_footing(
    design_input: AutoDesignInput,
    soil: SpreadSoilConfig,
    geometry: SpreadFootingGeometry,
    constants: DesignConstants | None = None,
    *,
    fast_mode: bool = False,
) -> SpreadFootingEvaluation:
    """단일 지내력기초 설계안에 대해 360° 지반안정성(지지력·전도·활동) 및 KDS 14 20 단면 검토 수행."""
    consts = constants or load_design_constants()
    sfd = consts.spread_footing_design
    n_div = 16 if fast_mode else int(sfd.grid_divisions)
    step_deg = 15.0 if fast_mode else float(consts.analysis_options.rotation_step_deg)
    angles_deg = generate_slewing_angles_deg(
        step_deg=step_deg,
        mandatory_angles_deg=consts.optimization_rules.mandatory_angles_deg,
    )

    X, Y, dA, in_mask_2d, poly_verts = _build_footing_grid(geometry, n_div)
    grid_tuple = (X, Y, dA)

    cl = design_input.crane_loads
    in_cases = cl.active_in_service_cases()
    out_cases = cl.active_out_of_service_cases()

    # 1) 사용하중 지반 안정성 조합 (KDS 11 50 05: 자중 비저감 1.0D + 1.0 크레인 사용하중)
    svc_specs: list[tuple[str, Literal["in_service", "out_of_service"], LoadFactorSet]] = [
        ("in_service", "in_service", consts.service_load_factors["in_service"]),
        (
            "out_of_service",
            "out_of_service",
            consts.service_load_factors["out_of_service_compression"],
        ),
    ]
    service_combos: dict[str, SpreadComboSummary] = {}
    service_q_mats: dict[str, np.ndarray] = {}

    for base_name, state_key, lfs in svc_specs:
        cases = in_cases if state_key == "in_service" else out_cases
        for idx, c_case in enumerate(cases):
            c_name = base_name if len(cases) == 1 else f"{base_name}[{c_case.label or f'#{idx + 1}'}]"
            sm, qm = _compute_spread_combo_summary(
                combo_name=c_name,
                load_state=state_key,
                is_ultimate=False,
                factors=lfs,
                crane_case=c_case,
                is_input_factored=cl.is_factored,
                geometry=geometry,
                soil=soil,
                constants=consts,
                angles_deg=angles_deg,
                precomputed_grid=grid_tuple,
                n_div=n_div,
                store_angle_states=not fast_mode,
                poly_verts=poly_verts,
            )
            service_combos[c_name] = sm
            service_q_mats[c_name] = qm

    # 2) 계수하중 기초판 RC 단면 조합 (KDS 41 12 00 / 14 20 + 선택 시 1.2D+1.6TC 추가)
    ultimate_combos: dict[str, SpreadComboSummary] = {}
    ultimate_q_mats: dict[str, np.ndarray] = {}
    ult_factor_map = _resolved_ultimate_load_factors(design_input, consts)
    for base_name, lfs in ult_factor_map.items():
        state_key = lfs.resolved_load_state(base_name)
        cases = in_cases if state_key == "in_service" else out_cases
        for idx, c_case in enumerate(cases):
            c_name = base_name if len(cases) == 1 else f"{base_name}[{c_case.label or f'#{idx + 1}'}]"
            sm, qm = _compute_spread_combo_summary(
                combo_name=c_name,
                load_state=state_key,
                is_ultimate=True,
                factors=lfs,
                crane_case=c_case,
                is_input_factored=cl.is_factored,
                geometry=geometry,
                soil=soil,
                constants=consts,
                angles_deg=angles_deg,
                precomputed_grid=grid_tuple,
                n_div=n_div,
                store_angle_states=False,
                poly_verts=poly_verts,
            )
            ultimate_combos[c_name] = sm
            ultimate_q_mats[c_name] = qm

    # 3) 지배 사용하중 요약 추출
    in_svcs = [s for s in service_combos.values() if s.load_state == "in_service"]
    out_svcs = [s for s in service_combos.values() if s.load_state == "out_of_service"]

    gov_q_sum = max(service_combos.values(), key=lambda s: s.max_q_kPa)
    gov_q_max = gov_q_sum.max_q_kPa
    gov_q_ang = gov_q_sum.max_q_angle_deg
    gov_q_combo = f"{gov_q_sum.combo_name} ({gov_q_ang:.0f}°)"

    gov_in_ecc_sum = max(in_svcs, key=lambda s: s.max_ecc_ratio)
    gov_in_ct_sum = min(in_svcs, key=lambda s: s.min_contact_ratio)
    gov_in_full = all(s.all_angles_full_contact for s in in_svcs)

    gov_out_ecc_sum = max(out_svcs, key=lambda s: s.max_ecc_ratio)
    gov_out_ct_sum = min(out_svcs, key=lambda s: s.min_contact_ratio)

    gov_sl_sum = min(service_combos.values(), key=lambda s: s.min_fs_sliding)

    # 지배 접지압 각도의 2D 격자 행렬 추출 (시각화용: 다각형 외부 셀은 -1.0 마스킹)
    gov_q_grid_2d: list[list[float]] = []
    if not fast_mode:
        gov_qm = service_q_mats[gov_q_sum.combo_name]
        ang_idx = angles_deg.index(gov_q_ang) if gov_q_ang in angles_deg else int(np.argmax(np.max(gov_qm, axis=1)))
        if geometry.is_irregular_cap:
            g2d = np.full((n_div, n_div), -1.0, dtype=float)
            g2d[in_mask_2d] = np.round(gov_qm[ang_idx], 2)
            gov_q_grid_2d = g2d.tolist()
        else:
            gov_q_grid_2d = np.round(gov_qm[ang_idx].reshape((n_div, n_div)), 2).tolist()

    # 4) KDS 14 20 기초판 단면 검토
    cap_res = evaluate_spread_cap_kds(
        design_input=design_input,
        geometry=geometry,
        service_combos=service_combos,
        service_q_mats=service_q_mats,
        ultimate_combos=ultimate_combos,
        ultimate_q_mats=ultimate_q_mats,
        precomputed_grid=grid_tuple,
        angles_deg=angles_deg,
        constants=consts,
    )

    # 5) 항목별 OK/NG 판정 리스트 조립
    qa_allow = soil.allowable_bearing_kPa * sfd.bearing_surcharge_out_of_service
    dc_bearing = gov_q_max / max(qa_allow, 1e-6) if math.isfinite(gov_q_max) else 999.0

    # 전도(편심) 검토: 가동시 e/B ≤ 1/4 (FS_ot ≥ 2.0), 비가동시 e/B ≤ 1/3 (FS_ot ≥ 1.5)
    dc_ot_in = (
        gov_in_ecc_sum.max_ecc_ratio / sfd.in_service_max_ecc_ratio
        if math.isfinite(gov_in_ecc_sum.max_ecc_ratio)
        else 999.0
    )
    dc_ot_out = (
        gov_out_ecc_sum.max_ecc_ratio / sfd.out_of_service_max_ecc_ratio
        if math.isfinite(gov_out_ecc_sum.max_ecc_ratio)
        else 999.0
    )

    # 유효접지율 검토: 가동시 ≥ 75% (들뜸 ≤ 25%), 비가동시 ≥ 50% (들뜸 ≤ 50%)
    # 들뜸 면적비 기준 D/C = (1 - contact) / (1 - min_contact) → 전면압축(100%) 시 D/C = 0.0, 한계 도달 시 D/C = 1.0
    dc_ct_in = max(0.0, 1.0 - gov_in_ct_sum.min_contact_ratio) / max(1.0 - sfd.in_service_min_contact_ratio, 1e-6)
    dc_ct_out = max(0.0, 1.0 - gov_out_ct_sum.min_contact_ratio) / max(1.0 - sfd.out_of_service_min_contact_ratio, 1e-6)

    # 활동 안정성 검토: FS_sl ≥ 1.5
    dc_sliding = (
        sfd.min_fs_sliding / max(gov_sl_sum.min_fs_sliding, 1e-6)
        if gov_sl_sum.min_fs_sliding < 998.0
        else 0.0
    )

    # 기초판 RC 단면 검토
    dc_punch = cap_res.mast_punching_vu_MPa / max(cap_res.mast_punching_phi_vc_MPa, 1e-6)
    dc_1way = cap_res.one_way_governing_Vu_kN / max(cap_res.one_way_governing_phi_Vc_kN, 1e-6)

    if cap_res.Mu_bot_x_kNm / max(cap_res.phi_Mn_max_bot_x_kNm, 1e-6) >= cap_res.Mu_bot_y_kNm / max(
        cap_res.phi_Mn_max_bot_y_kNm, 1e-6
    ):
        gov_Mu_bot, gov_phiMn_bot = cap_res.Mu_bot_x_kNm, cap_res.phi_Mn_max_bot_x_kNm
    else:
        gov_Mu_bot, gov_phiMn_bot = cap_res.Mu_bot_y_kNm, cap_res.phi_Mn_max_bot_y_kNm
    dc_flex_bot = gov_Mu_bot / max(gov_phiMn_bot, 1e-6)

    if cap_res.Mu_top_x_kNm / max(cap_res.phi_Mn_max_top_x_kNm, 1e-6) >= cap_res.Mu_top_y_kNm / max(
        cap_res.phi_Mn_max_top_y_kNm, 1e-6
    ):
        gov_Mu_top, gov_phiMn_top = cap_res.Mu_top_x_kNm, cap_res.phi_Mn_max_top_x_kNm
    else:
        gov_Mu_top, gov_phiMn_top = cap_res.Mu_top_y_kNm, cap_res.phi_Mn_max_top_y_kNm
    dc_flex_top = gov_Mu_top / max(gov_phiMn_top, 1e-6)

    dc_unbal = cap_res.unbal_transfer_dc
    rebar_spec_ok = (
        ("배근초과" not in cap_res.rebar_spec_bot_x)
        and ("배근초과" not in cap_res.rebar_spec_bot_y)
        and ("배근초과" not in cap_res.rebar_spec_top_x)
        and ("배근초과" not in cap_res.rebar_spec_top_y)
    )

    bot_cov_disp = (
        float(design_input.design_constraints.bottom_cover_mm)
        if design_input.design_constraints.bottom_cover_mm is not None
        else float(sfd.default_bottom_cover_mm)
    )
    B_min = min(geometry.cap_width_x_m, geometry.cap_width_y_m)
    checks: list[CheckItemResult] = [
        CheckItemResult(
            code="SPREAD_BEARING",
            name="최대 지반 접지압 (1.0×qa, 할증 없음)",
            category="pile",
            demand=round(gov_q_max, 2) if math.isfinite(gov_q_max) else 99999.0,
            capacity=round(qa_allow, 2),
            unit="kN/m²",
            dc_ratio=round(dc_bearing, 4),
            is_ok=(dc_bearing <= 1.0) and (not gov_q_sum.has_unstable_angle),
            governing_combo=gov_q_combo,
            note=f"360° 2D 무인장 평형 해 ({soil.soil_label})",
        ),
        CheckItemResult(
            code="SPREAD_OT_IN",
            name="가동시 전도·편심 (e ≤ B/4 · FS≥2.0)",
            category="pile",
            demand=round(gov_in_ecc_sum.max_ecc_m, 3) if math.isfinite(gov_in_ecc_sum.max_ecc_m) else 999.0,
            capacity=round(B_min * sfd.in_service_max_ecc_ratio, 3),
            unit="m",
            dc_ratio=round(dc_ot_in, 4),
            is_ok=(dc_ot_in <= 1.0),
            governing_combo=f"{gov_in_ecc_sum.combo_name} ({gov_in_ecc_sum.max_ecc_angle_deg:.0f}°)",
            note=(
                f"FS_ot={gov_in_ecc_sum.min_fs_overturning:.2f} · "
                f"{'전면압축(e≤B/6, 100%)' if gov_in_full else f'접지율 {gov_in_ct_sum.min_contact_ratio*100:.1f}%'}"
            ),
        ),
        CheckItemResult(
            code="SPREAD_OT_OUT",
            name="비가동시 전도·편심 (e ≤ B/3 · FS≥1.5)",
            category="pile",
            demand=round(gov_out_ecc_sum.max_ecc_m, 3) if math.isfinite(gov_out_ecc_sum.max_ecc_m) else 999.0,
            capacity=round(B_min * sfd.out_of_service_max_ecc_ratio, 3),
            unit="m",
            dc_ratio=round(dc_ot_out, 4),
            is_ok=(dc_ot_out <= 1.0),
            governing_combo=f"{gov_out_ecc_sum.combo_name} ({gov_out_ecc_sum.max_ecc_angle_deg:.0f}°)",
            note=f"FS_ot={gov_out_ecc_sum.min_fs_overturning:.2f} · 접지율 {gov_out_ct_sum.min_contact_ratio*100:.1f}%",
        ),
        CheckItemResult(
            code="SPREAD_CONTACT",
            name="유효접지율 (가동≥75% / 비가동≥50%)",
            category="pile",
            demand=round(min(gov_in_ct_sum.min_contact_ratio, gov_out_ct_sum.min_contact_ratio) * 100.0, 1),
            capacity=round(
                (sfd.in_service_min_contact_ratio if dc_ct_in >= dc_ct_out else sfd.out_of_service_min_contact_ratio)
                * 100.0,
                1,
            ),
            unit="%",
            dc_ratio=round(max(dc_ct_in, dc_ct_out), 4),
            is_ok=(
                gov_in_ct_sum.min_contact_ratio >= sfd.in_service_min_contact_ratio - 1e-6
                and gov_out_ct_sum.min_contact_ratio >= sfd.out_of_service_min_contact_ratio - 1e-6
            ),
            governing_combo=(
                f"{gov_in_ct_sum.combo_name} ({gov_in_ct_sum.min_contact_angle_deg:.0f}°)"
                if dc_ct_in >= dc_ct_out
                else f"{gov_out_ct_sum.combo_name} ({gov_out_ct_sum.min_contact_angle_deg:.0f}°)"
            ),
            note=f"가동 {gov_in_ct_sum.min_contact_ratio*100:.1f}% / 비가동 {gov_out_ct_sum.min_contact_ratio*100:.1f}%",
        ),
        CheckItemResult(
            code="SPREAD_SLIDING",
            name="활동 안정성 (FS_sl ≥ 1.5, μ·V/H)",
            category="pile",
            demand=round(sfd.min_fs_sliding, 2),
            capacity=round(gov_sl_sum.min_fs_sliding, 2),
            unit="FS",
            dc_ratio=round(dc_sliding, 4),
            is_ok=(gov_sl_sum.min_fs_sliding >= sfd.min_fs_sliding - 1e-6),
            governing_combo=gov_sl_sum.combo_name,
            note=f"마찰계수 μ={soil.friction_coeff_mu:.2f} (전면 수동토압 미고려 보수)",
        ),
        CheckItemResult(
            code="CAP_MAST_PUNCHING",
            name="마스트 2방향 뚫림전단 (KDS 14 20 22)",
            category="pile_cap",
            demand=round(cap_res.mast_punching_vu_MPa, 4),
            capacity=round(cap_res.mast_punching_phi_vc_MPa, 4),
            unit="MPa",
            dc_ratio=round(dc_punch, 4),
            is_ok=(dc_punch <= 1.0),
            governing_combo=cap_res.mast_punching_combo,
            note=f"b0={cap_res.mast_b0_m:.2f}m, d={cap_res.d_bot_m:.2f}m (하부피복 {bot_cov_disp:.0f}mm)",
        ),
        CheckItemResult(
            code="CAP_ONE_WAY_SHEAR",
            name="기초판 1방향 전단 (KDS 14 20 22)",
            category="pile_cap",
            demand=round(cap_res.one_way_governing_Vu_kN, 2),
            capacity=round(cap_res.one_way_governing_phi_Vc_kN, 2),
            unit="kN",
            dc_ratio=round(dc_1way, 4),
            is_ok=(dc_1way <= 1.0),
            governing_combo=cap_res.one_way_combo,
            note=f"마스트 외곽 d={cap_res.d_bot_m:.2f}m 위험단면",
        ),
        CheckItemResult(
            code="CAP_FLEXURE_BOT",
            name="기초판 하부 주철근 휨 강도 (KDS 14 20 20)",
            category="pile_cap",
            demand=round(gov_Mu_bot, 2),
            capacity=round(gov_phiMn_bot, 2),
            unit="kN·m",
            dc_ratio=round(dc_flex_bot, 4),
            is_ok=(dc_flex_bot <= 1.0) and rebar_spec_ok,
            governing_combo=cap_res.flexure_bot_combo,
            note=f"X:{cap_res.rebar_spec_bot_x} / Y:{cap_res.rebar_spec_bot_y}",
        ),
        CheckItemResult(
            code="CAP_FLEXURE_TOP",
            name="기초판 상부 인장근 휨 강도 (들뜸 자중)",
            category="pile_cap",
            demand=round(gov_Mu_top, 2),
            capacity=round(gov_phiMn_top, 2),
            unit="kN·m",
            dc_ratio=round(dc_flex_top, 4),
            is_ok=(dc_flex_top <= 1.0) and rebar_spec_ok,
            governing_combo=cap_res.flexure_top_combo,
            note=f"X:{cap_res.rebar_spec_top_x} / Y:{cap_res.rebar_spec_top_y}",
        ),
        CheckItemResult(
            code="CAP_UNBAL_MOMENT",
            name="불균형모멘트 유효폭 휨 전달 (KDS 14 20 22 4.11.7)",
            category="pile_cap",
            demand=round(cap_res.unbal_Muf_kNm, 2),
            capacity=round(cap_res.unbal_phi_Mn_eff_kNm, 2),
            unit="kN·m",
            dc_ratio=round(dc_unbal, 4),
            is_ok=(dc_unbal <= 1.0),
            governing_combo=cap_res.unbal_combo,
            note=f"γf={cap_res.unbal_gamma_f:.2f}, b_eff={cap_res.unbal_b_eff_m:.2f}m",
        ),
    ]

    # 마스트 편심·회전 시 4개 마스트 모서리가 기초판 내부에 모두 포함되는지 기하 검토
    mx_chk, my_chk = cl.effective_mast_dims_m()
    mast_corners_chk = geometry.mast_corner_coords_xy_m(mx_chk, my_chk)
    if not all(point_in_polygon(cx_m, cy_m, poly_verts) for cx_m, cy_m in mast_corners_chk):
        checks.append(
            CheckItemResult(
                code="CAP_MAST_GEOMETRY",
                name="마스트 기초판 내부 배치 여유 (편심·회전)",
                category="pile_cap",
                demand=1.0,
                capacity=0.0,
                unit="m",
                dc_ratio=9.99,
                is_ok=False,
                governing_combo="기하 배치",
                note="마스트 모서리가 기초판 외곽 경계를 벗어남 — 편심/회전각 축소 또는 기초판 확대 필요",
            )
        )

    failed_reasons = [f"{ck.name} (D/C={ck.dc_ratio:.2f})" for ck in checks if not ck.is_ok]
    is_all_ok = len(failed_reasons) == 0
    max_dc = max((ck.dc_ratio for ck in checks), default=0.0)

    if is_all_ok:
        summary_text = (
            f"지내력기초 {geometry.cap_width_x_m:.2f}×{geometry.cap_width_y_m:.2f}×{geometry.cap_thickness_m:.2f} m "
            f"(허용지내력 {soil.allowable_bearing_kPa:,.0f} kN/m²) 구성으로 360° 접지압·전도·활동 및 "
            f"KDS 기초판 전단·휨 강도를 모두 만족합니다 (최대 D/C = {max_dc:.3f})."
        )
    else:
        summary_text = (
            f"지내력기초 {geometry.cap_width_x_m:.2f}×{geometry.cap_width_y_m:.2f}×{geometry.cap_thickness_m:.2f} m "
            f"검토 결과 기준 초과: {' / '.join(failed_reasons[:3])}."
        )

    return SpreadFootingEvaluation(
        soil=soil,
        geometry=geometry,
        concrete_volume_m3=round(geometry.concrete_volume_m3, 3),
        governing_q_max_kPa=round(gov_q_max, 2) if math.isfinite(gov_q_max) else 99999.0,
        governing_q_angle_deg=gov_q_ang,
        governing_q_combo=gov_q_combo,
        governing_in_service_ecc_m=round(gov_in_ecc_sum.max_ecc_m, 3) if math.isfinite(gov_in_ecc_sum.max_ecc_m) else 999.0,
        governing_in_service_ecc_ratio=round(gov_in_ecc_sum.max_ecc_ratio, 4) if math.isfinite(gov_in_ecc_sum.max_ecc_ratio) else 9.99,
        governing_in_service_fs_ot=round(gov_in_ecc_sum.min_fs_overturning, 2),
        governing_in_service_contact_ratio=round(gov_in_ct_sum.min_contact_ratio, 4),
        governing_in_service_full_compression=gov_in_full,
        governing_out_service_ecc_m=round(gov_out_ecc_sum.max_ecc_m, 3) if math.isfinite(gov_out_ecc_sum.max_ecc_m) else 999.0,
        governing_out_service_ecc_ratio=round(gov_out_ecc_sum.max_ecc_ratio, 4) if math.isfinite(gov_out_ecc_sum.max_ecc_ratio) else 9.99,
        governing_out_service_fs_ot=round(gov_out_ecc_sum.min_fs_overturning, 2),
        governing_out_service_contact_ratio=round(gov_out_ct_sum.min_contact_ratio, 4),
        governing_fs_sliding=round(gov_sl_sum.min_fs_sliding, 2),
        governing_q_grid_kPa=gov_q_grid_2d,
        grid_divisions=n_div,
        service_combos=service_combos,
        ultimate_combos=ultimate_combos,
        cap_result=cap_res,
        checks=checks,
        is_all_ok=is_all_ok,
        max_dc_ratio=round(max_dc, 4),
        failed_reasons=failed_reasons,
        summary_text=summary_text,
    )


def run_spread_auto_optimization(
    design_input: AutoDesignInput,
    soil: SpreadSoilConfig,
    constants: DesignConstants | None = None,
) -> SpreadOptimizationResult:
    """지내력기초 자동 최적 치수 탐색 (현장 표준규격 7종 우선 → 백업 정사각형 그리드 탐색, Top 3 반환)."""
    consts = constants or load_design_constants()
    rules = consts.optimization_rules
    dc = design_input.design_constraints
    mx_m, my_m = design_input.crane_loads.effective_mast_dims_m()
    min_width_m = max(4.0, max(mx_m, my_m) + 1.0)
    max_width_m = float(dc.max_cap_width_m)
    min_h_m = float(dc.min_cap_thickness_m)
    max_h_m = float(dc.max_cap_thickness_m)
    dc_limit = float(rules.max_recommended_dc_ratio)

    # 1) 후보 치수 목록 생성: (is_preferred_standard, width_m, thickness_m)
    candidate_dims: list[tuple[bool, float, float]] = []
    seen_keys: set[tuple[float, float]] = set()
    geom_filtered = 0

    for spec in rules.preferred_standard_caps:
        w = round(float(spec.width_m), 2)
        h = round(float(spec.thickness_m), 2)
        if w < min_width_m or w > max_width_m + 1e-6:
            geom_filtered += 1
            continue
        if h < min_h_m - 1e-6 or h > max_h_m + 1e-6:
            geom_filtered += 1
            continue
        seen_keys.add((w, h))
        candidate_dims.append((True, w, h))

    # 백업 정사각형 그리드 (0.2m 폭 간격 × 표준 두께, 강체 형상비 4.0 ≤ B/H ≤ 6.0)
    w_start = max(min_width_m, 5.0)
    w_vals = []
    cur_w = math.ceil(w_start / 0.2) * 0.2
    while cur_w <= max_width_m + 1e-6:
        w_vals.append(round(cur_w, 2))
        cur_w += 0.2

    h_vals = sorted(
        {
            round(float(h), 2)
            for h in rules.standard_cap_thicknesses_m
            if min_h_m - 1e-6 <= h <= max_h_m + 1e-6
        }
    )
    if not h_vals:
        h_vals = [round(min_h_m, 2)]

    for w in w_vals:
        for h in h_vals:
            if (w, h) in seen_keys:
                continue
            ratio = w / max(h, 1e-6)
            if not (rules.min_cap_width_to_thickness_ratio - 1e-6 <= ratio <= rules.max_cap_width_to_thickness_ratio + 1e-6):
                geom_filtered += 1
                continue
            seen_keys.add((w, h))
            candidate_dims.append((False, w, h))

    total_explored = len(candidate_dims) + geom_filtered
    passed_fast: list[tuple[bool, float, float, float, SpreadFootingEvaluation]] = []
    fail_counter: dict[str, int] = {}

    for is_pref, w, h in candidate_dims:
        geom = SpreadFootingGeometry(cap_width_x_m=w, cap_width_y_m=w, cap_thickness_m=h)
        ev_fast = evaluate_spread_footing(
            design_input=design_input,
            soil=soil,
            geometry=geom,
            constants=consts,
            fast_mode=True,
        )
        if ev_fast.is_all_ok and ev_fast.max_dc_ratio <= dc_limit:
            passed_fast.append((is_pref, geom.concrete_volume_m3, w, ev_fast.max_dc_ratio, ev_fast))
        else:
            for ck in ev_fast.checks:
                if not ck.is_ok:
                    fail_counter[ck.name] = fail_counter.get(ck.name, 0) + 1

    # D/C < 0.95 통과안이 없으면 D/C ≤ 1.0 통과안으로 완화
    if not passed_fast:
        for is_pref, w, h in candidate_dims:
            geom = SpreadFootingGeometry(cap_width_x_m=w, cap_width_y_m=w, cap_thickness_m=h)
            ev_fast = evaluate_spread_footing(
                design_input=design_input,
                soil=soil,
                geometry=geom,
                constants=consts,
                fast_mode=True,
            )
            if ev_fast.is_all_ok:
                passed_fast.append((is_pref, geom.concrete_volume_m3, w, ev_fast.max_dc_ratio, ev_fast))

    # 정렬: 표준규격 우선 → 최소 체적 → 최소 폭 → 최소 D/C
    passed_fast.sort(key=lambda item: (0 if item[0] else 1, round(item[1], 3), item[2], item[3]))

    # 상위 후보 최대 10건을 정밀(24×24 격자, 5° 간격) 재평가 후 최종 Top 3 확정
    refined_ok: list[tuple[bool, SpreadFootingEvaluation]] = []
    for is_pref, _vol, _w, _dc, ev_f in passed_fast[:10]:
        ev_full = evaluate_spread_footing(
            design_input=design_input,
            soil=soil,
            geometry=ev_f.geometry,
            constants=consts,
            fast_mode=False,
        )
        if ev_full.is_all_ok:
            refined_ok.append((is_pref, ev_full))
        if len(refined_ok) >= 3:
            break

    top_designs: list[SpreadFootingEvaluation] = []
    for idx_r, (_, ev_full) in enumerate(refined_ok[:3], start=1):
        top_designs.append(ev_full.model_copy(update={"rank": idx_r}))

    if top_designs:
        bottleneck = ""
        recommendations: list[str] = []
    else:
        top_fail = max(fail_counter.items(), key=lambda x: x[1])[0] if fail_counter else "기초판 치수 제약"
        bottleneck = (
            f"현재 지반 허용지내력({soil.allowable_bearing_kPa:,.0f} kN/m²) 및 최대 기초판 폭({max_width_m:.1f} m) "
            f"범위 내에서 전 항목을 만족하는 지내력기초안이 없습니다. (주요 지배 항목: {top_fail})"
        )
        recommendations = [
            f"최대 기초판 폭(현재 {max_width_m:.1f} m) 또는 최대 두께(현재 {max_h_m:.1f} m)를 확대하여 접지압·전도 편심을 저감하십시오.",
            f"지반조사보고서 재확인 또는 치환·지반개량으로 허용지내력(현재 {soil.allowable_bearing_kPa:,.0f} kN/m²) 확보 여부를 검토하십시오.",
            "지내력기초 적용이 곤란한 연약지반·대형 타워크레인 조건이라면 상단에서 **[🔩 PHC 말뚝기초]** 모드로 전환하여 검토하십시오.",
        ]

    return SpreadOptimizationResult(
        total_candidates_explored=total_explored,
        geometry_filtered_count=geom_filtered,
        structural_evaluated_count=len(candidate_dims),
        passed_count=len(passed_fast),
        top_designs=top_designs,
        bottleneck_summary=bottleneck,
        relaxation_recommendations=recommendations,
    )
