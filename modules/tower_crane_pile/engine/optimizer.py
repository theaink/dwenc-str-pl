"""Auto-optimization engine: mandatory center pile + outer perimeter piles at 2.5D edge offset."""

from __future__ import annotations

from collections import Counter, defaultdict
import math
from typing import Literal

from modules.tower_crane_pile.engine.analyzer import evaluate_single_design
from modules.tower_crane_pile.engine.constants import DesignConstants, TipBearingPreset, load_design_constants
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    DesignConstraints,
    DesignGeometry,
    OptimizationResult,
    PileCoordinate,
    PileFEMResult,
    SingleDesignEvaluation,
    SoilLayer,
    SoilProfile,
)


# Center-mandatory symmetric patterns (odd pile counts natively supported; all outer piles sit on perimeter ring)
PATTERN_ORDER: list[tuple[str, int]] = [
    ("5본 (중심1 + 외곽4)", 5),
    ("7본 (중심1 + 외곽6)", 7),
    ("9본 (중심1 + 외곽8)", 9),
    ("11본 (중심1 + 외곽10)", 11),
    ("13본 (중심1 + 외곽12)", 13),
]


def ceil_cap_width(raw_width_m: float, step_m: float = 0.2) -> float:
    """Round foundation cap outer width UP to step_m increment (default 0.2m: e.g. 5.774 -> 5.80, 5.81 -> 6.00)."""
    if step_m <= 0.0:
        return round(raw_width_m, 4)
    n_steps = math.ceil(round(raw_width_m / step_m, 9) - 1e-12)
    return round(n_steps * step_m, 4)


def build_soil_profile_with_tip_bearing(
    pile_length_m: float,
    upper_layer_name: str,
    upper_kh_kN_m3: float,
    tip_preset: TipBearingPreset | None = None,
) -> SoilProfile:
    """Build continuous SoilProfile for modeling length L with tip bearing embedment (default: weathered rock 1m)."""
    L = round(float(pile_length_m), 4)
    if L <= 0.0:
        raise ValueError("말뚝 길이(pile_length_m)는 0보다 커야 합니다.")

    if tip_preset is None or tip_preset.embedment_m <= 0.0 or tip_preset.kh_kN_m3 <= 0.0:
        return SoilProfile(
            layers=[
                SoilLayer(
                    name=upper_layer_name,
                    z_top_m=0.0,
                    z_bottom_m=L,
                    N_value=20.0,
                    kh_kN_m3=float(upper_kh_kN_m3),
                )
            ]
        )

    embed = min(float(tip_preset.embedment_m), max(0.5, L - 0.5)) if L > 1.0 else L
    z_split = round(L - embed, 4)
    layers: list[SoilLayer] = []
    if z_split > 1e-6:
        layers.append(
            SoilLayer(
                name=upper_layer_name,
                z_top_m=0.0,
                z_bottom_m=z_split,
                N_value=20.0,
                kh_kN_m3=float(upper_kh_kN_m3),
            )
        )
    layers.append(
        SoilLayer(
            name=tip_preset.layer_name or "선단 지지층",
            z_top_m=max(0.0, z_split),
            z_bottom_m=L,
            N_value=50.0 if tip_preset.recommended_tip_support_mode == "cons" else 30.0,
            kh_kN_m3=float(tip_preset.kh_kN_m3),
        )
    )
    return SoilProfile(layers=layers)


def resolve_lateral_model_pile_length(
    design_input: AutoDesignInput,
    constants: DesignConstants,
) -> float:
    """Return finite pile length used for 1D lateral Winkler FEM & MIDAS Beam discretization."""
    if design_input.design_constraints.lateral_fem_pile_length_m is not None:
        return float(design_input.design_constraints.lateral_fem_pile_length_m)
    return min(
        float(constants.analysis_options.default_lateral_fem_length_m),
        float(design_input.soil_profile.total_depth_m),
    )


