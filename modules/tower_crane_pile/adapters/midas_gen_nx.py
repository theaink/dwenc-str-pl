"""Phase 2: MIDAS GEN NX REST API adapter, JSON Dry-Run builder, and /post/TABLE comparison parser.

Strictly follows endpoints and JSON schemas documented in `midas_api_manual.md`:
- /doc/NEW, /doc/SAVE, /doc/ANAL
- /db/UNIT, /db/MATL, /db/SECT, /db/THIK, /db/NODE, /db/ELEM
- /db/NSPR, /db/CONS, /db/FRLS
- /db/STLD, /db/BODF, /db/CNLD, /db/LCOM-GEN
- /post/TABLE (DISPLACEMENTG, BEAMFORCE, REACTIONG, PLATEFORCEUL)
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from typing import Any, Literal

from dotenv import load_dotenv
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
import requests

from modules.tower_crane_pile.engine.analyzer import (
    _rebar_nominal_area_mm2,
    _resolve_fy_for_bar_dia,
    _resolve_fy_for_spec,
    _resolve_fy_small_MPa,
    _resolved_ultimate_load_factors,
    _solve_flexural_reinforcement,
)
from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.pile_fem import build_depth_mesh, compute_nodal_soil_springs
from modules.tower_crane_pile.engine.spread_footing import SpreadFootingEvaluation
from modules.tower_crane_pile.engine.units import DistUnitCode, ForceUnitCode, UnitSystem
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    CandidatePile,
    MidasBoundaryConfig,
    SingleDesignEvaluation,
    point_in_polygon,
)


def compute_phc_vertical_spring_kv(
    pile: CandidatePile,
    pile_length_m: float,
    constants: DesignConstants | None = None,
) -> tuple[float, float]:
    """KDS / 도로교설계기준 PHC 타격말뚝 연직 스프링 상수 약산식:
    Kv = a * (Ep * Ap / L),  a = 0.014 * (L / D) + 0.72  [kN/m].

    Returns:
        (a_coeff, Kv_kN_per_m)
    """
    consts = constants or load_design_constants()
    if pile_length_m <= 0.0:
        raise ValueError("말뚝 길이(pile_length_m)는 0보다 커야 합니다.")
    slope = consts.midas_options.kv_formula_slope
    intercept = consts.midas_options.kv_formula_intercept
    a_coeff = slope * (pile_length_m / pile.diameter_m) + intercept
    Ep_kN_m2 = pile.Ep_MPa * 1000.0
    Ap_m2 = pile.area_m2
    kv_kN_per_m = a_coeff * (Ep_kN_m2 * Ap_m2 / pile_length_m)
    return round(a_coeff, 4), round(kv_kN_per_m, 2)


class MidasApiStep(BaseModel):
    """Single ordered REST API request step for Dry-Run export or live execution."""

    step_no: int
    method: str
    endpoint: str
    description: str
    payload: dict[str, Any]


class MidasModelBundle(BaseModel):
    """Complete generated MIDAS GEN NX model metadata and ordered API request steps."""

    unit_system: UnitSystem
    boundary_config: MidasBoundaryConfig
    mast_center_node_id: int
    pile_head_node_ids: list[int]
    pile_tip_node_ids: list[int]
    pile_top_beam_elem_ids: list[int]
    pile_beam_elem_ids: list[int]
    cap_plate_elem_ids: list[int]
    static_load_case_names: list[str]
    load_combo_names: list[str]
    steps: list[MidasApiStep] = Field(default_factory=list)
    post_table_requests: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def to_dry_run_dict(self) -> dict[str, Any]:
        return {
            "meta": {
                "unit_system": self.unit_system.to_midas_unit_dict(),
                "boundary_config": self.boundary_config.model_dump(),
                "mast_center_node_id": self.mast_center_node_id,
                "pile_head_node_ids": self.pile_head_node_ids,
                "pile_tip_node_ids": self.pile_tip_node_ids,
                "pile_top_beam_elem_ids": self.pile_top_beam_elem_ids,
                "n_pile_beam_elems": len(self.pile_beam_elem_ids),
                "n_cap_plate_elems": len(self.cap_plate_elem_ids),
                "static_load_case_names": self.static_load_case_names,
                "load_combo_names": self.load_combo_names,
            },
            "steps": [s.model_dump() for s in self.steps],
            "post_table_requests": self.post_table_requests,
        }

    def to_dry_run_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dry_run_dict(), ensure_ascii=False, indent=indent)


def default_spread_kv_kN_per_m3(allowable_bearing_kPa: float) -> float:
    """Bowles(1996) 경험식 기반 연직 지반반력계수 기본값: kv ≈ 40 × SF(=3) × qa = 120 × qa (kN/m³)."""
    return round(max(1000.0, 120.0 * float(allowable_bearing_kPa)), 0)


class SpreadMidasConfig(BaseModel):
    """지내력기초(직접기초) MIDAS GEN NX 지반스프링 및 Plate 메쉬 설정."""

    kv_kN_per_m3: float = Field(default=24000.0, gt=0.0, description="연직 지반반력계수 kv (kN/m³)")
    kh_ratio_of_kv: float = Field(
        default=0.25,
        ge=0.01,
        le=2.0,
        description="수평 지반스프링 강성 비율 (kh / kv, 강체 수평·회전 안정화용)",
    )
    spring_type: Literal["COMP", "LINEAR"] = Field(
        default="COMP",
        description="COMP: 압축전담 무인장 스프링(Dz-, 권장) / LINEAR: 선형 탄성 스프링",
    )
    mesh_size_m: float = Field(default=0.50, ge=0.25, le=1.50, description="기초판 Plate 메쉬 목표 간격 (m)")
    load_angle_mode: Literal["2dir", "8dir"] = Field(
        default="2dir",
        description="2dir: 0°·45° 대칭 표준 / 8dir: 0°~315° (45° 간격) 전방위 비대칭·비정형 대응",
    )


class SpreadMidasModelBundle(BaseModel):
    """지내력기초 MIDAS GEN NX REST API 요청 번들 및 메타데이터."""

    unit_system: UnitSystem
    spread_config: SpreadMidasConfig
    mast_center_node_id: int
    mast_leg_node_ids: list[int] = Field(default_factory=list)
    footing_node_ids: list[int]
    cap_plate_elem_ids: list[int]
    node_tributary_areas_m2: dict[int, float]
    node_xy_m: dict[int, tuple[float, float]] = Field(default_factory=dict)
    elem_centers_xy_m: dict[int, tuple[float, float]] = Field(default_factory=dict)
    elem_bounds_xy_m: dict[int, tuple[float, float, float, float]] = Field(default_factory=dict)
    elem_node_ids: dict[int, tuple[int, int, int, int]] = Field(default_factory=dict)
    total_area_m2: float
    static_load_case_names: list[str]
    service_lc_names: list[str]
    ultimate_lc_names: list[str]
    load_combo_names: list[str]
    steps: list[MidasApiStep] = Field(default_factory=list)
    post_table_requests: dict[str, dict[str, Any]] = Field(default_factory=dict)

    def to_dry_run_dict(self) -> dict[str, Any]:
        return {
            "meta": {
                "foundation_type": "spread_footing",
                "unit_system": self.unit_system.to_midas_unit_dict(),
                "spread_config": self.spread_config.model_dump(),
                "mast_center_node_id": self.mast_center_node_id,
                "mast_leg_node_ids": self.mast_leg_node_ids,
                "n_footing_nodes": len(self.footing_node_ids),
                "n_cap_plate_elems": len(self.cap_plate_elem_ids),
                "total_area_m2": round(self.total_area_m2, 4),
                "static_load_case_names": self.static_load_case_names,
                "service_lc_names": self.service_lc_names,
                "ultimate_lc_names": self.ultimate_lc_names,
                "load_combo_names": self.load_combo_names,
            },
            "steps": [s.model_dump() for s in self.steps],
            "post_table_requests": self.post_table_requests,
        }

    def to_dry_run_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dry_run_dict(), ensure_ascii=False, indent=indent)


def _sig_round(val: float, sig: int = 8) -> float:
    """Significant-figure rounding so tiny SI-converted numbers (e.g. kN/mm³ density) never truncate to 0.0."""
    if not math.isfinite(val) or abs(val) < 1e-30:
        return 0.0
    return float(f"{val:.{sig}g}")


def _distribute_wrench_to_leg_nodes_si(
    leg_nodes_xy_m: list[tuple[int, float, float]],
    fx_kN: float,
    fy_kN: float,
    fz_kN: float,
    mx_kNm: float,
    my_kNm: float,
    mz_kNm: float,
    fallback_nid: int,
    ref_xy_m: tuple[float, float] = (0.0, 0.0),
) -> list[tuple[int, float, float, float, float, float, float]]:
    """타워크레인 마스트 하부 6자유도 합력(Fx, Fy, Fz, Mx, My, Mz, 기준점 ref_xy_m 기준)을
    마스트 4개 모서리(픽싱앵글 위치) 절점의 순수 절점력(FX, FY, FZ; MX=MY=MZ=0)으로 정역학적 등가 분배.

    - 2D Plate 단일 절점에 집중모멘트(MX, MY)를 직접 재하할 때 발생하는 O(1/r) 수치 특이점을 제거함.
    - 마스트 편심(ref_xy_m != (0,0)) 및 임의 회전각(θ)에서도 기준점(ref_xy_m) 기준 정역학 평형 성립:
        Σ Fz_i = Fz,   Σ ((y_i - ry) · Fz_i) = Mx,   Σ (-(x_i - rx) · Fz_i) = My
        Σ Fx_i = Fx,   Σ Fy_i = Fy,                   Σ ((x_i - rx)·Fy_i - (y_i - ry)·Fx_i) = Mz
    - 유효 비일직선 절점이 3개 미만인 퇴화 케이스에서는 중앙 절점 집중 재하로 안전 폴백.
    """
    n_legs = len(leg_nodes_xy_m)
    rx, ry = float(ref_xy_m[0]), float(ref_xy_m[1])
    if n_legs >= 3:
        xs = np.array([pt[1] - rx for pt in leg_nodes_xy_m], dtype=float)
        ys = np.array([pt[2] - ry for pt in leg_nodes_xy_m], dtype=float)
        a_z = np.vstack([np.ones(n_legs, dtype=float), ys, -xs])
        g_z = a_z @ a_z.T

        x_bar = float(np.mean(xs))
        y_bar = float(np.mean(ys))
        dx = xs - x_bar
        dy = ys - y_bar
        j_polar = float(np.sum(dx * dx + dy * dy))

        if j_polar > 1e-6 and int(np.linalg.matrix_rank(a_z, tol=1e-6)) == 3:
            try:
                lam = np.linalg.solve(g_z, np.array([fz_kN, mx_kNm, my_kNm], dtype=float))
                fz_vec = a_z.T @ lam
                mz_c = mz_kNm - (x_bar * fy_kN - y_bar * fx_kN)
                fx_vec = (fx_kN / n_legs) - (mz_c / j_polar) * dy
                fy_vec = (fy_kN / n_legs) + (mz_c / j_polar) * dx
                return [
                    (
                        leg_nodes_xy_m[i][0],
                        float(fx_vec[i]),
                        float(fy_vec[i]),
                        float(fz_vec[i]),
                        0.0,
                        0.0,
                        0.0,
                    )
                    for i in range(n_legs)
                ]
            except np.linalg.LinAlgError:
                pass

    return [(fallback_nid, fx_kN, fy_kN, fz_kN, mx_kNm, my_kNm, mz_kNm)]


def _build_leg_patch_weights(
    leg_nid: int,
    leg_xy_m: tuple[float, float],
    node_xy_m: dict[int, tuple[float, float]],
    patch_radius_m: float,
) -> list[tuple[int, float]]:
    """픽싱앵글 정착폭(약 0.5~0.6m)을 모사해 단일 레그 하중을 반경 patch_radius_m 내 인접 절점 패치에 분산.

    - 중심 절점 약 50~60%, 인접 절점 약 40~50%의 양(+) 가중치를 부여한 뒤,
      Lagrange 투영으로 Σ p_j = 1, Σ (x_j - x0)·p_j = 0, Σ (y_j - y0)·p_j = 0 을
      기계 정밀도(1e-12)로 만족시켜 전체 6자유도 합력·모멘트 평형을 오차 0으로 보존함.
    - 경계 절단 등으로 양의 평형 가중치 구성이 불가하면 해당 레그 단독(1.0)으로 안전 폴백.
    """
    if patch_radius_m <= 1e-6:
        return [(leg_nid, 1.0)]

    x0, y0 = float(leg_xy_m[0]), float(leg_xy_m[1])
    patch_nodes: list[tuple[int, float, float, float]] = []
    for nid, (xm, ym) in node_xy_m.items():
        dist = math.hypot(xm - x0, ym - y0)
        if dist <= patch_radius_m + 1e-6:
            patch_nodes.append((nid, xm, ym, dist))

    m = len(patch_nodes)
    if m < 3:
        return [(leg_nid, 1.0)]

    xs = np.array([p[1] for p in patch_nodes], dtype=float)
    ys = np.array([p[2] for p in patch_nodes], dtype=float)
    dists = np.array([p[3] for p in patch_nodes], dtype=float)

    p0 = np.where(dists < 1e-6, 1.0, np.maximum(0.15, 0.5 * (1.0 - dists / (patch_radius_m * 1.35))))
    p0_sum = float(np.sum(p0))
    if p0_sum <= 1e-12:
        return [(leg_nid, 1.0)]
    p0 = p0 / p0_sum

    a_mat = np.vstack([np.ones(m, dtype=float), xs - x0, ys - y0])  # (3, m)
    g_mat = (a_mat * p0) @ a_mat.T  # (3, 3)
    if int(np.linalg.matrix_rank(g_mat, tol=1e-9)) < 3:
        return [(leg_nid, 1.0)]

    try:
        res = np.array([1.0, 0.0, 0.0], dtype=float) - (a_mat @ p0)
        lam = np.linalg.solve(g_mat, res)
        p_vec = p0 + p0 * (a_mat.T @ lam)
    except np.linalg.LinAlgError:
        return [(leg_nid, 1.0)]

    if (
        not np.all(np.isfinite(p_vec))
        or float(np.min(p_vec)) <= 1e-6
        or abs(float(np.sum(p_vec)) - 1.0) > 1e-6
        or abs(float(np.sum((xs - x0) * p_vec))) > 1e-6
        or abs(float(np.sum((ys - y0) * p_vec))) > 1e-6
    ):
        return [(leg_nid, 1.0)]

    return [(patch_nodes[i][0], float(p_vec[i])) for i in range(m)]


def _subdivide_axis_coordinates(
    raw_coords: set[float],
    bound_min: float,
    bound_max: float,
    max_panel_m: float = 1.0,
    min_gap_m: float = 0.05,
) -> list[float]:
    """Create sorted unique grid coordinates clamped to [bound_min, bound_max] with sliver-element merging."""
    b_min = round(float(bound_min), 4)
    b_max = round(float(bound_max), 4)
    anchors = {b_min, b_max}
    if b_min + min_gap_m < 0.0 < b_max - min_gap_m:
        anchors.add(0.0)

    # Only include interior coordinates strictly inside [b_min, b_max] and at least min_gap_m from anchors
    clamped = set(anchors)
    for v in sorted(raw_coords):
        rv = round(float(v), 4)
        if rv < b_min - 1e-6 or rv > b_max + 1e-6:
            continue
        if any(abs(rv - a) < min_gap_m for a in clamped):
            continue
        clamped.add(rv)

    sorted_pts = sorted(clamped)
    refined: list[float] = [sorted_pts[0]]
    for i in range(len(sorted_pts) - 1):
        a, b = sorted_pts[i], sorted_pts[i + 1]
        span = b - a
        if span <= 1e-6:
            continue
        n_div = max(1, int(math.ceil(span / max_panel_m - 1e-9)))
        for k in range(1, n_div + 1):
            refined.append(round(a + (span * k) / n_div, 4))
    return refined


def _kds_concrete_ec_MPa(fck_MPa: float) -> float:
    """KDS 14 20 10 concrete elastic modulus Ec = 8500 * (fck + delta_f)^(1/3) [MPa]."""
    delta_f = 4.0 if fck_MPa <= 40.0 else 6.0
    return 8500.0 * ((fck_MPa + delta_f) ** (1.0 / 3.0))


def _gravity_in_dist_unit(unit_sys: UnitSystem) -> float:
    """Standard gravity g = 9.81 m/s² expressed in selected DIST unit per s²."""
    return 9.81 / unit_sys.c_L


def _default_midas_windows_save_path(filename: str) -> str:
    """MIDAS GEN NX가 실행되는 Windows PC에서 별도 폴더 생성 없이 바로 저장 가능한 기본 .mgbx 경로."""
    return f"C:\\Users\\Public\\Documents\\{filename}"


def _find_governing_crane_case(cases: list, cap_thickness_m: float = 0.0) -> Any:
    """Select the governing crane load row (max overturning moment at cap bottom, tie-break by vertical load)."""
    return max(
        cases,
        key=lambda c: (
            abs(c.M_overturning_kNm) + abs(c.H_horizontal_kN) * cap_thickness_m,
            c.P_vertical_kN,
        ),
    )


class MidasGenNxAdapter:
    """Builder & REST client converting a Phase 1 SingleDesignEvaluation into MIDAS GEN NX payloads."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        constants: DesignConstants | None = None,
    ) -> None:
        load_dotenv()
        raw_url = base_url if base_url is not None else os.getenv("MIDAS_BASE_URL", "")
        raw_key = api_key if api_key is not None else os.getenv("MIDAS_API_KEY", "")
        self.base_url = raw_url.strip().strip('"').strip("'").rstrip("/")
        self.api_key = raw_key.strip().strip('"').strip("'")
        self.constants = constants or load_design_constants()

    @property
    def is_live_configured(self) -> bool:
        return bool(
            self.base_url
            and self.api_key
            and self.api_key != "your_midas_mapi_key_here"
        )

    def _validate_ascii_credentials(self) -> None:
        if not self.base_url.isascii():
            raise ValueError(
                "MIDAS Base URL에 한글 또는 비영문 문자가 포함되어 있습니다. "
                "예: https://moa-engineers.midasit.com:443/gen"
            )
        if not self.api_key.isascii():
            raise ValueError(
                "MAPI-Key에 한글 또는 비영문 문자가 포함되어 있습니다. "
                "MIDAS GEN NX → Apps → API Settings에서 복사한 순수 영문/숫자 MAPI-Key만 붙여넣어 주세요."
            )

    def _headers(self) -> dict[str, str]:
        self._validate_ascii_credentials()
        return {
            "Content-Type": "application/json",
            "MAPI-Key": self.api_key,
        }

    def build_model_bundle(
        self,
        design_input: AutoDesignInput,
        evaluation: SingleDesignEvaluation,
        unit_sys: UnitSystem | None = None,
        boundary_config: MidasBoundaryConfig | None = None,
        max_plate_mesh_m: float = 1.0,
        save_file_path: str | None = None,
    ) -> MidasModelBundle:
        """Build complete ordered MIDAS GEN NX REST API payloads strictly matching midas_api_manual.md."""
        consts = self.constants
        us = unit_sys or UnitSystem(
            force=consts.midas_options.default_force_unit,
            dist=consts.midas_options.default_dist_unit,
        )
        bc = boundary_config or MidasBoundaryConfig(
            tip_support_mode=consts.midas_options.default_tip_support_mode,
            tip_vertical_spring_SDz_kN_per_m=None,
            shaft_vertical_spring_SDz_kN_per_m=consts.midas_options.default_shaft_vertical_spring_SDz_kN_per_m,
            restrain_tip_torsion_Rz=consts.midas_options.default_restrain_tip_torsion_Rz,
        )

        geom = evaluation.geometry
        pile = evaluation.pile
        Bx = geom.cap_width_x_m
        By = geom.cap_width_y_m
        H_cap = geom.cap_thickness_m

        steps: list[MidasApiStep] = []

        def _add(method: str, endpoint: str, desc: str, payload: dict[str, Any]) -> None:
            steps.append(
                MidasApiStep(
                    step_no=len(steps) + 1,
                    method=method,
                    endpoint=endpoint,
                    description=desc,
                    payload=payload,
                )
            )

        # ------------------------------------------------------------------
        # 1. /doc/NEW & 2. /db/UNIT (Section 2 & Section 3)
        # ------------------------------------------------------------------
        _add("POST", "/doc/NEW", "새 MIDAS GEN NX 프로젝트 생성", {"Argument": {}})
        _add(
            "PUT",
            "/db/UNIT",
            f"단위계 설정 (FORCE={us.force}, DIST={us.dist})",
            us.to_midas_db_unit_payload(),
        )

        # ------------------------------------------------------------------
        # 3. /db/MATL — Material 1: PHC Pile, Material 2: Pile Cap Concrete (Section 9.1)
        # ------------------------------------------------------------------
        g_dist = _gravity_in_dist_unit(us)
        pile_elast = _sig_round(us.MPa_to_stress(pile.Ep_MPa), 8)
        pile_den = _sig_round(us.kN_m3_to_unit_weight(25.0), 8)
        pile_mass = _sig_round(pile_den / g_dist, 8)

        fck = design_input.design_constraints.fck_MPa
        cap_ec_MPa = _kds_concrete_ec_MPa(fck)
        cap_elast = _sig_round(us.MPa_to_stress(cap_ec_MPa), 8)
        cap_den = _sig_round(us.kN_m3_to_unit_weight(consts.material_constants.gamma_concrete_kN_m3), 8)
        cap_mass = _sig_round(cap_den / g_dist, 8)

        matl_payload: dict[str, Any] = {
            "Assign": {
                "1": {
                    "TYPE": "USER",
                    "NAME": pile.name.replace(" ", "_"),
                    "HE_SPEC": 0,
                    "HE_COND": 0,
                    "PLMT": 0,
                    "P_NAME": "",
                    "bMASS_DENS": True,
                    "DAMP_RAT": 0.05,
                    "PARAM": [
                        {
                            "P_TYPE": 2,
                            "ELAST": pile_elast,
                            "POISN": consts.material_constants.pile_poisson_ratio,
                            "THERMAL": 1e-05,
                            "DEN": pile_den,
                            "MASS": pile_mass,
                        }
                    ],
                },
                "2": {
                    "TYPE": "USER",
                    "NAME": f"CONC_fck{int(round(fck))}",
                    "HE_SPEC": 0,
                    "HE_COND": 0,
                    "PLMT": 0,
                    "P_NAME": "",
                    "bMASS_DENS": True,
                    "DAMP_RAT": 0.05,
                    "PARAM": [
                        {
                            "P_TYPE": 2,
                            "ELAST": cap_elast,
                            "POISN": consts.material_constants.concrete_poisson_ratio,
                            "THERMAL": 1e-05,
                            "DEN": cap_den,
                            "MASS": cap_mass,
                        }
                    ],
                },
            }
        }
        _add("POST", "/db/MATL", "말뚝(ID=1) 및 기초판 콘크리트(ID=2) 재료 물성 등록", matl_payload)

        # ------------------------------------------------------------------
        # 4. /db/SECT — PHC Hollow Pipe ("P") or Solid Round ("SR") (Section 9.2)
        # ------------------------------------------------------------------
        d_user = round(us.m_to_dist(pile.diameter_m), 6)
        if pile.thickness_m is not None and pile.thickness_m > 0.0:
            shape_code = "P"
            vsize = [d_user, round(us.m_to_dist(pile.thickness_m), 6), 0, 0, 0, 0, 0, 0, 0, 0]
        else:
            shape_code = "SR"
            vsize = [d_user, 0, 0, 0, 0, 0, 0, 0, 0, 0]

        sect_payload: dict[str, Any] = {
            "Assign": {
                "1": {
                    "SECTTYPE": "DBUSER",
                    "SECT_NAME": pile.name.replace(" ", "_"),
                    "SECT_BEFORE": {
                        "OFFSET_PT": "CC",
                        "OFFSET_CENTER": 0,
                        "USER_OFFSET_REF": 0,
                        "HORZ_OFFSET_OPT": 0,
                        "USERDEF_OFFSET_YI": 0,
                        "VERT_OFFSET_OPT": 0,
                        "USERDEF_OFFSET_ZI": 0,
                        "USE_SHEAR_DEFORM": True,
                        "USE_WARPING_EFFECT": False,
                        "SHAPE": shape_code,
                        "DATATYPE": 2,
                        "SECT_I": {"vSIZE": vsize},
                    },
                }
            }
        }
        _add("POST", "/db/SECT", f"말뚝 단면 등록 (DBUSER SHAPE={shape_code})", sect_payload)

        # ------------------------------------------------------------------
        # 5. /db/THIK — Pile Cap Plate Value Thickness (Section 9.3)
        # ------------------------------------------------------------------
        thik_payload: dict[str, Any] = {
            "Assign": {
                "1": {
                    "NAME": f"CAP_H{H_cap:.2f}m",
                    "TYPE": "VALUE",
                    "bINOUT": False,
                    "T_IN": round(us.m_to_dist(H_cap), 6),
                    "T_OUT": 0,
                    "O_VALUE": 0,
                }
            }
        }
        _add("POST", "/db/THIK", f"기초판 Plate 두께 등록 (H={H_cap:.2f}m)", thik_payload)

        # ------------------------------------------------------------------
        # 6. /db/NODE — Conforming Pile Cap Grid (z=0) + 0.5m Discretized Pile Shafts (Section 4)
        # ------------------------------------------------------------------
        x_raw = {-0.5 * Bx, 0.0, 0.5 * Bx} | {c.x_m for c in geom.coordinates}
        y_raw = {-0.5 * By, 0.0, 0.5 * By} | {c.y_m for c in geom.coordinates}
        x_grid = _subdivide_axis_coordinates(
            x_raw, bound_min=-0.5 * Bx, bound_max=0.5 * Bx, max_panel_m=max_plate_mesh_m, min_gap_m=0.05
        )
        y_grid = _subdivide_axis_coordinates(
            y_raw, bound_min=-0.5 * By, bound_max=0.5 * By, max_panel_m=max_plate_mesh_m, min_gap_m=0.05
        )

        node_assign: dict[str, dict[str, float]] = {}
        cap_grid_node_ids: dict[tuple[int, int], int] = {}
        coord_to_cap_node: dict[tuple[float, float], int] = {}
        next_node_id = 1

        for iy, y_val in enumerate(y_grid):
            for ix, x_val in enumerate(x_grid):
                nid = next_node_id
                next_node_id += 1
                cap_grid_node_ids[(ix, iy)] = nid
                coord_to_cap_node[(round(x_val, 4), round(y_val, 4))] = nid
                node_assign[str(nid)] = {
                    "X": _sig_round(us.m_to_dist(x_val), 8),
                    "Y": _sig_round(us.m_to_dist(y_val), 8),
                    "Z": 0.0,
                }

        mast_center_node_id = coord_to_cap_node.get((0.0, 0.0))
        if mast_center_node_id is None:
            mast_center_node_id = min(
                coord_to_cap_node.items(),
                key=lambda kv: kv[0][0] ** 2 + kv[0][1] ** 2,
            )[1]

        # Pile depth discretization matching Phase 1 1D FEM (0.5m elements)
        z_depths = build_depth_mesh(
            geom.pile_length_m, consts.analysis_options.pile_element_length_m
        )
        s_char = geom.characteristic_spacing_m
        s_ratio = (s_char / pile.diameter_m) if s_char > 0.0 else None
        kh_red = consts.group_pile_factors.interpolate_kh_reduction(s_ratio)
        lat_springs_kN_m = compute_nodal_soil_springs(
            z_nodes=z_depths,
            soil_profile=design_input.soil_profile,
            diameter_m=pile.diameter_m,
            kh_reduction_factor=kh_red,
        )

        pile_node_chains: list[list[int]] = []
        pile_head_node_ids: list[int] = []
        pile_tip_node_ids: list[int] = []

        for c in geom.coordinates:
            p_key = (round(c.x_m, 4), round(c.y_m, 4))
            head_nid = coord_to_cap_node.get(p_key)
            if head_nid is None:
                # Snap to nearest cap grid node if within sliver-merge tolerance (0.05m)
                best_k, best_nid = min(
                    coord_to_cap_node.items(),
                    key=lambda kv: math.hypot(kv[0][0] - c.x_m, kv[0][1] - c.y_m),
                )
                if math.hypot(best_k[0] - c.x_m, best_k[1] - c.y_m) <= 0.05 + 1e-6:
                    head_nid = best_nid
                else:
                    head_nid = next_node_id
                    next_node_id += 1
                    node_assign[str(head_nid)] = {
                        "X": _sig_round(us.m_to_dist(c.x_m), 8),
                        "Y": _sig_round(us.m_to_dist(c.y_m), 8),
                        "Z": 0.0,
                    }
            chain = [head_nid]
            head_x_m = c.x_m if head_nid not in coord_to_cap_node.values() else next(
                (k[0] for k, v in coord_to_cap_node.items() if v == head_nid), c.x_m
            )
            head_y_m = c.y_m if head_nid not in coord_to_cap_node.values() else next(
                (k[1] for k, v in coord_to_cap_node.items() if v == head_nid), c.y_m
            )
            for z_val in z_depths[1:]:
                nid = next_node_id
                next_node_id += 1
                node_assign[str(nid)] = {
                    "X": _sig_round(us.m_to_dist(head_x_m), 8),
                    "Y": _sig_round(us.m_to_dist(head_y_m), 8),
                    "Z": _sig_round(us.m_to_dist(-float(z_val)), 8),
                }
                chain.append(nid)
            pile_node_chains.append(chain)
            pile_head_node_ids.append(chain[0])
            pile_tip_node_ids.append(chain[-1])

        _add("POST", "/db/NODE", f"절점 생성 (총 {len(node_assign)}개)", {"Assign": node_assign})

        # ------------------------------------------------------------------
        # 7. /db/ELEM — Pile Beam Elements + Pile Cap Thick Plate Elements (Section 5)
        # ------------------------------------------------------------------
        elem_assign: dict[str, dict[str, Any]] = {}
        pile_beam_elem_ids: list[int] = []
        pile_top_beam_elem_ids: list[int] = []
        cap_plate_elem_ids: list[int] = []
        next_elem_id = 1

        for chain in pile_node_chains:
            for k in range(len(chain) - 1):
                eid = next_elem_id
                next_elem_id += 1
                elem_assign[str(eid)] = {
                    "TYPE": "BEAM",
                    "MATL": 1,
                    "SECT": 1,
                    "NODE": [chain[k], chain[k + 1]],
                    "ANGLE": 0,
                }
                pile_beam_elem_ids.append(eid)
                if k == 0:
                    pile_top_beam_elem_ids.append(eid)

        for iy in range(len(y_grid) - 1):
            for ix in range(len(x_grid) - 1):
                eid = next_elem_id
                next_elem_id += 1
                n_bl = cap_grid_node_ids[(ix, iy)]
                n_br = cap_grid_node_ids[(ix + 1, iy)]
                n_tr = cap_grid_node_ids[(ix + 1, iy + 1)]
                n_tl = cap_grid_node_ids[(ix, iy + 1)]
                elem_assign[str(eid)] = {
                    "TYPE": "PLATE",
                    "MATL": 2,
                    "SECT": 1,
                    "NODE": [n_bl, n_br, n_tr, n_tl],
                    "ANGLE": 0,
                    "STYPE": 1,  # Thick Plate
                }
                cap_plate_elem_ids.append(eid)

        _add(
            "POST",
            "/db/ELEM",
            f"요소 생성 (말뚝 Beam {len(pile_beam_elem_ids)}개 + 기초판 Plate {len(cap_plate_elem_ids)}개)",
            {"Assign": elem_assign},
        )

        # ------------------------------------------------------------------
        # 8. /db/NSPR — Multi-layer Horizontal + Vertical Point Springs (Section 6)
        # ------------------------------------------------------------------
        if bc.tip_support_mode == "spring":
            if bc.tip_vertical_spring_SDz_kN_per_m is not None:
                resolved_tip_sdz_kN_m = bc.tip_vertical_spring_SDz_kN_per_m
            else:
                _, resolved_tip_sdz_kN_m = compute_phc_vertical_spring_kv(
                    pile=pile,
                    pile_length_m=geom.pile_length_m,
                    constants=consts,
                )
            resolved_shaft_sdz_kN_m = bc.shaft_vertical_spring_SDz_kN_per_m
        else:
            resolved_tip_sdz_kN_m = 0.0
            resolved_shaft_sdz_kN_m = 0.0

        nspr_assign: dict[str, Any] = {}
        for chain in pile_node_chains:
            n_chain = len(chain)
            for idx_z, nid in enumerate(chain):
                sd_lat = _sig_round(us.kN_per_m_to_spring(float(lat_springs_kN_m[idx_z])), 8)
                if idx_z == n_chain - 1:
                    sd_vert_kN_m = resolved_tip_sdz_kN_m
                elif idx_z == 0:
                    sd_vert_kN_m = 0.0
                else:
                    sd_vert_kN_m = resolved_shaft_sdz_kN_m
                sd_vert = _sig_round(us.kN_per_m_to_spring(sd_vert_kN_m), 8)

                nspr_assign[str(nid)] = {
                    "ITEMS": [
                        {
                            "ID": 1,
                            "TYPE": "LINEAR",
                            "F_S": [False, False, False, False, False, False],
                            "SDR": [sd_lat, sd_lat, sd_vert, 0, 0, 0],
                            "DAMPING": False,
                            "GROUP_NAME": "",
                        }
                    ]
                }

        _add(
            "POST",
            "/db/NSPR",
            f"지층별 수평·연직 지반스프링 생성 (η={kh_red:.2f}, 선단모드={bc.tip_support_mode})",
            {"Assign": nspr_assign},
        )

        # ------------------------------------------------------------------
        # 9. /db/CONS — Pile Tip Constraints (Dz / Rz) (Section 9.5)
        # ------------------------------------------------------------------
        dz_flag = "1" if bc.tip_support_mode == "cons" else "0"
        rz_flag = "1" if bc.restrain_tip_torsion_Rz else "0"
        constraint_str = f"00{dz_flag}00{rz_flag}0"  # [DX, DY, DZ, RX, RY, RZ, RW]
        if constraint_str != "0000000":
            cons_assign = {
                str(tip_nid): {
                    "ITEMS": [
                        {
                            "ID": 1,
                            "GROUP_NAME": "",
                            "CONSTRAINT": constraint_str,
                        }
                    ]
                }
                for tip_nid in pile_tip_node_ids
            }
            _add(
                "POST",
                "/db/CONS",
                f"말뚝 선단 경계 구속 (CONSTRAINT='{constraint_str}')",
                {"Assign": cons_assign},
            )

        # ------------------------------------------------------------------
        # 10. /db/FRLS — Pinned Pile Head Release (i-Node My, Mz) (Section 9.6)
        # ------------------------------------------------------------------
        if geom.pile_head_condition == "pinned":
            frls_assign = {
                str(top_eid): {
                    "ITEMS": [
                        {
                            "ID": 1,
                            "GROUP_NAME": "",
                            "bVALUE": False,
                            "FLAG_I": "0000110",
                            "VALUE_I": [0, 0, 0, 0, 0, 0, 0],
                            "FLAG_J": "0000000",
                            "VALUE_J": [0, 0, 0, 0, 0, 0, 0],
                        }
                    ]
                }
                for top_eid in pile_top_beam_elem_ids
            }
            _add(
                "POST",
                "/db/FRLS",
                "말뚝 두부 힌지(Pinned) 조건 — 최상단 Beam i단 My·Mz 해제",
                {"Assign": frls_assign},
            )

        # ------------------------------------------------------------------
        # 11. /db/STLD — Static Load Cases (DL + Vertical/Lateral Split for exact 0.9D+1.3W) (Section 7)
        # ------------------------------------------------------------------
        sp = design_input.soil_profile
        submerged_h = max(0.0, H_cap - sp.groundwater_depth_from_cap_top_m) if sp.apply_buoyancy else 0.0
        u_buoy_kN = Bx * By * submerged_h * consts.material_constants.gamma_water_kN_m3 if sp.apply_buoyancy else 0.0
        has_buoyancy = sp.apply_buoyancy and u_buoy_kN > 1e-6

        stld_defs = [
            ("1", "DL", "D", "Pile Cap and Pile Self-Weight"),
            ("2", "TC_IN_V", "L", "In-Service Vertical Load P"),
            ("3", "TC_IN_0", "L", "In-Service 0 deg Lateral/Moment/Torsion"),
            ("4", "TC_IN_45", "L", "In-Service 45 deg Lateral/Moment/Torsion"),
            ("5", "TC_OUT_V", "W", "Out-of-Service Vertical Load P"),
            ("6", "TC_OUT_0", "W", "Out-of-Service 0 deg Lateral/Moment/Torsion"),
            ("7", "TC_OUT_45", "W", "Out-of-Service 45 deg Lateral/Moment/Torsion"),
        ]
        if has_buoyancy:
            stld_defs.append(("8", "BUOY", "L", "Hydrostatic Buoyancy Upward Force"))

        stld_payload = {
            "Assign": {
                idx_s: {"NAME": name, "TYPE": ltype, "DESC": desc}
                for idx_s, name, ltype, desc in stld_defs
            }
        }
        static_lc_names = [name for _, name, _, _ in stld_defs]
        _add("POST", "/db/STLD", "정적 하중케이스 등록 (DL, 수직·수평/모멘트 분리 0°/45° 가동·비가동)", stld_payload)

        # ------------------------------------------------------------------
        # 12. /db/BODF — Self-Weight (-Z) (Section 9.4)
        # ------------------------------------------------------------------
        bodf_payload = {
            "Assign": {
                "1": {
                    "LCNAME": "DL",
                    "GROUP_NAME": "",
                    "FV": [0, 0, -1],
                }
            }
        }
        _add("POST", "/db/BODF", "구조물 자중(DL, -Z 방향) 등록", bodf_payload)

        # ------------------------------------------------------------------
        # 13. /db/CNLD — Crane Nodal Loads (Vertical P & Lateral/Moment/Torsion Separated) (Section 8)
        # ------------------------------------------------------------------
        in_case = _find_governing_crane_case(
            design_input.crane_loads.active_in_service_cases(),
            cap_thickness_m=H_cap if consts.analysis_options.include_H_times_Hcap_moment else 0.0,
        )
        out_case = _find_governing_crane_case(
            design_input.crane_loads.active_out_of_service_cases(),
            cap_thickness_m=H_cap if consts.analysis_options.include_H_times_Hcap_moment else 0.0,
        )

        cnld_items: list[dict[str, Any]] = [
            {
                "ID": 1,
                "LCNAME": "TC_IN_V",
                "GROUP_NAME": "",
                "FX": 0.0,
                "FY": 0.0,
                "FZ": _sig_round(-us.kN_to_force(in_case.P_vertical_kN), 8),
                "MX": 0.0,
                "MY": 0.0,
                "MZ": 0.0,
            },
            {
                "ID": 2,
                "LCNAME": "TC_OUT_V",
                "GROUP_NAME": "",
                "FX": 0.0,
                "FY": 0.0,
                "FZ": _sig_round(-us.kN_to_force(out_case.P_vertical_kN), 8),
                "MX": 0.0,
                "MY": 0.0,
                "MZ": 0.0,
            },
        ]
        cnld_lat_specs = [
            (3, "TC_IN_0", in_case, 0.0),
            (4, "TC_IN_45", in_case, 45.0),
            (5, "TC_OUT_0", out_case, 0.0),
            (6, "TC_OUT_45", out_case, 45.0),
        ]
        for item_id, lc_name, c_case, ang_deg in cnld_lat_specs:
            rad = math.radians(ang_deg)
            H_kN = abs(c_case.H_horizontal_kN)
            M_kNm = abs(c_case.M_overturning_kNm)
            if consts.analysis_options.include_H_times_Hcap_moment:
                M_eff_kNm = M_kNm + H_kN * H_cap
            else:
                M_eff_kNm = M_kNm

            cnld_items.append(
                {
                    "ID": item_id,
                    "LCNAME": lc_name,
                    "GROUP_NAME": "",
                    "FX": _sig_round(us.kN_to_force(H_kN * math.cos(rad)), 8),
                    "FY": _sig_round(us.kN_to_force(H_kN * math.sin(rad)), 8),
                    "FZ": 0.0,
                    "MX": _sig_round(-us.kNm_to_moment(M_eff_kNm * math.sin(rad)), 8),
                    "MY": _sig_round(us.kNm_to_moment(M_eff_kNm * math.cos(rad)), 8),
                    "MZ": _sig_round(us.kNm_to_moment(c_case.T_torsion_kNm), 8),
                }
            )

        if has_buoyancy:
            cnld_items.append(
                {
                    "ID": 7,
                    "LCNAME": "BUOY",
                    "GROUP_NAME": "",
                    "FX": 0.0,
                    "FY": 0.0,
                    "FZ": _sig_round(us.kN_to_force(u_buoy_kN), 8),
                    "MX": 0.0,
                    "MY": 0.0,
                    "MZ": 0.0,
                }
            )

        cnld_payload = {
            "Assign": {
                str(mast_center_node_id): {
                    "ITEMS": cnld_items,
                }
            }
        }
        _add(
            "POST",
            "/db/CNLD",
            f"마스트 중앙 절점(Node #{mast_center_node_id}) 0°/45° 타워크레인 집중하중(수직·수평 분리) 재하",
            cnld_payload,
        )

        # ------------------------------------------------------------------
        # 14. /db/LCOM-GEN — Service & Ultimate Load Combinations from YAML (Section 9.7)
        # ------------------------------------------------------------------
        lcom_assign: dict[str, Any] = {}
        load_combo_names: list[str] = []
        lcom_idx = 1

        def _append_lcoms(factor_dict: dict[str, Any], prefix: str, is_ult: bool) -> None:
            nonlocal lcom_idx
            for idx_f, (c_name, f_set) in enumerate(factor_dict.items(), start=1):
                l_state = f_set.resolved_load_state(c_name)
                tc_v_lc = "TC_OUT_V" if l_state == "out_of_service" else "TC_IN_V"
                crane_lat_lcs = ["TC_OUT_0", "TC_OUT_45"] if l_state == "out_of_service" else ["TC_IN_0", "TC_IN_45"]

                if not design_input.crane_loads.is_factored:
                    f_p = float(f_set.crane_P)
                    f_lat = float(f_set.crane_M)
                elif is_ult:
                    f_p = 1.0
                    f_lat = 1.0
                else:
                    div = (
                        consts.factored_input_conversion.out_of_service_divisor
                        if l_state == "out_of_service"
                        else consts.factored_input_conversion.in_service_divisor
                    )
                    f_p = round(float(f_set.crane_P) / div, 6)
                    f_lat = round(float(f_set.crane_M) / div, 6)

                for tc_lc in crane_lat_lcs:
                    ang_suffix = "45" if tc_lc.endswith("45") else "0"
                    lc_title = f"{prefix}{idx_f}_{ang_suffix}"
                    vcomb_entries = [
                        {"ANAL": "ST", "LCNAME": "DL", "FACTOR": f_set.dead_cap},
                        {"ANAL": "ST", "LCNAME": tc_v_lc, "FACTOR": f_p},
                        {"ANAL": "ST", "LCNAME": tc_lc, "FACTOR": f_lat},
                    ]
                    if has_buoyancy:
                        vcomb_entries.append({"ANAL": "ST", "LCNAME": "BUOY", "FACTOR": f_set.buoyancy})
                    lcom_assign[str(lcom_idx)] = {
                        "NAME": lc_title,
                        "ACTIVE": "ACTIVE",
                        "bCB": False,
                        "iTYPE": 0,
                        "DESC": f"{'Ultimate' if is_ult else 'Service'} {c_name} ({ang_suffix} deg)",
                        "vCOMB": vcomb_entries,
                    }
                    load_combo_names.append(lc_title)
                    lcom_idx += 1

        _append_lcoms(consts.service_load_factors, "SVC", is_ult=False)
        _append_lcoms(consts.ultimate_load_factors, "ULT", is_ult=True)

        _add(
            "POST",
            "/db/LCOM-GEN",
            f"YAML 기반 사용하중·계수하중 조합 {len(load_combo_names)}건 등록",
            {"Assign": lcom_assign},
        )

        # ------------------------------------------------------------------
        # 15. /doc/SAVEAS & 16. /doc/ANAL — Commit .mgb file before running solver (Section 2)
        # ------------------------------------------------------------------
        mgb_path = (
            save_file_path.strip()
            if (save_file_path and save_file_path.strip())
            else _default_midas_windows_save_path(f"tc_pile_{geom.n_piles}P.mgbx")
        )
        _add("POST", "/doc/SAVEAS", f"해석용 모델 파일 저장 ({mgb_path})", {"Argument": mgb_path})
        _add("POST", "/doc/ANAL", "MIDAS GEN NX 정적 해석 실행", {"Argument": {}})

        # ------------------------------------------------------------------
        # 16. /post/TABLE Requests (Section 10 — DISPLACEMENTG, BEAMFORCE, REACTIONG, PLATEFORCEUL)
        # ------------------------------------------------------------------
        table_unit = {"FORCE": us.force, "DIST": us.dist_label}
        svc_cb_names = [f"{name}(CB)" for name in load_combo_names if name.startswith("SVC")]
        ult_cb_names = [f"{name}(CB)" for name in load_combo_names if name.startswith("ULT")]

        post_table_requests: dict[str, dict[str, Any]] = {
            "DISPLACEMENTG": {
                "Argument": {
                    "TABLE_NAME": "Pile_Head_Displacement",
                    "TABLE_TYPE": "DISPLACEMENTG",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 6},
                    "COMPONENTS": ["Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"],
                    "NODE_ELEMS": {"KEYS": pile_head_node_ids},
                    "LOAD_CASE_NAMES": svc_cb_names,
                    "OPT_CS": False,
                }
            },
            "BEAMFORCE": {
                "Argument": {
                    "TABLE_NAME": "Pile_Beam_Force",
                    "TABLE_TYPE": "BEAMFORCE",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 4},
                    "COMPONENTS": [],
                    "NODE_ELEMS": {"KEYS": pile_beam_elem_ids},
                    "LOAD_CASE_NAMES": svc_cb_names,
                    "OPT_CS": False,
                }
            },
            "REACTIONG": {
                "Argument": {
                    "TABLE_NAME": "Pile_Tip_Reaction",
                    "TABLE_TYPE": "REACTIONG",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 4},
                    "COMPONENTS": ["Node", "Load", "FX", "FY", "FZ", "MX", "MY", "MZ"],
                    "NODE_ELEMS": {"KEYS": pile_tip_node_ids},
                    "LOAD_CASE_NAMES": svc_cb_names,
                    "OPT_CS": False,
                }
            },
            "PLATEFORCEUL": {
                "Argument": {
                    "TABLE_NAME": "Cap_Plate_Force_UL",
                    "TABLE_TYPE": "PLATEFORCEUL",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 4},
                    "COMPONENTS": [],
                    "NODE_ELEMS": {"KEYS": cap_plate_elem_ids},
                    "LOAD_CASE_NAMES": ult_cb_names,
                    "OPT_CS": False,
                }
            },
        }

        return MidasModelBundle(
            unit_system=us,
            boundary_config=bc,
            mast_center_node_id=mast_center_node_id,
            pile_head_node_ids=pile_head_node_ids,
            pile_tip_node_ids=pile_tip_node_ids,
            pile_top_beam_elem_ids=pile_top_beam_elem_ids,
            pile_beam_elem_ids=pile_beam_elem_ids,
            cap_plate_elem_ids=cap_plate_elem_ids,
            static_load_case_names=static_lc_names,
            load_combo_names=load_combo_names,
            steps=steps,
            post_table_requests=post_table_requests,
        )

    def build_spread_model_bundle(
        self,
        design_input: AutoDesignInput,
        evaluation: SpreadFootingEvaluation,
        unit_sys: UnitSystem | None = None,
        spread_config: SpreadMidasConfig | None = None,
        save_file_path: str | None = None,
    ) -> SpreadMidasModelBundle:
        """지내력기초(직사각형·비정형 다각형) Thick Plate + 지반 스프링(COMP 무인장 / LINEAR) MIDAS GEN NX 번들 생성.

        핵심 설계:
        - 압축전담(COMP, Dz-) 스프링은 비선형 경계이므로 개별 하중 선형중첩이 불가함.
        - 따라서 모든 사용/계수 하중조합(0°/45°)을 자중(/db/BODF) + 크레인 하중(/db/CNLD)이 동시 재하되는
          독립 정적 하중케이스(/db/STLD)로 생성하고, 편의를 위해 포락 조합(ENV_SVC, ENV_ULT)을 /db/LCOM-GEN에 추가함.
        """
        consts = self.constants
        us = unit_sys or UnitSystem(force="KN", dist="M")
        geom = evaluation.geometry
        soil = evaluation.soil
        cfg = spread_config or SpreadMidasConfig(
            kv_kN_per_m3=default_spread_kv_kN_per_m3(soil.allowable_bearing_kPa)
        )

        steps: list[MidasApiStep] = []

        def _add(method: str, endpoint: str, desc: str, payload: dict[str, Any]) -> None:
            steps.append(
                MidasApiStep(
                    step_no=len(steps) + 1,
                    method=method,
                    endpoint=endpoint,
                    description=desc,
                    payload=payload,
                )
            )

        # 1. /doc/NEW & 2. /db/UNIT
        _add("POST", "/doc/NEW", "신규 MIDAS GEN NX 모델 초기화 (지내력기초)", {"Argument": {}})
        _add(
            "PUT",
            "/db/UNIT",
            f"단위계 설정 (FORCE={us.force}, DIST={us.dist})",
            us.to_midas_db_unit_payload(),
        )

        # 3. /db/MATL — Material 1: Footing Concrete (Isotropic P_TYPE=2, GEN NX 검증 스키마)
        fck_MPa = design_input.design_constraints.fck_MPa
        ec_cap_MPa = _kds_concrete_ec_MPa(fck_MPa)
        gamma_c_kN_m3 = consts.material_constants.gamma_concrete_kN_m3
        cap_poisson = consts.material_constants.concrete_poisson_ratio
        g_dist = _gravity_in_dist_unit(us)
        cap_den = _sig_round(us.kN_m3_to_unit_weight(gamma_c_kN_m3), 8)
        cap_mass = _sig_round(cap_den / g_dist, 8)

        matl_payload = {
            "Assign": {
                "1": {
                    "TYPE": "USER",
                    "NAME": f"CONC_fck{int(round(fck_MPa))}",
                    "HE_SPEC": 0,
                    "HE_COND": 0,
                    "PLMT": 0,
                    "P_NAME": "",
                    "bMASS_DENS": True,
                    "DAMP_RAT": 0.05,
                    "PARAM": [
                        {
                            "P_TYPE": 2,
                            "ELAST": _sig_round(us.MPa_to_stress(ec_cap_MPa), 8),
                            "POISN": cap_poisson,
                            "THERMAL": 1.0e-5,
                            "DEN": cap_den,
                            "MASS": cap_mass,
                        }
                    ],
                }
            }
        }
        _add("POST", "/db/MATL", f"지내력기초 콘크리트 재료 물성 등록 (fck={fck_MPa:.0f} MPa)", matl_payload)

        # 4. /db/THIK — Footing Thick Plate Thickness
        H_cap = geom.cap_thickness_m
        thik_payload = {
            "Assign": {
                "1": {
                    "NAME": f"CAP_H{int(round(H_cap * 1000))}",
                    "TYPE": "VALUE",
                    "bINOUT": False,
                    "T_IN": _sig_round(us.m_to_dist(H_cap), 8),
                    "T_OUT": 0,
                    "O_VALUE": 0,
                }
            }
        }
        _add("POST", "/db/THIK", f"기초판 Plate 두께 등록 (H={H_cap:.2f} m)", thik_payload)

        # 5. /db/NODE & 6. /db/ELEM — Conforming Rect or Irregular Polygon Thick Plate Mesh
        mx_m, my_m = design_input.crane_loads.effective_mast_dims_m()
        extra_cols = list(geom.extra_column_loads or [])

        if geom.is_irregular_cap and geom.cap_polygon_xy_m:
            poly_verts = geom.resolved_cap_polygon_xy_m
            x_min, x_max, y_min, y_max = geom.cap_bbox_xy_m
        else:
            poly_verts = []
            x_min, x_max = -0.5 * geom.cap_width_x_m, 0.5 * geom.cap_width_x_m
            y_min, y_max = -0.5 * geom.cap_width_y_m, 0.5 * geom.cap_width_y_m

        ox_m = float(geom.mast_offset_x_m)
        oy_m = float(geom.mast_offset_y_m)
        mast_corners_m = geom.mast_corner_coords_xy_m(mx_m, my_m)

        raw_x: set[float] = {0.0, ox_m, x_min, x_max}
        raw_y: set[float] = {0.0, oy_m, y_min, y_max}
        for lx_m, ly_m in mast_corners_m:
            raw_x.add(lx_m)
            raw_y.add(ly_m)
        for vx, vy in poly_verts:
            raw_x.add(vx)
            raw_y.add(vy)
        for col_ld in extra_cols:
            raw_x.add(float(col_ld.x_m))
            raw_y.add(float(col_ld.y_m))

        x_grid = _subdivide_axis_coordinates(raw_x, x_min, x_max, max_panel_m=cfg.mesh_size_m, min_gap_m=0.08)
        y_grid = _subdivide_axis_coordinates(raw_y, y_min, y_max, max_panel_m=cfg.mesh_size_m, min_gap_m=0.08)

        # 활성 Plate 셀 판정 (비정형 다각형은 셀 중심점 내부 포함 여부로 마스킹)
        active_cells: list[tuple[int, int, float]] = []
        for iy in range(len(y_grid) - 1):
            y0, y1 = y_grid[iy], y_grid[iy + 1]
            yc = 0.5 * (y0 + y1)
            for ix in range(len(x_grid) - 1):
                x0, x1 = x_grid[ix], x_grid[ix + 1]
                xc = 0.5 * (x0 + x1)
                if poly_verts and not point_in_polygon(xc, yc, poly_verts):
                    continue
                cell_area = max(0.0, (x1 - x0) * (y1 - y0))
                if cell_area > 1e-8:
                    active_cells.append((ix, iy, cell_area))

        if not active_cells:
            raise ValueError("지내력기초 MIDAS Plate 메쉬에 유효한 활성 요소가 생성되지 않았습니다.")

        # 활성 셀에 참조되는 절점만 번호 부여 (고립 절점 방지)
        used_grid_pts: set[tuple[int, int]] = set()
        for ix, iy, _ in active_cells:
            used_grid_pts.update({(ix, iy), (ix + 1, iy), (ix + 1, iy + 1), (ix, iy + 1)})

        node_assign: dict[str, Any] = {}
        grid_node_ids: dict[tuple[int, int], int] = {}
        node_xy_m: dict[int, tuple[float, float]] = {}
        next_node_id = 1
        for iy in range(len(y_grid)):
            for ix in range(len(x_grid)):
                if (ix, iy) not in used_grid_pts:
                    continue
                nid = next_node_id
                next_node_id += 1
                grid_node_ids[(ix, iy)] = nid
                xm, ym = x_grid[ix], y_grid[iy]
                node_xy_m[nid] = (xm, ym)
                node_assign[str(nid)] = {
                    "X": _sig_round(us.m_to_dist(xm), 8),
                    "Y": _sig_round(us.m_to_dist(ym), 8),
                    "Z": 0.0,
                }

        footing_node_ids = sorted(node_xy_m.keys())
        mast_center_node_id = min(
            footing_node_ids,
            key=lambda nid: (node_xy_m[nid][0] - ox_m) ** 2 + (node_xy_m[nid][1] - oy_m) ** 2,
        )
        mast_leg_node_ids: list[int] = []
        if mx_m > 1e-3 and my_m > 1e-3:
            for tx_m, ty_m in mast_corners_m:
                leg_nid = min(
                    footing_node_ids,
                    key=lambda nid: (node_xy_m[nid][0] - tx_m) ** 2 + (node_xy_m[nid][1] - ty_m) ** 2,
                )
                if leg_nid not in mast_leg_node_ids:
                    mast_leg_node_ids.append(leg_nid)
        if not mast_leg_node_ids:
            mast_leg_node_ids = [mast_center_node_id]
        mast_leg_nodes_xy = [(nid, node_xy_m[nid][0], node_xy_m[nid][1]) for nid in mast_leg_node_ids]
        # 각 픽싱앵글(마스트 레그) 정착폭(약 0.55m) 등가 패치 분산 가중치 사전 산정
        leg_patch_radius_m = (
            min(max(0.55, 1.05 * cfg.mesh_size_m), 0.42 * min(mx_m, my_m))
            if (len(mast_leg_node_ids) >= 3 and min(mx_m, my_m) > 0.5)
            else 0.0
        )
        leg_patch_map: dict[int, list[tuple[int, float]]] = {
            nid: _build_leg_patch_weights(nid, (lx, ly), node_xy_m, leg_patch_radius_m)
            for nid, lx, ly in mast_leg_nodes_xy
        }

        _add(
            "POST",
            "/db/NODE",
            f"지내력기초 Plate 절점 생성 (총 {len(footing_node_ids)}개)",
            {"Assign": node_assign},
        )

        # Plate 요소 생성 및 절점별 지배면적(A_i = Σ A_e / 4)·요소 중심좌표 정밀 집계
        elem_assign: dict[str, Any] = {}
        cap_plate_elem_ids: list[int] = []
        node_trib_area: dict[int, float] = {nid: 0.0 for nid in footing_node_ids}
        elem_centers_xy_m: dict[int, tuple[float, float]] = {}
        elem_bounds_xy_m: dict[int, tuple[float, float, float, float]] = {}
        elem_node_ids: dict[int, tuple[int, int, int, int]] = {}
        total_area_m2 = 0.0
        next_elem_id = 1
        for ix, iy, cell_area in active_cells:
            eid = next_elem_id
            next_elem_id += 1
            n_bl = grid_node_ids[(ix, iy)]
            n_br = grid_node_ids[(ix + 1, iy)]
            n_tr = grid_node_ids[(ix + 1, iy + 1)]
            n_tl = grid_node_ids[(ix, iy + 1)]
            elem_assign[str(eid)] = {
                "TYPE": "PLATE",
                "MATL": 1,
                "SECT": 1,
                "NODE": [n_bl, n_br, n_tr, n_tl],
                "ANGLE": 0,
                "STYPE": 1,  # Thick Plate
            }
            cap_plate_elem_ids.append(eid)
            elem_centers_xy_m[eid] = (
                round(0.5 * (x_grid[ix] + x_grid[ix + 1]), 4),
                round(0.5 * (y_grid[iy] + y_grid[iy + 1]), 4),
            )
            elem_bounds_xy_m[eid] = (
                round(float(x_grid[ix]), 4),
                round(float(y_grid[iy]), 4),
                round(float(x_grid[ix + 1]), 4),
                round(float(y_grid[iy + 1]), 4),
            )
            elem_node_ids[eid] = (n_bl, n_br, n_tr, n_tl)
            quarter_area = 0.25 * cell_area
            node_trib_area[n_bl] += quarter_area
            node_trib_area[n_br] += quarter_area
            node_trib_area[n_tr] += quarter_area
            node_trib_area[n_tl] += quarter_area
            total_area_m2 += cell_area

        _add(
            "POST",
            "/db/ELEM",
            f"기초판 Thick Plate 요소 생성 (총 {len(cap_plate_elem_ids)}개, 면적 {total_area_m2:.2f} m²)",
            {"Assign": elem_assign},
        )

        # 7. /db/NSPR — 절점별 지배면적 기반 지반 스프링 (COMP 무인장 Dz- / LINEAR)
        nspr_assign: dict[str, Any] = {}
        kh_kN_per_m3 = cfg.kv_kN_per_m3 * cfg.kh_ratio_of_kv
        for nid in footing_node_ids:
            area_i = node_trib_area[nid]
            sd_z = _sig_round(us.kN_per_m_to_spring(cfg.kv_kN_per_m3 * area_i), 8)
            sd_xy = _sig_round(us.kN_per_m_to_spring(kh_kN_per_m3 * area_i), 8)
            if cfg.spring_type == "COMP":
                nspr_assign[str(nid)] = {
                    "ITEMS": [
                        {
                            "ID": 1,
                            "TYPE": "LINEAR",
                            "F_S": [False, False, False, False, False, False],
                            "SDR": [sd_xy, sd_xy, 0.0, 0.0, 0.0, 0.0],
                            "DAMPING": False,
                            "GROUP_NAME": "",
                        },
                        {
                            "ID": 2,
                            "TYPE": "COMP",
                            "DIR": 5,  # Dz (-): 하향 침하 시 압축 저항, 상향 들뜸 시 무인장(0)
                            "STIFF": sd_z,
                            "GROUP_NAME": "",
                        },
                    ]
                }
            else:
                nspr_assign[str(nid)] = {
                    "ITEMS": [
                        {
                            "ID": 1,
                            "TYPE": "LINEAR",
                            "F_S": [False, False, False, False, False, False],
                            "SDR": [sd_xy, sd_xy, sd_z, 0.0, 0.0, 0.0],
                            "DAMPING": False,
                            "GROUP_NAME": "",
                        }
                    ]
                }

        spring_desc = (
            f"압축전담 무인장(COMP, Dz-) 연직스프링 + 수평안정스프링 생성 (kv={cfg.kv_kN_per_m3:,.0f} kN/m³, kh/kv={cfg.kh_ratio_of_kv:.2f})"
            if cfg.spring_type == "COMP"
            else f"선형 탄성(LINEAR) 지반스프링 생성 (kv={cfg.kv_kN_per_m3:,.0f} kN/m³, kh/kv={cfg.kh_ratio_of_kv:.2f})"
        )
        _add("POST", "/db/NSPR", spring_desc, {"Assign": nspr_assign})

        # 8. /db/STLD, 9. /db/BODF, 10. /db/CNLD — 비선형 무인장 정합용 동시 재하(Concurrent) 조합 케이스
        in_case = _find_governing_crane_case(
            design_input.crane_loads.active_in_service_cases(),
            cap_thickness_m=H_cap if consts.analysis_options.include_H_times_Hcap_moment else 0.0,
        )
        out_case = _find_governing_crane_case(
            design_input.crane_loads.active_out_of_service_cases(),
            cap_thickness_m=H_cap if consts.analysis_options.include_H_times_Hcap_moment else 0.0,
        )

        submerged_h = max(0.0, H_cap - soil.groundwater_depth_from_cap_top_m) if soil.apply_buoyancy else 0.0
        u_buoy_kN = total_area_m2 * submerged_h * consts.material_constants.gamma_water_kN_m3 if soil.apply_buoyancy else 0.0
        has_buoyancy = soil.apply_buoyancy and u_buoy_kN > 1e-6

        # 인접 기둥 추가 축하중 절점 매핑
        extra_col_nodes: list[tuple[int, float, str]] = []
        for col_ld in extra_cols:
            if abs(col_ld.P_vertical_kN) <= 1e-6:
                continue
            c_nid = min(
                footing_node_ids,
                key=lambda nid: (node_xy_m[nid][0] - col_ld.x_m) ** 2 + (node_xy_m[nid][1] - col_ld.y_m) ** 2,
            )
            extra_col_nodes.append((c_nid, float(col_ld.P_vertical_kN), col_ld.label))

        svc_factor_map = {
            "in_service": consts.service_load_factors["in_service"],
            "out_of_service": consts.service_load_factors["out_of_service_compression"],
        }
        ult_factor_map = _resolved_ultimate_load_factors(design_input, consts)

        combined_specs: list[dict[str, Any]] = []
        svc_lc_names: list[str] = []
        ult_lc_names: list[str] = []

        load_angles_deg: tuple[float, ...] = (
            (0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0)
            if cfg.load_angle_mode == "8dir"
            else (0.0, 45.0)
        )
        ang_mode_label = "8방위(0°~315°)" if cfg.load_angle_mode == "8dir" else "2방위(0°/45°)"

        def _register_combined_specs(factor_dict: dict[str, Any], prefix: str, is_ult: bool) -> None:
            for idx_f, (c_name, f_set) in enumerate(factor_dict.items(), start=1):
                l_state = f_set.resolved_load_state(c_name)
                c_case = out_case if l_state == "out_of_service" else in_case
                if not design_input.crane_loads.is_factored:
                    f_p = float(f_set.crane_P)
                    f_h = float(f_set.crane_H)
                    f_m = float(f_set.crane_M)
                    f_t = float(f_set.crane_T)
                elif is_ult:
                    f_p = f_h = f_m = f_t = 1.0
                else:
                    div = (
                        consts.factored_input_conversion.out_of_service_divisor
                        if l_state == "out_of_service"
                        else consts.factored_input_conversion.in_service_divisor
                    )
                    f_p = round(float(f_set.crane_P) / div, 6)
                    f_h = round(float(f_set.crane_H) / div, 6)
                    f_m = round(float(f_set.crane_M) / div, 6)
                    f_t = round(float(f_set.crane_T) / div, 6)

                for ang_deg in load_angles_deg:
                    ang_tag = str(int(round(ang_deg)))
                    if not is_ult:
                        lc_name = f"SVC_{'OUT' if l_state == 'out_of_service' else 'IN'}_{ang_tag}"
                        svc_lc_names.append(lc_name)
                    else:
                        lc_name = f"{prefix}{idx_f}_{ang_tag}"
                        ult_lc_names.append(lc_name)
                    combined_specs.append(
                        {
                            "lc_name": lc_name,
                            "ltype": "W" if l_state == "out_of_service" else "L",
                            "desc": f"{'Ultimate' if is_ult else 'Service'} {c_name} ({ang_tag} deg)",
                            "dead_factor": float(f_set.dead_cap),
                            "buoy_factor": float(f_set.buoyancy),
                            "f_p": f_p,
                            "f_h": f_h,
                            "f_m": f_m,
                            "f_t": f_t,
                            "case": c_case,
                            "ang_deg": ang_deg,
                        }
                    )

        _register_combined_specs(svc_factor_map, "SVC", is_ult=False)
        _register_combined_specs(ult_factor_map, "ULT", is_ult=True)

        stld_assign: dict[str, Any] = {}
        bodf_assign: dict[str, Any] = {}
        cnld_by_node: dict[str, list[dict[str, Any]]] = {}

        def _append_cnld(nid: int, lc_name: str, fx: float, fy: float, fz: float, mx: float, my: float, mz: float) -> None:
            key_n = str(nid)
            arr = cnld_by_node.setdefault(key_n, [])
            for existing in arr:
                if existing["LCNAME"] == lc_name:
                    existing["FX"] = _sig_round(float(existing["FX"]) + fx, 8)
                    existing["FY"] = _sig_round(float(existing["FY"]) + fy, 8)
                    existing["FZ"] = _sig_round(float(existing["FZ"]) + fz, 8)
                    existing["MX"] = _sig_round(float(existing["MX"]) + mx, 8)
                    existing["MY"] = _sig_round(float(existing["MY"]) + my, 8)
                    existing["MZ"] = _sig_round(float(existing["MZ"]) + mz, 8)
                    return
            arr.append(
                {
                    "ID": len(arr) + 1,
                    "LCNAME": lc_name,
                    "GROUP_NAME": "",
                    "FX": _sig_round(fx, 8),
                    "FY": _sig_round(fy, 8),
                    "FZ": _sig_round(fz, 8),
                    "MX": _sig_round(mx, 8),
                    "MY": _sig_round(my, 8),
                    "MZ": _sig_round(mz, 8),
                }
            )

        for idx_s, spec in enumerate(combined_specs, start=1):
            lc_name = spec["lc_name"]
            stld_assign[str(idx_s)] = {
                "NAME": lc_name,
                "TYPE": spec["ltype"],
                "DESC": spec["desc"],
            }
            bodf_assign[str(idx_s)] = {
                "LCNAME": lc_name,
                "GROUP_NAME": "",
                "FV": [0, 0, _sig_round(-spec["dead_factor"], 6)],
            }

            c_case = spec["case"]
            rad = math.radians(spec["ang_deg"])
            H_kN = abs(c_case.H_horizontal_kN) * spec["f_h"]
            M_kNm = abs(c_case.M_overturning_kNm) * spec["f_m"]
            M_eff_kNm = M_kNm + (H_kN * H_cap if consts.analysis_options.include_H_times_Hcap_moment else 0.0)
            P_net_kN = c_case.P_vertical_kN * spec["f_p"] - (u_buoy_kN * spec["buoy_factor"] if has_buoyancy else 0.0)
            T_kNm = c_case.T_torsion_kNm * spec["f_t"]

            leg_loads_si = _distribute_wrench_to_leg_nodes_si(
                leg_nodes_xy_m=mast_leg_nodes_xy,
                fx_kN=H_kN * math.cos(rad),
                fy_kN=H_kN * math.sin(rad),
                fz_kN=-P_net_kN,
                mx_kNm=-M_eff_kNm * math.sin(rad),
                my_kNm=M_eff_kNm * math.cos(rad),
                mz_kNm=T_kNm,
                fallback_nid=mast_center_node_id,
                ref_xy_m=(ox_m, oy_m),
            )
            for l_nid, l_fx_kN, l_fy_kN, l_fz_kN, l_mx_kNm, l_my_kNm, l_mz_kNm in leg_loads_si:
                if (
                    abs(l_mx_kNm) < 1e-9
                    and abs(l_my_kNm) < 1e-9
                    and abs(l_mz_kNm) < 1e-9
                    and l_nid in leg_patch_map
                ):
                    for p_nid, p_wt in leg_patch_map[l_nid]:
                        _append_cnld(
                            nid=p_nid,
                            lc_name=lc_name,
                            fx=us.kN_to_force(l_fx_kN * p_wt),
                            fy=us.kN_to_force(l_fy_kN * p_wt),
                            fz=us.kN_to_force(l_fz_kN * p_wt),
                            mx=0.0,
                            my=0.0,
                            mz=0.0,
                        )
                else:
                    _append_cnld(
                        nid=l_nid,
                        lc_name=lc_name,
                        fx=us.kN_to_force(l_fx_kN),
                        fy=us.kN_to_force(l_fy_kN),
                        fz=us.kN_to_force(l_fz_kN),
                        mx=us.kNm_to_moment(l_mx_kNm),
                        my=us.kNm_to_moment(l_my_kNm),
                        mz=us.kNm_to_moment(l_mz_kNm),
                    )
            for c_nid, col_p_kN, _ in extra_col_nodes:
                _append_cnld(
                    nid=c_nid,
                    lc_name=lc_name,
                    fx=0.0,
                    fy=0.0,
                    fz=-us.kN_to_force(col_p_kN * spec["dead_factor"]),
                    mx=0.0,
                    my=0.0,
                    mz=0.0,
                )

        static_lc_names = [s["lc_name"] for s in combined_specs]
        _add(
            "POST",
            "/db/STLD",
            f"동시 재하 정적 하중케이스 {len(static_lc_names)}건 등록 (사용 {len(svc_lc_names)} + 계수 {len(ult_lc_names)})",
            {"Assign": stld_assign},
        )
        _add(
            "POST",
            "/db/BODF",
            f"각 하중케이스별 자중 계수(-1.0 / -1.2 / -0.9, -Z 방향) 동시 등록",
            {"Assign": bodf_assign},
        )
        patch_node_cnt = len({p_nid for pts in leg_patch_map.values() for p_nid, _ in pts})
        cnld_target_desc = (
            f"마스트 4모서리 픽싱앵글 정착폭 패치(R={leg_patch_radius_m:.2f}m, 총 {patch_node_cnt}절점) 등가 우력 분산"
            if len(mast_leg_node_ids) >= 3
            else f"마스트 중앙 절점(Node #{mast_center_node_id}) 집중하중"
        )
        _add(
            "POST",
            "/db/CNLD",
            f"{cnld_target_desc} {ang_mode_label} 계수 적용 동시 재하",
            {"Assign": {k_n: {"ITEMS": items} for k_n, items in cnld_by_node.items()}},
        )

        # 11. /db/LCOM-GEN — Envelope Combinations (ENV_SVC, ENV_ULT)
        lcom_assign = {
            "1": {
                "NAME": "ENV_SVC",
                "ACTIVE": "ACTIVE",
                "bCB": False,
                "iTYPE": 1,  # Envelope
                "DESC": "Service Envelope (0/45 deg In & Out-of-Service)",
                "vCOMB": [{"ANAL": "ST", "LCNAME": lc, "FACTOR": 1.0} for lc in svc_lc_names],
            },
            "2": {
                "NAME": "ENV_ULT",
                "ACTIVE": "ACTIVE",
                "bCB": False,
                "iTYPE": 1,  # Envelope
                "DESC": "Ultimate Envelope (KDS Factored Combos)",
                "vCOMB": [{"ANAL": "ST", "LCNAME": lc, "FACTOR": 1.0} for lc in ult_lc_names],
            },
        }
        load_combo_names = ["ENV_SVC", "ENV_ULT"]
        _add(
            "POST",
            "/db/LCOM-GEN",
            "사용하중·계수하중 포락 조합 (ENV_SVC / ENV_ULT) 등록",
            {"Assign": lcom_assign},
        )

        # 12. /doc/SAVEAS & 13. /doc/ANAL
        mgb_path = (
            save_file_path.strip()
            if (save_file_path and save_file_path.strip())
            else _default_midas_windows_save_path(
                f"tc_spread_{geom.cap_width_x_m:.1f}x{geom.cap_width_y_m:.1f}.mgbx"
            )
        )
        _add("POST", "/doc/SAVEAS", f"해석용 모델 파일 저장 ({mgb_path})", {"Argument": mgb_path})
        _add("POST", "/doc/ANAL", "MIDAS GEN NX 정적(비선형 압축전담) 해석 실행", {"Argument": {}})

        # 14. /post/TABLE 요청 정의 (동시 재하 정적 케이스는 "(ST)" 접미사 사용)
        table_unit = {"FORCE": us.force, "DIST": us.dist_label}
        svc_st_names = [f"{name}(ST)" for name in svc_lc_names]
        ult_st_names = [f"{name}(ST)" for name in ult_lc_names]

        post_table_requests: dict[str, dict[str, Any]] = {
            "DISPLACEMENTG": {
                "Argument": {
                    "TABLE_NAME": "Spread_Footing_Displacement",
                    "TABLE_TYPE": "DISPLACEMENTG",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 6},
                    "COMPONENTS": ["Node", "Load", "DX", "DY", "DZ", "RX", "RY", "RZ"],
                    "NODE_ELEMS": {"KEYS": footing_node_ids},
                    "LOAD_CASE_NAMES": svc_st_names,
                    "OPT_CS": False,
                }
            },
            "REACTIONG": {
                "Argument": {
                    "TABLE_NAME": "Spread_Footing_Reaction",
                    "TABLE_TYPE": "REACTIONG",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 4},
                    "COMPONENTS": ["Node", "Load", "FX", "FY", "FZ", "MX", "MY", "MZ"],
                    "NODE_ELEMS": {"KEYS": footing_node_ids},
                    "LOAD_CASE_NAMES": svc_st_names,
                    "OPT_CS": False,
                }
            },
            "PLATEFORCEUL": {
                "Argument": {
                    "TABLE_NAME": "Spread_Footing_Plate_Force_UL",
                    "TABLE_TYPE": "PLATEFORCEUL",
                    "UNIT": table_unit,
                    "STYLES": {"FORMAT": "Fixed", "PLACE": 4},
                    "COMPONENTS": [],
                    "NODE_ELEMS": {"KEYS": cap_plate_elem_ids},
                    "LOAD_CASE_NAMES": ult_st_names,
                    "OPT_CS": False,
                }
            },
        }

        return SpreadMidasModelBundle(
            unit_system=us,
            spread_config=cfg,
            mast_center_node_id=mast_center_node_id,
            mast_leg_node_ids=mast_leg_node_ids,
            footing_node_ids=footing_node_ids,
            cap_plate_elem_ids=cap_plate_elem_ids,
            node_tributary_areas_m2={nid: round(a, 6) for nid, a in node_trib_area.items()},
            node_xy_m={nid: (round(xy[0], 4), round(xy[1], 4)) for nid, xy in node_xy_m.items()},
            elem_centers_xy_m=elem_centers_xy_m,
            elem_bounds_xy_m=elem_bounds_xy_m,
            elem_node_ids=elem_node_ids,
            total_area_m2=total_area_m2,
            static_load_case_names=static_lc_names,
            service_lc_names=svc_lc_names,
            ultimate_lc_names=ult_lc_names,
            load_combo_names=load_combo_names,
            steps=steps,
            post_table_requests=post_table_requests,
        )

    def test_connection(self, timeout_sec: float = 10.0) -> tuple[bool, str]:
        """Verify live MIDAS GEN NX connectivity via GET /db/UNIT."""
        if not self.is_live_configured:
            return False, "Base URL과 MAPI-Key를 먼저 입력해 주세요."
        url = f"{self.base_url}/db/UNIT"
        try:
            resp = requests.get(url, headers=self._headers(), timeout=timeout_sec)
            if resp.ok:
                return True, f"MIDAS GEN NX 연결 성공 (HTTP {resp.status_code})"
            return False, f"연결 실패 (HTTP {resp.status_code}): {resp.text[:250]}"
        except Exception as exc:
            return False, f"네트워크/연결 오류: {exc}"

    def execute_live_workflow(
        self,
        bundle: MidasModelBundle | SpreadMidasModelBundle,
        timeout_sec: float = 60.0,
    ) -> dict[str, Any]:
        """Execute all model creation steps, run /doc/ANAL, and fetch /post/TABLE responses from GEN NX."""
        if not self.is_live_configured:
            raise RuntimeError(
                "MIDAS Base URL과 MAPI-Key를 입력해 주세요. "
                "실서버 연결 없이 사용하려면 JSON Dry-Run 모드를 이용하십시오."
            )

        step_logs: list[dict[str, Any]] = []
        for step in bundle.steps:
            url = f"{self.base_url}{step.endpoint}"
            resp = requests.request(
                method=step.method,
                url=url,
                headers=self._headers(),
                json=step.payload,
                timeout=timeout_sec,
            )
            if not resp.ok:
                raise RuntimeError(
                    f"[Step {step.step_no}: {step.method} {step.endpoint}] "
                    f"HTTP {resp.status_code} 오류 — {resp.text[:300]}"
                )
            step_logs.append(
                {
                    "step_no": step.step_no,
                    "method": step.method,
                    "endpoint": step.endpoint,
                    "status_code": resp.status_code,
                    "response": resp.text[:200],
                }
            )

        table_responses: dict[str, dict[str, Any]] = {}
        for t_key, req_payload in bundle.post_table_requests.items():
            url = f"{self.base_url}/post/TABLE"
            last_resp: requests.Response | None = None
            for attempt in range(5):
                resp = requests.post(
                    url,
                    headers=self._headers(),
                    json=req_payload,
                    timeout=timeout_sec,
                )
                last_resp = resp
                if resp.ok:
                    table_responses[t_key] = resp.json()
                    break
                if "no analysis result" in resp.text.lower() and attempt < 4:
                    time.sleep(2.0)
                    continue
                break

            if t_key not in table_responses:
                anal_log = next((s for s in step_logs if s["endpoint"] == "/doc/ANAL"), {})
                save_log = next((s for s in step_logs if s["endpoint"] == "/doc/SAVEAS"), {})
                err_body = last_resp.text[:300] if last_resp is not None else "No response"
                code_val = last_resp.status_code if last_resp is not None else 0
                raise RuntimeError(
                    f"[/post/TABLE ({t_key})] HTTP {code_val} 오류 — {err_body} "
                    f"| SAVEAS={save_log.get('response', '')} | ANAL={anal_log.get('response', '')}"
                )

        return {
            "step_logs": step_logs,
            "table_responses": table_responses,
        }


