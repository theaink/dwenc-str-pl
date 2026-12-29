"""Single-design 360-degree slewing pile reaction solver and KDS 14 20 / 11 50 structural checker."""

from __future__ import annotations

import math

import numpy as np

from modules.tower_crane_pile.engine.constants import DesignConstants, LoadFactorSet, load_design_constants
from modules.tower_crane_pile.engine.pile_fem import scale_pile_fem_result, solve_pile_lateral_fem
from modules.tower_crane_pile.models.schemas import (
    AngleReactionState,
    AutoDesignInput,
    CandidatePile,
    CheckItemResult,
    ComboReactionSummary,
    CraneLoadCase,
    DesignGeometry,
    PileCapDesignResult,
    PileFEMResult,
    SingleDesignEvaluation,
    SoilProfile,
    point_in_polygon,
    point_to_polygon_edge_dist,
    polygon_slice_width_at_x,
    polygon_slice_width_at_y,
)


def resolve_allowable_lateral_disp_mm(
    design_input: AutoDesignInput,
    pile: CandidatePile,
    constants: DesignConstants | None = None,
) -> tuple[float, str]:
    """Return (allowable_disp_mm, label_note).

    When user does not specify an override, applies KDS 11 50 15 conservative service limit:
    min(0.01 * D, 15.0 mm) -> 5.0 mm for D500, 6.0 mm for D600.
    """
    consts = constants or load_design_constants()
    override = design_input.design_constraints.allowable_lateral_disp_mm
    if override is not None:
        return float(override), "사용자 지정"
    ratio = consts.analysis_options.kds_conservative_disp_ratio_D
    cap_mm = consts.analysis_options.kds_conservative_disp_cap_mm
    val_mm = min(pile.diameter_m * 1000.0 * ratio, cap_mm)
    return round(val_mm, 3), f"KDS 보수기준 min({ratio * 100:.0f}%D, {cap_mm:.0f}mm)"


def generate_slewing_angles_deg(
    step_deg: float = 5.0,
    mandatory_angles_deg: list[float] | None = None,
) -> list[float]:
    """Generate sorted slewing angles in [0, 360) always including 0/45/90/... mandatory angles."""
    if step_deg <= 0.0:
        raise ValueError("rotation_step_deg는 0보다 커야 합니다.")
    n_steps = int(math.ceil(360.0 / step_deg))
    angles = {round((i * step_deg) % 360.0, 6) for i in range(n_steps)}
    for req in mandatory_angles_deg or [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]:
        angles.add(round(req % 360.0, 6))
    return sorted(angles)


def compute_cap_weight_and_buoyancy(
    geometry: DesignGeometry,
    soil_profile: SoilProfile,
    constants: DesignConstants,
    apply_buoyancy_override: bool | None = None,
) -> tuple[float, float]:
    """Compute unfactored pile-cap self-weight W_cap (kN) and hydrostatic buoyancy U_buoy (kN)."""
    vol = geometry.concrete_volume_m3
    W_cap = vol * constants.material_constants.gamma_concrete_kN_m3

    use_buoyancy = (
        soil_profile.apply_buoyancy if apply_buoyancy_override is None else apply_buoyancy_override
    )
    if not use_buoyancy:
        return W_cap, 0.0

    submerged_h = max(0.0, geometry.cap_thickness_m - soil_profile.groundwater_depth_from_cap_top_m)
    U_buoy = (
        geometry.cap_area_m2
        * submerged_h
        * constants.material_constants.gamma_water_kN_m3
    )
    return W_cap, U_buoy


def _compute_combo_reactions_fast(
    combo_name: str,
    load_state: str,
    is_ultimate: bool,
    factors: LoadFactorSet,
    crane_case: CraneLoadCase,
    is_input_factored: bool,
    geometry: DesignGeometry,
    soil_profile: SoilProfile,
    constants: DesignConstants,
    angles_deg: list[float],
    apply_buoyancy_override: bool | None = None,
    include_h_cap_moment_override: bool | None = None,
    store_angle_states: bool = True,
) -> tuple[ComboReactionSummary, np.ndarray]:
    """Vectorized 360-degree reaction solver returning (ComboReactionSummary, N_mat[n_angles, n_piles])."""
    W_cap, U_buoy = compute_cap_weight_and_buoyancy(
        geometry=geometry,
        soil_profile=soil_profile,
        constants=constants,
        apply_buoyancy_override=apply_buoyancy_override,
    )

    if not is_input_factored:
        f_P, f_H, f_M, f_T = factors.crane_P, factors.crane_H, factors.crane_M, factors.crane_T
    else:
        if is_ultimate:
            f_P = f_H = f_M = f_T = 1.0
        else:
            div = (
                constants.factored_input_conversion.out_of_service_divisor
                if load_state == "out_of_service"
                else constants.factored_input_conversion.in_service_divisor
            )
            f_P = factors.crane_P / div
            f_H = factors.crane_H / div
            f_M = factors.crane_M / div
            f_T = factors.crane_T / div

    P_crane_f = f_P * crane_case.P_vertical_kN
    W_cap_f = factors.dead_cap * W_cap
    U_buoy_f = factors.buoyancy * U_buoy

    # 인접 건물 기둥 추가 축하중 (일체화 기초):
    # - 압축·극한 조합(dead_cap >= 1.0): 골조 하중 동시 작용 반영 (압축 불리측 포락)
    # - 인발 검토 조합(dead_cap < 1.0, 예: 0.9D): 시공 초기 기둥 미시공(P_col=0) 가정 (인발 불리측 포락)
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

    P_total = P_crane_f + W_cap_f - U_buoy_f + P_extra_f

    H_f = f_H * abs(crane_case.H_horizontal_kN)
    # Over 360-deg full slewing, signed counter-jib M (e.g. -31.91 tm at 85 deg) has magnitude |M|
    M_crane_f = f_M * abs(crane_case.M_overturning_kNm)
    include_h_moment = (
        constants.analysis_options.include_H_times_Hcap_moment
        if include_h_cap_moment_override is None
        else include_h_cap_moment_override
    )
    M_total = M_crane_f + (H_f * geometry.cap_thickness_m if include_h_moment else 0.0)
    T_f = f_T * abs(crane_case.T_torsion_kNm)

    coords = geometry.coordinates
    n = len(coords)
    if n < 3:
        raise ValueError("강체 기초판 3차원 평형을 위해 최소 3본 이상의 말뚝이 필요합니다.")

    xs = np.array([c.x_m for c in coords], dtype=float)
    ys = np.array([c.y_m for c in coords], dtype=float)
    pile_ids = [c.id for c in coords]

    for i in range(n):
        for j in range(i + 1, n):
            if math.hypot(float(xs[i] - xs[j]), float(ys[i] - ys[j])) < 1e-4:
                raise ValueError(
                    f"말뚝 #{pile_ids[i]}와 #{pile_ids[j]}의 좌표가 동일합니다. 각 말뚝은 서로 다른 위치에 배치해야 합니다."
                )

    x_bar = float(np.mean(xs))
    y_bar = float(np.mean(ys))
    dx = xs - x_bar
    dy = ys - y_bar

    I_xx = float(np.sum(dx * dx))
    I_yy = float(np.sum(dy * dy))
    I_xy = float(np.sum(dx * dy))
    det_I = I_xx * I_yy - I_xy * I_xy
    if det_I <= 1e-12:
        raise ValueError("말뚝 배치가 일직선(Collinear) 상에 있어 전도모멘트 저항이 불가능합니다.")

    J_p = I_xx + I_yy

    ang_arr = np.asarray(angles_deg, dtype=float)
    rad_arr = np.radians(ang_arr)
    cos_t = np.cos(rad_arr)
    sin_t = np.sin(rad_arr)

    cap_cx, cap_cy = geometry.cap_centroid_xy_m
    rhs_x = M_total * cos_t - P_total * x_bar + (W_cap_f - U_buoy_f) * cap_cx + Mx_extra_f
    rhs_y = M_total * sin_t - P_total * y_bar + (W_cap_f - U_buoy_f) * cap_cy + My_extra_f
    beta_x = (I_yy * rhs_x - I_xy * rhs_y) / det_I
    beta_y = (-I_xy * rhs_x + I_xx * rhs_y) / det_I

    N_mat = (P_total / n) + beta_x[:, None] * dx[None, :] + beta_y[:, None] * dy[None, :]

    flat_max_n = int(np.argmax(N_mat))
    a_max_n, p_max_n = divmod(flat_max_n, n)
    max_comp = float(N_mat[a_max_n, p_max_n])
    max_comp_angle = angles_deg[a_max_n]
    max_comp_pile = pile_ids[p_max_n]

    flat_min_n = int(np.argmin(N_mat))
    a_min_n, p_min_n = divmod(flat_min_n, n)
    min_axial = float(N_mat[a_min_n, p_min_n])
    min_axial_angle = angles_deg[a_min_n]
    min_axial_pile = pile_ids[p_min_n]

    Hx_total = H_f * cos_t
    Hy_total = H_f * sin_t

    torsion_signs = (1.0, -1.0) if abs(T_f) > 1e-12 else (1.0,)
    max_horiz = -float("inf")
    max_horiz_angle = 0.0
    max_horiz_pile = pile_ids[0]

    pos_hx_mat = np.zeros_like(N_mat)
    pos_hy_mat = np.zeros_like(N_mat)
    pos_hmag_mat = np.zeros_like(N_mat)

    for idx_s, t_sign in enumerate(torsion_signs):
        T_eff = (t_sign * T_f) - (x_bar * Hy_total - y_bar * Hx_total)
        hx_mat = (Hx_total[:, None] / n) - (T_eff[:, None] / J_p) * dy[None, :]
        hy_mat = (Hy_total[:, None] / n) + (T_eff[:, None] / J_p) * dx[None, :]
        h_mag_mat = np.hypot(hx_mat, hy_mat)

        flat_max_h = int(np.argmax(h_mag_mat))
        a_h, p_h = divmod(flat_max_h, n)
        val_h = float(h_mag_mat[a_h, p_h])
        if val_h > max_horiz:
            max_horiz = val_h
            max_horiz_angle = angles_deg[a_h]
            max_horiz_pile = pile_ids[p_h]

        if idx_s == 0:
            pos_hx_mat = hx_mat
            pos_hy_mat = hy_mat
            pos_hmag_mat = h_mag_mat

    angle_states: list[AngleReactionState] = []
    if store_angle_states:
        n_list = N_mat.tolist()
        hx_list = pos_hx_mat.tolist()
        hy_list = pos_hy_mat.tolist()
        hm_list = pos_hmag_mat.tolist()
        angle_states = [
            AngleReactionState(
                angle_deg=angles_deg[i],
                torsion_sign=1.0,
                axial_forces_kN=n_list[i],
                horiz_fx_kN=hx_list[i],
                horiz_fy_kN=hy_list[i],
                horiz_mag_kN=hm_list[i],
            )
            for i in range(len(angles_deg))
        ]

    summary = ComboReactionSummary(
        combo_name=combo_name,
        load_state=load_state,
        is_ultimate=is_ultimate,
        P_crane_factored_kN=P_crane_f,
        W_cap_factored_kN=W_cap_f,
        U_buoy_factored_kN=U_buoy_f,
        P_total_kN=P_total,
        H_factored_kN=H_f,
        M_crane_factored_kNm=M_crane_f,
        M_total_at_cap_bottom_kNm=M_total,
        T_factored_kNm=T_f,
        max_compression_kN=max_comp,
        max_compression_angle_deg=max_comp_angle,
        max_compression_pile_id=max_comp_pile,
        min_axial_kN=min_axial,
        max_uplift_kN=max(0.0, -min_axial),
        max_uplift_angle_deg=min_axial_angle,
        max_uplift_pile_id=min_axial_pile,
        max_horizontal_kN=max_horiz,
        max_horizontal_angle_deg=max_horiz_angle,
        max_horizontal_pile_id=max_horiz_pile,
        angle_states=angle_states,
    )
    return summary, N_mat


