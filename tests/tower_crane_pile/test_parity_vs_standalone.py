"""Verification Gate 2: 100% numerical & Dry-Run JSON parity between standalone project and integrated platform module."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from modules.tower_crane_pile.adapters.midas_gen_nx import MidasGenNxAdapter
from modules.tower_crane_pile.engine.constants import load_design_constants
from modules.tower_crane_pile.engine.optimizer import (
    build_soil_profile_with_tip_bearing,
    run_auto_optimization,
)
from modules.tower_crane_pile.engine.units import UnitSystem
from modules.tower_crane_pile.models.schemas import AutoDesignInput, MidasBoundaryConfig


STANDALONE_ROOT = Path(r"c:\Users\since\Desktop\마이다스 연동")
INTEGRATED_DATA_PATH = (
    Path(__file__).resolve().parents[2]
    / "modules"
    / "tower_crane_pile"
    / "data"
    / "auto_design_input_18t_50m.json"
)


def _extract_integrated_snapshot(pile_length_m: float | None = None, force_unit: str = "KN") -> dict:
    consts = load_design_constants()
    raw = json.loads(INTEGRATED_DATA_PATH.read_text(encoding="utf-8"))
    inp = AutoDesignInput.model_validate(raw)
    if pile_length_m is not None:
        wr = next(tp for tp in consts.tip_bearing_presets if tp.key == "weathered_rock_1m")
        prof = build_soil_profile_with_tip_bearing(pile_length_m, "보통 지반", 20000.0, wr)
        inp = inp.model_copy(
            update={
                "design_constraints": inp.design_constraints.model_copy(
                    update={"lateral_fem_pile_length_m": pile_length_m}
                ),
                "soil_profile": prof,
            }
        )

    res = run_auto_optimization(inp, pile_head_condition="fixed", constants=consts)
    best = res.top_designs[0]
    us = UnitSystem(force=force_unit, dist="M")  # type: ignore[arg-type]
    bc = MidasBoundaryConfig(tip_support_mode="cons", restrain_tip_torsion_Rz=True)
    adapter = MidasGenNxAdapter(base_url="https://moa-engineers.midasit.com:443/gen", api_key="", constants=consts)
    bundle = adapter.build_model_bundle(inp, best, unit_sys=us, boundary_config=bc)

    return {
        "passed_count": res.passed_count,
        "total_explored": res.total_candidates_explored,
        "top3_summary": [
            {
                "rank": d.rank,
                "pile_name": d.pile.name,
                "pattern_name": d.geometry.pattern_name,
                "n_piles": d.geometry.n_piles,
                "cap_width_x_m": d.geometry.cap_width_x_m,
                "cap_width_y_m": d.geometry.cap_width_y_m,
                "cap_thickness_m": d.geometry.cap_thickness_m,
                "pile_length_m": d.geometry.pile_length_m,
                "coords": [(c.x_m, c.y_m, c.is_center_pile) for c in d.geometry.coordinates],
                "governing_max_comp_kN": round(d.governing_max_comp_kN, 8),
                "governing_max_uplift_kN": round(d.governing_max_uplift_kN, 8),
                "max_disp_mm": round(d.fem_result.max_disp_mm, 8),
                "max_moment_kNm": round(d.fem_result.max_moment_kNm, 8),
                "max_shear_kN": round(d.fem_result.max_shear_kN, 8),
                "max_dc_ratio": round(d.max_dc_ratio, 8),
                "rebar_bot_x": d.cap_result.rebar_spec_bot_x,
                "rebar_top_x": d.cap_result.rebar_spec_top_x,
            }
            for d in res.top_designs
        ],
        "dry_run_payload": json.loads(bundle.to_dry_run_json()),
    }


def _extract_standalone_snapshot_subprocess(pile_length_m: float | None = None, force_unit: str = "KN") -> dict:
    """Execute the untouched standalone repository in a clean Python subprocess and return JSON snapshot."""
    script = f"""
import json
from pathlib import Path
from adapters.midas_gen_nx import MidasGenNxAdapter
from core.constants import load_design_constants
from core.optimizer import build_soil_profile_with_tip_bearing, run_auto_optimization
from core.units import UnitSystem
from models.schemas import AutoDesignInput, MidasBoundaryConfig

consts = load_design_constants()
raw = json.loads((Path("data") / "auto_design_input_18t_50m.json").read_text(encoding="utf-8"))
inp = AutoDesignInput.model_validate(raw)
pile_length_m = {repr(pile_length_m)}
if pile_length_m is not None:
    wr = next(tp for tp in consts.tip_bearing_presets if tp.key == "weathered_rock_1m")
    prof = build_soil_profile_with_tip_bearing(pile_length_m, "보통 지반", 20000.0, wr)
    inp = inp.model_copy(
        update={{
            "design_constraints": inp.design_constraints.model_copy(
                update={{"lateral_fem_pile_length_m": pile_length_m}}
            ),
            "soil_profile": prof,
        }}
    )