# ---------------------------------------------------------------------------
# /post/TABLE Response Parser (HEAD, DATA) & Phase 1 vs GEN NX Comparison Table
# ---------------------------------------------------------------------------


def _normalize_force_code(raw: str | None) -> ForceUnitCode:
    val = (raw or "KN").strip().upper()
    if val in ("KN", "TONF", "KGF", "N"):
        return val  # type: ignore[return-value]
    if val in ("T", "TF", "TON"):
        return "TONF"
    return "KN"


def _normalize_dist_code(raw: str | None) -> DistUnitCode:
    val = (raw or "M").strip().upper()
    if val in ("M", "CM", "MM"):
        return val  # type: ignore[return-value]
    return "M"


def _try_float(val: Any) -> Any:
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return s
        try:
            return float(s)
        except ValueError:
            return s
    return val


def parse_post_table_response(
    response_json: dict[str, Any],
    table_name: str | None = None,
) -> tuple[pd.DataFrame, UnitSystem]:
    """Parse MIDAS GEN NX /post/TABLE response ({TABLE_NAME: {FORCE, DIST, HEAD, DATA}}).

    Converts all numeric string entries in DATA to float while preserving text identifier columns.
    """
    if table_name and table_name in response_json:
        table_obj = response_json[table_name]
    else:
        table_obj = None
        for val in response_json.values():
            if isinstance(val, dict) and "HEAD" in val and "DATA" in val:
                table_obj = val
                break
        if table_obj is None:
            raise ValueError("유효한 /post/TABLE 응답 구조(HEAD, DATA)를 찾을 수 없습니다.")

    head: list[str] = list(table_obj["HEAD"])
    data_rows: list[list[Any]] = list(table_obj["DATA"])
    resp_unit = UnitSystem(
        force=_normalize_force_code(table_obj.get("FORCE")),
        dist=_normalize_dist_code(table_obj.get("DIST")),
    )

    # 중복·빈 컬럼명 정리 (MIDAS PLATEFORCEUL 등에서 동일 헤더 반복 시 DataFrame 반환 TypeError 방지)
    seen_counts: dict[str, int] = {}
    unique_head: list[str] = []
    for idx_h, raw_h in enumerate(head):
        h_clean = str(raw_h).strip() or f"Col_{idx_h}"
        cnt = seen_counts.get(h_clean, 0)
        seen_counts[h_clean] = cnt + 1
        unique_head.append(h_clean if cnt == 0 else f"{h_clean}_{cnt + 1}")

    if not data_rows:
        return pd.DataFrame(columns=unique_head), resp_unit

    converted_rows = [[_try_float(cell) for cell in row] for row in data_rows]
    max_cols = max(len(unique_head), max(len(r) for r in converted_rows))
    while len(unique_head) < max_cols:
        unique_head.append(f"Col_{len(unique_head)}")
    normalized_rows = [
        (r + [None] * (max_cols - len(r))) if len(r) < max_cols else r[:max_cols]
        for r in converted_rows
    ]
    df = pd.DataFrame(normalized_rows, columns=unique_head)

    # Coerce numeric columns cleanly using positional iloc (1-D Series guaranteed)
    text_like_cols = {"Load", "LoadCase", "Part", "Type", "ElemType", "Name"}
    for col_idx, col in enumerate(df.columns):
        if col in text_like_cols:
            continue
        col_series = df.iloc[:, col_idx]
        coerced = pd.to_numeric(col_series, errors="coerce")
        if coerced.notna().all():
            df.iloc[:, col_idx] = coerced

    return df, resp_unit