def compute_combo_reactions(
    combo_name: str,
    load_state: str,
    is_ultimate: bool,
    factors: LoadFactorSet,
    crane_case: CraneLoadCase,
    is_input_factored: bool,
    geometry: DesignGeometry,
    soil_profile: SoilProfile,
    constants: DesignConstants,
    angles_deg: list[float] | None = None,
    apply_buoyancy_override: bool | None = None,
    include_h_cap_moment_override: bool | None = None,
    store_angle_states: bool = True,
) -> ComboReactionSummary:
    """Compute 360-degree pile axial forces and vector horizontal shears under rigid pile-cap theory."""
    if angles_deg is None:
        angles_deg = generate_slewing_angles_deg(
            step_deg=constants.analysis_options.rotation_step_deg,
            mandatory_angles_deg=constants.optimization_rules.mandatory_angles_deg,
        )
    summary, _ = _compute_combo_reactions_fast(
        combo_name=combo_name,
        load_state=load_state,
        is_ultimate=is_ultimate,
        factors=factors,
        crane_case=crane_case,
        is_input_factored=is_input_factored,
        geometry=geometry,
        soil_profile=soil_profile,
        constants=constants,
        angles_deg=angles_deg,
        apply_buoyancy_override=apply_buoyancy_override,
        include_h_cap_moment_override=include_h_cap_moment_override,
        store_angle_states=store_angle_states,
    )
    return summary


def _kds_two_way_vc_MPa(
    fck_MPa: float,
    beta_ratio: float,
    alpha_s: float,
    d_m: float,
    b0_m: float,
    constants: DesignConstants,
    rho_avg: float = 0.005,
) -> float:
    """KDS 14 20 22 (4.11.2 (2), 식 4.11-1~4.11-8 & 4.11.2 (5)) 2방향 뚫림전단 공칭전단응력 vc (MPa)."""
    lam = constants.material_constants.concrete_lambda
    pcd = constants.pile_cap_design
    d_mm = max(d_m * 1000.0, 1.0)
    k_s = min(pcd.kds22_ks_max, max(pcd.kds22_ks_min, (300.0 / d_mm) ** 0.25))
    k_bo = min(
        pcd.kds22_kbo_max,
        4.0 / math.sqrt(max(alpha_s * (b0_m / max(d_m, 1e-6)), 1e-9)),
    )
    f_te = 0.2 * math.sqrt(fck_MPa)
    f_cc = (2.0 / 3.0) * fck_MPa
    cot_psi = math.sqrt(f_te * (f_te + f_cc)) / max(f_te, 1e-9)
    rho_eff = min(pcd.kds22_rho_max, max(pcd.kds22_rho_min, rho_avg))
    cu_over_d = 25.0 * math.sqrt(rho_eff / fck_MPa) - 300.0 * (rho_eff / fck_MPa)
    vc_eq = lam * k_s * k_bo * f_te * cot_psi * cu_over_d
    vc_cap = 0.58 * fck_MPa * cu_over_d
    return min(vc_eq, vc_cap)


_KDS_STRESS_BLOCK_TABLE: tuple[tuple[float, float, float, float], ...] = (
    # (fck_MPa, eps_cu, eta, beta1) — KDS 14 20 20 표 4.1-2 등가직사각형 응력분포 변수
    (40.0, 0.0033, 1.00, 0.80),
    (50.0, 0.0032, 0.97, 0.80),
    (60.0, 0.0031, 0.95, 0.76),
    (70.0, 0.0030, 0.91, 0.74),
    (80.0, 0.0029, 0.87, 0.72),
    (90.0, 0.0028, 0.84, 0.70),
)


def _kds_stress_block_params(fck_MPa: float) -> tuple[float, float, float]:
    """KDS 14 20 20 표 4.1-2 (eps_cu, eta, beta1) 반환 (40~90 MPa 선형보간)."""
    if fck_MPa <= _KDS_STRESS_BLOCK_TABLE[0][0]:
        _, eps_cu, eta, beta1 = _KDS_STRESS_BLOCK_TABLE[0]
        return eps_cu, eta, beta1
    if fck_MPa >= _KDS_STRESS_BLOCK_TABLE[-1][0]:
        _, eps_cu, eta, beta1 = _KDS_STRESS_BLOCK_TABLE[-1]
        return eps_cu, eta, beta1
    for i in range(len(_KDS_STRESS_BLOCK_TABLE) - 1):
        f0, e0, n0, b0 = _KDS_STRESS_BLOCK_TABLE[i]
        f1, e1, n1, b1 = _KDS_STRESS_BLOCK_TABLE[i + 1]
        if f0 <= fck_MPa <= f1:
            t = (fck_MPa - f0) / (f1 - f0)
            return e0 + t * (e1 - e0), n0 + t * (n1 - n0), b0 + t * (b1 - b0)
    return 0.0033, 1.00, 0.80


def _kds_beta1(fck_MPa: float) -> float:
    """KDS 14 20 20 표 4.1-2 등가직사각형 응력블록 계수 beta_1."""
    return _kds_stress_block_params(fck_MPa)[2]


_KS_REBAR_NOMINAL_AREA_MM2: dict[int, float] = {
    10: 71.33,
    13: 126.7,
    16: 198.6,
    19: 286.5,
    22: 387.1,
    25: 506.7,
    29: 642.4,
    32: 794.2,
    35: 956.6,
}


def _rebar_nominal_area_mm2(dia_mm: int) -> float:
    """Return KS D 3504 nominal deformed bar cross-sectional area (mm²)."""
    return _KS_REBAR_NOMINAL_AREA_MM2.get(int(dia_mm), math.pi * (dia_mm**2) / 4.0)


def _kds_total_shrinkage_temp_as_per_m(
    cap_thickness_m: float,
    fy_MPa: float,
    constants: DesignConstants,
) -> float:
    """KDS 14 20 50 (4.6.2 (1)~(2)) 단위 폭 m당 총 수축·온도철근 단면적(mm²/m, 상한 1,800)."""
    pcd = constants.pile_cap_design
    rho_total = pcd.min_shrinkage_temp_rho_total_fy400 * min(1.0, 400.0 / fy_MPa)
    rho_total = max(rho_total, pcd.min_shrinkage_temp_rho_total_floor)
    return min(
        rho_total * 1000.0 * (cap_thickness_m * 1000.0),
        pcd.max_shrinkage_temp_as_total_mm2_per_m,
    )


