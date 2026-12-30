"""Verification Gate 3: Full platform regression (existing 2 modules + 3rd Tower Crane module + specialist security gate)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core.auth import ACCESS_CODE, ADMIN_SECURITY_CODE
from modules.equip_load.db import load_equipment_db
from modules.equip_load.engine import (
    default_equipment_cases,
    default_zones,
    evaluate_equipment_item,
    evaluate_zone,
)
from modules.registry import ACTIVE_MODULES, UPCOMING_MODULES


PLATFORM_APP_PATH = Path(__file__).resolve().parents[2] / "app.py"


def test_registry_has_3_active_modules_and_2_upcoming() -> None:
    """Verify tower_crane_pile promoted from UPCOMING_MODULES to 3rd ACTIVE_MODULES entry."""
    ids = [m.id for m in ACTIVE_MODULES]
    assert ids == ["equip_load", "beam_joint", "tower_crane_pile"]
    assert len(UPCOMING_MODULES) == 2
    assert all("타워크레인" not in u["name"] for u in UPCOMING_MODULES)


def test_existing_equip_load_engine_no_regression() -> None:
    """Verify existing equip_load calculation engine and sanitized mobile equipment DB operate without regression."""
    ordered_db, equip_map = load_equipment_db()
    # 70 stationary tower cranes with 0 kg / unit-typo weights were purged (moved to Module 3 Crane DB)
    assert len(ordered_db) >= 1340
    assert all(row.get("category") != "타워크레인" for row in ordered_db)
    assert all(float(row.get("weight_kg", 0.0)) > 0.0 for row in ordered_db)
    assert all(float(row.get("gross_kg", 0.0)) >= float(row.get("weight_kg", 0.0)) for row in ordered_db)
    cmn = {
        "Im": 1.30,
        "js_mode": "보 중앙 J/S",
        "js_spacing": 2.0,
        "fck_min": 21.0,
        "outrigger_plate_mm": 600.0,
        "fy": 500.0,
        "finish_load": 0.0,
    }
    zones_eval = [evaluate_zone(z, cmn) for z in default_zones()]
    zones_by_name = {z["name"]: z for z in zones_eval}
    results = [evaluate_equipment_item(c, zones_by_name, equip_map, cmn) for c in default_equipment_cases()]
    assert len(results) >= 1
    assert all("final_status" in r for r in results)


def test_platform_apptest_all_three_modules_and_specialist_security_gate() -> None:
    """End-to-end Streamlit AppTest covering auth, home, equip_load, beam_joint, tower_crane_pile & security gate."""
    at = AppTest.from_file(str(PLATFORM_APP_PATH), default_timeout=45)
    at.run()
    assert len(at.exception) == 0

    # 1. Authenticate with platform access code (2788)
    at.text_input[0].set_value(ACCESS_CODE)
    at.button[0].click().run()
    assert len(at.exception) == 0
    assert at.session_state["authenticated"] is True
    assert at.session_state["active_module"] == "home"

    # 2. Switch to existing Module 1: equip_load -> zero exceptions
    at.button(key="nav_equip_load").click().run()
    assert len(at.exception) == 0
    assert at.session_state["active_module"] == "equip_load"

    # 3. Switch to existing Module 2: beam_joint -> zero exceptions
    at.button(key="nav_beam_joint").click().run()
    assert len(at.exception) == 0
    assert at.session_state["active_module"] == "beam_joint"

    # 4. Switch to new Module 3: tower_crane_pile -> renders cleanly without auto-calculating
    at.button(key="nav_tower_crane_pile").click().run()
    assert len(at.exception) == 0
    assert at.session_state["active_module"] == "tower_crane_pile"
    assert "tc_auto_calc_snapshot" not in at.session_state

    # 5. Click '🧮 설계 계산 실행' -> computes Top 3 designs cleanly
    at.button(key="tc_btn_run_auto_calc_top").click().run()
    assert len(at.exception) == 0
    assert "tc_auto_calc_snapshot" in at.session_state
    assert len(at.session_state["tc_auto_calc_snapshot"]["opt_result"].top_designs) == 3

    # 5b. Verify pure SVG 1D Winkler FEM lateral profile generator produces crisp Korean SVG
    from modules.tower_crane_pile.visuals.interactive_view import build_lateral_fem_svg

    snap = at.session_state["tc_auto_calc_snapshot"]
    fem_svg = build_lateral_fem_svg(
        snap["opt_result"].top_designs[0], snap["design_input"], snap["unit_sys"]
    )
    assert "<svg" in fem_svg and "</svg>" in fem_svg
    assert "다층 지반 1D Winkler FEM 수평거동 해석" in fem_svg
    assert "수평변위 분포" in fem_svg and "휨모멘트 분포" in fem_svg and "전단력 분포" in fem_svg

    # 6. Specialist security gate check (BEFORE unlock):
    # Basic mode must NOT expose manual layout, Excel report download, or MIDAS GEN NX controls!
    assert at.session_state["precision_unlocked"] is False
    exposed_btn_keys_locked = {getattr(b, "key", "") for b in at.button}
    assert "tc_btn_run_manual_calc" not in exposed_btn_keys_locked
    assert "tc_midas_live_btn" not in exposed_btn_keys_locked
    assert "tc_midas_ping_btn" not in exposed_btn_keys_locked
    assert "tc_auto_tab_sec_unlock_btn" not in exposed_btn_keys_locked

    # 7. Switch STEP 2 mode to expert; wrong specialist code must be rejected and remain locked
    at.radio(key="tc_review_mode").set_value("expert").run()
    assert len(at.exception) == 0
    at.text_input(key="tc_expert_sec_code_in").set_value("wrong_code")
    at.button(key="tc_expert_sec_unlock_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["precision_unlocked"] is False
    assert any("보안코드가 일치하지 않습니다" in e.value for e in at.error)

    # 8. Valid specialist code (ADMIN_SECURITY_CODE) unlocks Manual layout + MIDAS GEN NX + Excel inside Tab 2!
    at.text_input(key="tc_expert_sec_code_in").set_value(ADMIN_SECURITY_CODE)
    at.button(key="tc_expert_sec_unlock_btn").click().run()
    assert len(at.exception) == 0
    assert at.session_state["precision_unlocked"] is True
    assert at.session_state["excel_export_unlocked"] is True

    exposed_btn_keys_unlocked = {getattr(b, "key", "") for b in at.button}
    assert "tc_btn_run_manual_calc" in exposed_btn_keys_unlocked
    assert "tc_midas_live_btn" in exposed_btn_keys_unlocked
    assert "tc_midas_ping_btn" in exposed_btn_keys_unlocked
    assert "tc_expert_sec_relock_btn" in exposed_btn_keys_unlocked