def _find_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    lower_map = {str(c).strip().lower(): str(c) for c in df.columns}
    for cand in candidates:
        if cand.lower() in lower_map:
            return lower_map[cand.lower()]
    # 접두사 보조 매칭 (예: 'Mxx(Unit)', 'Mxx [kN*m/m]' 등 MIDAS 버전별 표기 대응)
    for cand in candidates:
        c_low = cand.lower()
        if len(c_low) < 2:
            continue
        for k_low, orig in lower_map.items():
            if k_low.startswith(c_low) and (
                len(k_low) == len(c_low) or k_low[len(c_low)] in (" ", "(", "[", "-", "_")
            ):
                return orig
    return None


def _filter_service_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Filter /post/TABLE DataFrame to SVC combinations when both SVC and ULT rows are present."""
    if df.empty:
        return df
    c_load = _find_col(df, ["Load", "LoadCase", "Load Case"])
    if not c_load:
        return df
    load_series = df[c_load].astype(str).str.upper()
    svc_mask = load_series.str.contains("SVC", na=False)
    if svc_mask.any():
        return df[svc_mask].copy()
    ult_mask = load_series.str.contains("ULT", na=False)
    if ult_mask.any() and (~ult_mask).any():
        return df[~ult_mask].copy()
    return df


def _col_to_float_array(df: pd.DataFrame, col_name: str) -> np.ndarray:
    """Safely convert a DataFrame column to finite float array (ignoring '', '-', 'N/A')."""
    series = pd.to_numeric(df[col_name], errors="coerce")
    arr = series.to_numpy(dtype=float)
    return arr[np.isfinite(arr)]


def extract_midas_summary_metrics(
    displacement_resp: dict[str, Any] | None = None,
    beamforce_resp: dict[str, Any] | None = None,
) -> dict[str, float | None]:
    """Extract governing service-level pile metrics in SI (kN, mm, kN·m) from GEN NX /post/TABLE responses."""
    metrics: dict[str, float | None] = {
        "max_compression_kN": None,
        "max_uplift_kN": None,
        "max_disp_mm": None,
        "max_moment_kNm": None,
        "max_shear_kN": None,
    }

    if displacement_resp:
        df_disp_raw, u_disp = parse_post_table_response(displacement_resp)
        df_disp = _filter_service_rows(df_disp_raw)
        c_dx = _find_col(df_disp, ["DX", "Dx"])
        c_dy = _find_col(df_disp, ["DY", "Dy"])
        if c_dx and c_dy and not df_disp.empty:
            dx_s = pd.to_numeric(df_disp[c_dx], errors="coerce")
            dy_s = pd.to_numeric(df_disp[c_dy], errors="coerce")
            valid = dx_s.notna() & dy_s.notna()
            if valid.any():
                max_lat_user = float(np.max(np.hypot(dx_s[valid].to_numpy(dtype=float), dy_s[valid].to_numpy(dtype=float))))
                metrics["max_disp_mm"] = u_disp.dist_to_m(max_lat_user) * 1000.0

    if beamforce_resp:
        df_bf_raw, u_bf = parse_post_table_response(beamforce_resp)
        df_bf = _filter_service_rows(df_bf_raw)
        if not df_bf.empty:
            c_axial = _find_col(df_bf, ["Axial", "FX", "Fx", "N"])
            if c_axial:
                ax_raw = _col_to_float_array(df_bf, c_axial)
                if ax_raw.size > 0:
                    ax_kN = np.array([u_bf.force_to_kN(v) for v in ax_raw])
                    metrics["max_compression_kN"] = float(max(0.0, -float(np.min(ax_kN))))
                    metrics["max_uplift_kN"] = float(max(0.0, float(np.max(ax_kN))))

            c_vy = _find_col(df_bf, ["Shear-y", "Fy", "FY", "Vy"])
            c_vz = _find_col(df_bf, ["Shear-z", "Fz", "FZ", "Vz"])
            if c_vy and c_vz:
                vy_s = pd.to_numeric(df_bf[c_vy], errors="coerce")
                vz_s = pd.to_numeric(df_bf[c_vz], errors="coerce")
                valid = vy_s.notna() & vz_s.notna()
                if valid.any():
                    metrics["max_shear_kN"] = u_bf.force_to_kN(
                        float(np.max(np.hypot(vy_s[valid].to_numpy(dtype=float), vz_s[valid].to_numpy(dtype=float))))
                    )
            elif c_vy or c_vz:
                col_v = c_vy or c_vz
                assert col_v is not None
                arr_v = _col_to_float_array(df_bf, col_v)
                if arr_v.size > 0:
                    metrics["max_shear_kN"] = u_bf.force_to_kN(float(np.max(np.abs(arr_v))))

            c_my = _find_col(df_bf, ["Moment-y", "My", "MY"])
            c_mz = _find_col(df_bf, ["Moment-z", "Mz", "MZ"])
            if c_my and c_mz:
                my_s = pd.to_numeric(df_bf[c_my], errors="coerce")
                mz_s = pd.to_numeric(df_bf[c_mz], errors="coerce")
                valid = my_s.notna() & mz_s.notna()
                if valid.any():
                    metrics["max_moment_kNm"] = u_bf.moment_to_kNm(
                        float(np.max(np.hypot(my_s[valid].to_numpy(dtype=float), mz_s[valid].to_numpy(dtype=float))))
                    )
            elif c_my or c_mz:
                col_m = c_my or c_mz
                assert col_m is not None
                arr_m = _col_to_float_array(df_bf, col_m)
                if arr_m.size > 0:
                    metrics["max_moment_kNm"] = u_bf.moment_to_kNm(float(np.max(np.abs(arr_m))))

    return metrics


def build_phase1_vs_midas_comparison(
    evaluation: SingleDesignEvaluation,
    unit_sys: UnitSystem | None = None,
    displacement_resp: dict[str, Any] | None = None,
    beamforce_resp: dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Build side-by-side comparison table: Phase 1 (Python 1D FEM) vs Phase 2 (MIDAS GEN NX)."""
    us = unit_sys or UnitSystem(force="KN", dist="M")
    f_lbl = us.force_label
    m_lbl = us.moment_label

    midas_si = extract_midas_summary_metrics(
        displacement_resp=displacement_resp,
        beamforce_resp=beamforce_resp,
    )
    allow_up_user = us.kN_to_force(max(evaluation.pile.resolved_uplift_kN, 1.0))

    items = [
        (
            "말뚝 최대 압축력",
            f_lbl,
            us.kN_to_force(evaluation.governing_max_comp_kN),
            None if midas_si["max_compression_kN"] is None else us.kN_to_force(midas_si["max_compression_kN"]),
            beamforce_resp is not None,
            False,
        ),
        (
            "말뚝 최대 인발력 (Uplift)",
            f_lbl,
            us.kN_to_force(evaluation.governing_max_uplift_kN),
            None if midas_si["max_uplift_kN"] is None else us.kN_to_force(midas_si["max_uplift_kN"]),
            beamforce_resp is not None,
            True,
        ),
        (
            "말뚝 두부 최대 수평변위",
            "mm",
            evaluation.fem_result.max_disp_mm,
            midas_si["max_disp_mm"],
            displacement_resp is not None,
            False,
        ),
        (
            "말뚝 최대 휨모멘트",
            m_lbl,
            us.kNm_to_moment(evaluation.fem_result.max_moment_kNm),
            None if midas_si["max_moment_kNm"] is None else us.kNm_to_moment(midas_si["max_moment_kNm"]),
            beamforce_resp is not None,
            False,
        ),
        (
            "말뚝 최대 전단력",
            f_lbl,
            us.kN_to_force(evaluation.fem_result.max_shear_kN),
            None if midas_si["max_shear_kN"] is None else us.kN_to_force(midas_si["max_shear_kN"]),
            beamforce_resp is not None,
            False,
        ),
    ]

    rows: list[dict[str, Any]] = []
    for label, unit_txt, p1_val, p2_val, has_resp_obj, is_uplift in items:
        if p2_val is None:
            abs_diff = None
            diff_pct = None
            status = "해석 결과 없음 (하중조합 확인)" if has_resp_obj else "GEN NX 해석 대기 (Dry-Run)"
        else:
            abs_diff = p2_val - p1_val
            if is_uplift and abs(p1_val) < 0.05 * allow_up_user:
                diff_pct = None if abs(p1_val) < 1e-6 else ((p2_val - p1_val) / abs(p1_val)) * 100.0
                pct_of_allow = (abs(abs_diff) / allow_up_user) * 100.0
                if abs(abs_diff) <= 0.25 * allow_up_user:
                    status = f"미소 인발 (허용치의 {pct_of_allow:.1f}%)"
                else:
                    status = f"차이 검토 필요 (허용치의 {pct_of_allow:.1f}%)"
            else:
                denom = max(abs(p1_val), 1e-6)
                diff_pct = ((p2_val - p1_val) / denom) * 100.0
                status = "정합 (≤10%)" if abs(diff_pct) <= 10.0 else "차이 검토 필요 (>10%)"
        rows.append(
            {
                "비교 항목": label,
                "단위": unit_txt,
                "Phase 1 (Python 1D FEM)": round(p1_val, 3),
                "Phase 2 (MIDAS GEN NX)": None if p2_val is None else round(p2_val, 3),
                "절대 차이": None if abs_diff is None else round(abs_diff, 3),
                "차이 (%)": None if diff_pct is None else round(diff_pct, 2),
                "검토 상태": status,
            }
        )

    return pd.DataFrame(rows)