def _min_pairwise_distance(coords: list[PileCoordinate]) -> float:
    min_d = float("inf")
    for i, p1 in enumerate(coords):
        for p2 in coords[i + 1 :]:
            d = math.hypot(p1.x_m - p2.x_m, p1.y_m - p2.y_m)
            if d < min_d:
                min_d = d
    return min_d


def generate_pattern_coordinates_from_half_spans(
    pattern_name: str,
    half_x: float,
    half_y: float,
) -> list[PileCoordinate]:
    """Generate center-mandatory coordinates where EVERY outer pile lies on [-half_x, +half_x] x [-half_y, +half_y].

    With half_x = Bx/2 - 2.5D and half_y = By/2 - 2.5D, every outer pile sits at exact 2.5D from foundation edges.
    """
    ax = float(half_x)
    ay = float(half_y)
    raw_pts: list[tuple[float, float, bool]] = [(0.0, 0.0, True)]

    if pattern_name == "5본 (중심1 + 외곽4)":
        for y in (-ay, ay):
            for x in (-ax, ax):
                raw_pts.append((x, y, False))

    elif pattern_name == "7본 (중심1 + 외곽6)":
        for y in (-ay, ay):
            for x in (-ax, 0.0, ax):
                raw_pts.append((x, y, False))

    elif pattern_name == "9본 (중심1 + 외곽8)":
        for y in (-ay, 0.0, ay):
            for x in (-ax, 0.0, ax):
                if abs(x) < 1e-9 and abs(y) < 1e-9:
                    continue
                raw_pts.append((x, y, False))

    elif pattern_name == "11본 (중심1 + 외곽10)":
        x_vals = (-ax, -ax / 3.0, ax / 3.0, ax)
        for y in (-ay, ay):
            for x in x_vals:
                raw_pts.append((x, y, False))
        raw_pts.append((-ax, 0.0, False))
        raw_pts.append((ax, 0.0, False))

    elif pattern_name == "13본 (중심1 + 외곽12)":
        x_vals = (-ax, -ax / 3.0, ax / 3.0, ax)
        y_vals = (-ay, -ay / 3.0, ay / 3.0, ay)
        for y in y_vals:
            for x in x_vals:
                if abs(x) < ax - 1e-9 and abs(y) < ay - 1e-9:
                    continue
                raw_pts.append((x, y, False))

    else:
        raise ValueError(f"알 수 없는 표준 말뚝 배치 패턴입니다: {pattern_name}")

    return [
        PileCoordinate(id=idx + 1, x_m=round(px, 4), y_m=round(py, 4), is_center_pile=is_ctr)
        for idx, (px, py, is_ctr) in enumerate(raw_pts)
    ]


def generate_pattern_coordinates(
    pattern_name: str,
    spacing_m: float,
) -> tuple[list[PileCoordinate], float, float]:
    """Return (coordinates, outer_span_x_m, outer_span_y_m) for standard center-mandatory patterns."""
    S = float(spacing_m)

    if pattern_name == "5본 (중심1 + 외곽4)":
        # S = outer corner-to-corner span (center-to-corner distance = S / sqrt(2))
        span_x, span_y = S, S
    elif pattern_name == "7본 (중심1 + 외곽6)":
        span_x, span_y = 2.0 * S, 2.0 * S
    elif pattern_name == "9본 (중심1 + 외곽8)":
        span_x, span_y = 2.0 * S, 2.0 * S
    elif pattern_name == "11본 (중심1 + 외곽10)":
        span_x, span_y = 3.0 * S, 2.0 * S
    elif pattern_name == "13본 (중심1 + 외곽12)":
        span_x, span_y = 3.0 * S, 3.0 * S
    else:
        raise ValueError(f"알 수 없는 표준 말뚝 배치 패턴입니다: {pattern_name}")

    coords = generate_pattern_coordinates_from_half_spans(
        pattern_name=pattern_name,
        half_x=0.5 * span_x,
        half_y=0.5 * span_y,
    )
    return coords, round(span_x, 4), round(span_y, 4)