def _kds_flexural_capacity_per_m_kNm(
    as_per_m_mm2: float,
    d_m: float,
    fck_MPa: float,
    fy_MPa: float,
    phi_b: float,
) -> float:
    """단위 폭(1m)당 배근 철근량 As(mm²/m)의 설계휨강도 φMn (kN·m/m, KDS 14 20 20 표 4.1-2 반영)."""
    if as_per_m_mm2 <= 1e-6 or d_m <= 1e-6:
        return 0.0
    _, eta, _ = _kds_stress_block_params(fck_MPa)
    f_c_eff = 0.85 * eta * fck_MPa
    d_mm = d_m * 1000.0
    a_mm = (as_per_m_mm2 * fy_MPa) / (f_c_eff * 1000.0)
    if a_mm >= d_mm:
        a_mm = 0.75 * d_mm
    return phi_b * as_per_m_mm2 * fy_MPa * (d_mm - 0.5 * a_mm) * 1e-6


def _extract_provided_as_per_m(spec: str, fallback_mm2_per_m: float) -> float:
    """배근 문자열(예: 'D22@200 (1,936 mm²/m)')에서 실제 배근량(mm²/m)을 추출."""
    if "(" in spec and "mm²/m" in spec:
        try:
            inner = spec.split("(", 1)[1].split("mm²/m", 1)[0]
            num_token = inner.split("<", 1)[0].strip().replace(",", "")
            val = float(num_token)
            if val >= 0.0:
                return val
        except ValueError:
            pass
    return max(0.0, fallback_mm2_per_m)


def _extract_bar_dia_mm(spec: str) -> int | None:
    """배근 문자열(예: 'D13@300 (422 mm²/m)', '2단 D25@150 (...)')에서 철근 직경(mm)을 추출."""
    txt = str(spec or "").upper()
    idx = txt.find("D")
    while idx != -1:
        j = idx + 1
        digits = []
        while j < len(txt) and txt[j].isdigit():
            digits.append(txt[j])
            j += 1
        if digits and j < len(txt) and txt[j] == "@":
            return int("".join(digits))
        idx = txt.find("D", idx + 1)
    return None


def _resolve_fy_small_MPa(
    fy_main_MPa: float,
    fy_small_override: float | None,
    constants: DesignConstants,
) -> float:
    """D13 이하(D10, D13) 철근 항복강도 반환 (기본 500 MPa, 주근 fy 이하로 상한 제한)."""
    if fy_small_override is not None:
        return float(fy_small_override)
    return min(float(constants.pile_cap_design.default_fy_small_MPa), float(fy_main_MPa))


def _resolve_fy_for_bar_dia(
    dia_mm: int,
    fy_main_MPa: float,
    fy_small_MPa: float,
    constants: DesignConstants,
) -> float:
    """철근 직경별 항복강도 반환 (D10·D13 -> fy_small_MPa=500 MPa, D16 이상 -> fy_main_MPa=600 MPa)."""
    if int(dia_mm) <= int(constants.pile_cap_design.small_rebar_max_dia_mm):
        return float(fy_small_MPa)
    return float(fy_main_MPa)


def _resolve_fy_for_spec(
    spec: str,
    fy_main_MPa: float,
    fy_small_MPa: float,
    constants: DesignConstants,
) -> float:
    """배근 문자열의 철근 직경에 따른 실제 항복강도(MPa) 반환."""
    dia = _extract_bar_dia_mm(spec)
    if dia is None:
        return float(fy_main_MPa)
    return _resolve_fy_for_bar_dia(dia, fy_main_MPa, fy_small_MPa, constants)


def _solve_flexural_reinforcement(
    Mu_kNm: float,
    width_m: float,
    d_m: float,
    cap_thickness_m: float,
    fck_MPa: float,
    fy_MPa: float,
    constants: DesignConstants,
    *,
    is_top_face: bool = False,
    top_rebar_mode: str = "slab_d13_300",
    fy_small_MPa: float | None = None,
) -> tuple[float, float, float, float, str, bool]:
    """Return (phi_Mn_max_kNm, As_req_mm2, As_min_face_mm2, As_design_mm2, rebar_spec, rebar_ok).

    - 규격별 항복강도 구분: D10·D13은 fy_small_MPa(기본 500 MPa), D16 이상은 fy_MPa(기본 600 MPa) 적용.
    - 하부 주철근(is_top_face=False): KDS 14 20 50 (4.6.2) 수축·온도철근 총량 100%(상한 1,800 mm²/m)와
      하부 휨 소요량 중 큰 값으로 배근 (표기: D22@200 등).
    - 상부 인장철근(is_top_face=True): 내수압슬래브 연동(기본 D13@300, 선택 D10@300) 또는
      표준 간격(@300/@200) 자동 최소 배근으로 산정하며 소요량 초과 시 자동 보강.
    """
    phi_b = constants.strength_reduction_factors.flexure_tension_controlled
    mat = constants.material_constants
    pcd = constants.pile_cap_design
    fy_sm = _resolve_fy_small_MPa(fy_MPa, fy_small_MPa, constants)

    eps_cu, eta, beta1 = _kds_stress_block_params(fck_MPa)
    f_c_eff = 0.85 * eta * fck_MPa

    def _calc_for_fy(fy_val: float) -> tuple[float, float, float, float, float]:
        eps_y = fy_val / mat.es_rebar_MPa
        # KDS 14 20 20 (4.1.2 (5)): 휨부재 최소 허용 순인장변형률 (fy<=400: 0.004, fy>400: 2*eps_y)
        eps_t_min = max(mat.min_net_tensile_strain, 2.0 * eps_y)
        c_max_m = (eps_cu / (eps_cu + eps_t_min)) * d_m
        a_max_m = beta1 * c_max_m
        phi_Mn_max = phi_b * f_c_eff * width_m * a_max_m * (d_m - 0.5 * a_max_m) * 1000.0

        if is_top_face:
            as_min_face_per_m = 0.0
        else:
            as_total_per_m = _kds_total_shrinkage_temp_as_per_m(cap_thickness_m, fy_val, constants)
            as_min_face_per_m = as_total_per_m * pcd.face_share_of_total_min_rho
        as_min_face = as_min_face_per_m * width_m

        if Mu_kNm <= 1e-6:
            as_req = 0.0
        else:
            Rn_MPa = (Mu_kNm / 1000.0) / (phi_b * width_m * (d_m**2))
            term = 1.0 - (2.0 * Rn_MPa) / f_c_eff
            if term <= 0.0:
                as_req = (f_c_eff * (width_m * 1000.0) * (a_max_m * 1000.0) / fy_val) * 2.0
            else:
                as_req = (
                    (f_c_eff * (width_m * 1000.0) * (d_m * 1000.0))
                    / fy_val
                    * (1.0 - math.sqrt(term))
                )
        as_des = max(as_req, as_min_face)
        return phi_Mn_max, as_req, as_min_face, as_des, as_des / max(width_m, 1e-6)

    def _req_per_m_for_dia(dia_mm: int) -> float:
        fy_bar = _resolve_fy_for_bar_dia(dia_mm, fy_MPa, fy_sm, constants)
        return _calc_for_fy(fy_bar)[4]

    phi_Mn_max_main, As_req_main, As_min_main, As_des_main, As_per_m_main = _calc_for_fy(fy_MPa)

    if is_top_face and top_rebar_mode == "auto_min" and As_per_m_main <= 1e-6:
        phi_Mn_sm = _calc_for_fy(fy_sm)[0]
        return phi_Mn_sm, 0.0, 0.0, 0.0, "배근 불필요 (인발 없음)", True

    chosen_spec = ""
    chosen_dia: int | None = None
    rebar_ok = True
    candidates = pcd.top_rebar_candidates_mm if is_top_face else pcd.rebar_candidates_mm

    if is_top_face:
        # (1) 내수압슬래브 연동 기준 배근 (D13@300 또는 D10@300 — D13 이하 SD500 기준 검토)
        if top_rebar_mode == "slab_d13_300":
            base_prov = _rebar_nominal_area_mm2(13) * (1000.0 / 300.0)
            if _req_per_m_for_dia(13) <= base_prov + 1e-6:
                chosen_spec = f"D13@300 ({base_prov:,.0f} mm²/m)"
                chosen_dia = 13
        elif top_rebar_mode == "slab_d10_300":
            base_prov = _rebar_nominal_area_mm2(10) * (1000.0 / 300.0)
            if _req_per_m_for_dia(10) <= base_prov + 1e-6:
                chosen_spec = f"D10@300 ({base_prov:,.0f} mm²/m)"
                chosen_dia = 10

        # (2) 자동 최소 배근 또는 내수압슬래브 기본 배근 초과 시 현장 표준 간격(@300, @200) 우선 보강
        if not chosen_spec:
            min_dia = 13 if top_rebar_mode == "slab_d13_300" else 10
            top_options: list[tuple[float, int, int]] = []
            for dia in candidates:
                if dia < min_dia:
                    continue
                bar_area = _rebar_nominal_area_mm2(dia)
                req_pm = _req_per_m_for_dia(dia)
                spacings = [300] if dia == 10 else [300, 200]
                for sp in spacings:
                    provided_per_m = bar_area * (1000.0 / sp)
                    if provided_per_m >= req_pm - 1e-6:
                        top_options.append((provided_per_m, -sp, dia))
            if top_options:
                best_prov, neg_sp, best_dia = min(top_options)
                chosen_spec = f"D{best_dia}@{-neg_sp} ({best_prov:,.0f} mm²/m)"
                chosen_dia = best_dia
        if not chosen_spec:
            for dia in candidates:
                if dia < 13:
                    continue
                bar_area = _rebar_nominal_area_mm2(dia)
                req_pm = _req_per_m_for_dia(dia)
                for sp in [150, 125]:
                    provided_per_m = bar_area * (1000.0 / sp)
                    if provided_per_m >= req_pm - 1e-6:
                        chosen_spec = f"D{dia}@{sp} ({provided_per_m:,.0f} mm²/m)"
                        chosen_dia = dia
                        break
                if chosen_spec:
                    break
    else:
        # 하부 주철근: 시공성 우수한 표준 간격(@250, @200)을 먼저 직경 오름차순으로 탐색한 뒤 조밀 간격(@150, @125) 탐색
        for spacing_tier in ([250, 200], [150, 125]):
            for dia in candidates:
                bar_area = _rebar_nominal_area_mm2(dia)
                req_pm = _req_per_m_for_dia(dia)
                for sp in spacing_tier:
                    provided_per_m = bar_area * (1000.0 / sp)
                    if provided_per_m >= req_pm - 1e-6:
                        chosen_spec = f"D{dia}@{sp} ({provided_per_m:,.0f} mm²/m)"
                        chosen_dia = dia
                        break
                if chosen_spec:
                    break
            if chosen_spec:
                break

    # 1단 표준 간격 초과 시 1단 @100/@75 → 2단 배근 순차 탐색 (배근 부족 시 NG 플래그)
    if not chosen_spec:
        for dia in candidates[-2:]:
            bar_area = _rebar_nominal_area_mm2(dia)
            req_pm = _req_per_m_for_dia(dia)
            for sp in [100, 75]:
                provided_per_m = bar_area * (1000.0 / sp)
                if provided_per_m >= req_pm - 1e-6:
                    chosen_spec = f"D{dia}@{sp} ({provided_per_m:,.0f} mm²/m)"
                    chosen_dia = dia
                    break
            if chosen_spec:
                break

    if not chosen_spec:
        for dia in candidates[-3:]:
            bar_area = _rebar_nominal_area_mm2(dia)
            req_pm = _req_per_m_for_dia(dia)
            for sp in [200, 150, 125, 100]:
                provided_per_m = 2.0 * bar_area * (1000.0 / sp)
                if provided_per_m >= req_pm - 1e-6:
                    chosen_spec = f"2단 D{dia}@{sp} ({provided_per_m:,.0f} mm²/m)"
                    chosen_dia = dia
                    break
            if chosen_spec:
                break

    if not chosen_spec:
        dia = candidates[-1]
        chosen_dia = dia
        bar_area = _rebar_nominal_area_mm2(dia)
        req_pm = _req_per_m_for_dia(dia)
        provided_per_m = 2.0 * bar_area * (1000.0 / 100.0)
        rebar_ok = provided_per_m >= req_pm - 1e-6
        chosen_spec = f"2단 D{dia}@100 ({provided_per_m:,.0f} < 필요 {req_pm:,.0f} mm²/m — 배근초과)"

    final_fy = (
        _resolve_fy_for_bar_dia(chosen_dia, fy_MPa, fy_sm, constants)
        if chosen_dia is not None
        else fy_MPa
    )
    phi_Mn_max_kNm, As_req_mm2, As_min_face_mm2, As_design_mm2, _ = _calc_for_fy(final_fy)
    return phi_Mn_max_kNm, As_req_mm2, As_min_face_mm2, As_design_mm2, chosen_spec, rebar_ok


