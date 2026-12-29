"""타워크레인 기초검토 프로젝트 파일(.json) 저장·복원 및 보안 제외 검증 테스트."""

from __future__ import annotations

import pandas as pd
import pytest

from modules.tower_crane_pile.project_io import (
    PROJECT_SCHEMA_ID,
    apply_project_payload_to_session,
    build_project_filename,
    parse_tc_project_json,
    serialize_tc_project_json,
)


def test_project_save_and_load_roundtrip_with_polygon_and_secret_stripping() -> None:
    """저장→파싱→복원 시 모든 SI 입력·다각형·좌표·MIDAS 설정이 보존되고 보안키는 제외되는지 검증."""
    src_state_si = {
        "foundation_mode": "spread",
        "unit_force": "TONF",
        "unit_dist": "MM",
        "proj_name": "도안 2-5지구 2호기",
        "spread_soil_preset_key": "weathered_soil_200",
        "spread_qa_kPa": 200.0,
        "spread_mu": 0.45,
        "fck": 27.0,
        "fy": 600.0,
        "fy_small": 500.0,
        "bottom_cover_mm": 80.0,
        "top_cover_mm": 50.0,
        "include_16_combo": True,
        "in_service_cases_si": [
            {"label": "대표 가동", "M_overturning_kNm": 4158.0, "P_vertical_kN": 1227.0, "H_horizontal_kN": 47.0, "T_torsion_kNm": 350.0}
        ],
        "out_service_cases_si": [
            {"label": "태풍/비가동", "M_overturning_kNm": 5915.0, "P_vertical_kN": 1076.0, "H_horizontal_kN": 159.0, "T_torsion_kNm": 0.0}
        ],
        "project": {
            "site_name": "대전 도안 2-5지구",
            "author": "홍길동",
            "reviewer": "김구조",
            "contact": "02-1234-5678",
        },
    }
    src_session = {
        "tc_sp_cap_shape": "비정형 다각형 (CAD 그리기 · 좌표표)",
        "tc_sp_man_bx": 7.5,
        "tc_sp_man_by": 7.6,
        "tc_sp_man_hc": 1.75,
        "tc_sp_poly_df": pd.DataFrame(
            [
                {"선택": False, "x_m": -4.0, "y_m": -4.0},
                {"선택": False, "x_m": 4.0, "y_m": -4.0},
                {"선택": False, "x_m": 4.0, "y_m": 1.0},
                {"선택": False, "x_m": -4.0, "y_m": 4.0},
            ]
        ),
        "tc_sp_extra_cols_df": pd.DataFrame(
            [{"선택": False, "label": "C1", "x_m": -2.5, "y_m": -2.0, "P_user": 850.0}]
        ),
        "tc_sp_midas_kv_in": 28000.0,
        "tc_sp_midas_ang_mode": "8dir",
        "tc_sp_midas_sp_type": "COMP",
        # 보안키: 반드시 저장 파일에서 제외되어야 함
        "tc_midas_ui_api_key": "SUPER_SECRET_MAPI_KEY_12345",
        "admin_unlocked": True,
        "authenticated": True,
    }

    raw_json = serialize_tc_project_json(src_state_si, src_session)
    assert "SUPER_SECRET_MAPI_KEY_12345" not in raw_json
    assert "admin_unlocked" not in raw_json

    fname = build_project_filename(src_state_si)
    assert fname.startswith("TC_지내력_대전_도안_2-5지구_")
    assert fname.endswith(".json")

    parsed = parse_tc_project_json(raw_json.encode("utf-8"))
    assert parsed["schema"] == PROJECT_SCHEMA_ID

    dst_state_si: dict = {"foundation_mode": "pile", "project": {"site_name": "(현장명 입력)"}}
    dst_session: dict = {
        "tc_sp_auto_snapshot": {"stale": True},
        "tc_sp_poly_ver": 2,
    }
    us = apply_project_payload_to_session(parsed, dst_state_si, dst_session)

    assert us.force == "TONF"
    assert us.dist == "MM"
    assert dst_state_si["foundation_mode"] == "spread"
    assert dst_state_si["include_16_combo"] is True
    assert dst_state_si["spread_qa_kPa"] == pytest.approx(200.0)
    assert dst_state_si["project"]["site_name"] == "대전 도안 2-5지구"
    assert dst_session["tc_foundation_mode_radio"] == "spread"
    assert dst_session["tc_sp_soil_preset_sel"] == "weathered_soil_200"
    assert dst_session["tc_sp_cap_shape"] == "비정형 다각형 (CAD 그리기 · 좌표표)"
    assert len(dst_session["tc_sp_poly_df"]) == 4
    assert len(dst_session["tc_sp_extra_cols_df"]) == 1
    assert dst_session["tc_sp_midas_kv_in"] == pytest.approx(28000.0)
    assert dst_session["tc_sp_midas_ang_mode"] == "8dir"
    assert dst_session["tc_sp_poly_ver"] == 3
    assert "tc_sp_auto_snapshot" not in dst_session


def test_parse_invalid_project_json_raises_clear_error() -> None:
    with pytest.raises(ValueError, match="JSON"):
        parse_tc_project_json("{not valid json")
    with pytest.raises(ValueError, match="전용 프로젝트 파일"):
        parse_tc_project_json('{"schema": "other_app", "state_si": {}}')
