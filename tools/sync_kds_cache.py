"""국가건설기준센터(KCSC) Open API → 로컬 오프라인 KDS 캐시 1회 동기화 스크립트.

사용법 (인터넷 연결 PC에서 1회 또는 기준 개정 시 실행):
    python tools/sync_kds_cache.py
    python tools/sync_kds_cache.py --codes 142020 142022 142050

인증키 입력 우선순위 (디스크 저장 없이 메모리에서만 사용 가능):
    1. 환경변수 KCSC_API_KEY (또는 로컬 .env 파일의 KCSC_API_KEY)
    2. 미설정 시 터미널에서 비밀번호 마스킹(getpass)으로 1회 입력
"""

from __future__ import annotations

import argparse
from datetime import datetime
import getpass
from html import unescape
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import unquote

import requests

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None


ROOT_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT_DIR / "data" / "kds_cache"

# 플랫폼(장비하중 · RC 보 이어치기 · 타워크레인 말뚝/지내력기초) 핵심 KDS 기준 8종
DEFAULT_KDS_CODES: list[tuple[str, str]] = [
    ("142020", "콘크리트구조 휨 및 압축 설계기준"),
    ("142022", "콘크리트구조 전단 및 비틀림 설계기준"),
    ("142050", "콘크리트구조 철근상세 설계기준"),
    ("142052", "콘크리트구조 정착 및 이음 설계기준"),
    ("142070", "콘크리트 슬래브와 기초판 설계기준"),
    ("115005", "얕은기초 설계기준"),
    ("115015", "기초설계기준"),
    ("411200", "건축물 설계하중"),
]

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n{3,}")


def _normalize_code(raw: str) -> tuple[str, str]:
    """'KDS 14 20 50' 또는 '142050' → ('KDS', '142050') 정규화."""
    cleaned = raw.strip().upper()
    code_type = "KCS" if cleaned.startswith("KCS") else "KDS"
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) != 6:
        raise ValueError(f"유효한 6자리 KDS/KCS 코드가 아닙니다: {raw!r}")
    return code_type, digits


def _format_full_code(code_type: str, digits: str) -> str:
    return f"{code_type} {digits[0:2]} {digits[2:4]} {digits[4:6]}"


def _html_to_plain_text(html_str: str) -> str:
    """KCSC 본문 HTML에서 검색용 텍스트를 추출 (태그 제거 + 줄바꿈 보존)."""
    if not html_str:
        return ""
    text = re.sub(r"(?i)<br\s*/?>", "\n", html_str)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", text)
    text = _TAG_RE.sub(" ", text)
    text = unescape(text)
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return _NL_RE.sub("\n\n", "\n".join(lines)).strip()


def _resolve_api_key() -> str:
    """환경변수 → 로컬 .env → 터미널 마스킹 입력 순으로 API 키 획득."""
    if load_dotenv is not None:
        env_path = ROOT_DIR / ".env"
        if env_path.is_file():
            load_dotenv(env_path, override=False)

    key = (os.environ.get("KCSC_API_KEY") or "").strip()
    if key:
        return key

    print("ℹ️ 환경변수(KCSC_API_KEY)가 설정되어 있지 않습니다.")
    print("   인증키는 파일에 저장되지 않고 이번 동기화 메모리에서만 사용됩니다.")
    entered = getpass.getpass("KCSC Open API 인증키 입력 (화면 미표시): ").strip()
    if not entered:
        raise SystemExit("❌ 인증키가 입력되지 않아 동기화를 중단합니다.")
    return entered


def _unwrap_kcsc_payload(data: Any) -> dict[str, Any] | None:
    """KCSC API 응답이 [{...}] 배열 또는 {...} 객체 어느 쪽이든 dict로 언패킹."""
    if isinstance(data, list) and data and isinstance(data[0], dict):
        return data[0]
    if isinstance(data, dict):
        return data
    return None


def _has_valid_kds_body(obj: dict[str, Any]) -> bool:
    """실제 기준 본문(code/name/실제 제목·본문이 있는 list)이 포함되어 있는지 검증."""
    if obj.get("code") or obj.get("name") or obj.get("fullCode"):
        return True
    raw_list = obj.get("list") or obj.get("List") or []
    return any(
        isinstance(it, dict) and (it.get("title") or it.get("contents") or it.get("label"))
        for it in raw_list
    )


def _fetch_kcsc_code_viewer(code_type: str, digits: str, api_key: str, timeout: int = 25) -> dict[str, Any]:
    """KCSC Open API CodeViewer 호출 (배열 응답 언패킹 + URL 인코딩 키 자동 대응)."""
    key_variants = [api_key]
    unquoted = unquote(api_key)
    if unquoted != api_key:
        key_variants.append(unquoted)

    urls = [
        f"https://kcsc.re.kr/OpenApi/CodeViewer/{code_type}/{digits}",
        f"https://www.kcsc.re.kr/OpenApi/CodeViewer/{code_type}/{digits}",
    ]
    headers = {"Accept": "application/json", "User-Agent": "dwenc-str-pl-kds-sync/1.0"}
    last_err: Exception | None = None

    for key_try in key_variants:
        for url in urls:
            try:
                resp = requests.get(url, params={"key": key_try}, headers=headers, timeout=timeout)
                resp.raise_for_status()
                raw_json = resp.json()
                obj = _unwrap_kcsc_payload(raw_json)
                if obj is not None and _has_valid_kds_body(obj):
                    return obj
                msg = (obj or {}).get("message") or (obj or {}).get("Message") or "빈 응답(인증키 또는 코드 확인 필요)"
                last_err = RuntimeError(str(msg))
            except Exception as exc:
                last_err = exc

    raise RuntimeError(f"{_format_full_code(code_type, digits)} 조회 실패: {last_err}")


