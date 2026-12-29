"""OpenPyXL KDS 수식 기반 구조계산서 엑셀 빌더 (PHC 말뚝기초 · 지내력기초 공용, 100% 오프라인).

- 단순 결과값 나열이 아니라, 실제 엑셀 `=` 수식(기초판 자중, 유효깊이, 말뚝 축력, KDS 11 50 05 전도·활동·편심,
  KDS 14 20 1·2방향 전단, 상·하부 휨 배근 및 D13↓500/D16↑600 강도, OK/NG 조건부 판정)이 살아있어
  구조기술사·감리자가 셀을 클릭해 즉시 계산과정과 수식을 검증할 수 있습니다.
- 다층 지반 1D Winkler FEM 수평거동 및 24×24 비선형 2D 무인장 접지압 반복해는 수치해석 결과로 명확히 구분 표기합니다.
"""

from __future__ import annotations

from io import BytesIO
import math

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from modules.tower_crane_pile.engine.analyzer import (
    _extract_provided_as_per_m,
    _kds_stress_block_params,
    _resolve_fy_for_spec,
    _resolve_fy_small_MPa,
)
from modules.tower_crane_pile.engine.constants import DesignConstants, load_design_constants
from modules.tower_crane_pile.engine.spread_footing import SpreadFootingEvaluation, SpreadOptimizationResult
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import (
    AutoDesignInput,
    OptimizationResult,
    PileCapDesignResult,
    SingleDesignEvaluation,
)

_THIN_SIDE = Side(border_style="thin", color="CBD5E1")
_BORDER_ALL = Border(left=_THIN_SIDE, right=_THIN_SIDE, top=_THIN_SIDE, bottom=_THIN_SIDE)

_FILL_DISCLAIMER = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
_FILL_TITLE = PatternFill(start_color="0A4F4D", end_color="0A4F4D", fill_type="solid")
_FILL_SECTION = PatternFill(start_color="E6F0EF", end_color="E6F0EF", fill_type="solid")
_FILL_HEADER = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
_FILL_FORMULA = PatternFill(start_color="F0F9FF", end_color="F0F9FF", fill_type="solid")
_FILL_INPUT = PatternFill(start_color="FFFDF5", end_color="FFFDF5", fill_type="solid")
_FILL_OK = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
_FILL_NG = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")

_FONT_DISCLAIMER = Font(name="맑은 고딕", size=9, bold=True, color="92400E")
_FONT_TITLE = Font(name="맑은 고딕", size=12, bold=True, color="FFFFFF")
_FONT_SECTION = Font(name="맑은 고딕", size=10, bold=True, color="0A4F4D")
_FONT_HEADER = Font(name="맑은 고딕", size=9.5, bold=True, color="0F172A")
_FONT_BODY = Font(name="맑은 고딕", size=9.5, color="1E293B")
_FONT_FORMULA = Font(name="맑은 고딕", size=9.5, bold=True, color="0369A1")
_FONT_INPUT = Font(name="맑은 고딕", size=9.5, bold=True, color="0F172A")
_FONT_NOTE = Font(name="맑은 고딕", size=8.8, color="475569")
_FONT_OK = Font(name="맑은 고딕", size=9.5, bold=True, color="166534")
_FONT_NG = Font(name="맑은 고딕", size=9.5, bold=True, color="991B1B")


def _apply_header_footer_disclaimer(ws, disclaimer: str, max_col: int) -> int:
    ws.oddHeader.center.text = disclaimer
    ws.oddFooter.center.text = disclaimer
    ws.evenHeader.center.text = disclaimer
    ws.evenFooter.center.text = disclaimer

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    c = ws.cell(row=1, column=1, value=f"※ {disclaimer}")
    c.fill = _FILL_DISCLAIMER
    c.font = _FONT_DISCLAIMER
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24
    return 2


def _append_bottom_disclaimer(ws, row_idx: int, disclaimer: str, max_col: int) -> None:
    r = row_idx + 1
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=max_col)
    c = ws.cell(row=r, column=1, value=f"※ {disclaimer}")
    c.fill = _FILL_DISCLAIMER
    c.font = _FONT_DISCLAIMER
    c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 24


def _safe_excel_val(val: object) -> object:
    """Prevent Excel formula injection on untrusted text strings (leading =, +, -, @)."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@"):
        return "'" + val
    return val


def _write_title(ws, row: int, title: str, max_col: int) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max_col)
    c = ws.cell(row=row, column=1, value=_safe_excel_val(title))
    c.fill = _FILL_TITLE
    c.font = _FONT_TITLE
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = 26
    return row + 1


def _write_section(ws, row: int, label: str, max_col: int) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max_col)
    c = ws.cell(row=row, column=1, value=f"■ {label}")
    c.fill = _FILL_SECTION
    c.font = _FONT_SECTION
    c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = 21
    return row + 1


def _set_cell(
    ws,
    row: int,
    col: int,
    value: object,
    *,
    is_formula: bool = False,
    is_input: bool = False,
    num_format: str | None = None,
    align: str | None = None,
    font: Font | None = None,
    fill: PatternFill | None = None,
):
    raw = value if is_formula else _safe_excel_val(value)
    c = ws.cell(row=row, column=col, value=raw)
    c.border = _BORDER_ALL
    if font is not None:
        c.font = font
    elif is_formula:
        c.font = _FONT_FORMULA
    elif is_input:
        c.font = _FONT_INPUT
    else:
        c.font = _FONT_BODY

    if fill is not None:
        c.fill = fill
    elif is_formula:
        c.fill = _FILL_FORMULA
    elif is_input:
        c.fill = _FILL_INPUT

    is_num = is_formula or (isinstance(value, (int, float)) and not isinstance(value, bool))
    c.alignment = Alignment(horizontal=align or ("right" if is_num else "center"), vertical="center", wrap_text=False)
    if num_format:
        c.number_format = num_format
    return c


def _apply_ok_ng_cf(ws, cell_range: str) -> None:
    ws.conditional_formatting.add(
        cell_range,
        CellIsRule(operator="equal", formula=['"OK"'], stopIfTrue=True, fill=_FILL_OK, font=_FONT_OK),
    )
    ws.conditional_formatting.add(
        cell_range,
        CellIsRule(operator="equal", formula=['"NG"'], stopIfTrue=True, fill=_FILL_NG, font=_FONT_NG),
    )


def _write_table(
    ws,
    start_row: int,
    headers: list[str],
    rows: list[list[object]],
    num_formats: dict[int, str] | None = None,
    formula_cols: set[int] | None = None,
) -> tuple[int, int]:
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=start_row, column=col_idx, value=h)
        cell.fill = _FILL_HEADER
        cell.font = _FONT_HEADER
        cell.border = _BORDER_ALL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[start_row].height = 22

    first_data = start_row + 1
    r_curr = first_data
    fcols = formula_cols or set()
    for row_vals in rows:
        for col_idx, val in enumerate(row_vals, start=1):
            is_f = col_idx in fcols and isinstance(val, str) and val.startswith("=")
            cell = ws.cell(row=r_curr, column=col_idx, value=(val if is_f else _safe_excel_val(val)))
            cell.font = _FONT_FORMULA if is_f else _FONT_BODY
            if is_f:
                cell.fill = _FILL_FORMULA
            cell.border = _BORDER_ALL
            is_num = is_f or (isinstance(val, (int, float)) and not isinstance(val, bool))
            cell.alignment = Alignment(
                horizontal="right" if is_num else "center",
                vertical="center",
            )
            if num_formats and col_idx in num_formats and (is_num or is_f):
                cell.number_format = num_formats[col_idx]
        ws.row_dimensions[r_curr].height = 19
        r_curr += 1

    return first_data, r_curr


def _autofit_columns(ws, max_col: int, min_width: float = 11.5, max_width: float = 42.0) -> None:
    for col in range(1, max_col + 1):
        letter = get_column_letter(col)
        best = min_width
        for row in range(2, ws.max_row):
            cell = ws.cell(row=row, column=col)
            if cell.coordinate in ws.merged_cells:
                continue
            val = cell.value
            if val is None:
                continue
            text = str(val)
            if text.startswith("="):
                # 수식 문자열 자체 길이가 아니라 출력 숫자 폭으로 추정
                width_est = 13.5
            else:
                width_est = sum(1.75 if ord(ch) > 127 else 0.95 for ch in text) + 3.0
            if width_est > best:
                best = width_est
        ws.column_dimensions[letter].width = min(best, max_width)


def _convert_check_value(val: float, unit_str: str, us: UnitSystem) -> tuple[float, str]:
    """Convert internal SI check demand/capacity into user's selected force/moment/bearing unit."""
    if unit_str == "kN":
        return us.kN_to_force(val), us.force_label
    if unit_str == "kN·m":
        return us.kNm_to_moment(val), us.moment_label
    if unit_str == "kN/m²":
        return us.kPa_to_bearing(val), us.bearing_label
    return val, unit_str