def _generate_spacings(
    diameter_m: float,
    constraints: DesignConstraints,
    step_m: float,
    pattern_name: str,
) -> list[float]:
    s_min_pair = constraints.min_pile_spacing_ratio_D * diameter_m
    # For 5-pile (center + 4 corners), center-to-corner = S / sqrt(2) >= s_min_pair -> S >= s_min_pair * sqrt(2)
    s_min = s_min_pair * math.sqrt(2.0) if pattern_name == "5본 (중심1 + 외곽4)" else s_min_pair
    s_max = constraints.max_pile_spacing_m
    if s_min > s_max + 1e-9:
        return []
    k_start = int(math.ceil((s_min - 1e-9) / step_m))
    k_end = int(math.floor((s_max + 1e-9) / step_m))
    vals = [round(k * step_m, 4) for k in range(k_start, k_end + 1)]
    if not vals and s_min <= s_max + 1e-9:
        vals = [round(s_min, 4)]
    return vals


def _generate_cap_thicknesses(
    constraints: DesignConstraints,
    constants: DesignConstants | None = None,
) -> list[float]:
    """Return standard discrete cap thicknesses (default: 1.0 / 1.2 / 1.5 / 1.8 / 2.0 m) within [h_min, h_max]."""
    h_min = constraints.min_cap_thickness_m
    h_max = constraints.max_cap_thickness_m
    std_list = (
        list(constants.optimization_rules.standard_cap_thicknesses_m)
        if constants is not None and constants.optimization_rules.standard_cap_thicknesses_m
        else [1.0, 1.2, 1.5, 1.8, 2.0]
    )
    vals = sorted({round(float(h), 4) for h in std_list if h_min - 1e-6 <= float(h) <= h_max + 1e-6})
    if vals:
        return vals
    # Fallback when user narrows [h_min, h_max] so no standard discrete thickness falls inside
    h_step = constraints.cap_thickness_step_m
    n_steps = int(math.floor(round((h_max - h_min) / h_step, 6)))
    fallback = [round(h_min + i * h_step, 4) for i in range(n_steps + 1)]
    if fallback[-1] < h_max - 1e-6:
        fallback.append(round(h_max, 4))
    return fallback


_REASON_LABELS_KO: dict[str, str] = {
    "cap_width_exceeded": "기초판 최대 허용 폭(max_cap_width_m) 초과",
    "cap_slenderness": "기초판 강체 형상비(4.0 ≤ 폭/두께 ≤ 6.0) 범위 이탈 — 폭·두께 비율 조정 필요",
    "dc_margin_insufficient": "자동 추천 안전여유 부족 (최대 D/C ≥ 0.95, 최소 5% 여유 미달)",
    "cap_mast_clearance": "기초판 최소 폭 (마스트 외곽+여유) 미달",
    "pile_out_of_cap": "말뚝 기초판 경계 이탈",
    "pile_overlap": "말뚝 간 물리적 겹침",
    "pile_compression": "말뚝 허용 압축지지력 초과",
    "pile_uplift": "말뚝 허용 인발지지력(압축의 10%) 초과",
    "pile_lateral_disp": "말뚝 두부 허용 수평변위 초과",
    "pile_moment": "말뚝 허용 휨모멘트 초과",
    "pile_shear": "말뚝 허용 전단력 초과",
    "cap_punching_mast": "기초판 마스트 주변 2방향 펀칭전단 강도 부족",
    "cap_punching_pile": "기초판 외곽 말뚝 주변 2방향 펀칭전단 강도 부족",
    "cap_one_way_shear": "기초판 1방향 전단 강도 부족",
    "cap_flexure": "기초판 휨강도(최대철근비 한계) 부족",
}