def _extract_sections(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """KCSC 응답의 list 항목을 오프라인 검색·열람용 표준 구조로 정규화."""
    raw_list = payload.get("list") or payload.get("List") or []
    sections: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            continue
        html_body = str(item.get("contents") or item.get("Contents") or "")
        sections.append(
            {
                "no": item.get("no", idx + 1),
                "sort": item.get("sort", idx + 1),
                "level": int(item.get("level") or 1),
                "label": str(item.get("label") or "").strip(),
                "title": str(item.get("title") or "").strip(),
                "contents_html": html_body,
                "plain_text": _html_to_plain_text(html_body),
            }
        )
    return sections


def _load_existing_meta(doc_path: Path) -> tuple[str, str]:
    if not doc_path.is_file():
        return "", ""
    try:
        old = json.loads(doc_path.read_text(encoding="utf-8"))
        return str(old.get("version") or ""), str(old.get("update_date") or "")
    except Exception:
        return "", ""


def sync_codes(code_specs: list[str], api_key: str) -> int:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    synced_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 기존 index.json이 있으면 병합(부분 코드 동기화 시 기존 다른 기준 보존)
    index_path = CACHE_DIR / "index.json"
    existing_index: dict[str, dict[str, Any]] = {}
    if index_path.is_file():
        try:
            old_idx = json.loads(index_path.read_text(encoding="utf-8"))
            for item in old_idx.get("documents", []):
                key_id = f"{item.get('code_type', 'KDS')}_{item.get('code', '')}"
                existing_index[key_id] = item
        except Exception:
            pass

    ok_count = 0
    fail_count = 0

    for raw_code in code_specs:
        code_type, digits = _normalize_code(raw_code)
        full_code = _format_full_code(code_type, digits)
        doc_filename = f"{code_type}_{digits}.json"
        doc_path = CACHE_DIR / doc_filename
        old_ver, old_upd = _load_existing_meta(doc_path)

        print(f"🔄 {full_code} 조회 중...", end=" ", flush=True)
        try:
            payload = _fetch_kcsc_code_viewer(code_type, digits, api_key)
            sections = _extract_sections(payload)
            name = str(payload.get("name") or payload.get("Name") or "").strip()
            version = str(payload.get("version") or payload.get("Version") or "").strip()
            update_date = str(payload.get("updateDate") or payload.get("UpdateDate") or "").strip()

            doc_obj = {
                "code_type": code_type,
                "code": digits,
                "full_code": full_code,
                "kcsc_internal_code": str(payload.get("fullCode") or "").strip(),
                "name": name,
                "version": version,
                "update_date": update_date,
                "synced_at": synced_at,
                "source": "국가건설기준센터(KCSC) Open API (CodeViewer)",
                "section_count": len(sections),
                "sections": sections,
            }
            doc_path.write_text(json.dumps(doc_obj, ensure_ascii=False, indent=2), encoding="utf-8")

            status_note = "신규" if not old_ver and not old_upd else (
                f"개정 감지 ({old_ver or old_upd} → {version or update_date})"
                if (old_ver != version or old_upd != update_date)
                else "최신 동일"
            )
            print(f"✅ 완료 ({name} | v.{version or '-'} | {len(sections)}개 항목 | {status_note})")

            existing_index[f"{code_type}_{digits}"] = {
                "code_type": code_type,
                "code": digits,
                "full_code": doc_obj["full_code"],
                "name": name,
                "version": version,
                "update_date": update_date,
                "synced_at": synced_at,
                "section_count": len(sections),
                "file": doc_filename,
            }
            ok_count += 1
        except Exception as exc:
            print(f"❌ 실패 ({exc})")
            fail_count += 1

    # 인덱스 정렬 저장
    docs_sorted = sorted(existing_index.values(), key=lambda x: (x.get("code_type", ""), x.get("code", "")))
    index_payload = {
        "updated_at": synced_at,
        "source": "국가건설기준센터(KCSC) Open API",
        "count": len(docs_sorted),
        "documents": docs_sorted,
    }
    index_path.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("-" * 68)
    print(f"📦 동기화 완료: 성공 {ok_count}건 / 실패 {fail_count}건")
    print(f"📁 저장 경로: {CACHE_DIR}")
    return 0 if fail_count == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="국가건설기준센터(KCSC) Open API로 오프라인 KDS 캐시(data/kds_cache/)를 동기화합니다."
    )
    parser.add_argument(
        "--codes",
        nargs="+",
        help="동기화할 6자리 코드 목록 (예: --codes 142020 142022 142050). 생략 시 핵심 KDS 7종 동기화",
    )
    args = parser.parse_args()

    target_codes = args.codes if args.codes else [c for c, _ in DEFAULT_KDS_CODES]
    api_key = _resolve_api_key()
    return sync_codes(target_codes, api_key)


if __name__ == "__main__":
    sys.exit(main())