def evaluate_pile_cap_kds(
    design_input: AutoDesignInput,
    pile: CandidatePile,
    geometry: DesignGeometry,
    ultimate_combos: dict[str, ComboReactionSummary],
    constants: DesignConstants,
    ultimate_N_mats: dict[str, np.ndarray] | None = None,
    angles_deg: list[float] | None = None,
) -> PileCapDesignResult:
    """Perform vectorized KDS 14 20 pile-cap concrete checks under ultimate load combinations."""
    pcd = constants.pile_cap_design
    phi_v = constants.strength_reduction_factors.shear_and_punching
    fck = design_input.design_constraints.fck_MPa
    fy = design_input.design_constraints.fy_MPa
    fy_small = _resolve_fy_small_MPa(fy, design_input.design_constraints.fy_small_MPa, constants)
    W_m = design_input.crane_loads.mast_base_width_m
    Bx = geometry.cap_width_x_m
    By = geometry.cap_width_y_m
    H_cap = geometry.cap_thickness_m
    D = pile.diameter_m

    bot_cov_mm = (
        float(design_input.design_constraints.bottom_cover_mm)
        if design_input.design_constraints.bottom_cover_mm is not None
        else float(pcd.default_bottom_cover_mm)
    )
    top_cov_mm = (
        float(design_input.design_constraints.top_cover_mm)
        if design_input.design_constraints.top_cover_mm is not None
        else float(pcd.default_top_cover_mm)
    )
    d_bot = max(0.10, H_cap - bot_cov_mm / 1000.0)
    d_top = max(0.10, H_cap - top_cov_mm / 1000.0)

    # KDS 14 20 22 후판 전단 크기효과계수 λs = min(1.0, sqrt(2 / (1 + 0.004 * d_mm))) (옵션)
    use_size_eff = design_input.design_constraints.apply_shear_size_effect_lambda_s
    if use_size_eff is None:
        use_size_eff = pcd.apply_shear_size_effect_lambda_s
    lambda_s = min(1.0, math.sqrt(2.0 / (1.0 + 0.004 * (d_bot * 1000.0)))) if use_size_eff else 1.0

    coords = geometry.coordinates
    n_piles = len(coords)
    xs = np.array([c.x_m for c in coords], dtype=float)
    ys = np.array([c.y_m for c in coords], dtype=float)

    c1 = min(Bx, W_m + d_bot)
    c2 = min(By, W_m + d_bot)
    b0_mast = 2.0 * (c1 + c2)

    J_cx = (d_bot * (c1**3)) / 6.0 + (c1 * (d_bot**3)) / 6.0 + (c2 * d_bot * (c1**2)) / 2.0
    J_cy = (d_bot * (c2**3)) / 6.0 + (c2 * (d_bot**3)) / 6.0 + (c1 * d_bot * (c2**2)) / 2.0
    inside_mast_perim = (np.abs(xs) <= 0.5 * c1) & (np.abs(ys) <= 0.5 * c2)
    all_inside_mast = bool(np.all(inside_mast_perim))

    is_poly = geometry.is_irregular_cap
    cap_poly = geometry.resolved_cap_polygon_xy_m
    cap_area = max(geometry.cap_area_m2, 1e-6)

    pile_b0_list: list[float] = []
    pile_alpha_list: list[float] = []
    for i in range(n_piles):
        b0_int = math.pi * (D + d_bot)
        if is_poly:
            edge_d = max(0.0, point_to_polygon_edge_dist(float(xs[i]), float(ys[i]), cap_poly))
            b0_edge = 0.5 * math.pi * (D + d_bot) + 2.0 * edge_d
            b0_corner = 0.25 * math.pi * (D + d_bot) + 2.0 * edge_d
            b0_eff, alpha_eff = min(
                [
                    (b0_int, pcd.kds22_alpha_s_interior),
                    (b0_edge, pcd.kds22_alpha_s_edge),
                    (b0_corner, pcd.kds22_alpha_s_corner),
                ],
                key=lambda item: item[0],
            )
        else:
            ex = max(0.0, 0.5 * Bx - abs(float(xs[i])))
            ey = max(0.0, 0.5 * By - abs(float(ys[i])))
            b0_edge_x = 0.5 * math.pi * (D + d_bot) + 2.0 * ex
            b0_edge_y = 0.5 * math.pi * (D + d_bot) + 2.0 * ey
            b0_corner = 0.25 * math.pi * (D + d_bot) + ex + ey
            b0_eff, alpha_eff = min(
                [
                    (b0_int, pcd.kds22_alpha_s_interior),
                    (b0_edge_x, pcd.kds22_alpha_s_edge),
                    (b0_edge_y, pcd.kds22_alpha_s_edge),
                    (b0_corner, pcd.kds22_alpha_s_corner),
                ],
                key=lambda item: item[0],
            )
        pile_b0_list.append(b0_eff)
        pile_alpha_list.append(alpha_eff)

    x_crit = 0.5 * W_m + d_bot
    y_crit = 0.5 * W_m + d_bot
    x_face = 0.5 * W_m
    y_face = 0.5 * W_m

    if is_poly:
        pos_sx = [w for w in (polygon_slice_width_at_x(cap_poly, x_crit), polygon_slice_width_at_x(cap_poly, -x_crit)) if w > 1e-3]
        pos_sy = [w for w in (polygon_slice_width_at_y(cap_poly, y_crit), polygon_slice_width_at_y(cap_poly, -y_crit)) if w > 1e-3]
        pos_fx = [w for w in (polygon_slice_width_at_x(cap_poly, x_face), polygon_slice_width_at_x(cap_poly, -x_face)) if w > 1e-3]
        pos_fy = [w for w in (polygon_slice_width_at_y(cap_poly, y_face), polygon_slice_width_at_y(cap_poly, -y_face)) if w > 1e-3]
        eff_By_1way = min(By, min(pos_sx)) if pos_sx else By
        eff_Bx_1way = min(Bx, min(pos_sy)) if pos_sy else Bx
        eff_By_flex = min(By, max(W_m, min(pos_fx))) if pos_fx else By
        eff_Bx_flex = min(Bx, max(W_m, min(pos_fy))) if pos_fy else Bx
    else:
        eff_By_1way = By
        eff_Bx_1way = Bx
        eff_By_flex = By
        eff_Bx_flex = Bx

    lam = constants.material_constants.concrete_lambda
    vc_1way_MPa = pcd.one_way_shear_coeff * lam * math.sqrt(fck) * lambda_s
    phi_Vc_1way_x = phi_v * vc_1way_MPa * eff_By_1way * d_bot * 1000.0
    phi_Vc_1way_y = phi_v * vc_1way_MPa * eff_Bx_1way * d_bot * 1000.0

    w_pos_x = np.clip((xs - (x_crit - 0.5 * D)) / max(D, 1e-6), 0.0, 1.0)
    w_neg_x = np.clip((-xs - (x_crit - 0.5 * D)) / max(D, 1e-6), 0.0, 1.0)
    w_pos_y = np.clip((ys - (y_crit - 0.5 * D)) / max(D, 1e-6), 0.0, 1.0)
    w_neg_y = np.clip((-ys - (y_crit - 0.5 * D)) / max(D, 1e-6), 0.0, 1.0)

    arm_pos_x = np.maximum(0.0, xs - x_face)
    arm_neg_x = np.maximum(0.0, -xs - x_face)
    arm_pos_y = np.maximum(0.0, ys - y_face)
    arm_neg_y = np.maximum(0.0, -ys - y_face)
    cant_len_x = max(0.0, 0.5 * Bx - x_face)
    cant_len_y = max(0.0, 0.5 * By - y_face)

    max_mast_vu_MPa = 0.0
    mast_combo_gov = ""
    pile_max_N_comp = np.zeros(n_piles, dtype=float)
    pile_max_combo: list[str] = [""] * n_piles
    max_Vu_1way_x = 0.0
    max_Vu_1way_y = 0.0
    one_way_combo_gov = ""
    max_1way_dc = -1.0
    Mu_bot_x = 0.0
    Mu_bot_y = 0.0
    Mu_top_x = 0.0
    Mu_top_y = 0.0
    flex_bot_combo = ""
    flex_top_combo = ""

    for c_name, summary in ultimate_combos.items():
        if ultimate_N_mats is not None and c_name in ultimate_N_mats and angles_deg is not None:
            N_mat = ultimate_N_mats[c_name]
            angs = angles_deg
        else:
            angs = [st.angle_deg for st in summary.angle_states]
            N_mat = np.asarray([st.axial_forces_kN for st in summary.angle_states], dtype=float)

        rad_arr = np.radians(np.asarray(angs, dtype=float))
        N_comp = np.maximum(0.0, N_mat)

        q_net_kPa = (summary.W_cap_factored_kN - summary.U_buoy_factored_kN) / cap_area
        overhang_w_x = q_net_kPa * eff_By_1way * max(0.0, 0.5 * Bx - x_crit)
        overhang_w_y = q_net_kPa * eff_Bx_1way * max(0.0, 0.5 * By - y_crit)
        cant_self_Mx = 0.5 * q_net_kPa * eff_By_flex * (cant_len_x**2)
        cant_self_My = 0.5 * q_net_kPa * eff_Bx_flex * (cant_len_y**2)

        if all_inside_mast:
            Vu_mast_vec = np.zeros(len(angs), dtype=float)
        else:
            Vu_mast_vec = np.maximum(
                0.0,
                summary.P_crane_factored_kN
                + q_net_kPa * (c1 * c2)
                - np.sum(N_mat[:, inside_mast_perim], axis=1),
            )
        Mux_vec = np.abs(summary.M_crane_factored_kNm * np.cos(rad_arr))
        Muy_vec = np.abs(summary.M_crane_factored_kNm * np.sin(rad_arr))
        vu_mast_vec = (
            (Vu_mast_vec / 1000.0) / max(b0_mast * d_bot, 1e-6)
            + pcd.unbalanced_moment_gamma_v * (Mux_vec / 1000.0) * (0.5 * c1) / max(J_cx, 1e-6)
            + pcd.unbalanced_moment_gamma_v * (Muy_vec / 1000.0) * (0.5 * c2) / max(J_cy, 1e-6)
        )
        idx_mv = int(np.argmax(vu_mast_vec))
        if float(vu_mast_vec[idx_mv]) > max_mast_vu_MPa:
            max_mast_vu_MPa = float(vu_mast_vec[idx_mv])
            mast_combo_gov = f"{c_name} ({angs[idx_mv]:.0f}°)"

        col_idx_max = np.argmax(N_comp, axis=0)
        col_val_max = N_comp[col_idx_max, np.arange(n_piles)]
        for i_p in range(n_piles):
            val_p = float(col_val_max[i_p])
            if val_p > float(pile_max_N_comp[i_p]) or not pile_max_combo[i_p]:
                pile_max_N_comp[i_p] = val_p
                pile_max_combo[i_p] = f"{c_name} ({angs[int(col_idx_max[i_p])]:.0f}°, Pile #{coords[i_p].id})"

        vx_vec = np.maximum(
            0.0, np.maximum(N_comp @ w_pos_x - overhang_w_x, N_comp @ w_neg_x - overhang_w_x)
        )
        vy_vec = np.maximum(
            0.0, np.maximum(N_comp @ w_pos_y - overhang_w_y, N_comp @ w_neg_y - overhang_w_y)
        )
        max_Vu_1way_x = max(max_Vu_1way_x, float(np.max(vx_vec)))
        max_Vu_1way_y = max(max_Vu_1way_y, float(np.max(vy_vec)))
        dc_1w_vec = np.maximum(
            vx_vec / max(phi_Vc_1way_x, 1e-6), vy_vec / max(phi_Vc_1way_y, 1e-6)
        )
        idx_1w = int(np.argmax(dc_1w_vec))
        if float(dc_1w_vec[idx_1w]) > max_1way_dc:
            max_1way_dc = float(dc_1w_vec[idx_1w])
            one_way_combo_gov = f"{c_name} ({angs[idx_1w]:.0f}°)"

        m_pos_x = N_mat @ arm_pos_x - cant_self_Mx
        m_neg_x = N_mat @ arm_neg_x - cant_self_Mx
        m_pos_y = N_mat @ arm_pos_y - cant_self_My
        m_neg_y = N_mat @ arm_neg_y - cant_self_My

        bot_env = np.maximum.reduce([m_pos_x, m_neg_x, m_pos_y, m_neg_y])
        idx_bot = int(np.argmax(bot_env))
        if float(bot_env[idx_bot]) > max(Mu_bot_x, Mu_bot_y):
            flex_bot_combo = f"{c_name} ({angs[idx_bot]:.0f}°)"
        Mu_bot_x = max(Mu_bot_x, float(np.max(m_pos_x)), float(np.max(m_neg_x)))
        Mu_bot_y = max(Mu_bot_y, float(np.max(m_pos_y)), float(np.max(m_neg_y)))

        top_env = np.maximum.reduce([-m_pos_x, -m_neg_x, -m_pos_y, -m_neg_y])
        idx_top = int(np.argmax(top_env))
        if float(top_env[idx_top]) > max(Mu_top_x, Mu_top_y):
            flex_top_combo = f"{c_name} ({angs[idx_top]:.0f}°)"
        Mu_top_x = max(Mu_top_x, float(np.max(-m_pos_x)), float(np.max(-m_neg_x)))
        Mu_top_y = max(Mu_top_y, float(np.max(-m_pos_y)), float(np.max(-m_neg_y)))

    if max_Vu_1way_x / max(phi_Vc_1way_x, 1e-6) >= max_Vu_1way_y / max(phi_Vc_1way_y, 1e-6):
        one_way_gov_Vu, one_way_gov_phi_Vc = max_Vu_1way_x, phi_Vc_1way_x
    else:
        one_way_gov_Vu, one_way_gov_phi_Vc = max_Vu_1way_y, phi_Vc_1way_y

    phi_Mn_bot_x, As_req_bot_x, As_min_x, As_des_bot_x, spec_bot_x, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_bot_x, width_m=eff_By_flex, d_m=d_bot, cap_thickness_m=H_cap, fck_MPa=fck, fy_MPa=fy,
        constants=constants, is_top_face=False, fy_small_MPa=fy_small,
    )
    phi_Mn_bot_y, As_req_bot_y, As_min_y, As_des_bot_y, spec_bot_y, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_bot_y, width_m=eff_Bx_flex, d_m=d_bot, cap_thickness_m=H_cap, fck_MPa=fck, fy_MPa=fy,
        constants=constants, is_top_face=False, fy_small_MPa=fy_small,
    )
    top_mode = design_input.design_constraints.top_rebar_mode
    phi_Mn_top_x, As_req_top_x, As_min_top_x, As_des_top_x, spec_top_x, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_top_x, width_m=eff_By_flex, d_m=d_top, cap_thickness_m=H_cap, fck_MPa=fck, fy_MPa=fy,
        constants=constants, is_top_face=True, top_rebar_mode=top_mode, fy_small_MPa=fy_small,
    )
    phi_Mn_top_y, As_req_top_y, As_min_top_y, As_des_top_y, spec_top_y, _ = _solve_flexural_reinforcement(
        Mu_kNm=Mu_top_y, width_m=eff_Bx_flex, d_m=d_top, cap_thickness_m=H_cap, fck_MPa=fck, fy_MPa=fy,
        constants=constants, is_top_face=True, top_rebar_mode=top_mode, fy_small_MPa=fy_small,
    )

    as_prov_bot_x = _extract_provided_as_per_m(spec_bot_x, As_des_bot_x / max(eff_By_flex, 1e-6))
    as_prov_bot_y = _extract_provided_as_per_m(spec_bot_y, As_des_bot_y / max(eff_Bx_flex, 1e-6))
    as_prov_top_x = _extract_provided_as_per_m(spec_top_x, As_des_top_x / max(eff_By_flex, 1e-6))
    as_prov_top_y = _extract_provided_as_per_m(spec_top_y, As_des_top_y / max(eff_Bx_flex, 1e-6))

    # KDS 14 20 22 (4.11.2 (2), 식 4.11-1~4.11-8): 실제 배근 평균 주인장철근비 ρ 반영 2방향 뚫림전단 강도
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

    pile_phi_Vc_list: list[float] = []
    for i in range(n_piles):
        vc_p = _kds_two_way_vc_MPa(
            fck_MPa=fck,
            beta_ratio=1.0,
            alpha_s=pile_alpha_list[i],
            d_m=d_bot,
            b0_m=pile_b0_list[i],
            constants=constants,
            rho_avg=rho_bot_avg,
        )
        pile_phi_Vc_list.append(phi_v * vc_p * pile_b0_list[i] * d_bot * 1000.0)
    pile_phi_Vc_arr = np.asarray(pile_phi_Vc_list, dtype=float)
    pile_dc_arr = pile_max_N_comp / np.maximum(pile_phi_Vc_arr, 1e-6)
    idx_gov_p = int(np.argmax(pile_dc_arr))
    gov_pile_Vu = float(pile_max_N_comp[idx_gov_p])
    gov_pile_phi_Vc = pile_phi_Vc_list[idx_gov_p]
    gov_pile_b0 = pile_b0_list[idx_gov_p]
    pile_combo_gov = pile_max_combo[idx_gov_p]

    # KDS 14 20 70 (4.1.2.3) & KDS 14 20 22 (4.11.7): 마스트 유효폭 내 불균형모멘트 휨 전달 검토
    phi_b = constants.strength_reduction_factors.flexure_tension_controlled
    gamma_f = max(0.0, 1.0 - pcd.unbalanced_moment_gamma_v)
    b_eff_x = min(By, W_m + 3.0 * H_cap)
    b_eff_y = min(Bx, W_m + 3.0 * H_cap)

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

    # KDS 14 20 70 (4.1.3.4 표 4.1-2): 보 없는 2방향 판(αf=0) 중앙 주열대(폭 B/2) 75% 휨집중 검토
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

    B_max = max(Bx, By)
    cap_to_mast_ratio = B_max / max(W_m, 1e-6)
    cap_slenderness_ratio = B_max / max(H_cap, 1e-6)

    return PileCapDesignResult(
        d_bot_m=d_bot,
        d_top_m=d_top,
        mast_b0_m=b0_mast,
        mast_punching_vu_MPa=max_mast_vu_MPa,
        mast_punching_phi_vc_MPa=phi_vc_mast,
        mast_punching_combo=mast_combo_gov,
        pile_b0_m=gov_pile_b0,
        pile_punching_Vu_kN=gov_pile_Vu,
        pile_punching_phi_Vc_kN=gov_pile_phi_Vc,
        pile_punching_combo=pile_combo_gov,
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
        flexure_bot_combo=flex_bot_combo or "-",
        flexure_top_combo=flex_top_combo or "-",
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
        cap_to_mast_ratio=cap_to_mast_ratio,
        cap_slenderness_ratio=cap_slenderness_ratio,
    )