def _build_bottleneck_diagnosis(
    rejection_counts: Counter[str],
    design_input: AutoDesignInput,
    passed_count: int,
) -> tuple[str, list[str]]:
    if passed_count > 0:
        top_rejects = [
            f"{_REASON_LABELS_KO.get(code, code)}({cnt}건)"
            for code, cnt in rejection_counts.most_common(3)
        ]
        summary = (
            f"총 {passed_count}개의 유효 설계안이 도출되었습니다."
            + (f" (탈락 후보 주요 제약: {', '.join(top_rejects)})" if top_rejects else "")
        )
        return summary, []

    if not rejection_counts:
        return "탐색 가능한 말뚝 간격 또는 기초판 두께 조합이 없습니다.", [
            "max_pile_spacing_m 또는 max_cap_width_m 제약 범위를 확대하십시오."
        ]

    top_items = rejection_counts.most_common(4)
    summary_parts = [f"{_REASON_LABELS_KO.get(k, k)} ({v}건)" for k, v in top_items]
    summary = "모든 후보 설계안이 NG 판정되었습니다. 주요 탈락 원인: " + ", ".join(summary_parts)

    recs: list[str] = []
    codes = {k for k, _ in top_items}
    if "pile_uplift" in codes:
        recs.append(
            "인발력(허용압축의 10%) 초과 지배: 말뚝 간격(max_pile_spacing_m) 및 기초판 폭(max_cap_width_m)·두께(max_cap_thickness_m)를 확대해 "
            "기초판 자중 및 저항 팔길이를 확보하거나, 말뚝 본수(7본/9본/11본/13본) 또는 설계 허용압축지지력을 상향하십시오."
        )
    if "pile_compression" in codes:
        recs.append(
            "압축지지력 초과: PHC D600 적용 또는 설계 허용압축지지력을 상향하거나, 다수 본수 배치가 가능하도록 max_cap_width_m을 완화하십시오."
        )
    if "cap_width_exceeded" in codes:
        recs.append(
            f"기초판 폭 제약: 현재 최대 허용 폭({design_input.design_constraints.max_cap_width_m:.1f}m) 초과로 다수 패턴이 제외되었습니다. max_cap_width_m 확대를 검토하십시오."
        )
    if "pile_lateral_disp" in codes or "pile_moment" in codes:
        recs.append(
            "수평거동(변위·휨모멘트) 초과: PHC D600 적용, 말뚝 본수 증가(수평분담력 감소), 또는 두부 고정(fixed) 조건을 검토하십시오."
        )
    if {"cap_punching_mast", "cap_punching_pile", "cap_one_way_shear", "cap_flexure", "cap_slenderness"} & codes:
        recs.append(
            "기초판 단면강도/형상비 부족: 기초판 최대 두께(max_cap_thickness_m) 또는 콘크리트 압축강도(fck_MPa)를 상향하십시오."
        )
    if "dc_margin_insufficient" in codes:
        recs.append(
            "안전여유(D/C < 0.95) 미달: 일부 설계안이 D/C 0.95~1.00 구간에 머물렀습니다. 기초판 두께·폭 또는 말뚝 본수/지지력을 소폭 상향해 5% 이상 여유를 확보하십시오."
        )

    return summary, recs


def _is_preferred_standard_cap(
    d: SingleDesignEvaluation,
    std_cap_pairs: set[tuple[float, float]],
) -> bool:
    """Return True if the cap matches the preferred square standard table (e.g., 7.0x1.5 ~ 10.0x2.1)."""
    bx = round(d.geometry.cap_width_x_m, 2)
    by = round(d.geometry.cap_width_y_m, 2)
    h = round(d.geometry.cap_thickness_m, 2)
    return bx == by and (bx, h) in std_cap_pairs