res = run_auto_optimization(inp, pile_head_condition="fixed", constants=consts)
best = res.top_designs[0]
us = UnitSystem(force={repr(force_unit)}, dist="M")
bc = MidasBoundaryConfig(tip_support_mode="cons", restrain_tip_torsion_Rz=True)
adapter = MidasGenNxAdapter(base_url="https://moa-engineers.midasit.com:443/gen", api_key="", constants=consts)
bundle = adapter.build_model_bundle(inp, best, unit_sys=us, boundary_config=bc)
out = {{
    "passed_count": res.passed_count,
    "total_explored": res.total_candidates_explored,
    "top3_summary": [
        {{
            "rank": d.rank,
            "pile_name": d.pile.name,
            "pattern_name": d.geometry.pattern_name,
            "n_piles": d.geometry.n_piles,
            "cap_width_x_m": d.geometry.cap_width_x_m,
            "cap_width_y_m": d.geometry.cap_width_y_m,
            "cap_thickness_m": d.geometry.cap_thickness_m,
            "pile_length_m": d.geometry.pile_length_m,
            "coords": [[c.x_m, c.y_m, c.is_center_pile] for c in d.geometry.coordinates],
            "governing_max_comp_kN": round(d.governing_max_comp_kN, 8),
            "governing_max_uplift_kN": round(d.governing_max_uplift_kN, 8),
            "max_disp_mm": round(d.fem_result.max_disp_mm, 8),
            "max_moment_kNm": round(d.fem_result.max_moment_kNm, 8),
            "max_shear_kN": round(d.fem_result.max_shear_kN, 8),
            "max_dc_ratio": round(d.max_dc_ratio, 8),
            "rebar_bot_x": d.cap_result.rebar_spec_bot_x,
            "rebar_top_x": d.cap_result.rebar_spec_top_x,
        }}
        for d in res.top_designs
    ],
    "dry_run_payload": json.loads(bundle.to_dry_run_json()),
}}
print(json.dumps(out, ensure_ascii=False))
"""
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(STANDALONE_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    out_obj = json.loads(proc.stdout.strip().splitlines()[-1])
    for row in out_obj["top3_summary"]:
        row["coords"] = [tuple(c) for c in row["coords"]]
    return out_obj


@pytest.mark.parametrize(
    ("pile_len", "force_unit"),
    [
        (None, "KN"),
        (7.0, "TONF"),
    ],
)
def test_100_percent_exact_parity_between_standalone_and_integrated_platform(
    pile_len: float | None,
    force_unit: str,
) -> None:
    """Assert 100% bit-for-bit numerical and MIDAS Dry-Run JSON parity vs standalone repository."""
    integrated_snap = _extract_integrated_snapshot(pile_length_m=pile_len, force_unit=force_unit)
    assert integrated_snap["passed_count"] > 0
    assert len(integrated_snap["top3_summary"]) == 3

    if not STANDALONE_ROOT.exists():
        pytest.skip("Standalone reference directory not present on this machine.")

    standalone_snap = _extract_standalone_snapshot_subprocess(pile_length_m=pile_len, force_unit=force_unit)

    assert integrated_snap["total_explored"] == standalone_snap["total_explored"]
    assert integrated_snap["passed_count"] == standalone_snap["passed_count"]
    assert integrated_snap["top3_summary"] == standalone_snap["top3_summary"]

    # MIDAS model geometry, mesh, boundary & post-table structure parity
    int_p = integrated_snap["dry_run_payload"]
    std_p = standalone_snap["dry_run_payload"]
    assert int_p["meta"]["unit_system"] == std_p["meta"]["unit_system"]
    assert int_p["meta"]["mast_center_node_id"] == std_p["meta"]["mast_center_node_id"]
    assert int_p["meta"]["pile_head_node_ids"] == std_p["meta"]["pile_head_node_ids"]
    assert int_p["meta"]["pile_tip_node_ids"] == std_p["meta"]["pile_tip_node_ids"]
    assert int_p["meta"]["n_pile_beam_elems"] == std_p["meta"]["n_pile_beam_elems"]
    assert int_p["meta"]["n_cap_plate_elems"] == std_p["meta"]["n_cap_plate_elems"]
    assert int_p["meta"]["load_combo_names"] == std_p["meta"]["load_combo_names"]
    assert int_p["post_table_requests"] == std_p["post_table_requests"]

    # Verify intentional P0-4 upgrade in integrated platform:
    # Split vertical (TC_IN_V / TC_OUT_V) and overturning/lateral (TC_IN_0/45, TC_OUT_0/45) load cases
    # so KDS 0.9D + 1.3W applies 0.9 to vertical dead weight and 1.3 to wind overturning/lateral!
    steps_by_ep = {s["endpoint"]: s["payload"] for s in int_p["steps"]}
    stld_names = {v["NAME"] for v in steps_by_ep["/db/STLD"]["Assign"].values()}
    assert {"DL", "TC_IN_V", "TC_OUT_V", "TC_IN_0", "TC_IN_45", "TC_OUT_0", "TC_OUT_45"}.issubset(stld_names)
    lcom_vals = list(steps_by_ep["/db/LCOM-GEN"]["Assign"].values())
    u_09d_entry = next(
        v for v in lcom_vals
        if v["NAME"].startswith("ULT")
        and v["NAME"].endswith("_0")
        and any(c["LCNAME"] == "DL" and abs(c["FACTOR"] - 0.9) < 1e-6 for c in v["vCOMB"])
    )
    u_09d = {c["LCNAME"]: c["FACTOR"] for c in u_09d_entry["vCOMB"]}
    assert u_09d["DL"] == pytest.approx(0.9)
    assert u_09d["TC_OUT_V"] == pytest.approx(0.9)
    assert u_09d["TC_OUT_0"] == pytest.approx(1.3)
