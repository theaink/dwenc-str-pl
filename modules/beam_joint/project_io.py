"""[모듈 2] RC 보 이어치기 보강 검토 프로젝트 파일(.json) 저장 · 불러오기 직렬화 모듈.

- 저장 대상: 이어치기 방향(수직/수평), 공통 재료·표면조건, 단면·배근 제원,
  수직/수평 검토 옵션, 추출된 DXF 보 일람표(`extracted_beams`), 문서정보(`bj_project`),
  의견서 편집 문구(`vj_report_*`, `hj_report_*`).
- 보안 원칙: 관리자 보안코드 및 인증 상태는 파일에 절대 포함하지 않음.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import re
from typing import Any, MutableMapping


PROJECT_SCHEMA_ID = "dwenc_beam_joint_project"
PROJECT_SCHEMA_VERSION = 1

_SCALAR_INPUT_KEYS: tuple[str, ...] = (
    "bj_joint_dir",
    "bj_fck",
    "bj_fy",
    "bj_fyt",
    "bj_cover",
    "bj_surface_cond",
    "bw",
    "beam_depth",
    "tension_zone",
    "main_bar",
    "bot_bar",
    "top_bars",
    "bot_bars",
    "st_dia",
    "st_legs",
    "st_spacing",
    "vj_calc_method_radio",
    "vj_clear_span_input",
    "vj_joint_x_slider",
    "vj_actual_vu_input",
    "vj_svg_view_mode",
    "hj_mode_radio",
    "hj_is_isolated_rect_chk",
    "hj_p_perm_input",
    "hj_use_actual_vu_chk",
    "hj_actual_vu_input",
    "hj_anch_bar_dia",
    "hj_anch_use_07",
    "hj_anch_use_excess",
    "hj_moment_mode_sel",
    "hj_h_joint_slider",
)

_SYNC_KEYS: tuple[str, ...] = (
    "bw",
    "beam_depth",
    "tension_zone",
    "main_bar",
    "bot_bar",
    "top_bars",
    "bot_bars",
    "st_dia",
    "st_legs",
    "st_spacing",
)

_REPORT_TEXT_KEYS: tuple[str, ...] = (
    "vj_report_notes",
    "vj_report_opinion",
    "hj_report_notes",
    "hj_report_opinion",
)

_BLOCKED_SECRET_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "security_code",
    "sec_code",
    "admin_unlocked",
    "precision_unlocked",
    "authenticated",
)


def _is_blocked_key(key: str) -> bool:
    low = key.lower()
    return any(tok in low for tok in _BLOCKED_SECRET_SUBSTRINGS)


def build_bj_project_filename(session_state: MutableMapping[str, Any]) -> str:
    """현재 검토 방향·현장명 기반 안전한 다운로드 파일명 생성."""
    jdir = str(session_state.get("bj_joint_dir") or "")
    dir_tag = "수평" if "수평" in jdir else "수직"
    proj = session_state.get("bj_project") if isinstance(session_state.get("bj_project"), dict) else {}
    site = str(proj.get("site_name") or "").strip()
    if not site or site == "(현장명 입력)":
        site = str(session_state.get("selected_beam_label") or "보이어치기").strip()
    safe_site = re.sub(r'[\\/:*?"<>|\s]+', "_", site).strip("_")[:36] or "보이어치기"
    date_tag = datetime.now().strftime("%Y%m%d")
    return f"BJ_{dir_tag}_{safe_site}_{date_tag}.json"


def serialize_bj_project(session_state: MutableMapping[str, Any]) -> dict[str, Any]:
    """RC 보 이어치기 보강 검토 세션 상태를 JSON 호환 딕셔너리로 직렬화."""
    proj = session_state.get("bj_project") or {}
    clean_proj = {str(k): deepcopy(v) for k, v in proj.items() if not _is_blocked_key(str(k))}

    inputs: dict[str, Any] = {}
    bkp = session_state.get("bj_state_backup") if isinstance(session_state.get("bj_state_backup"), dict) else {}
    for key in _SCALAR_INPUT_KEYS:
        if _is_blocked_key(key):
            continue
        if key in session_state:
            val = session_state[key]
        elif key in bkp:
            val = bkp[key]
        else:
            continue
        if isinstance(val, (str, int, float, bool)) or val is None:
            inputs[key] = val

    report_texts: dict[str, str] = {}
    for rk in _REPORT_TEXT_KEYS:
        if rk in session_state and isinstance(session_state[rk], str):
            report_texts[rk] = session_state[rk]

    return {
        "schema": PROJECT_SCHEMA_ID,
        "version": PROJECT_SCHEMA_VERSION,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "bj_project": clean_proj,
        "inputs": inputs,
        "top_layers": deepcopy(session_state.get("top_layers") or [int(inputs.get("top_bars", 6))]),
        "bot_layers": deepcopy(session_state.get("bot_layers") or [int(inputs.get("bot_bars", 5))]),
        "selected_beam_label": str(session_state.get("selected_beam_label") or "직접 입력"),
        "dxf_filename": session_state.get("dxf_filename"),
        "entity_count": int(session_state.get("entity_count") or 0),
        "extracted_beams": deepcopy(session_state.get("extracted_beams") or {}),
        "report_texts": report_texts,
    }


def serialize_bj_project_json(session_state: MutableMapping[str, Any]) -> str:
    payload = serialize_bj_project(session_state)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def parse_bj_project_json(raw_bytes: bytes | str) -> dict[str, Any]:
    """업로드된 JSON 바이트/문자열을 파싱하고 스키마를 검증."""
    text = raw_bytes.decode("utf-8-sig") if isinstance(raw_bytes, (bytes, bytearray)) else str(raw_bytes)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("JSON 최상위 구조가 올바른 객체(dict) 형식이 아닙니다.")
    if data.get("schema") != PROJECT_SCHEMA_ID:
        raise ValueError("보 이어치기 구조검토 저장 파일(.json)이 아닙니다.")
    if not isinstance(data.get("inputs"), dict):
        raise ValueError("필수 항목(inputs)이 누락되었습니다.")
    return data


def format_bj_project_preview(payload: dict[str, Any]) -> str:
    proj = payload.get("bj_project") or {}
    inputs = payload.get("inputs") or {}
    site = str(proj.get("site_name") or "(현장명 미입력)")
    jdir = "수평 이어치기" if "수평" in str(inputs.get("bj_joint_dir") or "") else "수직 이어치기"
    lbl = str(payload.get("selected_beam_label") or "직접 입력")
    n_beams = len(payload.get("extracted_beams") or {})
    dxf_txt = f" · DXF {n_beams}부재" if n_beams > 0 else ""
    saved_at = str(payload.get("saved_at") or "-")
    return f"**{jdir}** · {site} ({lbl}{dxf_txt})  \n저장 시각: `{saved_at}`"


def apply_bj_project_payload_to_session(
    payload: dict[str, Any],
    session_state: MutableMapping[str, Any],
) -> None:
    """파싱된 프로젝트 페이로드를 세션 상태·백업·수평 동기화 키에 안전하게 복원."""
    proj_in = payload.get("bj_project") or {}
    proj_cur = dict(session_state.get("bj_project") or {})
    for k, v in proj_in.items():
        if not _is_blocked_key(str(k)):
            proj_cur[str(k)] = deepcopy(v)
    session_state["bj_project"] = proj_cur

    inputs = payload.get("inputs") or {}
    bkp = dict(session_state.get("bj_state_backup") or {})
    for key, val in inputs.items():
        if _is_blocked_key(str(key)):
            continue
        session_state[key] = deepcopy(val)
        bkp[key] = deepcopy(val)
    session_state["bj_state_backup"] = bkp

    for sk in _SYNC_KEYS:
        if sk in session_state:
            session_state[f"hj_{sk}"] = deepcopy(session_state[sk])

    if isinstance(payload.get("top_layers"), list) and payload["top_layers"]:
        session_state["top_layers"] = deepcopy(payload["top_layers"])
    if isinstance(payload.get("bot_layers"), list) and payload["bot_layers"]:
        session_state["bot_layers"] = deepcopy(payload["bot_layers"])

    session_state["selected_beam_label"] = str(payload.get("selected_beam_label") or "직접 입력")
    session_state["dxf_filename"] = payload.get("dxf_filename")
    session_state["entity_count"] = int(payload.get("entity_count") or 0)
    extracted = payload.get("extracted_beams")
    session_state["extracted_beams"] = deepcopy(extracted) if isinstance(extracted, dict) else {}
    session_state["last_synced_beam_sec"] = None

    report_texts = payload.get("report_texts") or {}
    if isinstance(report_texts, dict):
        for rk in _REPORT_TEXT_KEYS:
            if rk in report_texts and isinstance(report_texts[rk], str):
                session_state[rk] = report_texts[rk]

    session_state["vj_notes_ver"] = int(session_state.get("vj_notes_ver", 0)) + 1
    session_state["hj_notes_ver"] = int(session_state.get("hj_notes_ver", 0)) + 1
