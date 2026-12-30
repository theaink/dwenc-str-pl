"""장비 운행 · RC 보 이어치기 프로젝트 저장/불러오기(.json) 왕복 직렬화 및 보안 차단 단위 테스트."""

from __future__ import annotations

import pytest

from modules.beam_joint.project_io import (
    PROJECT_SCHEMA_ID as BJ_SCHEMA_ID,
    apply_bj_project_payload_to_session,
    build_bj_project_filename,
    parse_bj_project_json,
    serialize_bj_project_json,
)
from modules.equip_load.project_io import (
    PROJECT_SCHEMA_ID as EQ_SCHEMA_ID,
    apply_eq_project_payload_to_session,
    build_eq_project_filename,
    parse_eq_project_json,
    serialize_eq_project_json,
)


def test_equip_load_project_io_roundtrip_and_schema_guard() -> None:
    src_session = {
        "eq_project": {
            "site_name": "테스트 아파트 신축공사",
            "author": "홍길동",
            "reviewer": "김철수",
            "contact": "T : 02-0000-0000",
        },
        "eq_common": {
            "Im": 1.25,
            "js_mode": "슬래브 직하부 J/S",
            "js_spacing": 1.8,
            "fck_min": 24.0,
            "outrigger_plate_mm": 700.0,
            "fy": 600.0,
        },
        "eq_zones_live": [
            {
                "name": "B1 주차장",
                "active": "O",
                "struct_type": "무량판",
                "h_mm": 250,
                "fck": 27.0,
                "rebar_dia": "D16",
                "rebar_spacing": 150,
                "Ls_m": 6.0,
                "Lg_m": 8.0,
                "live_load": 5.0,
                "D_rem": 1.2,
            }
        ],
        "eq_cases_live": [
            {"model": "20B-9F", "zone": "B1 주차장", "payload_override": 15.0, "outrigger": "검토"}
        ],
        "eq_report_notes": "사용자 편집 유의사항",
        "eq_report_slab_comment": "사용자 편집 의견",
        "excel_export_unlocked": True,
        "authenticated": True,
    }

    raw_json = serialize_eq_project_json(src_session)
    assert "excel_export_unlocked" not in raw_json
    assert "authenticated" not in raw_json
    assert build_eq_project_filename(src_session).startswith("EQ_테스트_아파트_신축공사_")

    parsed = parse_eq_project_json(raw_json.encode("utf-8"))
    assert parsed["schema"] == EQ_SCHEMA_ID

    dst_session: dict = {"eq_zone_ver": 0, "eq_case_ver": 0, "eq_notes_ver": 0}
    apply_eq_project_payload_to_session(parsed, dst_session)

    assert dst_session["eq_project"]["site_name"] == "테스트 아파트 신축공사"
    assert dst_session["eq_in_site"] == "테스트 아파트 신축공사"
    assert dst_session["eq_common"]["fy"] == 600.0
    assert dst_session["eq_in_fy"] == 600.0
    assert dst_session["eq_zones_live"][0]["name"] == "B1 주차장"
    assert dst_session["eq_cases_live"][0]["payload_override"] == 15.0
    assert dst_session["eq_report_notes"] == "사용자 편집 유의사항"
    assert dst_session["eq_zone_ver"] == 1
    assert dst_session["eq_case_ver"] == 1

    # 타 모듈 스키마 거부 확인
    with pytest.raises(ValueError):
        parse_bj_project_json(raw_json)


def test_beam_joint_project_io_roundtrip_and_schema_guard() -> None:
    src_session = {
        "bj_project": {
            "site_name": "판교 오피스 현장",
            "author": "이영희",
            "reviewer": "박민수",
            "contact": "T : 02-1111-2222",
        },
        "bj_joint_dir": "↕️ 수평 이어치기 검토",
        "bj_fck": 30,
        "bj_fy": 500,
        "bj_fyt": 500,
        "bj_cover": 45.0,
        "bw": 750.0,
        "beam_depth": 800.0,
        "main_bar": 22,
        "bot_bar": 19,
        "top_bars": 8,
        "bot_bars": 6,
        "st_dia": 13,
        "st_legs": 4,
        "st_spacing": 150.0,
        "top_layers": [4, 4],
        "bot_layers": [6],
        "selected_beam_label": "2F G1 (END)",
        "dxf_filename": "beam_schedule.dxf",
        "extracted_beams": {"2F G1": {"END": {"bw": 750.0, "depth": 800.0}}},
        "vj_report_notes": "수직 편집 메모",
        "hj_report_opinion": "수평 편집 의견",
        "precision_unlocked": True,
    }

    raw_json = serialize_bj_project_json(src_session)
    assert "precision_unlocked" not in raw_json
    assert build_bj_project_filename(src_session).startswith("BJ_수평_판교_오피스_현장_")

    parsed = parse_bj_project_json(raw_json.encode("utf-8"))
    assert parsed["schema"] == BJ_SCHEMA_ID

    dst_session: dict = {}
    apply_bj_project_payload_to_session(parsed, dst_session)

    assert dst_session["bj_project"]["site_name"] == "판교 오피스 현장"
    assert dst_session["bj_joint_dir"] == "↕️ 수평 이어치기 검토"
    assert dst_session["bw"] == 750.0
    assert dst_session["hj_bw"] == 750.0
    assert dst_session["top_layers"] == [4, 4]
    assert dst_session["dxf_filename"] == "beam_schedule.dxf"
    assert "2F G1" in dst_session["extracted_beams"]
    assert dst_session["hj_report_opinion"] == "수평 편집 의견"

    # 타 모듈 스키마 거부 확인
    with pytest.raises(ValueError):
        parse_eq_project_json(raw_json)
