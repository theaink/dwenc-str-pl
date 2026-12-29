"""[모듈 3] 타워크레인 기초검토 프로젝트 파일(.json) 저장 · 불러오기 직렬화 모듈.

- 공통 SI 상태(`tc_state_si`): 기초 형식(PHC/지내력), 기종, 단위계, 가동/비가동 하중표,
  지반·말뚝 조건, 피복두께, 재료강도(fck/fy/fy_small), 1.2D+1.6TC 옵션, 의견서 문서정보.
- 전문가 모드 데이터: 비정형 다각형 좌표표, 수동 말뚝 좌표표, 인접 기둥 축하중표,
  MIDAS GEN NX 설정(kv, kh/kv, 메쉬 간격, 스프링 타입, 2/8방위, 저장 경로).
- 보안 원칙: `MAPI-Key`, 담당자 보안코드, 인증 상태는 파일에 절대 포함하지 않음.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import re
from typing import Any, MutableMapping

import pandas as pd

from modules.tower_crane_pile.engine.units import UnitSystem


PROJECT_SCHEMA_ID = "dwenc_tower_crane_project"
PROJECT_SCHEMA_VERSION = 1

_DF_KEYS: tuple[str, ...] = (
    "tc_man_poly_df",
    "tc_man_coords_df",
    "tc_man_extra_cols_df",
    "tc_sp_poly_df",
    "tc_sp_extra_cols_df",
)

_SCALAR_EXPERT_KEYS: tuple[str, ...] = (
    "tc_man_cap_shape",
    "tc_man_pile_idx",
    "tc_man_last_pile_name",
    "tc_sp_cap_shape",
    "tc_sp_man_bx",
    "tc_sp_man_by",
    "tc_sp_man_hc",
    "tc_sp_mast_ox",
    "tc_sp_mast_oy",
    "tc_sp_mast_ang",
    "tc_sp_midas_kv_in",
    "tc_sp_midas_kh_ratio",
    "tc_sp_midas_mesh_sz",
    "tc_sp_midas_sp_type",
    "tc_sp_midas_ang_mode",
    "tc_sp_midas_save_path",
    "tc_sp_midas_wood_armer",
    "tc_rep_notes_txt",
    "tc_rep_opinion_txt",
    "tc_sp_rep_notes_txt",
    "tc_sp_rep_opinion_txt",
)

_BLOCKED_SECRET_SUBSTRINGS: tuple[str, ...] = (
    "api_key",
    "mapi_key",
    "password",
    "security_code",
    "sec_code",
    "admin_unlocked",
    "authenticated",
)


def _df_to_records(obj: Any) -> list[dict[str, Any]] | None:
    if not isinstance(obj, pd.DataFrame):
        return None
    records: list[dict[str, Any]] = []
    for row in obj.to_dict(orient="records"):
        clean_row: dict[str, Any] = {}
        for k, v in row.items():
            if pd.isna(v):
                clean_row[str(k)] = None
            elif hasattr(v, "item"):
                clean_row[str(k)] = v.item()
            else:
                clean_row[str(k)] = v
        records.append(clean_row)
    return records


def _is_blocked_key(key: str) -> bool:
    low = key.lower()
    return any(tok in low for tok in _BLOCKED_SECRET_SUBSTRINGS)


def build_project_filename(state_si: dict[str, Any]) -> str:
    """현재 검토 조건 기반 안전한 다운로드 파일명 생성."""
    fmode = "지내력" if state_si.get("foundation_mode") == "spread" else "PHC말뚝"
    proj_meta = state_si.get("project") if isinstance(state_si.get("project"), dict) else {}
    site = str(proj_meta.get("site_name") or "").strip()
    if not site or site == "(현장명 입력)":
        site = str(state_si.get("proj_name") or state_si.get("crane_model_label") or "타워크레인").strip()
    safe_site = re.sub(r'[\\/:*?"<>|\s]+', "_", site).strip("_")[:36] or "검토"
    date_tag = datetime.now().strftime("%Y%m%d")
    return f"TC_{fmode}_{safe_site}_{date_tag}.json"


def serialize_tc_project(
    state_si: dict[str, Any],
    session_state: MutableMapping[str, Any],
) -> dict[str, Any]:
    """현재 세션의 타워크레인 검토 상태 전체를 버전 포함 JSON 호환 딕셔너리로 직렬화."""
    clean_state_si = {
        k: deepcopy(v)
        for k, v in state_si.items()
        if not _is_blocked_key(str(k))
    }

    expert_scalars: dict[str, Any] = {}
    for key in _SCALAR_EXPERT_KEYS:
        if _is_blocked_key(key) or key not in session_state:
            continue
        val = session_state[key]
        if isinstance(val, (str, int, float, bool)) or val is None:
            expert_scalars[key] = val

    expert_tables: dict[str, list[dict[str, Any]]] = {}
    for df_key in _DF_KEYS:
        recs = _df_to_records(session_state.get(df_key))
        if recs is not None:
            expert_tables[df_key] = recs

    return {
        "schema": PROJECT_SCHEMA_ID,
        "version": PROJECT_SCHEMA_VERSION,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "state_si": clean_state_si,
        "expert_scalars": expert_scalars,
        "expert_tables": expert_tables,
    }


def serialize_tc_project_json(
    state_si: dict[str, Any],
    session_state: MutableMapping[str, Any],
) -> str:
    """직렬화된 검토 프로젝트 딕셔너리를 UTF-8 JSON 문자열로 반환."""
    payload = serialize_tc_project(state_si, session_state)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def parse_tc_project_json(raw_bytes_or_str: bytes | str) -> dict[str, Any]:
    """업로드된 검토 프로젝트 파일(.json) 파싱 및 기본 스키마 검증."""
    if isinstance(raw_bytes_or_str, bytes):
        text = raw_bytes_or_str.decode("utf-8-sig")
    else:
        text = str(raw_bytes_or_str)

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"올바른 JSON 형식이 아닙니다: {exc.msg}") from exc

    if not isinstance(data, dict):
        raise ValueError("검토 파일 최상위 구조가 JSON 객체가 아닙니다.")
    if data.get("schema") != PROJECT_SCHEMA_ID:
        raise ValueError("타워크레인 기초검토 전용 프로젝트 파일(.json)이 아닙니다.")
    if not isinstance(data.get("state_si"), dict):
        raise ValueError("검토 파일에 'state_si' 입력 데이터가 누락되었습니다.")
    return data


def apply_project_payload_to_session(
    payload: dict[str, Any],
    state_si: dict[str, Any],
    session_state: MutableMapping[str, Any],
) -> UnitSystem:
    """검증된 프로젝트 페이로드를 `state_si` 및 `session_state`에 복원하고 단위계(UnitSystem) 반환.

    호출 시점: 반드시 Streamlit 위젯 인스턴스화 이전(`render()` 최상단)에 호출해야
    위젯 키 충돌 없이 모든 입력창·데이터에디터·CAD 캔버스가 즉시 동기화된다.
    """
    loaded_si = payload.get("state_si") or {}
    for k, v in loaded_si.items():
        if _is_blocked_key(str(k)):
            continue
        if k == "project" and isinstance(v, dict) and isinstance(state_si.get("project"), dict):
            state_si["project"].update(deepcopy(v))
        else:
            state_si[k] = deepcopy(v)

    u_force = str(state_si.get("unit_force", "KN"))
    u_dist = str(state_si.get("unit_dist", "M"))
    us = UnitSystem(force=u_force, dist=u_dist)  # type: ignore[arg-type]

    session_state["tc_state_si"] = state_si
    session_state["tc_last_unit"] = (us.force, us.dist)
    session_state["tc_foundation_mode_radio"] = (
        "spread" if state_si.get("foundation_mode") == "spread" else "pile"
    )
    session_state["tc_sp_soil_preset_sel"] = str(
        state_si.get("spread_soil_preset_key", "weathered_soil_300")
    )

    # 전문가 스칼라 키 복원
    expert_scalars = payload.get("expert_scalars") or {}
    if isinstance(expert_scalars, dict):
        for key in _SCALAR_EXPERT_KEYS:
            if key in expert_scalars and not _is_blocked_key(key):
                session_state[key] = expert_scalars[key]

    # 전문가 테이블(DataFrame) 복원
    expert_tables = payload.get("expert_tables") or {}
    if isinstance(expert_tables, dict):
        for df_key in _DF_KEYS:
            recs = expert_tables.get(df_key)
            if isinstance(recs, list):
                if recs:
                    df_new = pd.DataFrame(recs)
                else:
                    df_new = _empty_df_for_key(df_key)
                session_state[df_key] = df_new

    # 지반 qa 기준 MIDAS kv 자동 덮어쓰기 방지 (저장된 kv 유지)
    if "tc_sp_midas_kv_in" in expert_scalars:
        session_state["tc_sp_midas_last_qa"] = round(float(state_si.get("spread_qa_kPa", 300.0)), 2)

    # 데이터 에디터·CAD 캔버스 강제 갱신용 버전 카운터 일괄 증가
    for ver_key in (
        "tc_multi_jib_ver",
        "tc_man_poly_ver",
        "tc_man_coords_ver",
        "tc_man_extra_cols_ver",
        "tc_sp_poly_ver",
        "tc_sp_extra_cols_ver",
        "tc_rep_ver",
        "tc_sp_rep_ver",
    ):
        session_state[ver_key] = int(session_state.get(ver_key, 0)) + 1

    # 이전 자동/수동 계산 스냅샷 정리 (새로 불러온 조건으로 재계산 유도, 수동 치수는 보존)
    for stale_key in (
        "tc_auto_calc_snapshot",
        "tc_sp_auto_snapshot",
        "tc_manual_eval",
        "tc_sp_manual_result",
    ):
        session_state.pop(stale_key, None)

    return us


def _empty_df_for_key(df_key: str) -> pd.DataFrame:
    if df_key in ("tc_man_poly_df", "tc_sp_poly_df"):
        return pd.DataFrame(columns=["선택", "x_m", "y_m"])
    if df_key == "tc_man_coords_df":
        return pd.DataFrame(columns=["선택", "x_m", "y_m", "is_center_pile"])
    return pd.DataFrame(columns=["선택", "label", "x_m", "y_m", "P_user"])