def _structural_sort_key(
    d: SingleDesignEvaluation,
    has_5pile_pass: bool = True,
    std_cap_pairs: set[tuple[float, float]] | None = None,
) -> tuple[int, int, int, float, float, float, float]:
    """Pure structural & geometric optimality ranking (no cost):
    - When 5-pile passes: 5본 > 9본 > 7본 > 11본 > 13본 priority
    - When 5-pile fails (5본 과소): 7본 > 9본 > 11본 > 13본 priority
    Within same pile count (constrained by 4.0 <= B/H <= 6.0 and D/C < 0.95):
    preferred standard cap table first -> minimum concrete volume -> smaller footprint width -> smaller pile diameter -> lower D/C.
    """
    n = d.geometry.n_piles
    if has_5pile_pass:
        tier_map = {5: 0, 9: 1, 7: 2, 11: 3, 13: 4}
    else:
        tier_map = {5: 0, 7: 1, 9: 2, 11: 3, 13: 4}
    is_std_rank = 0 if (std_cap_pairs and _is_preferred_standard_cap(d, std_cap_pairs)) else 1
    max_b = max(d.geometry.cap_width_x_m, d.geometry.cap_width_y_m)
    return (
        tier_map.get(n, 99),
        is_std_rank,
        n,
        round(d.concrete_volume_m3, 4),
        round(max_b, 4),
        round(d.pile.diameter_m, 4),
        round(d.max_dc_ratio, 6),
    )