def _filter_plateforce_center_rows(df_pf: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """MIDAS PLATEFORCEUL 테이블에서 모서리 절점(Node i,j,k,l) 외삽 피크를 배제하고
    요소 중심(Center) 설계모멘트 행만 추출.

    - 1순위: Node/Part 컬럼의 명시적 중심 표기('Center', 'Cen', '0', '0.0', 'Avg', 공란/하이픈) 필터링
    - 2순위: 중심 행 없이 요소별 다중 절점(3~4개 코너) 행만 존재 시 (Elem, Load)별 평균(요소 중심 등가값) 자동 환산
    - 3순위: Node 컬럼이 없는 약식 테이블은 원본 유지
    """
    if df_pf.empty:
        return df_pf, "데이터 없음"
    c_loc = _find_col(df_pf, ["Node", "NODE", "Part", "PART", "Position", "Pos"])
    if not c_loc:
        return df_pf, f"약식 테이블 전체 ({len(df_pf)}행)"

    s_raw = df_pf[c_loc].fillna("").astype(str).str.strip()
    s_up = s_raw.str.upper()

    explicit_center = s_up.isin({"CENTER", "CENTRE", "CEN", "0", "0.0", "AVG", "AVERAGE"}) | s_up.str.contains(
        "CENTER", regex=False
    )
    if explicit_center.any():
        tokens = sorted({tok or "(공란)" for tok in s_raw[explicit_center].tolist()})[:3]
        return (
            df_pf.loc[explicit_center].copy(),
            f"요소 중심 행 필터링 ({'/'.join(tokens)} · {int(explicit_center.sum())}/{len(df_pf)}행)",
        )

    blank_center = s_up.isin({"", "-"})
    if blank_center.any() and (int(blank_center.sum()) / max(len(df_pf), 1)) >= 0.15:
        return (
            df_pf.loc[blank_center].copy(),
            f"요소 중심(공란) 행 필터링 ({int(blank_center.sum())}/{len(df_pf)}행)",
        )

    # Center 행 없이 요소별 다중 절점 행만 존재하는 경우 → (Elem, Load)별 평균으로 요소 중심 모멘트 복원
    c_elem = _find_col(df_pf, ["Elem", "ELEM", "Element"])
    c_load = _find_col(df_pf, ["Load", "LOAD", "LC"])
    if c_elem:
        group_cols = [c_elem, c_load] if c_load else [c_elem]
        n_groups = int(df_pf.groupby(group_cols, dropna=False).ngroups)
        if n_groups > 0 and len(df_pf) > n_groups:
            work = df_pf.copy()
            num_cols: list[str] = []
            for col in work.columns:
                if col in group_cols or col == c_loc:
                    continue
                coerced = pd.to_numeric(work[col], errors="coerce")
                if coerced.notna().any():
                    work[col] = coerced
                    num_cols.append(col)
            if num_cols:
                agg_df = work.groupby(group_cols, as_index=False, sort=False)[num_cols].mean()
                return (
                    agg_df,
                    f"요소별 절점 평균 환산 ({len(agg_df)}요소·케이스 ← 원본 {len(df_pf)}절점행)",
                )

    sample_vals = sorted(set(s_raw.tolist()))[:3]
    return df_pf, f"원본 유지 (Node={','.join(sample_vals)} · {len(df_pf)}행)"


def _reconstruct_grid_cell_widths(
    elem_centers_xy_m: dict[int, tuple[float, float]],
) -> tuple[dict[float, float], dict[float, float]]:
    """직교 Plate 메쉬의 요소 중심 좌표 목록에서 각 중심선(xc, yc)별 셀 폭(dx, dy)을 복원."""
    xs = sorted({round(float(pt[0]), 4) for pt in elem_centers_xy_m.values()})
    ys = sorted({round(float(pt[1]), 4) for pt in elem_centers_xy_m.values()})

    def _axis_widths(coords: list[float]) -> dict[float, float]:
        n_c = len(coords)
        if n_c == 0:
            return {}
        if n_c == 1:
            return {coords[0]: 1.0}
        edges: list[float] = [coords[0] - 0.5 * (coords[1] - coords[0])]
        for idx in range(n_c - 1):
            edges.append(0.5 * (coords[idx] + coords[idx + 1]))
        edges.append(coords[-1] + 0.5 * (coords[-1] - coords[-2]))
        return {coords[idx]: max(0.05, edges[idx + 1] - edges[idx]) for idx in range(n_c)}

    return _axis_widths(xs), _axis_widths(ys)


def _kds142070_effective_band_mu_per_m(evaluation: SpreadFootingEvaluation) -> float:
    """KDS 14 20 70 (4.2.2.1 (3)·(4) 식 4.2-1) 기초판 유효폭(단변길이) 기준 단위폭 설계휨모멘트 산정.

    - 정사각형 기초판(β=1): 전폭에 균등 배치 → Mu / B
    - 직사각형 기초판(β=L/B>1): 장변방향은 전폭(B_short) 균등, 단변방향은 중앙 유효폭(B_short)에 γs = 2/(β+1) 배분
    """
    geom = evaluation.geometry
    cap = evaluation.cap_result
    bx = max(float(geom.cap_width_x_m), 1e-6)
    by = max(float(geom.cap_width_y_m), 1e-6)
    b_short = min(bx, by)
    b_long = max(bx, by)
    gamma_s = 2.0 / ((b_long / b_short) + 1.0)
    if bx <= by:
        mu_x_pm = (gamma_s * float(cap.Mu_bot_x_kNm)) / b_short
        mu_y_pm = float(cap.Mu_bot_y_kNm) / bx
    else:
        mu_x_pm = float(cap.Mu_bot_x_kNm) / by
        mu_y_pm = (gamma_s * float(cap.Mu_bot_y_kNm)) / b_short
    return max(mu_x_pm, mu_y_pm)


def _compute_kds_strip_peaks(
    df_pf: pd.DataFrame,
    u_pf: UnitSystem,
    elem_centers_xy_m: dict[int, tuple[float, float]] | None,
    cap_width_x_m: float,
    cap_width_y_m: float,
    cap_thickness_m: float,
    mast_wx_m: float = 2.0,
    mast_wy_m: float = 2.0,
    mast_offset_x_m: float = 0.0,
    mast_offset_y_m: float = 0.0,
    col_strip_half_m: float = 0.0,
    use_wood_armer: bool = True,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """KDS 14 20 70 (4.2.2.1) 유효 설계대(Design Strip) 단면 폭 적분 평균 기준 면별 최대 설계모멘트 추출.

    - 다중 요소 2D 메쉬에서는 두께(H)보다 좁은 단일 유한요소 1개의 점 피크 대신,
      각 수직 절단면(x=const 또는 y=const)에서 KDS 기초판 유효폭(단변길이 B_short, 대형 매트 시 c+4.5H 상한)에 걸친
      폭 가중 평균 Wood-Armer 설계모멘트를 산정하여 과보수 국부 피크 왜곡을 방지함.
    - 단일 요소 약식 테이블(테스트 mock 등)에서는 해당 단일 요소 값을 그대로 반환함.
    """
    peaks: dict[str, dict[str, Any]] = {}
    if df_pf.empty:
        return peaks, False

    c_elem = _find_col(df_pf, ["Elem", "ELEM", "Element"])
    c_load = _find_col(df_pf, ["Load", "LOAD", "LC"])
    c_mxx = _find_col(df_pf, ["Mxx", "MXX", "Mx"])
    c_myy = _find_col(df_pf, ["Myy", "MYY", "My"])
    c_mxy = _find_col(df_pf, ["Mxy", "MXY"])
    has_mxy = c_mxy is not None

    n_rows = len(df_pf)
    mxx_s = pd.to_numeric(df_pf[c_mxx], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_mxx else np.zeros(n_rows)
    myy_s = pd.to_numeric(df_pf[c_myy], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_myy else np.zeros(n_rows)
    mxy_s = pd.to_numeric(df_pf[c_mxy], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_mxy else np.zeros(n_rows)

    mxx_kNm = np.array([u_pf.force_to_kN(v) for v in mxx_s], dtype=float)
    myy_kNm = np.array([u_pf.force_to_kN(v) for v in myy_s], dtype=float)
    mxy_abs = np.array([abs(u_pf.force_to_kN(v)) for v in mxy_s], dtype=float) if use_wood_armer else np.zeros(n_rows)

    face_arrays = {
        "bot_x": np.maximum(0.0, mxx_kNm + mxy_abs),
        "bot_y": np.maximum(0.0, myy_kNm + mxy_abs),
        "top_x": np.maximum(0.0, -mxx_kNm + mxy_abs),
        "top_y": np.maximum(0.0, -myy_kNm + mxy_abs),
    }

    eids: list[int] = []
    if c_elem:
        for raw_el in df_pf[c_elem]:
            try:
                eids.append(int(float(raw_el)))
            except (TypeError, ValueError):
                eids.append(-1)
    else:
        eids = [-1] * n_rows

    loads: list[str] = [str(v) for v in df_pf[c_load]] if c_load else ["ALL"] * n_rows
    mapped_eids = {eid for eid in eids if elem_centers_xy_m and eid in elem_centers_xy_m}

    # 단일 요소 약식 테이블 또는 요소 좌표 미제공 시 기존 단일 행 피크 폴백
    if not elem_centers_xy_m or len(mapped_eids) <= 1:
        cs_half = col_strip_half_m if col_strip_half_m > 0 else 0.25 * min(cap_width_x_m, cap_width_y_m)
        for f_key, arr in face_arrays.items():
            if arr.size == 0:
                continue
            idx_max = int(np.argmax(arr))
            mu_val = float(arr[idx_max])
            elem_txt = "-"
            zone_txt = "-"
            if c_elem:
                eid = eids[idx_max]
                if eid > 0:
                    elem_txt = f"Elem #{eid}"
                    if elem_centers_xy_m and eid in elem_centers_xy_m:
                        ex, ey = elem_centers_xy_m[eid]
                        zone_txt = (
                            "중앙 주열대"
                            if (
                                abs(ex - mast_offset_x_m) <= cs_half + 1e-6
                                and abs(ey - mast_offset_y_m) <= cs_half + 1e-6
                            )
                            else "외곽부"
                        )
                else:
                    elem_txt = str(df_pf.iloc[idx_max][c_elem])
            peaks[f_key] = {
                "mu_kNm_per_m": mu_val,
                "local_peak_kNm_per_m": mu_val,
                "elem_txt": elem_txt,
                "zone_txt": zone_txt,
                "load_txt": loads[idx_max],
            }
        return peaks, has_mxy

    # 다중 요소 2D 메쉬: KDS 14 20 70 (4.2.2.1) 유효폭(Design Strip) 단면 적분 평균 산정
    dx_by_xc, dy_by_yc = _reconstruct_grid_cell_widths(elem_centers_xy_m)
    b_short = min(cap_width_x_m, cap_width_y_m)
    band_w_y = min(cap_width_y_m, b_short, max(2.0 * cap_thickness_m, mast_wy_m + 4.5 * cap_thickness_m))
    band_w_x = min(cap_width_x_m, b_short, max(2.0 * cap_thickness_m, mast_wx_m + 4.5 * cap_thickness_m))
    half_wy = 0.5 * band_w_y
    half_wx = 0.5 * band_w_x

    # (Load, 절단선 좌표)별 인덱스 그룹 구성
    by_lc_xc: dict[tuple[str, float], list[int]] = {}
    by_lc_yc: dict[tuple[str, float], list[int]] = {}
    for r_idx, eid in enumerate(eids):
        if eid not in elem_centers_xy_m:
            continue
        xc_r = round(float(elem_centers_xy_m[eid][0]), 4)
        yc_r = round(float(elem_centers_xy_m[eid][1]), 4)
        lc_r = loads[r_idx]
        by_lc_xc.setdefault((lc_r, xc_r), []).append(r_idx)
        by_lc_yc.setdefault((lc_r, yc_r), []).append(r_idx)

    def _eval_direction(
        f_key: str,
        grouped: dict[tuple[str, float], list[int]],
        is_x_bending: bool,
    ) -> None:
        arr = face_arrays[f_key]
        best_mu = -1.0
        best_info: dict[str, Any] | None = None
        band_w = band_w_y if is_x_bending else band_w_x
        half_w = half_wy if is_x_bending else half_wx
        offset_perp = mast_offset_y_m if is_x_bending else mast_offset_x_m

        for (lc_r, cut_coord), idxs in grouped.items():
            bands: dict[str, list[tuple[int, float]]] = {"central": [], "pos": [], "neg": []}
            for i_row in idxs:
                eid_i = eids[i_row]
                ex_i, ey_i = elem_centers_xy_m[eid_i]
                perp_c = round(float(ey_i if is_x_bending else ex_i), 4)
                cell_w = dy_by_yc.get(perp_c, 0.5) if is_x_bending else dx_by_xc.get(perp_c, 0.5)
                rel = perp_c - offset_perp
                if abs(rel) <= half_w + 1e-6:
                    bands["central"].append((i_row, cell_w))
                elif rel > half_w + 1e-6:
                    bands["pos"].append((i_row, cell_w))
                else:
                    bands["neg"].append((i_row, cell_w))

            for b_tag, items_b in bands.items():
                if not items_b:
                    continue
                tot_w = sum(w for _, w in items_b)
                if tot_w <= 1e-6:
                    continue
                mu_avg = sum(float(arr[ir]) * w for ir, w in items_b) / tot_w
                if mu_avg > best_mu:
                    best_mu = mu_avg
                    loc_ir, _ = max(items_b, key=lambda pair: float(arr[pair[0]]))
                    loc_eid = eids[loc_ir]
                    loc_peak = float(arr[loc_ir])
                    axis_lbl = "x" if is_x_bending else "y"
                    zone_lbl = (
                        f"중앙 주열대·유효폭 {tot_w:.2f}m 평균"
                        if b_tag == "central"
                        else f"외곽대({tot_w:.2f}m 평균)"
                    )
                    best_info = {
                        "mu_kNm_per_m": mu_avg,
                        "local_peak_kNm_per_m": loc_peak,
                        "elem_txt": f"{axis_lbl}={cut_coord:+.2f}m 단면 (국부최대 Elem #{loc_eid})",
                        "zone_txt": zone_lbl,
                        "load_txt": lc_r,
                    }

        if best_info is not None:
            peaks[f_key] = best_info

    _eval_direction("bot_x", by_lc_xc, is_x_bending=True)
    _eval_direction("top_x", by_lc_xc, is_x_bending=True)
    _eval_direction("bot_y", by_lc_yc, is_x_bending=False)
    _eval_direction("top_y", by_lc_yc, is_x_bending=False)
    return peaks, has_mxy


def extract_spread_midas_metrics(
    kv_kN_per_m3: float,
    node_tributary_areas_m2: dict[int, float] | None = None,
    displacement_resp: dict[str, Any] | None = None,
    plateforce_resp: dict[str, Any] | None = None,
    *,
    evaluation: SpreadFootingEvaluation | None = None,
    elem_centers_xy_m: dict[int, tuple[float, float]] | None = None,
    mast_dims_xy_m: tuple[float, float] | None = None,
    use_wood_armer: bool = False,
) -> dict[str, float | None]:
    """지내력기초 MIDAS GEN NX /post/TABLE 응답에서 침하·접지압·접지율·Plate 최대모멘트 추출 (SI 단위)."""
    metrics: dict[str, float | None] = {
        "max_bearing_kPa": None,
        "max_settlement_mm": None,
        "min_contact_ratio_pct": None,
        "max_plate_moment_kNm_per_m": None,
    }

    if displacement_resp:
        df_disp_raw, u_disp = parse_post_table_response(displacement_resp)
        df_disp = _filter_service_rows(df_disp_raw)
        c_dz = _find_col(df_disp, ["DZ", "Dz"])
        c_load = _find_col(df_disp, ["Load", "LOAD", "LC"])
        c_node = _find_col(df_disp, ["Node", "NODE"])
        if c_dz and not df_disp.empty:
            dz_series = pd.to_numeric(df_disp[c_dz], errors="coerce")
            valid = dz_series.notna()
            if valid.any():
                dz_m_all = np.array([u_disp.dist_to_m(v) for v in dz_series[valid].to_numpy(dtype=float)])
                max_settle_m = float(max(0.0, -float(np.min(dz_m_all))))
                metrics["max_settlement_mm"] = max_settle_m * 1000.0
                metrics["max_bearing_kPa"] = max_settle_m * float(kv_kN_per_m3)

                # 하중케이스별 최소 유효접지율 산정 (면적 가중 우선, 없으면 절점 비율)
                df_v = df_disp[valid].copy()
                df_v["_dz_m"] = dz_m_all
                groups = df_v.groupby(c_load) if c_load else [("ALL", df_v)]
                contact_list: list[float] = []
                for _, grp in groups:
                    if node_tributary_areas_m2 and c_node:
                        tot_a = 0.0
                        act_a = 0.0
                        for n_raw, dz_v in zip(grp[c_node], grp["_dz_m"]):
                            try:
                                nid = int(float(n_raw))
                            except (TypeError, ValueError):
                                continue
                            a_i = float(node_tributary_areas_m2.get(nid, 0.0))
                            tot_a += a_i
                            if dz_v < -1e-9:
                                act_a += a_i
                        if tot_a > 1e-9:
                            contact_list.append((act_a / tot_a) * 100.0)
                    else:
                        n_tot = len(grp)
                        if n_tot > 0:
                            n_act = int(np.count_nonzero(grp["_dz_m"].to_numpy(dtype=float) < -1e-9))
                            contact_list.append((n_act / n_tot) * 100.0)
                if contact_list:
                    metrics["min_contact_ratio_pct"] = float(min(contact_list))

    if plateforce_resp:
        df_pf_raw, u_pf = parse_post_table_response(plateforce_resp)
        df_pf, _ = _filter_plateforce_center_rows(df_pf_raw)
        if not df_pf.empty:
            if elem_centers_xy_m and evaluation is not None:
                geom = evaluation.geometry
                mx_w, my_w = mast_dims_xy_m if mast_dims_xy_m else (2.0, 2.0)
                strip_peaks, _ = _compute_kds_strip_peaks(
                    df_pf=df_pf,
                    u_pf=u_pf,
                    elem_centers_xy_m=elem_centers_xy_m,
                    cap_width_x_m=geom.cap_width_x_m,
                    cap_width_y_m=geom.cap_width_y_m,
                    cap_thickness_m=geom.cap_thickness_m,
                    mast_wx_m=mx_w,
                    mast_wy_m=my_w,
                    mast_offset_x_m=geom.mast_offset_x_m,
                    mast_offset_y_m=geom.mast_offset_y_m,
                    col_strip_half_m=0.5 * evaluation.cap_result.col_strip_width_m,
                    use_wood_armer=use_wood_armer,
                )
                if strip_peaks:
                    metrics["max_plate_moment_kNm_per_m"] = max(
                        p["mu_kNm_per_m"] for p in strip_peaks.values()
                    )
            if metrics["max_plate_moment_kNm_per_m"] is None:
                c_mxx = _find_col(df_pf, ["Mxx", "MXX", "Mx"])
                c_myy = _find_col(df_pf, ["Myy", "MYY", "My"])
                m_vals_kNm_m: list[float] = []
                # PLATEFORCEUL 단위 모멘트는 [Force·Dist / Dist] = [Force] (예: kN·m/m = kN)
                for col_m in (c_mxx, c_myy):
                    if col_m:
                        arr = _col_to_float_array(df_pf, col_m)
                        if arr.size > 0:
                            m_vals_kNm_m.append(u_pf.force_to_kN(float(np.max(np.abs(arr)))))
                if m_vals_kNm_m:
                    metrics["max_plate_moment_kNm_per_m"] = max(m_vals_kNm_m)

    return metrics


def build_spread_phase1_vs_midas_comparison(
    evaluation: SpreadFootingEvaluation,
    kv_kN_per_m3: float,
    node_tributary_areas_m2: dict[int, float] | None = None,
    unit_sys: UnitSystem | None = None,
    displacement_resp: dict[str, Any] | None = None,
    plateforce_resp: dict[str, Any] | None = None,
    *,
    elem_centers_xy_m: dict[int, tuple[float, float]] | None = None,
    mast_dims_xy_m: tuple[float, float] | None = None,
    use_wood_armer: bool = False,
) -> pd.DataFrame:
    """지내력기초 Phase 1 (Python 2D 무인장 평형 해) vs Phase 2 (MIDAS GEN NX Plate+Spring) 비교표."""
    us = unit_sys or UnitSystem(force="KN", dist="M")
    s_lbl = us.bearing_label
    m_lbl = us.moment_label

    midas_si = extract_spread_midas_metrics(
        kv_kN_per_m3=kv_kN_per_m3,
        node_tributary_areas_m2=node_tributary_areas_m2,
        displacement_resp=displacement_resp,
        plateforce_resp=plateforce_resp,
        evaluation=evaluation,
        elem_centers_xy_m=elem_centers_xy_m,
        mast_dims_xy_m=mast_dims_xy_m,
        use_wood_armer=use_wood_armer,
    )

    p1_q_kPa = evaluation.governing_q_max_kPa if math.isfinite(evaluation.governing_q_max_kPa) else 0.0
    p1_settle_mm = (p1_q_kPa / max(kv_kN_per_m3, 1e-6)) * 1000.0
    p1_contact_pct = evaluation.governing_out_service_contact_ratio * 100.0
    # KDS 14 20 70 (4.2.2.1 (3)·(4) 식 4.2-1) 기초판 유효폭(단변길이) 기준 단위폭 설계휨모멘트
    p1_mu_per_m_kNm = _kds142070_effective_band_mu_per_m(evaluation)

    items = [
        (
            "최대 지반 접지압 (q_max)",
            s_lbl,
            us.kPa_to_bearing(p1_q_kPa),
            None if midas_si["max_bearing_kPa"] is None else us.kPa_to_bearing(midas_si["max_bearing_kPa"]),
            displacement_resp is not None,
        ),
        (
            "최대 연직 침하량 (δz = q/kv)",
            "mm",
            p1_settle_mm,
            midas_si["max_settlement_mm"],
            displacement_resp is not None,
        ),
        (
            "최소 유효 접지율 (비가동 포함)",
            "%",
            p1_contact_pct,
            midas_si["min_contact_ratio_pct"],
            displacement_resp is not None,
        ),
        (
            "기초판 단위폭 최대 휨모멘트 (Mu/m)",
            f"{m_lbl}/m",
            us.kNm_to_moment(p1_mu_per_m_kNm),
            None if midas_si["max_plate_moment_kNm_per_m"] is None else us.kNm_to_moment(midas_si["max_plate_moment_kNm_per_m"]),
            plateforce_resp is not None,
        ),
    ]

    rows: list[dict[str, Any]] = []
    for label, unit_txt, p1_val, p2_val, has_resp_obj in items:
        if p2_val is None:
            abs_diff = None
            diff_pct = None
            status = "해석 결과 없음 (하중케이스 확인)" if has_resp_obj else "GEN NX 해석 대기 (Dry-Run)"
        else:
            abs_diff = p2_val - p1_val
            denom = max(abs(p1_val), 1e-6)
            diff_pct = ((p2_val - p1_val) / denom) * 100.0
            status = "정합 (≤15%)" if abs(diff_pct) <= 15.0 else "탄성판 효과 검토 (>15%)"
        rows.append(
            {
                "비교 항목": label,
                "단위": unit_txt,
                "Phase 1 (강체 2D 무인장)": round(p1_val, 2),
                "Phase 2 (MIDAS Plate+Spring)": None if p2_val is None else round(p2_val, 2),
                "절대 차이": None if abs_diff is None else round(abs_diff, 2),
                "차이 (%)": None if diff_pct is None else round(diff_pct, 2),
                "검토 상태": status,
            }
        )

    return pd.DataFrame(rows)


def _parse_base_rebar_spec(spec: str) -> tuple[float, int]:
    """'D22@200 (1,936 mm²/m)' -> (1935.5 mm²/m, 200 mm) 파싱."""
    txt = str(spec or "").strip()
    head = txt.split("(", 1)[0].strip()
    dia_mm = 0
    spacing_mm = 200
    if "@" in head:
        d_part, s_part = head.split("@", 1)
        digits_d = "".join(ch for ch in d_part if ch.isdigit())
        digits_s = "".join(ch for ch in s_part if ch.isdigit())
        if digits_d:
            dia_mm = int(digits_d)
        if digits_s:
            spacing_mm = max(50, int(digits_s))
    if dia_mm > 0:
        return _rebar_nominal_area_mm2(dia_mm) * (1000.0 / spacing_mm), spacing_mm
    return 0.0, spacing_mm


def _select_fem_add_rebar_spec(
    deficit_tension_N_per_m: float,
    base_spacing_mm: int,
    fy_main_MPa: float,
    fy_small_MPa: float,
    constants: DesignConstants,
) -> tuple[str, float]:
    """부족 인장력(N/m)을 만족하는 최소 추가 보강근(ADD) 규격 선정 (주철근 사이 @base_spacing 배치 우선)."""
    if deficit_tension_N_per_m <= 1e-3:
        return "ADD 불필요", 0.0

    cand_dias = [13, 16, 19, 22, 25, 29, 32]
    # 주철근과 동일 간격(주철근 사이 1:1 추가 배근)을 최우선, 부족 시 @200/@150/@100 검토
    sp_order: list[int] = []
    for sp in (base_spacing_mm, 300, 200, 150, 100):
        if sp >= 100 and sp not in sp_order:
            sp_order.append(sp)

    for sp in sp_order:
        for dia in cand_dias:
            area_pm = _rebar_nominal_area_mm2(dia) * (1000.0 / sp)
            fy_bar = _resolve_fy_for_bar_dia(dia, fy_main_MPa, fy_small_MPa, constants)
            if area_pm * fy_bar >= deficit_tension_N_per_m - 1e-3:
                return f"+D{dia}@{sp} ({area_pm:,.0f} mm²/m)", area_pm

    # 매우 큰 모멘트 시 최대 규격 2겹 안내
    max_area = _rebar_nominal_area_mm2(32) * (1000.0 / 100.0)
    return f"+D32@100 이상 (2단·두께증대 검토)", max_area


def evaluate_spread_fem_add_rebar(
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    plateforce_resp: dict[str, Any] | None = None,
    elem_centers_xy_m: dict[int, tuple[float, float]] | None = None,
    unit_sys: UnitSystem | None = None,
    constants: DesignConstants | None = None,
    use_wood_armer: bool = True,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """MIDAS GEN NX PLATEFORCEUL 결과 기반 KDS 14 20 20 2차 FEM 판요소 휨철근 및 중앙부 보강근(ADD) 자동 산정.

    - Wood-Armer 옵션 ON(기본): 하부 Mu* = max(0, M + |Mxy|), 상부 Mu* = max(0, -M + |Mxy|)
    - Phase 1 기본 배근(rebar_spec_bot/top)의 실제 인장내력(As_base × fy_base)과 비교하여
      부족 시 주철근 사이 배치 가능한 최소 보강근(ADD, 예: +D16@200)을 자동 제안함.
    """
    consts = constants or load_design_constants()
    us = unit_sys or UnitSystem(force="KN", dist="M")
    m_lbl = us.moment_label
    geom = evaluation.geometry
    cap = evaluation.cap_result
    dc = design_input.design_constraints
    fy_main = float(dc.fy_MPa)
    fy_sm = _resolve_fy_small_MPa(fy_main, dc.fy_small_MPa, consts)
    col_strip_half = 0.5 * cap.col_strip_width_m

    # 4개 검토면 정의: (key, label, is_top, d_m, base_spec)
    face_specs = [
        ("bot_x", "하부 X방향 (Mxx+)", False, cap.d_bot_m, cap.rebar_spec_bot_x),
        ("bot_y", "하부 Y방향 (Myy+)", False, cap.d_bot_m, cap.rebar_spec_bot_y),
        ("top_x", "상부 X방향 (Mxx-)", True, cap.d_top_m, cap.rebar_spec_top_x),
        ("top_y", "상부 Y방향 (Myy-)", True, cap.d_top_m, cap.rebar_spec_top_y),
    ]

    # PLATEFORCEUL에서 면별 KDS 14 20 70 유효 설계대(Design Strip) 단면 평균 최대 모멘트 및 지배 영역 추출
    fem_peaks: dict[str, dict[str, Any]] = {}
    has_mxy = False
    pf_filter_mode = "대기"
    if plateforce_resp:
        df_pf_raw, u_pf = parse_post_table_response(plateforce_resp)
        df_pf, pf_filter_mode = _filter_plateforce_center_rows(df_pf_raw)
        if not df_pf.empty:
            mx_w, my_w = design_input.crane_loads.effective_mast_dims_m()
            fem_peaks, has_mxy = _compute_kds_strip_peaks(
                df_pf=df_pf,
                u_pf=u_pf,
                elem_centers_xy_m=elem_centers_xy_m,
                cap_width_x_m=geom.cap_width_x_m,
                cap_width_y_m=geom.cap_width_y_m,
                cap_thickness_m=geom.cap_thickness_m,
                mast_wx_m=mx_w,
                mast_wy_m=my_w,
                mast_offset_x_m=geom.mast_offset_x_m,
                mast_offset_y_m=geom.mast_offset_y_m,
                col_strip_half_m=col_strip_half,
                use_wood_armer=use_wood_armer,
            )

    rows: list[dict[str, Any]] = []
    any_add_needed = False
    add_recommendations: list[str] = []
    face_results: dict[str, dict[str, Any]] = {}

    for f_key, label, is_top, d_m, base_spec in face_specs:
        base_area_pm, base_sp_mm = _parse_base_rebar_spec(base_spec)
        fy_base = _resolve_fy_for_spec(base_spec, fy_main, fy_sm, consts)
        base_short = base_spec.split(" (")[0].strip() if " (" in base_spec else base_spec

        peak = fem_peaks.get(f_key)
        if peak is None:
            rows.append(
                {
                    "검토 면 (방향)": label,
                    f"FEM Mu* ({m_lbl}/m)": None,
                    "지배 요소 / 영역": "GEN NX 해석 대기",
                    "FEM 필요 As (mm²/m)": None,
                    "기본 배근 (As)": f"{base_short} ({base_area_pm:,.0f})",
                    "부족 As (mm²/m)": None,
                    "2차 FEM 보강근 (ADD)": "PLATEFORCEUL 대기",
                    "판정": "대기",
                }
            )
            continue

        mu_kNm = peak["mu_kNm_per_m"]
        phi_mn_max, as_req_main, _, _, _, _ = _solve_flexural_reinforcement(
            Mu_kNm=mu_kNm,
            width_m=1.0,
            d_m=d_m,
            cap_thickness_m=geom.cap_thickness_m,
            fck_MPa=dc.fck_MPa,
            fy_MPa=fy_main,
            constants=consts,
            is_top_face=is_top,
            fy_small_MPa=fy_sm,
        )
        # 기본 배근 인장내력(As_base * fy_base) vs FEM 소요 인장력(As_req_main * fy_main)
        req_tension_N = as_req_main * fy_main
        base_tension_N = base_area_pm * fy_base
        deficit_tension_N = max(0.0, req_tension_N - base_tension_N)
        deficit_as_equiv = deficit_tension_N / max(fy_main, 1.0)

        add_spec_clean = ""
        if mu_kNm > phi_mn_max + 1e-6:
            add_txt = "⚠️ 단면 휨상한(φMn,max) 초과 — 기초판 두께 증대 필요"
            status_txt = "두께 부족"
            any_add_needed = True
            add_spec_clean = "두께 증대 필요"
            add_recommendations.append(f"{label}: 단면 휨상한 초과 ({us.kNm_to_moment(mu_kNm):,.1f} > {us.kNm_to_moment(phi_mn_max):,.1f} {m_lbl}/m)")
        elif deficit_tension_N <= 1e-3:
            add_txt = "✅ 기본 배근 충분 (ADD 불필요)"
            status_txt = "OK"
        else:
            add_spec, _ = _select_fem_add_rebar_spec(
                deficit_tension_N_per_m=deficit_tension_N,
                base_spacing_mm=base_sp_mm,
                fy_main_MPa=fy_main,
                fy_small_MPa=fy_sm,
                constants=consts,
            )
            add_txt = f"⚠️ {add_spec}"
            status_txt = "ADD 보강"
            any_add_needed = True
            add_spec_clean = add_spec.split(" (")[0].strip() if " (" in add_spec else add_spec
            zone_tag = f" [{peak['zone_txt']}]" if peak["zone_txt"] != "-" else ""
            add_recommendations.append(f"{label}{zone_tag}: {add_spec} 추가 (기본 {base_short} 사이 배근)")

        loc_str = f"{peak['elem_txt']} ({peak['zone_txt']})" if peak["zone_txt"] != "-" else peak["elem_txt"]
        face_results[f_key] = {
            "label": label,
            "base_short": base_short,
            "mu_kNm_per_m": round(mu_kNm, 2),
            "as_req_mm2_per_m": round(as_req_main, 1),
            "deficit_as_mm2_per_m": round(deficit_as_equiv, 1),
            "add_spec": add_spec_clean,
            "status": status_txt,
            "loc_str": loc_str,
        }
        rows.append(
            {
                "검토 면 (방향)": label,
                f"FEM Mu* ({m_lbl}/m)": round(us.kNm_to_moment(mu_kNm), 1),
                "지배 요소 / 영역": loc_str,
                "FEM 필요 As (mm²/m)": round(as_req_main, 0),
                "기본 배근 (As)": f"{base_short} ({base_area_pm:,.0f})",
                "부족 As (mm²/m)": round(deficit_as_equiv, 0),
                "2차 FEM 보강근 (ADD)": add_txt,
                "판정": status_txt,
            }
        )

    summary = {
        "has_results": bool(fem_peaks),
        "use_wood_armer": bool(use_wood_armer),
        "has_mxy": has_mxy,
        "any_add_needed": any_add_needed,
        "add_recommendations": add_recommendations,
        "pf_filter_mode": pf_filter_mode,
        "face_results": face_results,
    }
    return pd.DataFrame(rows), summary


def _parse_lc_angle_deg(lc_name: Any) -> int | None:
    """하중케이스명(예: SVC_OUT_45, SVC_OUT_45(ST), ULT2_135(ST), 1.2D+1.3W (45°))에서 선회각(도) 추출."""
    s = str(lc_name or "").strip()
    if not s:
        return None
    s_clean = re.sub(r"\([^()]*\)\s*$", "", s).strip()
    m = re.search(r"_(\d{1,3})\s*$", s_clean)
    if not m:
        m = re.search(r"\((\d{1,3})\s*°\)", s)
    if not m:
        return None
    val = int(m.group(1))
    if 0 <= val <= 360:
        return val % 360
    return None


def extract_spread_midas_contour_data(
    bundle: SpreadMidasModelBundle,
    kv_kN_per_m3: float,
    displacement_resp: dict[str, Any] | None = None,
    plateforce_resp: dict[str, Any] | None = None,
    use_wood_armer: bool = True,
) -> dict[str, Any]:
    """MIDAS GEN NX /post/TABLE 응답(DISPLACEMENTG, PLATEFORCEUL)에서
    A4 벡터 SVG 컨투어 렌더링용 요소별 접지압(q=kv·δz) 및 상·하부 휨모멘트(Mu*) 셀 데이터 추출 (SI 단위).
    전 방위 포락(Envelope)과 개별 선회각(0°~315°)별 데이터를 모두 반환한다.
    """
    out: dict[str, Any] = {
        "has_bearing": False,
        "has_moments": False,
        "gov_disp_lc": "-",
        "q_max_kPa": 0.0,
        "settle_max_mm": 0.0,
        "q_max_xy_m": (0.0, 0.0),
        "bearing_cells": [],
        "bearing_envelope_cells": [],
        "bot_max_kNm_m": 0.0,
        "bot_max_xy_m": (0.0, 0.0),
        "bot_max_eid": None,
        "bot_moment_cells": [],
        "top_max_kNm_m": 0.0,
        "top_max_xy_m": (0.0, 0.0),
        "top_max_eid": None,
        "top_moment_cells": [],
        "pf_filter_mode": "대기",
        "available_angles_deg": [],
        "gov_angle_deg": None,
        "by_angle": {},
    }

    elem_bounds = bundle.elem_bounds_xy_m
    if not elem_bounds and bundle.elem_centers_xy_m:
        dx_m, dy_m = _reconstruct_grid_cell_widths(bundle.elem_centers_xy_m)
        elem_bounds = {
            eid: (
                round(xc - 0.5 * dx_m.get(round(xc, 4), 0.5), 4),
                round(yc - 0.5 * dy_m.get(round(yc, 4), 0.5), 4),
                round(xc + 0.5 * dx_m.get(round(xc, 4), 0.5), 4),
                round(yc + 0.5 * dy_m.get(round(yc, 4), 0.5), 4),
            )
            for eid, (xc, yc) in bundle.elem_centers_xy_m.items()
        }

    by_angle: dict[str, dict[str, Any]] = {}

    def _ensure_angle_entry(ang: int) -> dict[str, Any]:
        k = str(ang)
        if k not in by_angle:
            by_angle[k] = {
                "angle_deg": ang,
                "has_bearing": False,
                "gov_disp_lc": "-",
                "q_max_kPa": 0.0,
                "settle_max_mm": 0.0,
                "q_max_xy_m": (0.0, 0.0),
                "bearing_cells": [],
                "has_moments": False,
                "bot_max_kNm_m": 0.0,
                "bot_max_xy_m": (0.0, 0.0),
                "bot_max_eid": None,
                "bot_moment_cells": [],
                "top_max_kNm_m": 0.0,
                "top_max_xy_m": (0.0, 0.0),
                "top_max_eid": None,
                "top_moment_cells": [],
            }
        return by_angle[k]

    def _build_bearing_from_df(df_sub: pd.DataFrame, col_node: str) -> tuple[list[dict[str, float]], float, tuple[float, float]]:
        node_q_map: dict[int, float] = {}
        max_q_node = 0.0
        max_q_xy = (0.0, 0.0)
        for n_raw, dz_m in zip(df_sub[col_node], df_sub["_dz_m"]):
            try:
                nid = int(float(n_raw))
            except (TypeError, ValueError):
                continue
            q_val = max(0.0, -float(dz_m)) * float(kv_kN_per_m3)
            if q_val > node_q_map.get(nid, -1.0):
                node_q_map[nid] = q_val
            if q_val >= max_q_node:
                max_q_node = q_val
                if nid in bundle.node_xy_m:
                    max_q_xy = bundle.node_xy_m[nid]
        cells: list[dict[str, float]] = []
        for eid, (x0, y0, x1, y1) in elem_bounds.items():
            nids_e = bundle.elem_node_ids.get(eid)
            if nids_e:
                q_vals = [node_q_map[n] for n in nids_e if n in node_q_map]
                q_cell = sum(q_vals) / len(q_vals) if q_vals else 0.0
            else:
                q_cell = 0.0
            cells.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "val": round(q_cell, 2)})
        return cells, max_q_node, max_q_xy

    # 1) 지반 접지압 컨투어 (DISPLACEMENTG: 전 방위 포락 + 지배 케이스 + 방위별 개별)
    if displacement_resp and elem_bounds:
        df_disp_raw, u_disp = parse_post_table_response(displacement_resp)
        df_disp = _filter_service_rows(df_disp_raw)
        c_dz = _find_col(df_disp, ["DZ", "Dz"])
        c_node = _find_col(df_disp, ["Node", "NODE"])
        c_load = _find_col(df_disp, ["Load", "LOAD", "LC"])
        if c_dz and c_node and not df_disp.empty:
            dz_s = pd.to_numeric(df_disp[c_dz], errors="coerce")
            valid = dz_s.notna()
            if valid.any():
                df_v = df_disp.loc[valid].copy()
                dz_m_arr = np.array([u_disp.dist_to_m(v) for v in dz_s[valid].to_numpy(dtype=float)], dtype=float)
                df_v["_dz_m"] = dz_m_arr
                idx_min_dz = int(np.argmin(dz_m_arr))
                gov_lc = str(df_v.iloc[idx_min_dz][c_load]) if c_load else "ALL"
                df_gov = df_v[df_v[c_load].astype(str) == gov_lc] if c_load else df_v

                bearing_cells, max_q_node, max_q_xy = _build_bearing_from_df(df_gov, c_node)
                env_cells, _, _ = _build_bearing_from_df(df_v, c_node)

                if bearing_cells and max_q_node > 1e-6:
                    out["has_bearing"] = True
                    out["gov_disp_lc"] = gov_lc
                    out["q_max_kPa"] = round(max_q_node, 2)
                    out["settle_max_mm"] = round((max_q_node / max(float(kv_kN_per_m3), 1e-6)) * 1000.0, 2)
                    out["q_max_xy_m"] = max_q_xy
                    out["bearing_cells"] = bearing_cells
                    out["bearing_envelope_cells"] = env_cells
                    gov_a = _parse_lc_angle_deg(gov_lc)
                    if gov_a is not None:
                        out["gov_angle_deg"] = gov_a

                if c_load:
                    df_v["_ang"] = df_v[c_load].map(_parse_lc_angle_deg)
                    for ang_val, df_ang in df_v.dropna(subset=["_ang"]).groupby("_ang"):
                        ang_i = int(ang_val)
                        idx_a_min = int(np.argmin(df_ang["_dz_m"].to_numpy(dtype=float)))
                        lc_a = str(df_ang.iloc[idx_a_min][c_load])
                        df_a_gov = df_ang[df_ang[c_load].astype(str) == lc_a]
                        a_cells, a_qmax, a_xy = _build_bearing_from_df(df_a_gov, c_node)
                        if a_cells and a_qmax > 1e-6:
                            ent = _ensure_angle_entry(ang_i)
                            ent["has_bearing"] = True
                            ent["gov_disp_lc"] = lc_a
                            ent["q_max_kPa"] = round(a_qmax, 2)
                            ent["settle_max_mm"] = round((a_qmax / max(float(kv_kN_per_m3), 1e-6)) * 1000.0, 2)
                            ent["q_max_xy_m"] = a_xy
                            ent["bearing_cells"] = a_cells

    # 2) 상·하부 휨모멘트 컨투어 (PLATEFORCEUL: 전 방위 포락 + 방위별 개별 포락)
    if plateforce_resp and elem_bounds:
        df_pf_raw, u_pf = parse_post_table_response(plateforce_resp)
        df_pf, pf_mode = _filter_plateforce_center_rows(df_pf_raw)
        out["pf_filter_mode"] = pf_mode
        c_elem = _find_col(df_pf, ["Elem", "ELEM", "Element"])
        c_load_pf = _find_col(df_pf, ["Load", "LOAD", "LC"])
        c_mxx = _find_col(df_pf, ["Mxx", "MXX", "Mx"])
        c_myy = _find_col(df_pf, ["Myy", "MYY", "My"])
        c_mxy = _find_col(df_pf, ["Mxy", "MXY"])
        if c_elem and not df_pf.empty and (c_mxx or c_myy):
            n_r = len(df_pf)
            mxx_s = pd.to_numeric(df_pf[c_mxx], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_mxx else np.zeros(n_r)
            myy_s = pd.to_numeric(df_pf[c_myy], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_myy else np.zeros(n_r)
            mxy_s = pd.to_numeric(df_pf[c_mxy], errors="coerce").fillna(0.0).to_numpy(dtype=float) if c_mxy else np.zeros(n_r)

            mxx_k = np.array([u_pf.force_to_kN(v) for v in mxx_s], dtype=float)
            myy_k = np.array([u_pf.force_to_kN(v) for v in myy_s], dtype=float)
            mxy_a = np.array([abs(u_pf.force_to_kN(v)) for v in mxy_s], dtype=float) if use_wood_armer else np.zeros(n_r)

            bot_env_arr = np.maximum(np.maximum(0.0, mxx_k + mxy_a), np.maximum(0.0, myy_k + mxy_a))
            top_env_arr = np.maximum(np.maximum(0.0, -mxx_k + mxy_a), np.maximum(0.0, -myy_k + mxy_a))

            lc_angles = (
                [_parse_lc_angle_deg(v) for v in df_pf[c_load_pf]]
                if c_load_pf
                else [None] * n_r
            )

            elem_bot_max: dict[int, float] = {}
            elem_top_max: dict[int, float] = {}
            ang_bot_max: dict[int, dict[int, float]] = {}
            ang_top_max: dict[int, dict[int, float]] = {}

            for idx_r, raw_el in enumerate(df_pf[c_elem]):
                try:
                    eid = int(float(raw_el))
                except (TypeError, ValueError):
                    continue
                if eid not in elem_bounds:
                    continue
                bv = float(bot_env_arr[idx_r])
                tv = float(top_env_arr[idx_r])
                if bv > elem_bot_max.get(eid, -1.0):
                    elem_bot_max[eid] = bv
                if tv > elem_top_max.get(eid, -1.0):
                    elem_top_max[eid] = tv
                ang_r = lc_angles[idx_r]
                if ang_r is not None:
                    ab = ang_bot_max.setdefault(ang_r, {})
                    at = ang_top_max.setdefault(ang_r, {})
                    if bv > ab.get(eid, -1.0):
                        ab[eid] = bv
                    if tv > at.get(eid, -1.0):
                        at[eid] = tv

            def _pack_moment_cells(
                eb_map: dict[int, float],
                et_map: dict[int, float],
            ) -> tuple[list[dict[str, float]], list[dict[str, float]], float, tuple[float, float], int | None, float, tuple[float, float], int | None]:
                b_cells: list[dict[str, float]] = []
                t_cells: list[dict[str, float]] = []
                b_pk, b_xy, b_id = 0.0, (0.0, 0.0), None
                t_pk, t_xy, t_id = 0.0, (0.0, 0.0), None
                for eid, (x0, y0, x1, y1) in elem_bounds.items():
                    bv = eb_map.get(eid, 0.0)
                    tv = et_map.get(eid, 0.0)
                    b_cells.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "val": round(bv, 2)})
                    t_cells.append({"x0": x0, "y0": y0, "x1": x1, "y1": y1, "val": round(tv, 2)})
                    cx_e, cy_e = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
                    if bv >= b_pk:
                        b_pk, b_xy, b_id = bv, (cx_e, cy_e), eid
                    if tv >= t_pk:
                        t_pk, t_xy, t_id = tv, (cx_e, cy_e), eid
                return b_cells, t_cells, b_pk, b_xy, b_id, t_pk, t_xy, t_id

            bot_cells, top_cells, b_peak, b_xy, b_eid, t_peak, t_xy, t_eid = _pack_moment_cells(
                elem_bot_max, elem_top_max
            )
            if bot_cells:
                out["has_moments"] = True
                out["bot_max_kNm_m"] = round(b_peak, 2)
                out["bot_max_xy_m"] = b_xy
                out["bot_max_eid"] = b_eid
                out["bot_moment_cells"] = bot_cells
                out["top_max_kNm_m"] = round(t_peak, 2)
                out["top_max_xy_m"] = t_xy
                out["top_max_eid"] = t_eid
                out["top_moment_cells"] = top_cells

            for ang_i in sorted(set(ang_bot_max.keys()) | set(ang_top_max.keys())):
                ab_c, at_c, ab_pk, ab_xy, ab_id, at_pk, at_xy, at_id = _pack_moment_cells(
                    ang_bot_max.get(ang_i, {}), ang_top_max.get(ang_i, {})
                )
                if ab_c:
                    ent = _ensure_angle_entry(ang_i)
                    ent["has_moments"] = True
                    ent["bot_max_kNm_m"] = round(ab_pk, 2)
                    ent["bot_max_xy_m"] = ab_xy
                    ent["bot_max_eid"] = ab_id
                    ent["bot_moment_cells"] = ab_c
                    ent["top_max_kNm_m"] = round(at_pk, 2)
                    ent["top_max_xy_m"] = at_xy
                    ent["top_max_eid"] = at_id
                    ent["top_moment_cells"] = at_c

    avail_angs = sorted(int(k) for k in by_angle.keys())
    out["available_angles_deg"] = avail_angs
    out["by_angle"] = by_angle
    if out["gov_angle_deg"] is None and avail_angs:
        out["gov_angle_deg"] = max(
            avail_angs,
            key=lambda a: (by_angle[str(a)].get("q_max_kPa", 0.0), by_angle[str(a)].get("bot_max_kNm_m", 0.0)),
        )
    return out


def build_spread_midas_report_context(
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    bundle: SpreadMidasModelBundle,
    displacement_resp: dict[str, Any] | None = None,
    plateforce_resp: dict[str, Any] | None = None,
    unit_sys: UnitSystem | None = None,
    constants: DesignConstants | None = None,
    use_wood_armer: bool = True,
) -> dict[str, Any]:
    """MIDAS GEN NX 2차 FEM 해석 결과(비교표 · KDS 설계대 배근 판정 · 컨투어 셀 · 최종 배근)를
    Streamlit UI 및 A4 구조검토의견서(갑지 + 별첨 3) 공용 컨텍스트 딕셔너리로 패키징.
    """
    consts = constants or load_design_constants()
    us = unit_sys or bundle.unit_system
    cfg = bundle.spread_config
    mast_dims = design_input.crane_loads.effective_mast_dims_m()

    comp_df = build_spread_phase1_vs_midas_comparison(
        evaluation=evaluation,
        kv_kN_per_m3=cfg.kv_kN_per_m3,
        node_tributary_areas_m2=bundle.node_tributary_areas_m2,
        unit_sys=us,
        displacement_resp=displacement_resp,
        plateforce_resp=plateforce_resp,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        mast_dims_xy_m=mast_dims,
        use_wood_armer=use_wood_armer,
    )
    fem_rebar_df, fem_rebar_sum = evaluate_spread_fem_add_rebar(
        design_input=design_input,
        evaluation=evaluation,
        plateforce_resp=plateforce_resp,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        unit_sys=us,
        constants=consts,
        use_wood_armer=use_wood_armer,
    )
    contour_data = extract_spread_midas_contour_data(
        bundle=bundle,
        kv_kN_per_m3=cfg.kv_kN_per_m3,
        displacement_resp=displacement_resp,
        plateforce_resp=plateforce_resp,
        use_wood_armer=use_wood_armer,
    )
    midas_si = extract_spread_midas_metrics(
        kv_kN_per_m3=cfg.kv_kN_per_m3,
        node_tributary_areas_m2=bundle.node_tributary_areas_m2,
        displacement_resp=displacement_resp,
        plateforce_resp=plateforce_resp,
        evaluation=evaluation,
        elem_centers_xy_m=bundle.elem_centers_xy_m,
        mast_dims_xy_m=mast_dims,
        use_wood_armer=use_wood_armer,
    )

    face_res = fem_rebar_sum.get("face_results", {})
    cap = evaluation.cap_result

    def _fmt_final(base_spec: str, f_key: str) -> tuple[str, str]:
        base_short = base_spec.split(" (")[0].strip() if " (" in base_spec else base_spec
        fr = face_res.get(f_key, {})
        add_sp = str(fr.get("add_spec") or "").strip()
        if add_sp:
            return f"{base_short} ({add_sp} ADD)", add_sp
        return base_short, ""

    fin_bx, add_bx = _fmt_final(cap.rebar_spec_bot_x, "bot_x")
    fin_by, add_by = _fmt_final(cap.rebar_spec_bot_y, "bot_y")
    fin_tx, add_tx = _fmt_final(cap.rebar_spec_top_x, "top_x")
    fin_ty, add_ty = _fmt_final(cap.rebar_spec_top_y, "top_y")

    has_any = bool(contour_data["has_bearing"] or contour_data["has_moments"] or fem_rebar_sum.get("has_results"))
    return {
        "has_results": has_any,
        "comp_rows": comp_df.to_dict(orient="records"),
        "comp_columns": list(comp_df.columns),
        "fem_rebar_rows": fem_rebar_df.to_dict(orient="records"),
        "fem_rebar_columns": list(fem_rebar_df.columns),
        "fem_rebar_summary": fem_rebar_sum,
        "contour_data": contour_data,
        "metrics_si": midas_si,
        "model_meta": {
            "n_nodes": len(bundle.footing_node_ids),
            "n_elems": len(bundle.cap_plate_elem_ids),
            "total_area_m2": round(bundle.total_area_m2, 2),
            "kv_kN_per_m3": float(cfg.kv_kN_per_m3),
            "kh_ratio": float(cfg.kh_ratio_of_kv),
            "spring_type": cfg.spring_type,
            "mesh_size_m": float(cfg.mesh_size_m),
            "ang_mode": cfg.load_angle_mode,
            "n_svc_lc": len(bundle.service_lc_names),
            "n_ult_lc": len(bundle.ultimate_lc_names),
            "use_wood_armer": bool(use_wood_armer),
            "pf_filter_mode": fem_rebar_sum.get("pf_filter_mode", "-"),
        },
        "final_rebar": {
            "bot_x": fin_bx,
            "bot_y": fin_by,
            "top_x": fin_tx,
            "top_y": fin_ty,
            "add_bot_x": add_bx,
            "add_bot_y": add_by,
            "add_top_x": add_tx,
            "add_top_y": add_ty,
            "any_add_needed": bool(fem_rebar_sum.get("any_add_needed", False)),
            "add_recommendations": list(fem_rebar_sum.get("add_recommendations", [])),
        },
    }
