"""지내력기초(직접기초 / Spread Footing) 엔진 · 시각화 · A4 의견서 단위 테스트 및 실무 PDF 벤치마크."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from modules.tower_crane_pile.engine.constants import load_design_constants
from modules.tower_crane_pile.engine.spread_footing import (
    SpreadFootingGeometry,
    SpreadSoilConfig,
    evaluate_spread_footing,
    run_spread_auto_optimization,
    solve_no_tension_bearing_grid,
)
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput
from modules.tower_crane_pile.reports.spread_opinion_report import (
    build_spread_opinion_report,
    default_spread_opinion_notes_text,
    default_spread_opinion_summary_text,
)
from modules.tower_crane_pile.visuals.spread_view import (
    build_spread_cad_plan_svg,
    build_spread_combined_plan_and_3d_html,
    build_spread_polar_svg,
)

DEFAULT_JSON = Path(__file__).resolve().parents[2] / "modules" / "tower_crane_pile" / "data" / "auto_design_input_18t_50m.json"


def _load_sample_input() -> AutoDesignInput:
    raw = json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
    return AutoDesignInput.model_validate(raw)


def test_full_compression_exact_analytical_parity() -> None:
    """e <= B/6 전면압축 시 폐형식 q_max = P/A + 6M/(B*L^2) 정확 일치 검증."""
    Bx, By = 8.0, 8.0
    P = 4000.0
    Mx = 3200.0  # e = 0.8 m < B/6 = 1.333 m
    res = solve_no_tension_bearing_grid(Bx, By, P, Mx, 0.0, n_div=24, return_2d_grid=True)
    expected_qmax = P / (Bx * By) + 6.0 * Mx / (By * (Bx**2))
    expected_qmin = P / (Bx * By) - 6.0 * Mx / (By * (Bx**2))

    assert res.is_full_contact is True
    assert res.is_unstable is False
    assert res.contact_ratio == pytest.approx(1.0, abs=1e-9)
    assert res.q_max_kPa == pytest.approx(expected_qmax, rel=1e-6)
    assert res.q_min_kPa == pytest.approx(expected_qmin, rel=1e-6)
    assert len(res.q_grid_kPa) == 24 and len(res.q_grid_kPa[0]) == 24


def test_uniaxial_partial_uplift_analytical_parity() -> None:
    """1축 편심 e = B/3 부분들뜸 시 해석식 q_max = 2P / (3*B*(B/2 - e)) 및 접지율 50% 일치 검증."""
    Bx, By = 8.0, 8.0
    P = 4000.0
    e = Bx / 3.0
    Mx = P * e
    res = solve_no_tension_bearing_grid(Bx, By, P, Mx, 0.0, n_div=24)
    expected_qmax = (2.0 * P) / (3.0 * By * (0.5 * Bx - e))

    assert res.is_full_contact is False
    assert res.is_unstable is False
    assert res.contact_ratio == pytest.approx(0.50, abs=0.05)
    assert res.q_max_kPa == pytest.approx(expected_qmax, rel=0.015)


def test_biaxial_45deg_uplift_equilibrium() -> None:
    """45° 이축 편심 무인장 평형 해가 힘·모멘트 평형(Σq·dA=P, Σq·x·dA=Mx, Σq·y·dA=My)을 만족하는지 검증."""
    Bx, By = 8.2, 8.2
    P = 4100.0
    M = 10500.0
    Mx = M * math.cos(math.radians(45.0))
    My = M * math.sin(math.radians(45.0))
    n_div = 24
    res = solve_no_tension_bearing_grid(Bx, By, P, Mx, My, n_div=n_div, return_2d_grid=True)

    assert res.is_unstable is False
    assert 0.45 < res.contact_ratio < 0.85

    dx = Bx / n_div
    dy = By / n_div
    dA = dx * dy
    xs = -0.5 * Bx + (np.arange(n_div) + 0.5) * dx
    ys = -0.5 * By + (np.arange(n_div) + 0.5) * dy
    XX, YY = np.meshgrid(xs, ys, indexing="xy")
    Q = np.asarray(res.q_grid_kPa, dtype=float)

    assert float(np.sum(Q) * dA) == pytest.approx(P, rel=1e-3)
    assert float(np.sum(Q * XX) * dA) == pytest.approx(Mx, rel=1e-3)
    assert float(np.sum(Q * YY) * dA) == pytest.approx(My, rel=1e-3)


def test_overturning_unstable_detected() -> None:
    """편심이 B/2를 초과하는 전도 불안정 조건 즉시 감지 검증."""
    res = solve_no_tension_bearing_grid(6.0, 6.0, 1000.0, 3100.0, 0.0, n_div=24)
    assert res.is_unstable is True
    assert res.contact_ratio == 0.0


def test_py332_pdf_benchmark_and_auto_optimization() -> None:
    """실무 계산서(PY332-12 #2호기, 8.2×8.2×1.6, qa=24 tf/m²) 벤치마크 및 자동 최적화 검증."""
    raw = json.loads(DEFAULT_JSON.read_text(encoding="utf-8"))
    g = 9.80665
    raw["crane_loads"]["mast_base_width_m"] = 1.884
    raw["crane_loads"]["mast_width_x_m"] = 1.884
    raw["crane_loads"]["mast_width_y_m"] = 1.884
    raw["crane_loads"]["in_service"] = {
        "label": "가동시",
        "P_vertical_kN": 168.71 * g,
        "H_horizontal_kN": 5.15 * g,
        "M_overturning_kNm": 398.73 * g,
        "T_torsion_kNm": 0.0,
    }
    raw["crane_loads"]["out_of_service"] = {
        "label": "비가동시",
        "P_vertical_kN": 155.51 * g,
        "H_horizontal_kN": 29.61 * g,
        "M_overturning_kNm": 1065.87 * g,
        "T_torsion_kNm": 0.0,
    }
    raw["design_constraints"]["fck_MPa"] = 24.0
    raw["design_constraints"]["fy_MPa"] = 600.0
    inp = AutoDesignInput.model_validate(raw)

    soil = SpreadSoilConfig(soil_label="풍화토 (24 tf/m²)", allowable_bearing_kPa=24.0 * g, friction_coeff_mu=0.50)
    geom = SpreadFootingGeometry(cap_width_x_m=8.2, cap_width_y_m=8.2, cap_thickness_m=1.6)
    ev = evaluate_spread_footing(inp, soil, geom)

    # 1) 편심거리 (PDF: 가동 0.953m, 비가동 2.691m — KDS γc=24.0 적용 시 1% 이내 근접)
    assert ev.governing_in_service_ecc_m == pytest.approx(0.942, abs=0.02)
    assert ev.governing_out_service_ecc_m == pytest.approx(2.658, abs=0.05)
    assert ev.governing_in_service_full_compression is True
    assert ev.governing_out_service_contact_ratio >= 0.50
    # 2) 지내력기초 기본 피복두께: 하부 80mm / 상부 50mm -> d_bot = 1.52 m, d_top = 1.55 m
    assert ev.cap_result.d_bot_m == pytest.approx(1.52, abs=1e-6)
    assert ev.cap_result.d_top_m == pytest.approx(1.55, abs=1e-6)
    # 3) 철근 표기: HD 미사용, 상부 기본 D13@300
    assert "HD" not in ev.cap_result.rebar_spec_bot_x
    assert ev.cap_result.rebar_spec_top_x.startswith("D13@300")

    # 4) 자동 최적화 시 표준규격표(9.0×1.7m) 우선 추천 및 100% 통과 검증
    opt = run_spread_auto_optimization(inp, soil)
    assert opt.passed_count > 0
    assert len(opt.top_designs) >= 1
    top1 = opt.top_designs[0]
    assert top1.is_all_ok is True
    assert top1.geometry.cap_width_x_m == pytest.approx(9.0, abs=0.5)


def test_weak_soil_reports_clear_recommendations() -> None:
    """극연약 지반(qa=50 kN/m²) 시 유효안 없음 + PHC 말뚝기초 전환 안내 확인."""
    inp = _load_sample_input()
    soil = SpreadSoilConfig(soil_label="극연약 (50 kN/m²)", allowable_bearing_kPa=50.0, friction_coeff_mu=0.35)
    opt = run_spread_auto_optimization(inp, soil)
    assert opt.passed_count == 0
    assert len(opt.top_designs) == 0
    assert "PHC 말뚝기초" in " ".join(opt.relaxation_recommendations)


def test_spread_visuals_and_opinion_report_offline_html() -> None:
    """CAD 접지압 평면도 SVG · 360° 극좌표 SVG · 3D 뷰어 · A4 의견서 오프라인 HTML 생성 검증."""
    consts = load_design_constants()
    inp = _load_sample_input()
    soil = SpreadSoilConfig(soil_label="풍화암 (500 kN/m²)", allowable_bearing_kPa=500.0, friction_coeff_mu=0.55)
    opt = run_spread_auto_optimization(inp, soil, constants=consts)
    assert opt.top_designs
    ev = opt.top_designs[0]
    us = UnitSystem(force="KN", dist="M")

    plan_svg = build_spread_cad_plan_svg(ev, inp, consts, us)
    polar_svg = build_spread_polar_svg(ev, us)
    comb_html = build_spread_combined_plan_and_3d_html(ev, inp, us, consts)
    rep_html = build_spread_opinion_report(
        project={"site_name": "테스트 현장"},
        design_input=inp,
        evaluation=ev,
        unit_sys=us,
        constants=consts,
        include_appendix_plots=True,
    )

    assert "<svg" in plan_svg and "Bx =" in plan_svg
    assert "<svg" in polar_svg and "허용 qa" in polar_svg
    assert "<canvas id=\"cv3d\"" in comb_html
    assert "구 조 검 토 의 견 서" in rep_html
    assert "[별첨 1]" in rep_html and "[별첨 2]" in rep_html
    assert "평판재하시험" in default_spread_opinion_notes_text(inp, ev, us)
    assert "지내력기초" in default_spread_opinion_summary_text(inp, ev, us)
    # 폐쇄망 필수 제약: 외부 CDN 미포함
    for html_str in (comb_html, rep_html):
        assert "cdn.jsdelivr.net" not in html_str
        assert "fonts.googleapis.com" not in html_str


def test_custom_cover_thickness_for_pile_and_spread() -> None:
    """피복두께 기본값(말뚝 150/50, 지내력 80/50) 및 사용자 수정값 정확 반영 검증."""
    from modules.tower_crane_pile.engine.analyzer import evaluate_single_design
    from modules.tower_crane_pile.engine.optimizer import generate_pattern_coordinates_from_half_spans
    from modules.tower_crane_pile.models.schemas import DesignGeometry

    inp_def = _load_sample_input()
    pile = inp_def.candidate_piles[0]
    coords = generate_pattern_coordinates_from_half_spans("5본 (중심1 + 외곽4)", 3.0, 3.0)
    geom_p = DesignGeometry(
        pattern_name="5본 (중심1 + 외곽4)",
        n_piles=5,
        spacing_x_m=4.24,
        spacing_y_m=4.24,
        cap_width_x_m=7.5,
        cap_width_y_m=7.5,
        cap_thickness_m=1.5,
        pile_length_m=12.0,
        coordinates=coords,
    )
    ev_pile_def = evaluate_single_design(inp_def, pile, geom_p)
    assert ev_pile_def.cap_result.d_bot_m == pytest.approx(1.5 - 0.15, abs=1e-6)
    assert ev_pile_def.cap_result.d_top_m == pytest.approx(1.5 - 0.05, abs=1e-6)

    inp_custom = inp_def.model_copy(
        update={
            "design_constraints": inp_def.design_constraints.model_copy(
                update={"bottom_cover_mm": 120.0, "top_cover_mm": 60.0}
            )
        }
    )
    ev_pile_cust = evaluate_single_design(inp_custom, pile, geom_p)
    assert ev_pile_cust.cap_result.d_bot_m == pytest.approx(1.5 - 0.12, abs=1e-6)
    assert ev_pile_cust.cap_result.d_top_m == pytest.approx(1.5 - 0.06, abs=1e-6)

    soil = SpreadSoilConfig(soil_label="풍화암 (500 kN/m²)", allowable_bearing_kPa=500.0, friction_coeff_mu=0.55)
    geom_s = SpreadFootingGeometry(cap_width_x_m=8.0, cap_width_y_m=8.0, cap_thickness_m=1.6)
    ev_sp_cust = evaluate_spread_footing(inp_custom, soil, geom_s)
    assert ev_sp_cust.cap_result.d_bot_m == pytest.approx(1.6 - 0.12, abs=1e-6)
    assert ev_sp_cust.cap_result.d_top_m == pytest.approx(1.6 - 0.06, abs=1e-6)


def test_bar_size_yield_strength_split_500_vs_600() -> None:
    """D10·D13은 500 MPa, D16 이상은 600 MPa로 규격별 항복강도가 구분 적용되는지 검증."""
    from modules.tower_crane_pile.engine.analyzer import _solve_flexural_reinforcement

    consts = load_design_constants()
    # 상부근 D13@300 구간 (소모멘트): D13이므로 fy=500 MPa 적용 -> 600 MPa 대비 필요 As가 정확히 600/500 = 1.2배
    _, as_req_500, _, _, spec_500, _ = _solve_flexural_reinforcement(
        Mu_kNm=1200.0, width_m=8.0, d_m=1.55, cap_thickness_m=1.6,
        fck_MPa=24.0, fy_MPa=600.0, constants=consts,
        is_top_face=True, top_rebar_mode="slab_d13_300", fy_small_MPa=500.0,
    )
    _, as_req_600, _, _, spec_600, _ = _solve_flexural_reinforcement(
        Mu_kNm=1200.0, width_m=8.0, d_m=1.55, cap_thickness_m=1.6,
        fck_MPa=24.0, fy_MPa=600.0, constants=consts,
        is_top_face=True, top_rebar_mode="slab_d13_300", fy_small_MPa=600.0,
    )
    assert spec_500.startswith("D13@300")
    assert spec_600.startswith("D13@300")
    assert as_req_500 / as_req_600 == pytest.approx(600.0 / 500.0, rel=1e-3)

    # 하부 주철근(D16 이상): fy_small_MPa=500이어도 D16+이므로 fy=600 MPa 유지
    _, as_bot_split, _, _, spec_bot_split, _ = _solve_flexural_reinforcement(
        Mu_kNm=8000.0, width_m=8.0, d_m=1.52, cap_thickness_m=1.6,
        fck_MPa=24.0, fy_MPa=600.0, constants=consts,
        is_top_face=False, fy_small_MPa=500.0,
    )
    _, as_bot_same, _, _, spec_bot_same, _ = _solve_flexural_reinforcement(
        Mu_kNm=8000.0, width_m=8.0, d_m=1.52, cap_thickness_m=1.6,
        fck_MPa=24.0, fy_MPa=600.0, constants=consts,
        is_top_face=False, fy_small_MPa=600.0,
    )
    assert spec_bot_split == spec_bot_same
    assert as_bot_split == pytest.approx(as_bot_same, rel=1e-6)


def test_optional_12d_16tc_combo_increases_rc_demands() -> None:
    """선택 옵션(1.2D + 1.6TC) 활성화 시 계수 조합이 추가되고 기초판 RC 단면력이 보수적으로 증가하는지 검증."""
    inp_std = _load_sample_input()
    inp_16 = inp_std.model_copy(
        update={
            "design_constraints": inp_std.design_constraints.model_copy(
                update={"include_conservative_16_combo": True}
            )
        }
    )
    soil = SpreadSoilConfig(soil_label="풍화암 (500 kN/m²)", allowable_bearing_kPa=500.0, friction_coeff_mu=0.55)
    geom = SpreadFootingGeometry(cap_width_x_m=8.0, cap_width_y_m=8.0, cap_thickness_m=1.6)

    ev_std = evaluate_spread_footing(inp_std, soil, geom)
    ev_16 = evaluate_spread_footing(inp_16, soil, geom)

    assert "conservative_12D_16TC_out" not in ev_std.ultimate_combos
    assert "conservative_12D_16TC_out" in ev_16.ultimate_combos
    assert "conservative_12D_16TC_in" in ev_16.ultimate_combos
    # 사용하중 접지압은 동일, 계수하중 휨·전단은 1.6 계수 반영으로 엄격히 증가
    assert ev_16.governing_q_max_kPa == pytest.approx(ev_std.governing_q_max_kPa, rel=1e-6)
    assert ev_16.cap_result.Mu_bot_x_kNm > ev_std.cap_result.Mu_bot_x_kNm
    assert ev_16.cap_result.mast_punching_vu_MPa > ev_std.cap_result.mast_punching_vu_MPa


def test_irregular_polygon_spread_footing_analysis_and_report() -> None:
    """비정형 다각형(L자 확장형 A+B) 지내력기초 2D 무인장 평형·시각화·의견서 검증."""
    from modules.tower_crane_pile.models.schemas import ExtraColumnLoad

    inp = _load_sample_input()
    soil = SpreadSoilConfig(soil_label="풍화토 (300 kN/m²)", allowable_bearing_kPa=300.0, friction_coeff_mu=0.50)

    # tc sample.pdf A(7.50×7.61) + B(좌측 하부 0.80×3.80 돌출) 유사 6각형
    poly_ab = [
        (-4.58, -3.80),
        (3.72, -3.80),
        (3.72, 3.81),
        (-3.78, 3.81),
        (-3.78, 0.00),
        (-4.58, 0.00),
    ]
    geom_poly = SpreadFootingGeometry(
        cap_width_x_m=8.30,
        cap_width_y_m=7.61,
        cap_thickness_m=1.75,
        cap_polygon_xy_m=poly_ab,
        extra_column_loads=[ExtraColumnLoad(label="C1", x_m=-4.18, y_m=-1.93, P_service_kN=300.0)],
    )
    assert geom_poly.is_irregular_cap is True
    assert geom_poly.cap_area_m2 == pytest.approx(7.50 * 7.61 + 0.80 * 3.80, rel=1e-2)

    ev_poly = evaluate_spread_footing(inp, soil, geom_poly)
    assert math.isfinite(ev_poly.governing_q_max_kPa)
    assert ev_poly.governing_q_max_kPa > 0.0
    assert any(v < -0.5 for row in ev_poly.governing_q_grid_kPa for v in row)  # 외부 셀 -1.0 마스킹 확인

    us = UnitSystem(force="KN", dist="M")
    consts = load_design_constants()
    svg = build_spread_cad_plan_svg(ev_poly, inp, consts, us)
    comb = build_spread_combined_plan_and_3d_html(ev_poly, inp, us, consts)
    rep = build_spread_opinion_report(
        project={"site_name": "비정형 테스트"},
        design_input=inp,
        evaluation=ev_poly,
        unit_sys=us,
        constants=consts,
    )
    assert "clipPath" in svg and "C1" in svg
    assert '"isPoly": true' in comb
    assert "비정형 다각형" in rep and "45° 사보강근" in rep and "인접 건물 기둥" in rep


def test_live_formula_excel_reports_for_pile_and_spread() -> None:
    """PHC 말뚝기초 및 지내력기초 엑셀(.xlsx) 계산서에 실제 `=` KDS 수식이 정상 삽입되는지 검증."""
    from io import BytesIO
    from openpyxl import load_workbook
    from modules.tower_crane_pile.engine.optimizer import run_auto_optimization
    from modules.tower_crane_pile.reports.excel_exporter import (
        generate_excel_report,
        generate_spread_excel_report,
    )

    consts = load_design_constants()
    inp = _load_sample_input()
    us = UnitSystem(force="KN", dist="M")

    # 1) PHC 말뚝기초 엑셀 수식 검증 (기존 4개 시트명 100% 유지)
    opt_p = run_auto_optimization(inp, constants=consts)
    xlsx_p = generate_excel_report(inp, opt_p.top_designs[0], opt_p, consts, us)
    wb_p = load_workbook(BytesIO(xlsx_p), data_only=False)
    assert wb_p.sheetnames == ["1_입력요약", "2_Top3_비교", "3_선택안_하중조합", "4_구조검토결과"]
    p_formulas = [
        str(val)
        for ws in wb_p.worksheets
        for row in ws.iter_rows(values_only=True)
        for val in row
        if isinstance(val, str) and val.startswith("=")
    ]
    assert len(p_formulas) >= 40
    assert any("COS(RADIANS(" in f for f in p_formulas)
    assert any("POWER(300/" in f for f in p_formulas)  # KDS 14 20 22 ks 수식
    assert any("SQRT(" in f for f in p_formulas)

    # 2) 지내력기초 엑셀 수식 검증
    soil = SpreadSoilConfig(soil_label="풍화암 (500 kN/m²)", allowable_bearing_kPa=500.0, friction_coeff_mu=0.55)
    opt_s = run_spread_auto_optimization(inp, soil, constants=consts)
    xlsx_s = generate_spread_excel_report(inp, opt_s.top_designs[0], opt_s, consts, us)
    wb_s = load_workbook(BytesIO(xlsx_s), data_only=False)
    assert wb_s.sheetnames == ["1_입력요약", "2_안정성_전도활동", "3_KDS_기초판수식"]
    s_formulas = [
        str(val)
        for ws in wb_s.worksheets
        for row in ws.iter_rows(values_only=True)
        for val in row
        if isinstance(val, str) and val.startswith("=")
    ]
    assert len(s_formulas) >= 50
    assert any("/6," in f and "/2," in f for f in s_formulas)  # 주축 이론 접지압 수식
    assert any("POWER(300/" in f for f in s_formulas)  # KDS 14 20 22 ks 수식
    for ws in wb_s.worksheets:
        for row in ws.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str):
                    assert "파일캡" not in val