def run_auto_optimization(
    design_input: AutoDesignInput,
    pile_head_condition: Literal["fixed", "pinned"] | None = None,
    constants: DesignConstants | None = None,
) -> OptimizationResult:
    """Explore PHC piles with staged priority:
    1) Stage 1: 5본 → 9본 우선 검토 (표준 규격표 7.0×1.5~10.0×2.1m 우선 + 4.0≤B/H≤6.0 백업 탐색)
    2) Stage 2: 5본 불가(과소) 또는 1차 그룹 < 3개 시 7본 보완 검토
    3) Stage 3: 5·7·9본 모두 불가 시 11본·13본 확장 검토
    """
    consts = constants or load_design_constants()
    head_cond = pile_head_condition or consts.analysis_options.default_pile_head_condition
    constraints = design_input.design_constraints

    lateral_lp_m = resolve_lateral_model_pile_length(design_input, consts)
    thicknesses = _generate_cap_thicknesses(constraints, consts)
    spacing_step = consts.optimization_rules.pile_spacing_step_m
    width_ceil_step = consts.optimization_rules.cap_width_ceil_step_m
    max_rec_dc = consts.optimization_rules.max_recommended_dc_ratio
    min_aspect = consts.optimization_rules.min_cap_width_to_thickness_ratio
    max_aspect = consts.optimization_rules.max_cap_width_to_thickness_ratio
    std_caps = list(consts.optimization_rules.preferred_standard_caps)
    std_cap_pairs: set[tuple[float, float]] = {
        (round(sc.width_m, 2), round(sc.thickness_m, 2)) for sc in std_caps
    }
    pref_edge_ratio = max(
        constraints.min_edge_distance_ratio_D,
        consts.optimization_rules.preferred_edge_distance_ratio_D,
    )
    mast_w_x, mast_w_y = design_input.crane_loads.effective_mast_dims_m()
    min_mast_cap_x = ceil_cap_width(
        mast_w_x + 2.0 * consts.pile_cap_design.min_mast_edge_clearance_m,
        width_ceil_step,
    )
    min_mast_cap_y = ceil_cap_width(
        mast_w_y + 2.0 * consts.pile_cap_design.min_mast_edge_clearance_m,
        width_ceil_step,
    )

    total_explored = 0
    geom_filtered = 0
    struct_evaluated = 0

    rejection_counts: Counter[str] = Counter()
    group_rejections: dict[str, Counter[str]] = defaultdict(Counter)
    passed_designs: list[SingleDesignEvaluation] = []
    unit_fem_cache: dict[tuple[str, float, float, str], PileFEMResult] = {}

    pattern_by_count = {n: pat_name for pat_name, n in PATTERN_ORDER}
    stage1_counts = [n for n in consts.optimization_rules.primary_pile_counts if n in pattern_by_count]
    stage2_counts = [n for n in consts.optimization_rules.secondary_pile_counts if n in pattern_by_count]
    stage3_counts = [n for n in consts.optimization_rules.extended_pile_counts if n in pattern_by_count]

    def _evaluate_candidate(
        pile,
        pattern_name: str,
        group_key: str,
        n_piles: int,
        chosen_Bx: float,
        chosen_By: float,
        H_cap: float,
        eff_sp_min: float,
        coords: list[PileCoordinate],
    ) -> None:
        nonlocal struct_evaluated
        geometry = DesignGeometry(
            pattern_name=pattern_name,
            n_piles=n_piles,
            spacing_x_m=eff_sp_min,
            spacing_y_m=eff_sp_min,
            cap_width_x_m=chosen_Bx,
            cap_width_y_m=chosen_By,
            cap_thickness_m=H_cap,
            pile_length_m=lateral_lp_m,
            coordinates=coords,
            pile_head_condition=head_cond,
        )
        struct_evaluated += 1
        ev = evaluate_single_design(
            design_input=design_input,
            pile=pile,
            geometry=geometry,
            constants=consts,
            unit_fem_cache=unit_fem_cache,
            store_angle_states=False,
        )
        if ev.is_all_ok and ev.max_dc_ratio < max_rec_dc - 1e-9:
            passed_designs.append(ev)
        elif ev.is_all_ok:
            rejection_counts["dc_margin_insufficient"] += 1
            group_rejections[group_key]["dc_margin_insufficient"] += 1
        else:
            for f_code in ev.failed_codes:
                rejection_counts[f_code] += 1
                group_rejections[group_key][f_code] += 1

    def _explore_counts(target_counts: list[int]) -> None:
        nonlocal total_explored, geom_filtered
        for pile in design_input.candidate_piles:
            D = pile.diameter_m
            s_min_pair = constraints.min_pile_spacing_ratio_D * D
            edge_ratios = [pref_edge_ratio]
            if constraints.min_edge_distance_ratio_D < pref_edge_ratio - 1e-6:
                edge_ratios.append(constraints.min_edge_distance_ratio_D)

            for n_piles in target_counts:
                pattern_name = pattern_by_count[n_piles]
                group_key = f"{pile.name} | {pattern_name}"
                seen_cap_h: set[tuple[float, float, float, float]] = set()

                # (A) 현장 표준 정사각형 기초판 규격표(7종) 우선 평가
                if n_piles != 11 and std_caps:
                    min_mast_sq = max(
                        mast_w_x + 2.0 * consts.pile_cap_design.min_mast_edge_clearance_m,
                        mast_w_y + 2.0 * consts.pile_cap_design.min_mast_edge_clearance_m,
                    )
                    for sc in std_caps:
                        w_std = round(float(sc.width_m), 4)
                        h_std = round(float(sc.thickness_m), 4)
                        if w_std > constraints.max_cap_width_m + 1e-9:
                            continue
                        if w_std < min_mast_sq - 1e-9:
                            continue
                        if not (constraints.min_cap_thickness_m - 1e-6 <= h_std <= constraints.max_cap_thickness_m + 1e-6):
                            continue

                        edge_m = edge_ratios[0] * D
                        half_std = round(0.5 * w_std - edge_m, 4)
                        if half_std <= 0.0:
                            continue
                        eff_s = (
                            2.0 * half_std
                            if n_piles == 5
                            else (2.0 * half_std / 3.0 if n_piles == 13 else half_std)
                        )
                        if eff_s > constraints.max_pile_spacing_m + 1e-6:
                            continue

                        coords_std = generate_pattern_coordinates_from_half_spans(
                            pattern_name, half_std, half_std
                        )
                        eff_sp_std = round(_min_pairwise_distance(coords_std), 4)
                        if eff_sp_std < s_min_pair - 1e-6:
                            continue

                        cap_h_key = (w_std, w_std, h_std, round(edge_m, 4))
                        if cap_h_key in seen_cap_h:
                            continue
                        seen_cap_h.add(cap_h_key)
                        total_explored += 1
                        _evaluate_candidate(
                            pile, pattern_name, group_key, n_piles,
                            w_std, w_std, h_std, eff_sp_std, coords_std,
                        )

                # (B) 일반 격자 보완 탐색 (소형·직사각형·표준 규격 불가 시 백업)
                spacings = _generate_spacings(D, constraints, spacing_step, pattern_name)
                seen_cap_sizes: set[tuple[float, float, float]] = set()

                for S in spacings:
                    _, raw_span_x, raw_span_y = generate_pattern_coordinates(pattern_name, S)

                    chosen_Bx: float | None = None
                    chosen_By: float | None = None
                    chosen_edge_m: float = pref_edge_ratio * D
                    for er in edge_ratios:
                        edge_m = er * D
                        cand_Bx = max(ceil_cap_width(raw_span_x + 2.0 * edge_m, width_ceil_step), min_mast_cap_x)
                        cand_By = max(ceil_cap_width(raw_span_y + 2.0 * edge_m, width_ceil_step), min_mast_cap_y)
                        if (
                            cand_Bx <= constraints.max_cap_width_m + 1e-9
                            and cand_By <= constraints.max_cap_width_m + 1e-9
                        ):
                            chosen_Bx = cand_Bx
                            chosen_By = cand_By
                            chosen_edge_m = edge_m
                            break

                    if chosen_Bx is None or chosen_By is None:
                        for _ in thicknesses:
                            total_explored += 1
                            geom_filtered += 1
                            rejection_counts["cap_width_exceeded"] += 1
                            group_rejections[group_key]["cap_width_exceeded"] += 1
                        continue

                    size_key = (chosen_Bx, chosen_By, round(chosen_edge_m, 4))
                    if size_key in seen_cap_sizes:
                        continue
                    seen_cap_sizes.add(size_key)

                    half_x = round(0.5 * chosen_Bx - chosen_edge_m, 4)
                    half_y = round(0.5 * chosen_By - chosen_edge_m, 4)
                    coords = generate_pattern_coordinates_from_half_spans(pattern_name, half_x, half_y)

                    if _min_pairwise_distance(coords) < s_min_pair - 1e-6:
                        for _ in thicknesses:
                            total_explored += 1
                            geom_filtered += 1
                            rejection_counts["cap_width_exceeded"] += 1
                            group_rejections[group_key]["cap_width_exceeded"] += 1
                        continue

                    eff_sp_min = round(_min_pairwise_distance(coords), 4)

                    for H_cap in thicknesses:
                        cap_h_key = (chosen_Bx, chosen_By, round(H_cap, 4), round(chosen_edge_m, 4))
                        if cap_h_key in seen_cap_h:
                            continue
                        seen_cap_h.add(cap_h_key)

                        total_explored += 1
                        aspect = max(chosen_Bx, chosen_By) / H_cap
                        if aspect > max_aspect + 1e-6 or aspect < min_aspect - 1e-6:
                            geom_filtered += 1
                            rejection_counts["cap_slenderness"] += 1
                            group_rejections[group_key]["cap_slenderness"] += 1
                            continue

                        _evaluate_candidate(
                            pile, pattern_name, group_key, n_piles,
                            chosen_Bx, chosen_By, H_cap, eff_sp_min, coords,
                        )

    # Stage 1: 5본 → 9본 우선 탐색
    _explore_counts(stage1_counts)
    stage_note = (
        f"1차 우선 탐색 (5본·9본 위주 · 표준규격 7.0×1.5~10.0×2.1m 우선 · "
        f"{min_aspect:.1f}≤B/H≤{max_aspect:.1f} · D/C<{max_rec_dc:.2f})"
    )

    passed_5 = [d for d in passed_designs if d.geometry.n_piles == 5]
    distinct_stage1_groups = {(d.pile.name, d.geometry.pattern_name) for d in passed_designs}

    # Stage 2: 5본 불가(과소) 또는 1차 그룹 수 < 3개 시 7본 보완 탐색
    if stage2_counts and (len(passed_5) == 0 or len(distinct_stage1_groups) < 3):
        _explore_counts(stage2_counts)
        if len(passed_5) == 0:
            stage_note = (
                f"2차 보완 탐색 (5본 과소/불가 → 7본·9본 비교 · 표준규격 우선 · "
                f"{min_aspect:.1f}≤B/H≤{max_aspect:.1f} · D/C<{max_rec_dc:.2f})"
            )
        else:
            stage_note = (
                f"2차 보완 탐색 (5본·9본 + 7본 비교 · 표준규격 우선 · "
                f"{min_aspect:.1f}≤B/H≤{max_aspect:.1f} · D/C<{max_rec_dc:.2f})"
            )

    # Stage 3: 5·7·9본 모두 통과안이 없을 때만 11·13본 확장 탐색
    if stage3_counts and len(passed_designs) == 0:
        _explore_counts(stage3_counts)
        stage_note = (
            f"3차 확장 탐색 (5·7·9본 불가 → 11본·13본 확장 · "
            f"{min_aspect:.1f}≤B/H≤{max_aspect:.1f} · D/C<{max_rec_dc:.2f})"
        )

    has_5_pass = any(d.geometry.n_piles == 5 for d in passed_designs)
    passed_designs.sort(
        key=lambda d: _structural_sort_key(d, has_5pile_pass=has_5_pass, std_cap_pairs=std_cap_pairs)
    )

    best_by_group: list[SingleDesignEvaluation] = []
    seen_groups: set[tuple[str, str]] = set()
    leftover_designs: list[SingleDesignEvaluation] = []

    for d in passed_designs:
        g_id = (d.pile.name, d.geometry.pattern_name)
        if g_id not in seen_groups:
            seen_groups.add(g_id)
            best_by_group.append(d)
        else:
            leftover_designs.append(d)

    top_candidates = best_by_group[:3]
    if len(top_candidates) < 3 and leftover_designs:
        needed = 3 - len(top_candidates)
        top_candidates.extend(leftover_designs[:needed])
        top_candidates.sort(
            key=lambda d: _structural_sort_key(d, has_5pile_pass=has_5_pass, std_cap_pairs=std_cap_pairs)
        )

    top_designs = [
        evaluate_single_design(
            design_input=design_input,
            pile=d.pile,
            geometry=d.geometry,
            constants=consts,
            unit_fem_cache=unit_fem_cache,
            warnings=d.warnings,
            store_angle_states=True,
        ).model_copy(update={"rank": idx + 1})
        for idx, d in enumerate(top_candidates)
    ]

    passed_group_keys = {f"{d.pile.name} | {d.geometry.pattern_name}" for d in passed_designs}
    pile_pattern_rejection_reasons: dict[str, list[str]] = {}
    for g_key, counter in group_rejections.items():
        if g_key not in passed_group_keys:
            pile_pattern_rejection_reasons[g_key] = [code for code, _ in counter.most_common()]

    summary_text, recs = _build_bottleneck_diagnosis(
        rejection_counts=rejection_counts,
        design_input=design_input,
        passed_count=len(passed_designs),
    )

    return OptimizationResult(
        lateral_model_pile_length_m=lateral_lp_m,
        total_candidates_explored=total_explored,
        geometry_filtered_count=geom_filtered,
        structural_evaluated_count=struct_evaluated,
        passed_count=len(passed_designs),
        top_designs=top_designs,
        all_passed_designs=passed_designs,
        rejection_counts=dict(rejection_counts),
        pile_pattern_rejection_reasons=pile_pattern_rejection_reasons,
        bottleneck_summary=summary_text,
        relaxation_recommendations=recs,
        search_stage_note=stage_note,
    )
