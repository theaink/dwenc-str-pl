"""[모듈 1] 장비 운행 구조검토 프로젝트 파일(.json) 저장 · 불러오기 직렬화 모듈.

- 저장 대상: 기본정보(`eq_project`), 공통조건(`eq_common`), 검토구역 목록(`eq_zones_live`),
  투입장비 목록(`eq_cases_live`), 의견서 편집 문구(`eq_report_notes`, `eq_report_slab_comment`).
- 보안 원칙: 관리자 보안코드 및 인증 상태는 파일에 절대 포함하지 않음.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import re
from typing import Any, MutableMapping


PROJECT_SCHEMA_ID = "dwenc_equip_load_project"
PROJECT_SCHEMA_VERSION = 1

_BLOCKED_SECRET_SUBSTRINGS: tuple[str, ...] = (
    "password",
    "security_code",
    "sec_code",
    "admin_unlocked",
    "excel_export_unlocked",
    "authenticated",
)


def _is_blocked_key(key: str) -> bool:
    low = key.lower()
    return any(tok in low for tok in _BLOCKED_SECRET_SUBSTRINGS)


def build_eq_project_filename(session_state: MutableMapping[str, Any]) -> str:
    """현재 검토 현장명 기반 안전한 다운로드 파일명 생성."""
    proj = session_state.get("eq_project") if isinstance(session_state.get("eq_project"), dict) else {}
    site = str(proj.get("site_name") or "").strip()
    if not site or site == "(현장명 입력)":
        site = "장비운행검토"
    safe_site = re.sub(r'[\\/:*?"<>|\s]+', "_", site).strip("_")[:36] or "장비운행검토"
    date_tag = datetime.now().strftime("%Y%m%d")
    return f"EQ_{safe_site}_{date_tag}.json"


def serialize_eq_project(session_state: MutableMapping[str, Any]) -> dict[str, Any]:
    """장비 운행 구조검토 세션 상태를 JSON 호환 딕셔너리로 직렬화."""
    proj = session_state.get("eq_project") or {}
    cmn = session_state.get("eq_common") or {}
    zones = session_state.get("eq_zones_live") or []
    cases = session_state.get("eq_cases_live") or []

    clean_proj = {str(k): deepcopy(v) for k, v in proj.items() if not _is_blocked_key(str(k))}
    clean_cmn = {str(k): deepcopy(v) for k, v in cmn.items() if not _is_blocked_key(str(k))}

    report_texts: dict[str, str] = {}
    for rk in ("eq_report_notes", "eq_report_slab_comment"):
        if rk in session_state and isinstance(session_state[rk], str):
            report_texts[rk] = session_state[rk]

    return {
        "schema": PROJECT_SCHEMA_ID,
        "version": PROJECT_SCHEMA_VERSION,
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "eq_project": clean_proj,
        "eq_common": clean_cmn,
        "eq_zones_live": deepcopy(list(zones)),
        "eq_cases_live": deepcopy(list(cases)),
        "report_texts": report_texts,
    }


def serialize_eq_project_json(session_state: MutableMapping[str, Any]) -> str:
    payload = serialize_eq_project(session_state)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def parse_eq_project_json(raw_bytes: bytes | str) -> dict[str, Any]:
    """업로드된 JSON 바이트/문자열을 파싱하고 스키마를 검증."""
    text = raw_bytes.decode("utf-8-sig") if isinstance(raw_bytes, (bytes, bytearray)) else str(raw_bytes)
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("JSON 최상위 구조가 올바른 객체(dict) 형식이 아닙니다.")
    if data.get("schema") != PROJECT_SCHEMA_ID:
        raise ValueError("슬래브 장비 운행 구조검토 저장 파일(.json)이 아닙니다.")
    if not isinstance(data.get("eq_common"), dict) or not isinstance(data.get("eq_zones_live"), list):
        raise ValueError("필수 항목(공통조건 또는 구역 목록)이 누락되었습니다.")
    return data


def format_eq_project_preview(payload: dict[str, Any]) -> str:
    proj = payload.get("eq_project") or {}
    site = str(proj.get("site_name") or "(현장명 미입력)")
    n_zones = len(payload.get("eq_zones_live") or [])
    n_cases = len(payload.get("eq_cases_live") or [])
    saved_at = str(payload.get("saved_at") or "-")
    return f"**{site}** · 구역 {n_zones}개 / 장비 {n_cases}건  \n저장 시각: `{saved_at}`"


def apply_eq_project_payload_to_session(
    payload: dict[str, Any],
    session_state: MutableMapping[str, Any],
) -> None:
    """파싱된 프로젝트 페이로드를 세션 상태 및 STEP 0 위젯 키에 안전하게 복원."""
    proj_in = payload.get("eq_project") or {}
    cmn_in = payload.get("eq_common") or {}
    zones_in = payload.get("eq_zones_live") or []
    cases_in = payload.get("eq_cases_live") or []

    proj_cur = dict(session_state.get("eq_project") or {})
    for k, v in proj_in.items():
        if not _is_blocked_key(str(k)):
            proj_cur[str(k)] = deepcopy(v)
    session_state["eq_project"] = proj_cur

    cmn_cur = dict(session_state.get("eq_common") or {})
    for k, v in cmn_in.items():
        if not _is_blocked_key(str(k)):
            cmn_cur[str(k)] = deepcopy(v)
    session_state["eq_common"] = cmn_cur

    # STEP 0 위젯 키 동기화 (위젯 생성 전 호출)
    session_state["eq_in_site"] = str(proj_cur.get("site_name", "(현장명 입력)"))
    session_state["eq_in_author"] = str(proj_cur.get("author", "㈜대우건설 건축기술팀"))
    session_state["eq_in_reviewer"] = str(proj_cur.get("reviewer", "㈜대우건설 건축기술팀"))
    session_state["eq_in_js_mode"] = str(cmn_cur.get("js_mode", "보 중앙 J/S"))
    session_state["eq_in_js_sp"] = float(cmn_cur.get("js_spacing", 2.0))
    session_state["eq_in_fy"] = float(cmn_cur.get("fy", 500.0))
    session_state["eq_in_fck_min"] = float(cmn_cur.get("fck_min", 21.0))
    session_state["eq_in_im"] = float(cmn_cur.get("Im", 1.30))
    session_state["eq_in_plate"] = float(cmn_cur.get("outrigger_plate_mm", 600.0))

    norm_zones: list[dict[str, Any]] = []
    for z in zones_in:
        if isinstance(z, dict):
            nz = deepcopy(z)
            nz["active"] = "O"
            nz.setdefault("top_rebar_dia", nz.get("rebar_dia", "D13"))
            nz.setdefault("top_rebar_spacing", nz.get("rebar_spacing", 200))
            nz.setdefault("D_add", 0.0)
            norm_zones.append(nz)
    session_state["eq_zones_live"] = norm_zones
    session_state["eq_cases_live"] = [deepcopy(c) for c in cases_in if isinstance(c, dict)]

    report_texts = payload.get("report_texts") or {}
    if isinstance(report_texts, dict):
        for rk in ("eq_report_notes", "eq_report_slab_comment"):
            if rk in report_texts and isinstance(report_texts[rk], str):
                session_state[rk] = report_texts[rk]

    session_state["eq_zone_ver"] = int(session_state.get("eq_zone_ver", 0)) + 1
    session_state["eq_case_ver"] = int(session_state.get("eq_case_ver", 0)) + 1
    session_state["eq_notes_ver"] = int(session_state.get("eq_notes_ver", 0)) + 1
    session_state["eq_svg_sel"] = 0