def _write_kds_cap_formula_block(
    ws,
    start_row: int,
    *,
    design_input: AutoDesignInput,
    cap: PileCapDesignResult,
    Bx_m: float,
    By_m: float,
    H_cap_m: float,
    cap_area_m2: float,
    bot_cover_mm: float,
    top_cover_mm: float,
    consts: DesignConstants,
    eff_B_1way_m: float,
    eff_By_flex_m: float,
    eff_Bx_flex_m: float,
    max_Mu_crane_ult_kNm: float,
    max_col: int = 9,
) -> int:
    """KDS 14 20 기초판 단면검토(1·2방향 전단, 상·하부 휨 배근, 불균형모멘트) 살아있는 `=` 수식 블록 작성.

    내부 계산 단위는 KDS 원문 기준 SI (kN, m, MPa, mm²)로 통일하여 수식 검산 오류를 원천 차단합니다.
    """
    dc = design_input.design_constraints
    pcd = consts.pile_cap_design
    fck = float(dc.fck_MPa)
    fy_main = float(dc.fy_MPa)
    fy_small = _resolve_fy_small_MPa(fy_main, dc.fy_small_MPa, consts)
    mx_m, my_m = design_input.crane_loads.effective_mast_dims_m()
    _, eta_val, _ = _kds_stress_block_params(fck)
    phi_b = float(consts.strength_reduction_factors.flexure_tension_controlled)
    phi_v = float(consts.strength_reduction_factors.shear_and_punching)
    use_size_eff = (
        bool(dc.apply_shear_size_effect_lambda_s)
        if dc.apply_shear_size_effect_lambda_s is not None
        else bool(pcd.apply_shear_size_effect_lambda_s)
    )

    r = _write_section(
        ws,
        start_row,
        "KDS 14 20 기초판 단면 상세 수식 계산서 (SI 기준: kN, m, MPa, mm² — 파란색 셀은 엑셀 실시간 수식)",
        max_col,
    )

    # 1) 기본 단면·재료 파라미터 블록 (Col B: 값, Col E: 값)
    headers_p = ["기초판·재료 제원", "적용값", "단위", "재료·계수 제원", "적용값", "단위", "산정식 / KDS 근거", "", ""]
    ws.merge_cells(start_row=r, start_column=7, end_row=r, end_column=max_col)
    for ci, h in enumerate(headers_p[:7], start=1):
        c = ws.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center")
    for ci in range(8, max_col + 1):
        ws.cell(row=r, column=ci).border = _BORDER_ALL
        ws.cell(row=r, column=ci).fill = _FILL_HEADER
    ws.row_dimensions[r].height = 21
    r += 1

    r_bx = r
    r_by = r + 1
    r_h = r + 2
    r_area = r + 3
    r_wcap = r + 4
    r_cb = r + 5
    r_ct = r + 6
    r_db = r + 7
    r_dt = r + 8

    # 좌측: 기하/피복/유효깊이, 우측: fck/fy/η/φb/φv/마스트
    param_rows = [
        ("기초판 가로 Bx", Bx_m, "m", False, "콘크리트 강도 fck", fck, "MPa", False, "입력 제원"),
        ("기초판 세로 By", By_m, "m", False, "철근 fy (D16 이상)", fy_main, "MPa", False, "주근 SD600 (규격별 자동 적용)"),
        ("기초판 두께 H", H_cap_m, "m", False, "철근 fy (D10·D13)", fy_small, "MPa", False, "소구경 SD500 (규격별 자동 적용)"),
        (
            "기초판 면적 A",
            (f"=B{r_bx}*B{r_by}" if abs(cap_area_m2 - Bx_m * By_m) < 0.05 else cap_area_m2),
            "m²",
            abs(cap_area_m2 - Bx_m * By_m) < 0.05,
            "응력블록 계수 η",
            eta_val,
            "-",
            False,
            "KDS 14 20 20 표 4.1-2",
        ),
        ("기초판 자중 W_cap", f"=B{r_area}*B{r_h}*24", "kN", True, "유효압축강도 0.85ηfck", f"=0.85*E{r_area}*E{r_bx}", "MPa", True, "W = A×H×24 kN/m³"),
        ("하부 피복두께 c_bot", bot_cover_mm, "mm", False, "휨 강도감소계수 φb", phi_b, "-", False, "KDS 14 20 20 인장지배"),
        ("상부 피복두께 c_top", top_cover_mm, "mm", False, "전단 강도감소계수 φv", phi_v, "-", False, "KDS 14 20 22 전단·뚫림"),
        ("하부 유효깊이 d_bot", f"=MAX(0.1,B{r_h}-B{r_cb}/1000)", "m", True, "마스트 가로 Wmx", mx_m, "m", False, "d_bot = H - c_bot/1000"),
        ("상부 유효깊이 d_top", f"=MAX(0.1,B{r_h}-B{r_ct}/1000)", "m", True, "마스트 세로 Wmy", my_m, "m", False, "d_top = H - c_top/1000"),
    ]
    for idx_p, (l1, v1, u1, f1, l2, v2, u2, f2, note) in enumerate(param_rows):
        rr = r + idx_p
        _set_cell(ws, rr, 1, l1, align="left")
        _set_cell(ws, rr, 2, v1, is_formula=f1, is_input=not f1, num_format="#,##0.000" if u1 in ("m",) else "#,##0.0")
        _set_cell(ws, rr, 3, u1)
        _set_cell(ws, rr, 4, l2, align="left")
        _set_cell(ws, rr, 5, v2, is_formula=f2, is_input=not f2, num_format="0.00" if u2 in ("-", "m") else "#,##0.0")
        _set_cell(ws, rr, 6, u2)
        ws.merge_cells(start_row=rr, start_column=7, end_row=rr, end_column=max_col)
        _set_cell(ws, rr, 7, note, align="left", font=_FONT_NOTE)
        for ci in range(8, max_col + 1):
            ws.cell(row=rr, column=ci).border = _BORDER_ALL
        ws.row_dimensions[rr].height = 19

    # 셀 주소 참조 별칭
    c_Bx = f"B{r_bx}"
    c_By = f"B{r_by}"
    c_H = f"B{r_h}"
    c_db = f"B{r_db}"
    c_dt = f"B{r_dt}"
    c_fck = f"E{r_bx}"
    c_fym = f"E{r_by}"
    c_fys = f"E{r_h}"
    c_fceff = f"E{r_wcap}"
    c_phib = f"E{r_cb}"
    c_phiv = f"E{r_ct}"
    c_wmx = f"E{r_db}"
    c_wmy = f"E{r_dt}"

    r = r_dt + 2

    # 2) 상·하부 휨철근 산정 (먼저 배치해 실제 배근량 ρ_bot을 2방향 뚫림전단 수식에서 직접 참조!)
    r = _write_section(ws, r, "① 기초판 상·하부 휨철근 산정 (KDS 14 20 20 · KDS 14 20 50 — 전 항목 엑셀 수식)", max_col)
    flex_headers = [
        "배근 위치",
        "설계 Mu (kN·m)",
        "단면폭 B (m)",
        "적용 fy (MPa)",
        "소요 As,req (mm²)",
        "최소 As,min (mm²)",
        "적용 As,prov (mm²)",
        "설계강도 φMn (kN·m)",
        "판정 (D/C)",
    ]
    for ci, h in enumerate(flex_headers, start=1):
        c = ws.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 24
    r += 1

    as_prov_bx_pm = _extract_provided_as_per_m(cap.rebar_spec_bot_x, cap.As_design_bot_x_mm2 / max(eff_By_flex_m, 1e-6))
    as_prov_by_pm = _extract_provided_as_per_m(cap.rebar_spec_bot_y, cap.As_design_bot_y_mm2 / max(eff_Bx_flex_m, 1e-6))
    as_prov_tx_pm = _extract_provided_as_per_m(cap.rebar_spec_top_x, cap.As_design_top_x_mm2 / max(eff_By_flex_m, 1e-6))
    as_prov_ty_pm = _extract_provided_as_per_m(cap.rebar_spec_top_y, cap.As_design_top_y_mm2 / max(eff_Bx_flex_m, 1e-6))

    fy_bx = _resolve_fy_for_spec(cap.rebar_spec_bot_x, fy_main, fy_small, consts)
    fy_by = _resolve_fy_for_spec(cap.rebar_spec_bot_y, fy_main, fy_small, consts)
    fy_tx = _resolve_fy_for_spec(cap.rebar_spec_top_x, fy_main, fy_small, consts)
    fy_ty = _resolve_fy_for_spec(cap.rebar_spec_top_y, fy_main, fy_small, consts)

    flex_specs = [
        (f"하부 X ({cap.rebar_spec_bot_x.split(' (')[0]})", cap.Mu_bot_x_kNm, eff_By_flex_m, c_db, f"={c_fym}" if fy_bx >= fy_main - 1 else f"={c_fys}", False, as_prov_bx_pm),
        (f"하부 Y ({cap.rebar_spec_bot_y.split(' (')[0]})", cap.Mu_bot_y_kNm, eff_Bx_flex_m, c_db, f"={c_fym}" if fy_by >= fy_main - 1 else f"={c_fys}", False, as_prov_by_pm),
        (f"상부 X ({cap.rebar_spec_top_x.split(' (')[0]})", cap.Mu_top_x_kNm, eff_By_flex_m, c_dt, f"={c_fys}" if fy_tx <= fy_small + 1 else f"={c_fym}", True, as_prov_tx_pm),
        (f"상부 Y ({cap.rebar_spec_top_y.split(' (')[0]})", cap.Mu_top_y_kNm, eff_Bx_flex_m, c_dt, f"={c_fys}" if fy_ty <= fy_small + 1 else f"={c_fym}", True, as_prov_ty_pm),
    ]
    r_flex_start = r
    for lbl, mu_v, b_v, d_ref, fy_f, is_top, prov_pm in flex_specs:
        _set_cell(ws, r, 1, lbl, align="left")
        _set_cell(ws, r, 2, round(mu_v, 2), is_input=True, num_format="#,##0.1")
        _set_cell(ws, r, 3, round(b_v, 3), is_input=True, num_format="0.00")
        _set_cell(ws, r, 4, fy_f, is_formula=True, num_format="#,##0")
        # 소요 As,req = (f_ceff*B*1000*d*1000 / fy) * (1 - SQRT(MAX(0, 1 - 2*(Mu/1000)/(φb*B*d^2*f_ceff))))
        as_req_f = (
            f"=IF(B{r}<=0,0,({c_fceff}*C{r}*1000*{d_ref}*1000/D{r})*"
            f"(1-SQRT(MAX(0,1-2*(B{r}/1000)/({c_phib}*C{r}*{d_ref}^2*{c_fceff})))))"
        )
        _set_cell(ws, r, 5, as_req_f, is_formula=True, num_format="#,##0")
        # 최소 수축·온도철근 (하부 100%, 상한 1,800 mm²/m / 상부 0)
        as_min_f = (
            "=0"
            if is_top
            else f"=MIN(MAX(0.002*MIN(1,400/D{r}),0.0014)*1000*{c_H}*1000,1800)*C{r}"
        )
        _set_cell(ws, r, 6, as_min_f, is_formula=True, num_format="#,##0")
        _set_cell(ws, r, 7, f"={round(prov_pm, 2)}*C{r}", is_formula=True, num_format="#,##0")
        # φMn = φb * As_prov * fy * (d*1000 - 0.5 * (As_prov*fy)/(f_ceff*B*1000)) * 1E-6
        phi_mn_f = (
            f"=IF(G{r}<=0,0,{c_phib}*G{r}*D{r}*"
            f"({d_ref}*1000-0.5*(G{r}*D{r})/({c_fceff}*C{r}*1000))*0.000001)"
        )
        _set_cell(ws, r, 8, phi_mn_f, is_formula=True, num_format="#,##0.1")
        ok_f = f'=IF(AND(G{r}>=MAX(E{r},F{r})-1,IF(H{r}>0,B{r}/H{r},0)<=1),"OK","NG")'
        _set_cell(ws, r, 9, ok_f, is_formula=True, align="center")
        ws.row_dimensions[r].height = 20
        r += 1
    _apply_ok_ng_cf(ws, f"I{r_flex_start}:I{r - 1}")
    r_bot_x = r_flex_start
    r_bot_y = r_flex_start + 1
    r_top_x = r_flex_start + 2
    r_top_y = r_flex_start + 3

    r += 1
    # 3) 1방향 전단 · 2방향 뚫림전단 · 불균형모멘트 단계별 수식 계산표
    r = _write_section(ws, r, "② 1방향 전단 · 마스트 2방향 뚫림전단 · 불균형모멘트 전달 (KDS 14 20 22 — 단계별 수식)", max_col)
    sh_headers = ["검토 구분", "세부 항목", "기호", "계산값(수식)", "단위", "적용 수식 / 기준", "비교 강도", "D/C 비", "판정"]
    for ci, h in enumerate(sh_headers, start=1):
        c = ws.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[r].height = 22
    r += 1

    # 1방향 전단 행들
    r_lam_s = r
    lam_s_f = f"=MIN(1,SQRT(2/(1+0.004*{c_db}*1000)))" if use_size_eff else "=1"
    r_vc1 = r + 1
    r_phivc1 = r + 2
    r_vu1 = r + 3

    # 2방향 뚫림전단 행들
    r_c1 = r + 4
    r_c2 = r + 5
    r_b0 = r + 6
    r_ks = r + 7
    r_kbo = r + 8
    r_rho = r + 9
    r_cud = r + 10
    r_vc2 = r + 11
    r_phivc2 = r + 12
    r_vu2 = r + 13

    # 불균형모멘트 전달 행들
    r_beff = r + 14
    r_muf = r + 15
    r_phimn_eff = r + 16

    shear_rows = [
        ("1방향 전단", "크기효과계수 (옵션)", "λs", lam_s_f, True, "0.000", "-", "KDS 14 20 22 (미적용 시 1.0)", "", "", ""),
        ("1방향 전단", "콘크리트 전단강도", "vc", f"=(1/6)*SQRT({c_fck})*D{r_lam_s}", True, "0.000", "MPa", "(1/6)·λ·√fck·λs (식 4.2-1)", "", "", ""),
        ("1방향 전단", "설계 전단강도 (지배폭)", "φVc", f"={c_phiv}*D{r_vc1}*{round(eff_B_1way_m, 3)}*{c_db}*1000", True, "#,##0.1", "kN", f"φv·vc·B({eff_B_1way_m:.2f}m)·d", "", "", ""),
        ("1방향 전단", "지배 계수전단력 검토", "Vu", round(cap.one_way_governing_Vu_kN, 2), False, "#,##0.1", "kN", "마스트 외곽 d 위험단면 포락", f"=D{r_phivc1}", f"=D{r_vu1}/G{r_vu1}", f'=IF(H{r_vu1}<=1,"OK","NG")'),
        ("2방향 뚫림", "위험단면 폭 (X)", "c1", f"=MIN({c_Bx},{c_wmx}+{c_db})", True, "0.000", "m", "MIN(Bx, Wmx + d)", "", "", ""),
        ("2방향 뚫림", "위험단면 폭 (Y)", "c2", f"=MIN({c_By},{c_wmy}+{c_db})", True, "0.000", "m", "MIN(By, Wmy + d)", "", "", ""),
        ("2방향 뚫림", "위험단면 둘레길이", "b0", f"=2*(D{r_c1}+D{r_c2})", True, "0.000", "m", "2·(c1 + c2)", "", "", ""),
        ("2방향 뚫림", "두께계수", "ks", f"=MAX(0.75,MIN(1.1,POWER(300/({c_db}*1000),0.25)))", True, "0.000", "-", "KDS 14 20 22 식 (4.11-3)", "", "", ""),
        ("2방향 뚫림", "둘레길이계수", "kbo", f"=MIN(1.25,4/(1.0*(D{r_b0}/{c_db}))+0.5)", True, "0.000", "-", "KDS 14 20 22 식 (4.11-4, αs=1.0)", "", "", ""),
        ("2방향 뚫림", "유효 인장철근비", "ρ_eff", f"=MIN(0.03,MAX(0.005,0.5*(G{r_bot_x}/C{r_bot_x}+G{r_bot_y}/C{r_bot_y})/(1000*{c_db}*1000)))", True, "0.0000", "-", "0.005 ≤ ρ_avg ≤ 0.030 (식 4.11-7)", "", "", ""),
        ("2방향 뚫림", "압축대 중립축비", "cu/d", f"=25*SQRT(D{r_rho}/{c_fck})-300*(D{r_rho}/{c_fck})", True, "0.000", "-", "25√(ρ/fck) - 300(ρ/fck)", "", "", ""),
        ("2방향 뚫림", "공칭 뚫림전단강도", "vc", f"=MIN(D{r_ks}*D{r_kbo}*(0.21*SQRT({c_fck}))*(SQRT((0.21*SQRT({c_fck}))*(0.21*SQRT({c_fck})+0.85*{c_fck}))/(0.21*SQRT({c_fck})))*D{r_cud},0.58*{c_fck}*D{r_cud})", True, "0.000", "MPa", "KDS 14 20 22 식 (4.11-1~2)", "", "", ""),
        ("2방향 뚫림", "설계 뚫림전단강도", "φvc", f"={c_phiv}*D{r_vc2}", True, "0.000", "MPa", "φv · vc", "", "", ""),
        ("2방향 뚫림", "마스트 뚫림전단 검토", "vu", round(cap.mast_punching_vu_MPa, 4), False, "0.000", "MPa", "Vu/(b0·d) + γv·Mu·c/(2·Jc) 포락", f"=D{r_phivc2}", f"=D{r_vu2}/G{r_vu2}", f'=IF(H{r_vu2}<=1,"OK","NG")'),
        ("불균형모멘트", "휨 전달 유효폭", "b_eff", f"=MIN({c_Bx},{c_By},MAX({c_wmx},{c_wmy})+3*{c_H})", True, "0.000", "m", "MIN(B, Wm + 3H) (KDS 4.11.7)", "", "", ""),
        ("불균형모멘트", "전달 불균형모멘트", "Muf", f"=0.60*{round(max_Mu_crane_ult_kNm, 2)}", True, "#,##0.1", "kN·m", "γf(=0.60) × Mu,crane", "", "", ""),
        ("불균형모멘트", "유효폭 휨전달 검토", "φMn,eff", f"=MIN(H{r_bot_x}/C{r_bot_x}+H{r_top_x}/C{r_top_x},H{r_bot_y}/C{r_bot_y}+H{r_top_y}/C{r_top_y})*D{r_beff}", True, "#,##0.1", "kN·m", "(φMn,bot/m + φMn,top/m)·b_eff", f"=D{r_muf}", f"=IF(D{r_phimn_eff}>0,D{r_muf}/D{r_phimn_eff},0)", f'=IF(H{r_phimn_eff}<=1,"OK","NG")'),
    ]
    ok_rows_sh: list[int] = []
    for idx_s, (cat, item, sym, val, is_f, nfmt, unit_s, desc, cmp_f, dc_f, ok_f) in enumerate(shear_rows):
        rr = r + idx_s
        _set_cell(ws, rr, 1, cat)
        _set_cell(ws, rr, 2, item, align="left")
        _set_cell(ws, rr, 3, sym)
        _set_cell(ws, rr, 4, val, is_formula=is_f, is_input=not is_f, num_format=nfmt)
        _set_cell(ws, rr, 5, unit_s)
        _set_cell(ws, rr, 6, desc, align="left", font=_FONT_NOTE)
        if cmp_f:
            _set_cell(ws, rr, 7, cmp_f, is_formula=True, num_format=nfmt)
        else:
            _set_cell(ws, rr, 7, "-")
        if dc_f:
            _set_cell(ws, rr, 8, dc_f, is_formula=True, num_format="0.000")
        else:
            _set_cell(ws, rr, 8, "-")
        if ok_f:
            _set_cell(ws, rr, 9, ok_f, is_formula=True, align="center")
            ok_rows_sh.append(rr)
        else:
            _set_cell(ws, rr, 9, "-")
        ws.row_dimensions[rr].height = 19

    if ok_rows_sh:
        _apply_ok_ng_cf(ws, f"I{min(ok_rows_sh)}:I{max(ok_rows_sh)}")

    return r + len(shear_rows) + 1