_COMBO_KO_LABELS: tuple[tuple[str, str], ...] = (
    ("conservative_12D_16TC_out", "1.2D+1.6TC (비가동)"),
    ("conservative_12D_16TC_in", "1.2D+1.6TC (가동)"),
    ("out_of_service_wind_gravity", "1.2D+1.3W (비가동)"),
    ("out_of_service_wind_dominant", "0.9D+1.3W (비가동)"),
    ("in_service_gravity_dominant", "1.2D+1.4L (가동)"),
    ("out_of_service_compression", "사용하중 (비가동)"),
    ("out_of_service_uplift_check", "사용하중 0.9D (인발)"),
    ("out_of_service", "사용하중 (비가동)"),
    ("in_service", "사용하중 (가동)"),
)


def format_combo_label_ko(raw_combo: str) -> str:
    """엔진 내부 영문 하중조합 키를 UI·보고서용 한국어 수식 표기로 변환."""
    text = str(raw_combo or "").strip()
    if not text:
        return "-"
    for token, ko_label in _COMBO_KO_LABELS:
        if token in text:
            text = text.replace(token, ko_label)
    return text


def _resolved_ultimate_load_factors(
    design_input: AutoDesignInput,
    constants: DesignConstants,
) -> dict[str, LoadFactorSet]:
    """계수하중조합 반환 (옵션 선택 시 외부 비교용 1.2D + 1.6TC 가동/비가동 조합 추가)."""
    factors = dict(constants.ultimate_load_factors)
    if design_input.design_constraints.include_conservative_16_combo:
        factors["conservative_12D_16TC_in"] = LoadFactorSet(
            load_state="in_service",
            dead_cap=1.2,
            buoyancy=1.0,
            crane_P=1.6,
            crane_H=1.6,
            crane_M=1.6,
            crane_T=1.6,
        )
        factors["conservative_12D_16TC_out"] = LoadFactorSet(
            load_state="out_of_service",
            dead_cap=1.2,
            buoyancy=1.0,
            crane_P=1.6,
            crane_H=1.6,
            crane_M=1.6,
            crane_T=1.6,
        )
    return factors