def generate_excel_report(
    design_input: AutoDesignInput,
    selected_design: SingleDesignEvaluation,
    opt_result: OptimizationResult | None = None,
    constants: DesignConstants | None = None,
    unit_sys: UnitSystem | None = None,
) -> bytes:
    """PHC 말뚝기초 KDS 수식 구조계산서 (.xlsx) 생성 (기존 4개 시트명 100% 유지 + 실시간 엑셀 수식 탑재)."""
    consts = constants or load_design_constants()
    us = unit_sys or UnitSystem(force="KN", dist="M")
    f_lbl = us.force_label
    m_lbl = us.moment_label
    d_lbl = us.dist_label
    disclaimer = consts.disclaimer_text
    wb = Workbook()

    # =========================================================================
    # Sheet 1: 입력 요약 (기본 제원 + 자중·유효깊이·허용인발 실시간 수식)
    # =========================================================================
    ws1 = wb.active
    ws1.title = "1_입력요약"
    max_c1 = 6
    r = _apply_header_footer_disclaimer(ws1, disclaimer, max_c1)
    r = _write_title(
        ws1,
        r,
        f"타워크레인 PHC 말뚝기초 KDS 수식 구조계산서 — {design_input.project_info.name} "
        f"[단위계: {us.force} / {us.dist}]",
        max_c1,
    )
    r += 1

    r = _write_section(ws1, r, "타워크레인 제원표 하중 (M: 전도모멘트, V: 수직하중, H: 수평하중, Mt: 비틀림/토션)", max_c1)
    cl = design_input.crane_loads
    mx_m, my_m = cl.effective_mast_dims_m()
    load_rows: list[list[object]] = []
    for idx_i, c_in in enumerate(cl.active_in_service_cases(), start=1):
        tag = f" ({c_in.label})" if c_in.label else (f" #{idx_i}" if len(cl.active_in_service_cases()) > 1 else "")
        load_rows.append([
            f"가동시{tag}",
            us.kNm_to_moment(c_in.M_overturning_kNm),
            us.kN_to_force(c_in.P_vertical_kN),
            us.kN_to_force(c_in.H_horizontal_kN),
            us.kNm_to_moment(c_in.T_torsion_kNm),
            "계수하중" if cl.is_factored else "사용하중(비계수)",
        ])
    for idx_o, c_out in enumerate(cl.active_out_of_service_cases(), start=1):
        tag = f" ({c_out.label})" if c_out.label else (f" #{idx_o}" if len(cl.active_out_of_service_cases()) > 1 else "")
        load_rows.append([
            f"비가동시{tag}",
            us.kNm_to_moment(c_out.M_overturning_kNm),
            us.kN_to_force(c_out.P_vertical_kN),
            us.kN_to_force(c_out.H_horizontal_kN),
            us.kNm_to_moment(c_out.T_torsion_kNm),
            f"마스트 외곽: {us.m_to_dist(mx_m):,.2f}×{us.m_to_dist(my_m):,.2f} {d_lbl}",
        ])
    _, r = _write_table(
        ws1,
        r,
        ["운전 상태", f"M ({m_lbl})", f"V ({f_lbl})", f"H ({f_lbl})", f"Mt ({m_lbl})", "비고"],
        load_rows,
        num_formats={2: "#,##0.00", 3: "#,##0.00", 4: "#,##0.00", 5: "#,##0.00"},
    )
    r += 1

    r = _write_section(ws1, r, "기하·재료 설계 제약조건 및 피복·강도 설정", max_c1)
    dc = design_input.design_constraints
    fy_sm = _resolve_fy_small_MPa(dc.fy_MPa, dc.fy_small_MPa, consts)
    bot_cov = float(dc.bottom_cover_mm) if dc.bottom_cover_mm is not None else float(consts.pile_cap_design.default_bottom_cover_mm)
    top_cov = float(dc.top_cover_mm) if dc.top_cover_mm is not None else float(consts.pile_cap_design.default_top_cover_mm)
    disp_text = (
        f"{dc.allowable_lateral_disp_mm:.1f} mm (사용자 지정)"
        if dc.allowable_lateral_disp_mm is not None
        else f"min({consts.analysis_options.kds_conservative_disp_ratio_D * 100:.0f}%D, {consts.analysis_options.kds_conservative_disp_cap_mm:.0f}mm)"
    )
    _, r = _write_table(
        ws1,
        r,
        ["항목", "설계값", "단위", "항목", "설계값", "단위"],
        [
            ["최대 기초판 폭", dc.max_cap_width_m, "m", "콘크리트 fck", dc.fck_MPa, "MPa"],
            ["기초판 두께 범위", f"{dc.min_cap_thickness_m:.1f} ~ {dc.max_cap_thickness_m:.1f}", "m", "철근 fy (D16↑ / D13↓)", f"{dc.fy_MPa:.0f} / {fy_sm:.0f}", "MPa"],
            ["하부 / 상부 피복두께", f"{bot_cov:.0f} / {top_cov:.0f}", "mm", "최소 연단거리 비", dc.min_edge_distance_ratio_D, "× D"],
            ["최소 / 최대 말뚝간격", f"{dc.min_pile_spacing_ratio_D:.1f}D / {dc.max_pile_spacing_m:.1f}m", "-", "허용 두부 수평변위", disp_text, "-"],
            ["비교용 1.2D+1.6TC 조합", "포함" if dc.include_conservative_16_combo else "미포함(KDS 기본)", "-", "MIDAS 연동 단위계", f"{us.force} / {us.dist}", "-"],
        ],
        num_formats={2: "#,##0.00", 5: "#,##0.00"},
    )
    r += 1

    r = _write_section(ws1, r, "지반 수평지반반력계수 주상도 (1D Winkler FEM 입력용)", max_c1)
    sp = design_input.soil_profile
    first_ly, r = _write_table(
        ws1,
        r,
        ["지층명", "상단 심도 (m)", "하단 심도 (m)", "층두께 (m)", "참고 N치", "수평지반반력계수 kh (kN/m³)"],
        [
            [ly.name, ly.z_top_m, ly.z_bottom_m, f"=C{r + 1 + i}-B{r + 1 + i}", ly.N_value, ly.kh_kN_m3]
            for i, ly in enumerate(sp.layers)
        ],
        num_formats={2: "0.00", 3: "0.00", 4: "0.00", 5: "0", 6: "#,##0.0"},
        formula_cols={4},
    )
    _ = first_ly
    r += 1

    r = _write_section(ws1, r, "적용 PHC 말뚝 제원 (허용 인발지지력 = 허용압축 × 10% 수식 연동)", max_c1)
    uplift_ratio = consts.phc_pile_catalog.uplift_to_compression_ratio
    _, r = _write_table(
        ws1,
        r,
        [
            "말뚝 규격명",
            "직경 D (m)",
            "휨강성 EI (kN·m²)",
            f"허용 압축지지력 ({f_lbl})",
            f"허용 인발지지력 10% ({f_lbl})",
            f"허용 휨({m_lbl}) / 전단({f_lbl})",
        ],
        [
            [
                p.name,
                p.diameter_m,
                p.EI_kNm2,
                us.kN_to_force(p.allowable_compression_kN),
                f"=D{r + 1 + i}*{uplift_ratio:.2f}",
                f"{us.kNm_to_moment(p.allowable_moment_kNm):,.1f} / {us.kN_to_force(p.allowable_shear_kN):,.1f}",
            ]
            for i, p in enumerate(design_input.candidate_piles)
        ],
        num_formats={2: "0.000", 3: "#,##0.0", 4: "#,##0.1", 5: "#,##0.1"},
        formula_cols={5},
    )
    _append_bottom_disclaimer(ws1, r, disclaimer, max_c1)
    _autofit_columns(ws1, max_c1)

    # =========================================================================
    # Sheet 2: Top 3 비교
    # =========================================================================
    ws2 = wb.create_sheet(title="2_Top3_비교")
    max_c2 = 9
    r = _apply_header_footer_disclaimer(ws2, disclaimer, max_c2)
    r = _write_title(ws2, r, "자동 최적 설계 Top 3 추천안 비교 (표준규격 우선 → 최소 기초판 체적 → 최소 D/C 순)", max_c2)
    r += 1

    designs_to_list = opt_result.top_designs if (opt_result and opt_result.top_designs) else [selected_design]
    r = _write_section(ws2, r, "추천 설계안 구조·기하 비교표", max_c2)
    _, r = _write_table(
        ws2,
        r,
        [
            "순위",
            "말뚝 규격",
            "배치 패턴 (본수)",
            "말뚝 간격 S (m)",
            "기초판 Bx×By×H (m)",
            "콘크리트 체적 (m³)",
            f"최대 압축 / 인발 ({f_lbl})",
            "두부 수평변위 (mm)",
            "최대 D/C 비",
        ],
        [
            [
                f"Top {d.rank}" if d.rank else "수동검토안",
                d.pile.name,
                d.geometry.pattern_name,
                d.geometry.characteristic_spacing_m,
                f"{d.geometry.cap_width_x_m:.2f} × {d.geometry.cap_width_y_m:.2f} × {d.geometry.cap_thickness_m:.2f}",
                d.concrete_volume_m3,
                f"{us.kN_to_force(d.governing_max_comp_kN):,.1f} / {us.kN_to_force(d.governing_max_uplift_kN):,.1f}",
                d.fem_result.max_disp_mm,
                d.max_dc_ratio,
            ]
            for d in designs_to_list
        ],
        num_formats={4: "0.00", 6: "#,##0.2", 8: "0.00", 9: "0.000"},
    )
    r += 1

    if opt_result is not None:
        r = _write_section(ws2, r, "탐색 통계 및 병목 진단 요약", max_c2)
        _, r = _write_table(
            ws2,
            r,
            ["총 탐색 조합", "기초판 폭 제외", "구조검토 수행", "최종 통과(OK)", "진단 요약", "", "", "", ""],
            [[
                opt_result.total_candidates_explored,
                opt_result.geometry_filtered_count,
                opt_result.structural_evaluated_count,
                opt_result.passed_count,
                opt_result.bottleneck_summary,
                "",
                "",
                "",
                "",
            ]],
        )

    _append_bottom_disclaimer(ws2, r, disclaimer, max_c2)
    _autofit_columns(ws2, max_c2)

    # =========================================================================
    # Sheet 3: 선택안 하중조합 + 지배각 말뚝 축력 실시간 엑셀 수식 검산표
    # =========================================================================
    ws3 = wb.create_sheet(title="3_선택안_하중조합")
    max_c3 = 9
    r = _apply_header_footer_disclaimer(ws3, disclaimer, max_c3)
    g_sel = selected_design.geometry
    r = _write_title(
        ws3,
        r,
        f"선택안 하중조합 및 말뚝 축력 실시간 수식 검산 — {selected_design.pile.name} / {g_sel.pattern_name} "
        f"({g_sel.cap_width_x_m:.2f}×{g_sel.cap_width_y_m:.2f}×{g_sel.cap_thickness_m:.2f}m)",
        max_c3,
    )
    r += 1

    r = _write_section(ws3, r, f"사용하중 및 계수하중 조합별 360° 선회 최대 반력 요약 (단위: {f_lbl}, {m_lbl})", max_c3)
    combo_rows: list[list[object]] = []
    all_combos = list(selected_design.service_combos.values()) + list(selected_design.ultimate_combos.values())
    for cb in all_combos:
        combo_rows.append([
            cb.combo_name,
            "계수하중(RC강도)" if cb.is_ultimate else "사용하중(말뚝허용)",
            us.kN_to_force(cb.P_total_kN),
            us.kNm_to_moment(cb.M_total_at_cap_bottom_kNm),
            us.kN_to_force(cb.H_factored_kN),
            us.kNm_to_moment(cb.T_factored_kNm),
            f"{us.kN_to_force(cb.max_compression_kN):,.1f} ({cb.max_compression_angle_deg:.0f}°)",
            f"{us.kN_to_force(cb.max_uplift_kN):,.1f} ({cb.max_uplift_angle_deg:.0f}°)",
            f"{us.kN_to_force(cb.max_horizontal_kN):,.2f} ({cb.max_horizontal_angle_deg:.0f}°)",
        ])
    _, r = _write_table(
        ws3,
        r,
        [
            "하중조합명",
            "구분",
            f"총 수직력 V_tot ({f_lbl})",
            f"하단 모멘트 M_tot ({m_lbl})",
            f"수평력 H ({f_lbl})",
            f"비틀림 Mt ({m_lbl})",
            f"최대 압축력 ({f_lbl})",
            f"최대 인발력 ({f_lbl})",
            f"최대 수평력 ({f_lbl})",
        ],
        combo_rows,
        num_formats={3: "#,##0.1", 4: "#,##0.1", 5: "#,##0.1", 6: "#,##0.1"},
    )
    r += 1

    # 지배 사용하중 조합 (압축 지배 / 인발 지배) 실시간 수식 검산 파라미터
    comp_cb = max(selected_design.service_combos.values(), key=lambda c: c.max_compression_kN)
    up_cb = max(selected_design.service_combos.values(), key=lambda c: c.max_uplift_kN)
    r = _write_section(
        ws3,
        r,
        "지배 선회각 말뚝 축력 실시간 엑셀 수식 검산 (강체 기초판: N_i = P/n + Mx·x_i/Σx² + My·y_i/Σy², SI: kN·m)",
        max_c3,
    )
    r_gov_hdr = r
    gov_hdrs = ["검토 케이스", "지배 조합", "P_tot (kN)", "M_tot (kN·m)", "선회각 θ (°)", "Mx = M·cosθ", "My = M·sinθ", "허용지지력 (kN)", "말뚝 본수 n"]
    for ci, h in enumerate(gov_hdrs, start=1):
        c = ws3.cell(row=r_gov_hdr, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws3.row_dimensions[r_gov_hdr].height = 22

    r_comp_ref = r_gov_hdr + 1
    r_up_ref = r_gov_hdr + 2
    n_piles_int = len(g_sel.coordinates)
    for rr, tag, cb_obj, ang_val, allow_v in [
        (r_comp_ref, "최대 압축 지배", comp_cb, comp_cb.max_compression_angle_deg, selected_design.pile.allowable_compression_kN),
        (r_up_ref, "최대 인발 지배", up_cb, up_cb.max_uplift_angle_deg, selected_design.pile.resolved_uplift_kN),
    ]:
        _set_cell(ws3, rr, 1, tag)
        _set_cell(ws3, rr, 2, cb_obj.combo_name, align="left")
        _set_cell(ws3, rr, 3, round(cb_obj.P_total_kN, 2), is_input=True, num_format="#,##0.1")
        _set_cell(ws3, rr, 4, round(cb_obj.M_total_at_cap_bottom_kNm, 2), is_input=True, num_format="#,##0.1")
        _set_cell(ws3, rr, 5, round(ang_val, 1), is_input=True, num_format="0.0")
        _set_cell(ws3, rr, 6, f"=D{rr}*COS(RADIANS(E{rr}))", is_formula=True, num_format="#,##0.1")
        _set_cell(ws3, rr, 7, f"=D{rr}*SIN(RADIANS(E{rr}))", is_formula=True, num_format="#,##0.1")
        _set_cell(ws3, rr, 8, round(allow_v, 1), is_input=True, num_format="#,##0.1")
        _set_cell(ws3, rr, 9, n_piles_int, is_input=True, num_format="0")
        ws3.row_dimensions[rr].height = 19

    r = r_up_ref + 2
    r = _write_section(ws3, r, "말뚝별 좌표 (m) · x²/y² 합계 및 지배각 축력 N_i 수식 검산표", max_c3)
    p_hdrs = [
        "말뚝 번호",
        "X 좌표 (m)",
        "Y 좌표 (m)",
        "중심거리 r (m)",
        "x_i² (m²)",
        "y_i² (m²)",
        "압축지배 N_i (kN)",
        "인발지배 N_i (kN)",
        "위치 구분",
    ]
    for ci, h in enumerate(p_hdrs, start=1):
        c = ws3.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws3.row_dimensions[r].height = 22

    r_p_start = r + 1
    r_p_end = r_p_start + n_piles_int - 1
    r_p_sum = r_p_end + 1
    for idx_p, coord in enumerate(g_sel.coordinates):
        rr = r_p_start + idx_p
        _set_cell(ws3, rr, 1, f"Pile #{coord.id}")
        _set_cell(ws3, rr, 2, round(coord.x_m, 4), is_input=True, num_format="+#,##0.000;-#,##0.000;0.000")
        _set_cell(ws3, rr, 3, round(coord.y_m, 4), is_input=True, num_format="+#,##0.000;-#,##0.000;0.000")
        _set_cell(ws3, rr, 4, f"=SQRT(B{rr}^2+C{rr}^2)", is_formula=True, num_format="0.000")
        _set_cell(ws3, rr, 5, f"=B{rr}^2", is_formula=True, num_format="0.000")
        _set_cell(ws3, rr, 6, f"=C{rr}^2", is_formula=True, num_format="0.000")
        _set_cell(
            ws3,
            rr,
            7,
            f"=$C${r_comp_ref}/$I${r_comp_ref}+IF($E${r_p_sum}>0,$F${r_comp_ref}*B{rr}/$E${r_p_sum},0)+IF($F${r_p_sum}>0,$G${r_comp_ref}*C{rr}/$F${r_p_sum},0)",
            is_formula=True,
            num_format="#,##0.1",
        )
        _set_cell(
            ws3,
            rr,
            8,
            f"=$C${r_up_ref}/$I${r_up_ref}+IF($E${r_p_sum}>0,$F${r_up_ref}*B{rr}/$E${r_p_sum},0)+IF($F${r_p_sum}>0,$G${r_up_ref}*C{rr}/$F${r_p_sum},0)",
            is_formula=True,
            num_format="#,##0.1",
        )
        _set_cell(ws3, rr, 9, "중앙" if coord.is_center_pile else "외곽")
        ws3.row_dimensions[rr].height = 19

    # 합계 / 극치 판정 행
    _set_cell(ws3, r_p_sum, 1, "Σ / 극치", font=_FONT_HEADER, fill=_FILL_HEADER)
    _set_cell(ws3, r_p_sum, 2, f"=AVERAGE(B{r_p_start}:B{r_p_end})", is_formula=True, num_format="0.000")
    _set_cell(ws3, r_p_sum, 3, f"=AVERAGE(C{r_p_start}:C{r_p_end})", is_formula=True, num_format="0.000")
    _set_cell(ws3, r_p_sum, 4, f"=MAX(D{r_p_start}:D{r_p_end})", is_formula=True, num_format="0.000")
    _set_cell(ws3, r_p_sum, 5, f"=SUM(E{r_p_start}:E{r_p_end})", is_formula=True, num_format="#,##0.00")
    _set_cell(ws3, r_p_sum, 6, f"=SUM(F{r_p_start}:F{r_p_end})", is_formula=True, num_format="#,##0.00")
    _set_cell(ws3, r_p_sum, 7, f"=MAX(G{r_p_start}:G{r_p_end})", is_formula=True, num_format="#,##0.1")
    _set_cell(ws3, r_p_sum, 8, f"=MIN(H{r_p_start}:H{r_p_end})", is_formula=True, num_format="#,##0.1")
    _set_cell(
        ws3,
        r_p_sum,
        9,
        f'=IF(AND(G{r_p_sum}<=$H${r_comp_ref},ABS(MIN(0,H{r_p_sum}))<=$H${r_up_ref}),"OK","NG")',
        is_formula=True,
        align="center",
    )
    _apply_ok_ng_cf(ws3, f"I{r_p_sum}:I{r_p_sum}")
    ws3.row_dimensions[r_p_sum].height = 21

    _append_bottom_disclaimer(ws3, r_p_sum + 1, disclaimer, max_c3)
    _autofit_columns(ws3, max_c3)

    # =========================================================================
    # Sheet 4: 구조 검토 결과표 + KDS 14 20 기초판 실시간 수식 계산서
    # =========================================================================
    ws4 = wb.create_sheet(title="4_구조검토결과")
    max_c4 = 9
    r = _apply_header_footer_disclaimer(ws4, disclaimer, max_c4)
    r = _write_title(ws4, r, f"말뚝 및 기초판({consts.design_code}) 구조·지반 상세 검토 및 KDS 수식 계산서", max_c4)
    r += 1

    r = _write_section(ws4, r, "항목별 안전성 검토 총괄표 (D/C 및 OK/NG 실시간 엑셀 수식)", max_c4)
    first_ck_row = r + 1
    ck_hdrs = ["No.", "구분", "검토 항목", "작용 하중/응력", "허용/설계 강도", "단위", "검토비 (D/C)", "판정", "지배 조합 및 비고"]
    for ci, h in enumerate(ck_hdrs, start=1):
        c = ws4.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws4.row_dimensions[r].height = 22
    r += 1

    for idx_ck, ck in enumerate(selected_design.checks, start=1):
        dem_conv, unit_conv = _convert_check_value(ck.demand, ck.unit, us)
        cap_conv, _ = _convert_check_value(ck.capacity, ck.unit, us)
        _set_cell(ws4, r, 1, idx_ck)
        _set_cell(ws4, r, 2, "말뚝(지반/단면)" if ck.category == "pile" else "기초판(RC강도)")
        _set_cell(ws4, r, 3, ck.name, align="left")
        _set_cell(ws4, r, 4, round(dem_conv, 3), num_format="#,##0.00")
        _set_cell(ws4, r, 5, round(cap_conv, 3), num_format="#,##0.00")
        _set_cell(ws4, r, 6, unit_conv)
        _set_cell(ws4, r, 7, f"=IF(E{r}>0,D{r}/E{r},0)", is_formula=True, num_format="0.000")
        _set_cell(ws4, r, 8, f'=IF(G{r}<=1,"OK","NG")', is_formula=True, align="center")
        _set_cell(ws4, r, 9, f"{ck.governing_combo} | {ck.note}", align="left", font=_FONT_NOTE)
        ws4.row_dimensions[r].height = 19
        r += 1
    last_ck_row = r - 1
    _apply_ok_ng_cf(ws4, f"H{first_ck_row}:H{last_ck_row}")
    r += 1

    # KDS 14 20 기초판 실시간 수식 블록 삽입
    cap = selected_design.cap_result
    eff_B_1way = (
        g_sel.cap_width_y_m
        if cap.one_way_Vu_x_kN / max(cap.one_way_phi_Vc_x_kN, 1e-6) >= cap.one_way_Vu_y_kN / max(cap.one_way_phi_Vc_y_kN, 1e-6)
        else g_sel.cap_width_x_m
    )
    max_Mu_crane_ult = max((cb.M_crane_factored_kNm for cb in selected_design.ultimate_combos.values()), default=0.0)
    r = _write_kds_cap_formula_block(
        ws4,
        r,
        design_input=design_input,
        cap=cap,
        Bx_m=g_sel.cap_width_x_m,
        By_m=g_sel.cap_width_y_m,
        H_cap_m=g_sel.cap_thickness_m,
        cap_area_m2=g_sel.cap_area_m2,
        bot_cover_mm=bot_cov,
        top_cover_mm=top_cov,
        consts=consts,
        eff_B_1way_m=eff_B_1way,
        eff_By_flex_m=g_sel.cap_width_y_m,
        eff_Bx_flex_m=g_sel.cap_width_x_m,
        max_Mu_crane_ult_kNm=max_Mu_crane_ult,
        max_col=max_c4,
    )

    _append_bottom_disclaimer(ws4, r, disclaimer, max_c4)
    _autofit_columns(ws4, max_c4)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_spread_excel_report(
    design_input: AutoDesignInput,
    evaluation: SpreadFootingEvaluation,
    opt_result: SpreadOptimizationResult | None = None,
    constants: DesignConstants | None = None,
    unit_sys: UnitSystem | None = None,
) -> bytes:
    """지내력기초(직접기초) KDS 11 50 05 / KDS 14 20 살아있는 `=` 수식 구조계산서 (.xlsx) 생성."""
    consts = constants or load_design_constants()
    us = unit_sys or UnitSystem(force="KN", dist="M")
    f_lbl = us.force_label
    m_lbl = us.moment_label
    s_lbl = us.bearing_label
    disclaimer = consts.disclaimer_text
    geom = evaluation.geometry
    soil = evaluation.soil
    dc = design_input.design_constraints
    cl = design_input.crane_loads
    mx_m, my_m = cl.effective_mast_dims_m()
    fy_sm = _resolve_fy_small_MPa(dc.fy_MPa, dc.fy_small_MPa, consts)
    bot_cov = float(dc.bottom_cover_mm) if dc.bottom_cover_mm is not None else float(consts.spread_footing_design.default_bottom_cover_mm)
    top_cov = float(dc.top_cover_mm) if dc.top_cover_mm is not None else float(consts.spread_footing_design.default_top_cover_mm)

    wb = Workbook()

    # =========================================================================
    # Sheet 1: 입력 요약 및 기초판 제원 (수식 연동)
    # =========================================================================
    ws1 = wb.active
    ws1.title = "1_입력요약"
    max_c1 = 6
    r = _apply_header_footer_disclaimer(ws1, disclaimer, max_c1)
    r = _write_title(
        ws1,
        r,
        f"타워크레인 지내력기초(직접기초) KDS 수식 구조계산서 — {design_input.project_info.name} [단위계: {us.force} / {us.dist}]",
        max_c1,
    )
    r += 1

    r = _write_section(ws1, r, "타워크레인 제원표 작용하중 (SI 기준 수식 연동 병기)", max_c1)
    load_rows: list[list[object]] = []
    for idx_i, c_in in enumerate(cl.active_in_service_cases(), start=1):
        tag = f" ({c_in.label})" if c_in.label else (f" #{idx_i}" if len(cl.active_in_service_cases()) > 1 else "")
        load_rows.append([
            f"가동시{tag}",
            us.kNm_to_moment(c_in.M_overturning_kNm),
            us.kN_to_force(c_in.P_vertical_kN),
            us.kN_to_force(c_in.H_horizontal_kN),
            us.kNm_to_moment(c_in.T_torsion_kNm),
            "계수하중" if cl.is_factored else "사용하중(비계수)",
        ])
    for idx_o, c_out in enumerate(cl.active_out_of_service_cases(), start=1):
        tag = f" ({c_out.label})" if c_out.label else (f" #{idx_o}" if len(cl.active_out_of_service_cases()) > 1 else "")
        load_rows.append([
            f"비가동시{tag}",
            us.kNm_to_moment(c_out.M_overturning_kNm),
            us.kN_to_force(c_out.P_vertical_kN),
            us.kN_to_force(c_out.H_horizontal_kN),
            us.kNm_to_moment(c_out.T_torsion_kNm),
            f"마스트: {mx_m:.3f}×{my_m:.3f} m",
        ])
    _, r = _write_table(
        ws1,
        r,
        ["운전 상태", f"M ({m_lbl})", f"V ({f_lbl})", f"H ({f_lbl})", f"Mt ({m_lbl})", "비고"],
        load_rows,
        num_formats={2: "#,##0.00", 3: "#,##0.00", 4: "#,##0.00", 5: "#,##0.00"},
    )
    r += 1

    r = _write_section(ws1, r, "지내력기초 형상 · 지반조건 · 재료 및 피복 설정", max_c1)
    _, r = _write_table(
        ws1,
        r,
        ["항목", "적용값", "단위", "항목", "적용값", "단위"],
        [
            ["기초판 가로 Bx", geom.cap_width_x_m, "m", "설계 허용지내력 qa", us.kPa_to_bearing(soil.allowable_bearing_kPa), s_lbl],
            ["기초판 세로 By", geom.cap_width_y_m, "m", "지내력 할증 여부", "할증 없음 (1.0×qa)", "-"],
            ["기초판 두께 H", geom.cap_thickness_m, "m", "저면 마찰계수 μ", soil.friction_coeff_mu, "-"],
            ["기초판 면적 A", round(geom.cap_area_m2, 3), "m²", "콘크리트 강도 fck", dc.fck_MPa, "MPa"],
            ["기초판 체적 V", f"=B{r + 4}*B{r + 3}", "m³", "철근 fy (D16↑ / D13↓)", f"{dc.fy_MPa:.0f} / {fy_sm:.0f}", "MPa"],
            ["기초판 자중 W_cap", f"=B{r + 5}*24", "kN", "하부 / 상부 피복두께", f"{bot_cov:.0f} / {top_cov:.0f}", "mm"],
        ],
        num_formats={2: "#,##0.00", 5: "#,##0.00"},
        formula_cols={2},
    )
    if opt_result and opt_result.top_designs:
        r += 1
        r = _write_section(ws1, r, "자동 최적화 Top 3 추천안 비교", max_c1)
        _, r = _write_table(
            ws1,
            r,
            ["순위", "기초판 Bx×By×H (m)", "체적 (m³)", f"최대 접지압 ({s_lbl})", "비가동 접지율 (%)", "최대 D/C"],
            [
                [
                    f"Top {d.rank}",
                    f"{d.geometry.cap_width_x_m:.2f}×{d.geometry.cap_width_y_m:.2f}×{d.geometry.cap_thickness_m:.2f}",
                    d.concrete_volume_m3,
                    us.kPa_to_bearing(d.governing_q_max_kPa),
                    d.governing_out_service_contact_ratio * 100.0,
                    d.max_dc_ratio,
                ]
                for d in opt_result.top_designs
            ],
            num_formats={3: "#,##0.1", 4: "#,##0.1", 5: "0.0", 6: "0.000"},
        )
    _append_bottom_disclaimer(ws1, r, disclaimer, max_c1)
    _autofit_columns(ws1, max_c1)

    # =========================================================================
    # Sheet 2: KDS 11 50 05 지반 안정성 (전도·편심·활동·접지압 전 과정 엑셀 수식)
    # =========================================================================
    ws2 = wb.create_sheet(title="2_안정성_전도활동")
    max_c2 = 9
    r = _apply_header_footer_disclaimer(ws2, disclaimer, max_c2)
    r = _write_title(ws2, r, "KDS 11 50 05 지내력기초 안정성(편심 · 전도 · 활동 · 접지압) 실시간 수식 계산서 (SI: kN, m, kN/m²)", max_c2)
    r += 1

    in_sum = max([s for s in evaluation.service_combos.values() if s.load_state == "in_service"], key=lambda s: s.max_q_kPa)
    out_sum = max([s for s in evaluation.service_combos.values() if s.load_state == "out_of_service"], key=lambda s: s.max_q_kPa)

    r = _write_section(ws2, r, "① 기본 지반·기하 입력값 (수식 참조 원본)", max_c2)
    r_p0 = r + 1
    p_hdr = ["Bx (m)", "By (m)", "H (m)", "면적 A (m²)", "자중 W_cap (kN)", "부력 U (kN)", "허용지내력 qa (kN/m²)", "마찰계수 μ", "유효 단변 B_min (m)"]
    for ci, h in enumerate(p_hdr, start=1):
        c = ws2.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws2.row_dimensions[r].height = 22
    _set_cell(ws2, r_p0, 1, geom.cap_width_x_m, is_input=True, num_format="0.00")
    _set_cell(ws2, r_p0, 2, geom.cap_width_y_m, is_input=True, num_format="0.00")
    _set_cell(ws2, r_p0, 3, geom.cap_thickness_m, is_input=True, num_format="0.00")
    _set_cell(ws2, r_p0, 4, (f"=A{r_p0}*B{r_p0}" if not geom.is_irregular_cap else round(geom.cap_area_m2, 3)), is_formula=not geom.is_irregular_cap, is_input=geom.is_irregular_cap, num_format="#,##0.2")
    _set_cell(ws2, r_p0, 5, f"=D{r_p0}*C{r_p0}*24", is_formula=True, num_format="#,##0.1")
    _set_cell(ws2, r_p0, 6, round(out_sum.U_buoy_factored_kN, 2), is_input=True, num_format="#,##0.1")
    _set_cell(ws2, r_p0, 7, round(soil.allowable_bearing_kPa, 2), is_input=True, num_format="#,##0.1")
    _set_cell(ws2, r_p0, 8, soil.friction_coeff_mu, is_input=True, num_format="0.00")
    _set_cell(ws2, r_p0, 9, f"=MIN(A{r_p0},B{r_p0})", is_formula=True, num_format="0.00")
    ws2.row_dimensions[r_p0].height = 20

    r = r_p0 + 2
    r = _write_section(ws2, r, "② 가동시 · 비가동시 전도(편심) · 활동 · 접지압 실시간 엑셀 수식 계산", max_c2)
    s_hdr = ["검토 항목", "기호", "가동시 (장기)", "비가동시 (단기)", "단위", "적용 수식 (KDS 11 50 05)", "가동 판정", "비가동 판정", "비고"]
    for ci, h in enumerate(s_hdr, start=1):
        c = ws2.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws2.row_dimensions[r].height = 22
    r += 1

    r_vp = r
    r_hp = r + 1
    r_mp = r + 2
    r_pt = r + 3
    r_mb = r + 4
    r_ecc = r + 5
    r_er = r + 6
    r_fsot = r + 7
    r_fssl = r + 8
    r_q0 = r + 9
    r_q360 = r + 10

    stab_rows = [
        ("크레인 수직하중", "V_tc", round(in_sum.P_crane_factored_kN, 2), round(out_sum.P_crane_factored_kN, 2), False, "#,##0.1", "kN", "사용하중 기준", "-", "-", "지배 케이스"),
        ("크레인 수평하중", "H_tc", round(in_sum.H_factored_kN, 2), round(out_sum.H_factored_kN, 2), False, "#,##0.1", "kN", "사용하중 기준", "-", "-", ""),
        ("크레인 전도모멘트", "M_tc", round(in_sum.M_crane_factored_kNm, 2), round(out_sum.M_crane_factored_kNm, 2), False, "#,##0.1", "kN·m", "사용하중 기준", "-", "-", ""),
        ("기초 저면 총 연직력", "P_tot", f"=C{r_vp}+$E${r_p0}-$F${r_p0}", f"=D{r_vp}+$E${r_p0}-$F${r_p0}", True, "#,##0.1", "kN", "V_tc + W_cap - U", "-", "-", "자중 비저감(1.0D)"),
        ("기초 저면 전도모멘트", "M_base", f"=C{r_mp}+C{r_hp}*$C${r_p0}", f"=D{r_mp}+D{r_hp}*$C${r_p0}", True, "#,##0.1", "kN·m", "M_tc + H_tc × H", "-", "-", "수평력 팔길이 반영"),
        ("합력 편심거리", "e", f"=C{r_mb}/C{r_pt}", f"=D{r_mb}/D{r_pt}", True, "0.000", "m", "M_base / P_tot", f'=IF(C{r_ecc}<=$I${r_p0}/4,"OK","NG")', f'=IF(D{r_ecc}<=$I${r_p0}/3,"OK","NG")', "가동≤B/4, 비가동≤B/3"),
        ("편심비 (e / B)", "e/B", f"=C{r_ecc}/$I${r_p0}", f"=D{r_ecc}/$I${r_p0}", True, "0.0%", "-", "e / B_min (≤16.7% 전면압축)", f'=IF(C{r_er}<=0.25,"OK","NG")', f'=IF(D{r_er}<=1/3+0.0001,"OK","NG")', "가동≤25%, 비가동≤33.3%"),
        ("전도 안전율", "FS_ot", f"=(C{r_pt}*$I${r_p0}/2)/C{r_mb}", f"=(D{r_pt}*$I${r_p0}/2)/D{r_mb}", True, "0.00", "-", "(P_tot·B/2) / M_base", f'=IF(C{r_fsot}>=2,"OK","NG")', f'=IF(D{r_fsot}>=1.5,"OK","NG")', "KDS 가동≥2.0, 비가동≥1.5"),
        ("활동 안전율", "FS_sl", f"=IF(C{r_hp}>0,$H${r_p0}*C{r_pt}/C{r_hp},999)", f"=IF(D{r_hp}>0,$H${r_p0}*D{r_pt}/D{r_hp},999)", True, "0.00", "-", "μ · P_tot / H_tc", f'=IF(C{r_fssl}>=1.5,"OK","NG")', f'=IF(D{r_fssl}>=1.5,"OK","NG")', "KDS ≥ 1.5 (수동토압 미고려)"),
        ("주축(0°) 이론 접지압", "q_0°", f"=IF(C{r_ecc}<=$A${r_p0}/6,(C{r_pt}/$D${r_p0})*(1+6*C{r_ecc}/$A${r_p0}),IF(C{r_ecc}<$A${r_p0}/2,2*C{r_pt}/(3*$B${r_p0}*($A${r_p0}/2-C{r_ecc})),99999))", f"=IF(D{r_ecc}<=$A${r_p0}/6,(D{r_pt}/$D${r_p0})*(1+6*D{r_ecc}/$A${r_p0}),IF(D{r_ecc}<$A${r_p0}/2,2*D{r_pt}/(3*$B${r_p0}*($A${r_p0}/2-D{r_ecc})),99999))", True, "#,##0.1", "kN/m²", "e≤B/6: P/A(1+6e/B), 초과: 2P/3B(B/2-e)", f'=IF(C{r_q0}<=$G${r_p0},"OK","NG")', f'=IF(D{r_q0}<=$G${r_p0},"OK","NG")', "1축 이론 검산식"),
        ("360° 2D 최대 접지압", "q_max", round(in_sum.max_q_kPa, 2), round(out_sum.max_q_kPa, 2), False, "#,##0.1", "kN/m²", "24×24 2D 무인장 평형해 (45° 모서리 포함)", f'=IF(C{r_q360}<=$G${r_p0},"OK","NG")', f'=IF(D{r_q360}<=$G${r_p0},"OK","NG")', "1.0×qa (할증 없음)"),
    ]
    for idx_st, (lbl, sym, v_in, v_out, is_f, nfmt, unit_s, desc, ok_in, ok_out, note) in enumerate(stab_rows):
        rr = r + idx_st
        _set_cell(ws2, rr, 1, lbl, align="left")
        _set_cell(ws2, rr, 2, sym)
        _set_cell(ws2, rr, 3, v_in, is_formula=is_f, is_input=not is_f, num_format=nfmt)
        _set_cell(ws2, rr, 4, v_out, is_formula=is_f, is_input=not is_f, num_format=nfmt)
        _set_cell(ws2, rr, 5, unit_s)
        _set_cell(ws2, rr, 6, desc, align="left", font=_FONT_NOTE)
        _set_cell(ws2, rr, 7, ok_in, is_formula=ok_in.startswith("="), align="center")
        _set_cell(ws2, rr, 8, ok_out, is_formula=ok_out.startswith("="), align="center")
        _set_cell(ws2, rr, 9, note, align="left", font=_FONT_NOTE)
        ws2.row_dimensions[rr].height = 20
    _apply_ok_ng_cf(ws2, f"G{r_ecc}:H{r_q360}")

    r = r_q360 + 2
    r = _write_section(ws2, r, "③ 360° 주요 선회각별 2D 무인장 접지압 · 접지율 요약 (비가동시 지배 기준)", max_c2)
    ang_rows: list[list[object]] = []
    for ka in [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]:
        st_m = min(out_sum.angle_states, key=lambda s: abs(s.angle_deg - ka)) if out_sum.angle_states else None
        if st_m is None:
            continue
        rr_a = r + 1 + len(ang_rows)
        ang_rows.append([
            f"{ka:.0f}°",
            round(st_m.q_max_kPa, 2) if math.isfinite(st_m.q_max_kPa) else 99999.0,
            f"=$G${r_p0}",
            f"=B{rr_a}/C{rr_a}",
            round(st_m.contact_ratio * 100.0, 1),
            round(st_m.ecc_mag_m, 3) if math.isfinite(st_m.ecc_mag_m) else 999.0,
            round(st_m.fs_overturning, 2),
            f'=IF(AND(D{rr_a}<=1,E{rr_a}>=50),"OK","NG")',
            "전면압축" if st_m.is_full_contact else "부분들뜸",
        ])
    first_a, r = _write_table(
        ws2,
        r,
        ["선회각", "q_max (kN/m²)", "허용 qa (kN/m²)", "D/C 비", "유효접지율 (%)", "편심 e (m)", "전도 FS", "판정", "접지 상태"],
        ang_rows,
        num_formats={2: "#,##0.1", 3: "#,##0.1", 4: "0.000", 5: "0.0", 6: "0.000", 7: "0.00"},
        formula_cols={3, 4, 8},
    )
    if ang_rows:
        _apply_ok_ng_cf(ws2, f"H{first_a}:H{r - 1}")

    _append_bottom_disclaimer(ws2, r, disclaimer, max_c2)
    _autofit_columns(ws2, max_c2)

    # =========================================================================
    # Sheet 3: KDS 14 20 기초판 단면 수식 계산서
    # =========================================================================
    ws3 = wb.create_sheet(title="3_KDS_기초판수식")
    max_c3 = 9
    r = _apply_header_footer_disclaimer(ws3, disclaimer, max_c3)
    r = _write_title(ws3, r, "지내력기초 KDS 14 20 기초판 단면 검토 총괄 및 실시간 수식 계산서", max_c3)
    r += 1

    r = _write_section(ws3, r, "전체 검토 항목 총괄표 (지반안정 + 기초판 RC)", max_c3)
    first_ck_sp = r + 1
    ck_hdrs = ["No.", "구분", "검토 항목", "작용 하중/응력", "허용/설계 강도", "단위", "검토비 (D/C)", "판정", "지배 조합 및 비고"]
    for ci, h in enumerate(ck_hdrs, start=1):
        c = ws3.cell(row=r, column=ci, value=h)
        c.fill = _FILL_HEADER
        c.font = _FONT_HEADER
        c.border = _BORDER_ALL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws3.row_dimensions[r].height = 22
    r += 1
    for idx_ck, ck in enumerate(evaluation.checks, start=1):
        dem_conv, unit_conv = _convert_check_value(ck.demand, ck.unit, us)
        cap_conv, _ = _convert_check_value(ck.capacity, ck.unit, us)
        _set_cell(ws3, r, 1, idx_ck)
        _set_cell(ws3, r, 2, "지반안정" if ck.category == "pile" else "기초판(RC)")
        _set_cell(ws3, r, 3, ck.name, align="left")
        _set_cell(ws3, r, 4, round(dem_conv, 3), num_format="#,##0.00")
        _set_cell(ws3, r, 5, round(cap_conv, 3), num_format="#,##0.00")
        _set_cell(ws3, r, 6, unit_conv)
        _set_cell(ws3, r, 7, ck.dc_ratio, num_format="0.000")
        _set_cell(ws3, r, 8, f'=IF(G{r}<=1,"OK","NG")', is_formula=True, align="center")
        _set_cell(ws3, r, 9, f"{ck.governing_combo} | {ck.note}", align="left", font=_FONT_NOTE)
        ws3.row_dimensions[r].height = 19
        r += 1
    _apply_ok_ng_cf(ws3, f"H{first_ck_sp}:H{r - 1}")
    r += 1

    cap = evaluation.cap_result
    eff_B_1way = (
        geom.cap_width_y_m
        if cap.one_way_Vu_x_kN / max(cap.one_way_phi_Vc_x_kN, 1e-6) >= cap.one_way_Vu_y_kN / max(cap.one_way_phi_Vc_y_kN, 1e-6)
        else geom.cap_width_x_m
    )
    max_Mu_crane_ult = max((cb.M_crane_factored_kNm for cb in evaluation.ultimate_combos.values()), default=0.0)
    r = _write_kds_cap_formula_block(
        ws3,
        r,
        design_input=design_input,
        cap=cap,
        Bx_m=geom.cap_width_x_m,
        By_m=geom.cap_width_y_m,
        H_cap_m=geom.cap_thickness_m,
        cap_area_m2=geom.cap_area_m2,
        bot_cover_mm=bot_cov,
        top_cover_mm=top_cov,
        consts=consts,
        eff_B_1way_m=eff_B_1way,
        eff_By_flex_m=geom.cap_width_y_m,
        eff_Bx_flex_m=geom.cap_width_x_m,
        max_Mu_crane_ult_kNm=max_Mu_crane_ult,
        max_col=max_c3,
    )

    _append_bottom_disclaimer(ws3, r, disclaimer, max_c3)
    _autofit_columns(ws3, max_c3)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