def evaluate_single_design(
    design_input: AutoDesignInput,
    pile: CandidatePile,
    geometry: DesignGeometry,
    constants: DesignConstants | None = None,
    unit_fem_cache: dict[tuple[str, float, float, str], PileFEMResult] | None = None,
    warnings: list[str] | None = None,
    store_angle_states: bool = True,
) -> SingleDesignEvaluation:
    """Run full 360-degree reaction analysis, 1D Winkler FEM, and KDS pile + pile-cap checks."""
    consts = constants or load_design_constants()
    angles = generate_slewing_angles_deg(
        step_deg=consts.analysis_options.rotation_step_deg,
        mandatory_angles_deg=consts.optimization_rules.mandatory_angles_deg,
    )

    in_cases = design_input.crane_loads.active_in_service_cases()
    out_cases = design_input.crane_loads.active_out_of_service_cases()

    service_combos: dict[str, ComboReactionSummary] = {}
    service_N_mats: list[np.ndarray] = []
    for c_name, f_set in consts.service_load_factors.items():
        l_state = f_set.resolved_load_state(c_name)
        cases = out_cases if l_state == "out_of_service" else in_cases
        for idx_c, c_case in enumerate(cases):
            key = (
                c_name
                if len(cases) == 1
                else f"{c_name}[{c_case.label or f'#{idx_c + 1}'}]"
            )
            summary_s, n_mat_s = _compute_combo_reactions_fast(
                combo_name=key,
                load_state=l_state,
                is_ultimate=False,
                factors=f_set,
                crane_case=c_case,
                is_input_factored=design_input.crane_loads.is_factored,
                geometry=geometry,
                soil_profile=design_input.soil_profile,
                constants=consts,
                angles_deg=angles,
                store_angle_states=store_angle_states,
            )
            service_combos[key] = summary_s
            service_N_mats.append(n_mat_s)

    ultimate_combos: dict[str, ComboReactionSummary] = {}
    ultimate_N_mats: dict[str, np.ndarray] = {}
    ult_factor_map = _resolved_ultimate_load_factors(design_input, consts)
    for c_name, f_set in ult_factor_map.items():
        l_state = f_set.resolved_load_state(c_name)
        cases = out_cases if l_state == "out_of_service" else in_cases
        for idx_c, c_case in enumerate(cases):
            key = (
                c_name
                if len(cases) == 1
                else f"{c_name}[{c_case.label or f'#{idx_c + 1}'}]"
            )
            summary_u, n_mat_u = _compute_combo_reactions_fast(
                combo_name=key,
                load_state=l_state,
                is_ultimate=True,
                factors=f_set,
                crane_case=c_case,
                is_input_factored=design_input.crane_loads.is_factored,
                geometry=geometry,
                soil_profile=design_input.soil_profile,
                constants=consts,
                angles_deg=angles,
                store_angle_states=store_angle_states,
            )
            ultimate_combos[key] = summary_u
            ultimate_N_mats[key] = n_mat_u

    comp_combo_name, comp_summary = max(
        service_combos.items(), key=lambda kv: kv[1].max_compression_kN
    )
    uplift_combo_name, uplift_summary = max(
        service_combos.items(), key=lambda kv: kv[1].max_uplift_kN
    )
    horiz_combo_name, horiz_summary = max(
        service_combos.items(), key=lambda kv: kv[1].max_horizontal_kN
    )

    gov_comp_kN = comp_summary.max_compression_kN
    gov_uplift_kN = uplift_summary.max_uplift_kN
    gov_horiz_kN = horiz_summary.max_horizontal_kN

    stacked_service_N = np.stack(service_N_mats, axis=0)
    polar_comp = np.max(stacked_service_N, axis=(0, 2)).tolist()
    polar_uplift = np.maximum(0.0, -np.min(stacked_service_N, axis=(0, 2))).tolist()

    s_char = geometry.characteristic_spacing_m
    s_ratio = (s_char / pile.diameter_m) if s_char > 0.0 else None
    kh_red = consts.group_pile_factors.interpolate_kh_reduction(s_ratio)

    cache_key = (
        pile.name,
        round(kh_red, 6),
        round(geometry.pile_length_m, 4),
        geometry.pile_head_condition,
    )
    if unit_fem_cache is not None and cache_key in unit_fem_cache:
        unit_fem = unit_fem_cache[cache_key]
        fem_res = scale_pile_fem_result(unit_fem, gov_horiz_kN)
    elif unit_fem_cache is not None:
        unit_fem = solve_pile_lateral_fem(
            pile=pile,
            soil_profile=design_input.soil_profile,
            pile_length_m=geometry.pile_length_m,
            applied_H_kN=1.0,
            head_condition=geometry.pile_head_condition,
            element_length_m=consts.analysis_options.pile_element_length_m,
            kh_reduction_factor=kh_red,
        )
        unit_fem_cache[cache_key] = unit_fem
        fem_res = scale_pile_fem_result(unit_fem, gov_horiz_kN)
    else:
        fem_res = solve_pile_lateral_fem(
            pile=pile,
            soil_profile=design_input.soil_profile,
            pile_length_m=geometry.pile_length_m,
            applied_H_kN=gov_horiz_kN,
            head_condition=geometry.pile_head_condition,
            element_length_m=consts.analysis_options.pile_element_length_m,
            kh_reduction_factor=kh_red,
        )

    cap_res = evaluate_pile_cap_kds(
        design_input=design_input,
        pile=pile,
        geometry=geometry,
        ultimate_combos=ultimate_combos,
        constants=consts,
        ultimate_N_mats=ultimate_N_mats,
        angles_deg=angles,
    )

    axial_eff = consts.group_pile_factors.axial_efficiency
    allow_comp = pile.allowable_compression_kN * axial_eff
    allow_up = pile.resolved_uplift_kN * axial_eff
    allow_disp, disp_basis = resolve_allowable_lateral_disp_mm(design_input, pile, consts)

    if allow_up <= 0.0:
        dc_uplift = 0.0 if gov_uplift_kN <= 1e-9 else 999.0
    else:
        dc_uplift = max(0.0, gov_uplift_kN) / allow_up

    flex_candidates = [
        (cap_res.Mu_bot_x_kNm, cap_res.phi_Mn_max_bot_x_kNm, f"하부X ({cap_res.rebar_spec_bot_x})", cap_res.flexure_bot_combo),
        (cap_res.Mu_bot_y_kNm, cap_res.phi_Mn_max_bot_y_kNm, f"하부Y ({cap_res.rebar_spec_bot_y})", cap_res.flexure_bot_combo),
        (cap_res.Mu_top_x_kNm, cap_res.phi_Mn_max_top_x_kNm, f"상부X ({cap_res.rebar_spec_top_x})", cap_res.flexure_top_combo),
        (cap_res.Mu_top_y_kNm, cap_res.phi_Mn_max_top_y_kNm, f"상부Y ({cap_res.rebar_spec_top_y})", cap_res.flexure_top_combo),
    ]
    gov_Mu, gov_phi_Mn, gov_rebar_note, gov_flex_combo = max(
        flex_candidates, key=lambda item: item[0] / max(item[1], 1e-6)
    )

    rebar_spec_ok = all(
        "배근초과" not in spec
        for spec in (
            cap_res.rebar_spec_bot_x,
            cap_res.rebar_spec_bot_y,
            cap_res.rebar_spec_top_x,
            cap_res.rebar_spec_top_y,
        )
    )
    checks: list[CheckItemResult] = [
        CheckItemResult(
            code="pile_compression",
            name="말뚝 허용 압축지지력",
            category="pile",
            demand=round(max(0.0, gov_comp_kN), 2),
            capacity=round(allow_comp, 2),
            unit="kN",
            dc_ratio=round(max(0.0, gov_comp_kN) / allow_comp, 4),
            is_ok=(gov_comp_kN <= allow_comp + 1e-6),
            governing_combo=f"{comp_combo_name} ({comp_summary.max_compression_angle_deg:.0f}°)",
            note=f"Pile #{comp_summary.max_compression_pile_id}",
        ),
        CheckItemResult(
            code="pile_uplift",
            name="말뚝 허용 인발지지력 (압축의 10%)",
            category="pile",
            demand=round(gov_uplift_kN, 2),
            capacity=round(allow_up, 2),
            unit="kN",
            dc_ratio=round(dc_uplift, 4),
            is_ok=(gov_uplift_kN <= allow_up + 1e-6),
            governing_combo=f"{uplift_combo_name} ({uplift_summary.max_uplift_angle_deg:.0f}°)",
            note="인발 미발생" if gov_uplift_kN <= 1e-6 else f"Pile #{uplift_summary.max_uplift_pile_id}",
        ),
        CheckItemResult(
            code="pile_lateral_disp",
            name="말뚝 두부 수평변위",
            category="pile",
            demand=round(fem_res.max_disp_mm, 3),
            capacity=round(allow_disp, 3),
            unit="mm",
            dc_ratio=round(fem_res.max_disp_mm / allow_disp, 4),
            is_ok=(fem_res.max_disp_mm <= allow_disp + 1e-6),
            governing_combo=f"{horiz_combo_name} ({horiz_summary.max_horizontal_angle_deg:.0f}°)",
            note=f"{disp_basis}, kh 저감 η={kh_red:.2f}, 두부={geometry.pile_head_condition}",
        ),
        CheckItemResult(
            code="pile_moment",
            name="말뚝 허용 휨모멘트",
            category="pile",
            demand=round(fem_res.max_moment_kNm, 2),
            capacity=round(pile.allowable_moment_kNm, 2),
            unit="kN·m",
            dc_ratio=round(fem_res.max_moment_kNm / pile.allowable_moment_kNm, 4),
            is_ok=(fem_res.max_moment_kNm <= pile.allowable_moment_kNm + 1e-6),
            governing_combo=f"{horiz_combo_name} (Hmax={gov_horiz_kN:.1f} kN)",
            note=f"두부={geometry.pile_head_condition}",
        ),
        CheckItemResult(
            code="pile_shear",
            name="말뚝 허용 전단력",
            category="pile",
            demand=round(fem_res.max_shear_kN, 2),
            capacity=round(pile.allowable_shear_kN, 2),
            unit="kN",
            dc_ratio=round(fem_res.max_shear_kN / pile.allowable_shear_kN, 4),
            is_ok=(fem_res.max_shear_kN <= pile.allowable_shear_kN + 1e-6),
            governing_combo=f"{horiz_combo_name} (Hmax={gov_horiz_kN:.1f} kN)",
            note=f"Pile #{horiz_summary.max_horizontal_pile_id}",
        ),
        CheckItemResult(
            code="cap_punching_mast",
            name="기초판 2방향 펀칭전단 (마스트 주변)",
            category="pile_cap",
            demand=round(cap_res.mast_punching_vu_MPa, 3),
            capacity=round(cap_res.mast_punching_phi_vc_MPa, 3),
            unit="MPa",
            dc_ratio=round(
                cap_res.mast_punching_vu_MPa / max(cap_res.mast_punching_phi_vc_MPa, 1e-6), 4
            ),
            is_ok=(cap_res.mast_punching_vu_MPa <= cap_res.mast_punching_phi_vc_MPa + 1e-6),
            governing_combo=cap_res.mast_punching_combo,
            note=f"KDS 14 20 22(4.11.2) b0={cap_res.mast_b0_m:.2f}m, d={cap_res.d_bot_m:.2f}m (ks·kbo·cu 반영)",
        ),
        CheckItemResult(
            code="cap_punching_pile",
            name="기초판 2방향 펀칭전단 (외곽 말뚝 주변)",
            category="pile_cap",
            demand=round(cap_res.pile_punching_Vu_kN, 2),
            capacity=round(cap_res.pile_punching_phi_Vc_kN, 2),
            unit="kN",
            dc_ratio=round(
                cap_res.pile_punching_Vu_kN / max(cap_res.pile_punching_phi_Vc_kN, 1e-6), 4
            ),
            is_ok=(cap_res.pile_punching_Vu_kN <= cap_res.pile_punching_phi_Vc_kN + 1e-6),
            governing_combo=cap_res.pile_punching_combo,
            note=f"KDS 14 20 22(4.11.2) 유효둘레 b0={cap_res.pile_b0_m:.2f}m (ks·kbo·cu 반영)",
        ),
        CheckItemResult(
            code="cap_one_way_shear",
            name="기초판 1방향 전단",
            category="pile_cap",
            demand=round(cap_res.one_way_governing_Vu_kN, 2),
            capacity=round(cap_res.one_way_governing_phi_Vc_kN, 2),
            unit="kN",
            dc_ratio=round(
                cap_res.one_way_governing_Vu_kN / max(cap_res.one_way_governing_phi_Vc_kN, 1e-6),
                4,
            ),
            is_ok=(cap_res.one_way_governing_Vu_kN <= cap_res.one_way_governing_phi_Vc_kN + 1e-6),
            governing_combo=cap_res.one_way_combo or "-",
            note=f"위험단면 마스트 전면+{cap_res.d_bot_m:.2f}m",
        ),
        CheckItemResult(
            code="cap_flexure",
            name="기초판 상·하부 휨강도 및 철근비",
            category="pile_cap",
            demand=round(gov_Mu, 2),
            capacity=round(gov_phi_Mn, 2),
            unit="kN·m",
            dc_ratio=round(gov_Mu / max(gov_phi_Mn, 1e-6), 4),
            is_ok=(gov_Mu <= gov_phi_Mn + 1e-6) and rebar_spec_ok,
            governing_combo=gov_flex_combo,
            note=f"지배: {gov_rebar_note} | 상부: {cap_res.rebar_spec_top_x}",
        ),
        CheckItemResult(
            code="cap_unbalanced_flexure",
            name="기초판 불균형모멘트 휨 전달 (마스트 유효폭)",
            category="pile_cap",
            demand=round(cap_res.unbal_Muf_kNm, 2),
            capacity=round(cap_res.unbal_phi_Mn_eff_kNm, 2),
            unit="kN·m",
            dc_ratio=round(cap_res.unbal_transfer_dc, 4),
            is_ok=(cap_res.unbal_transfer_dc <= 1.0 + 1e-6),
            governing_combo=cap_res.unbal_combo or "-",
            note=(
                f"KDS 14 20 22(4.11.7) γf={cap_res.unbal_gamma_f:.2f}, "
                f"유효폭 b_eff={cap_res.unbal_b_eff_m:.2f}m (전면상부+후면하부)"
            ),
        ),
    ]

    # 기하 제약 검증: (1) 마스트 폭 + 여유거리 확보, (2) 말뚝 기초판 경계 이탈 및 과밀 간섭 차단
    min_mast_cap = (
        design_input.crane_loads.mast_base_width_m
        + 2.0 * consts.pile_cap_design.min_mast_edge_clearance_m
    )
    min_cap_side = min(geometry.cap_width_x_m, geometry.cap_width_y_m)
    if min_cap_side < min_mast_cap - 1e-6:
        checks.append(
            CheckItemResult(
                code="cap_mast_clearance",
                name="기초판 최소 폭 (마스트 외곽+여유)",
                category="geometry",
                demand=round(min_mast_cap, 2),
                capacity=round(min_cap_side, 2),
                unit="m",
                dc_ratio=round(min_mast_cap / max(min_cap_side, 1e-6), 4),
                is_ok=False,
                governing_combo="기하조건",
                note=f"마스트 폭({design_input.crane_loads.mast_base_width_m:.2f}m) + 양측 여유 확보 필수",
            )
        )

    if geometry.is_irregular_cap:
        cap_poly = geometry.resolved_cap_polygon_xy_m
        out_of_cap_ids = [
            c.id
            for c in geometry.coordinates
            if (not point_in_polygon(c.x_m, c.y_m, cap_poly))
            or (point_to_polygon_edge_dist(c.x_m, c.y_m, cap_poly) < 0.5 * pile.diameter_m - 1e-6)
        ]
    else:
        out_of_cap_ids = [
            c.id
            for c in geometry.coordinates
            if abs(c.x_m) + 0.5 * pile.diameter_m > 0.5 * geometry.cap_width_x_m + 1e-6
            or abs(c.y_m) + 0.5 * pile.diameter_m > 0.5 * geometry.cap_width_y_m + 1e-6
        ]
    if out_of_cap_ids:
        checks.append(
            CheckItemResult(
                code="pile_out_of_cap",
                name="말뚝 기초판 경계 내 수납",
                category="geometry",
                demand=float(len(out_of_cap_ids)),
                capacity=0.0,
                unit="본",
                dc_ratio=9.99,
                is_ok=False,
                governing_combo="기하조건",
                note=f"기초판 경계 이탈 말뚝: {', '.join(f'P{pid}' for pid in out_of_cap_ids)}",
            )
        )

    min_pair_dist = float("inf")
    for i_p, p1 in enumerate(geometry.coordinates):
        for p2 in geometry.coordinates[i_p + 1 :]:
            d_pair = math.hypot(p1.x_m - p2.x_m, p1.y_m - p2.y_m)
            if d_pair < min_pair_dist:
                min_pair_dist = d_pair
    if min_pair_dist < pile.diameter_m - 1e-6:
        checks.append(
            CheckItemResult(
                code="pile_overlap",
                name="말뚝 간 물리적 겹침(간섭)",
                category="geometry",
                demand=round(pile.diameter_m, 3),
                capacity=round(min_pair_dist, 3),
                unit="m",
                dc_ratio=round(pile.diameter_m / max(min_pair_dist, 1e-6), 4),
                is_ok=False,
                governing_combo="기하조건",
                note=f"최소 중심간격 {min_pair_dist:.3f}m < 말뚝 직경 {pile.diameter_m:.3f}m",
            )
        )

    # KDS 공식 기반 2차 판요소(FEM) 검증 및 중앙부 보강근(ADD) 권장 판정 (임의 컷오프 미사용, D/C > 1.0 기준)
    min_cap_side_for_ecc = min(geometry.cap_width_x_m, geometry.cap_width_y_m)
    max_ecc_ratio = 0.0
    for s_sum in service_combos.values():
        if s_sum.P_total_kN > 1e-6 and min_cap_side_for_ecc > 1e-6:
            ecc_r = (s_sum.M_total_at_cap_bottom_kNm / s_sum.P_total_kN) / min_cap_side_for_ecc
            if ecc_r > max_ecc_ratio:
                max_ecc_ratio = ecc_r

    fem_reasons: list[str] = []
    if cap_res.col_strip_dc > 1.0 + 1e-6:
        fem_reasons.append(
            f"KDS 14 20 70(4.1.3.4) 중앙 주열대(폭 {cap_res.col_strip_width_m:.2f}m, 75% 분배) "
            f"휨집중 D/C={cap_res.col_strip_dc:.2f} > 1.00"
        )
    if cap_res.unbal_transfer_dc > 1.0 + 1e-6:
        fem_reasons.append(
            f"KDS 14 20 22(4.11.7) 불균형모멘트 휨 전달 D/C={cap_res.unbal_transfer_dc:.2f} > 1.00"
        )

    cap_res = cap_res.model_copy(
        update={
            "eccentricity_ratio_e_over_B": round(max_ecc_ratio, 4),
            "fem_2nd_check_reasons": fem_reasons,
        }
    )

    eval_warnings = list(warnings or [])
    if geometry.is_irregular_cap:
        poly_warn = (
            f"비정형 다각형 기초판(면적 {geometry.cap_area_m2:.2f} m², 체적 {geometry.concrete_volume_m3:.1f} m³) 적용 — "
            f"말뚝 반력·자중·펀칭은 다각형 기하를 직접 반영하며, 1방향 전단·휨은 유효 단면폭 기준 1차 검토이므로 "
            f"최종 단면은 MIDAS GEN NX 2차 판요소 해석으로 확인을 권장합니다."
        )
        if poly_warn not in eval_warnings:
            eval_warnings.append(poly_warn)
    if geometry.extra_column_loads:
        tot_ec_kN = sum(ec.P_service_kN for ec in geometry.extra_column_loads)
        col_warn = (
            f"인접 건물 기둥 추가 축하중 {len(geometry.extra_column_loads)}개소(합계 {tot_ec_kN:,.1f} kN) 반영 — "
            f"압축·단면 검토는 기둥하중 동시작용, 인발 검토(0.9D)는 시공 초기 미작용으로 보수적 포락 검토되었습니다."
        )
        if col_warn not in eval_warnings:
            eval_warnings.append(col_warn)
    if fem_reasons:
        fem_warn = (
            f"마스트 중앙부 국부 휨집중 초과 ({'; '.join(fem_reasons)}) — "
            f"중앙 주열대(폭 {cap_res.col_strip_width_m:.2f}m) 하부 보강근(ADD) 추가 및 "
            f"전문가 모드 MIDAS GEN NX 2차 판요소 검증을 권장합니다."
        )
        if fem_warn not in eval_warnings:
            eval_warnings.append(fem_warn)

    failed_codes = [c.code for c in checks if not c.is_ok]
    failed_reasons = [
        f"{c.name} 초과 ({c.demand:,.2f} > {c.capacity:,.2f} {c.unit}, D/C={c.dc_ratio:.2f})"
        for c in checks
        if not c.is_ok
    ]
    is_all_ok = len(failed_codes) == 0
    max_dc = max(c.dc_ratio for c in checks)

    return SingleDesignEvaluation(
        pile=pile,
        geometry=geometry,
        is_all_ok=is_all_ok,
        warnings=eval_warnings,
        failed_codes=failed_codes,
        failed_reasons=failed_reasons,
        checks=checks,
        service_combos=service_combos,
        ultimate_combos=ultimate_combos,
        governing_max_comp_kN=gov_comp_kN,
        governing_max_uplift_kN=gov_uplift_kN,
        governing_max_horiz_kN=gov_horiz_kN,
        polar_angles_deg=angles,
        polar_max_comp_kN=polar_comp,
        polar_max_uplift_kN=polar_uplift,
        fem_result=fem_res,
        cap_result=cap_res,
        concrete_volume_m3=round(geometry.concrete_volume_m3, 3),
        max_dc_ratio=round(max_dc, 4),
    )
