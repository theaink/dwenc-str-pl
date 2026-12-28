"""폐쇄망·오프라인 전용 로컬 KDS 공식 기준 로더 및 Streamlit 원문 뷰어.

- 외부 네트워크/API 호출 0회: `data/kds_cache/`에 동기화된 JSON 파일만 읽기 전용으로 로드합니다.
- 개발·검증 시 Python에서 직접 조항 검색(`search_kds_clauses`) 및 앱 UI 원문 열람(`render_kds_reference_viewer`) 공용.
"""

from __future__ import annotations

from html import escape
import json
from pathlib import Path
import re
from typing import Any

import streamlit as st

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "kds_cache"
INDEX_PATH = CACHE_DIR / "index.json"

_SCRIPT_OR_FRAME_RE = re.compile(r"(?is)<(script|style|iframe|object|embed)\b.*?</\1>")
_EVENT_ATTR_RE = re.compile(r"(?i)\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)")
_EXTERNAL_IMG_RE = re.compile(r"(?i)<img\b[^>]*src\s*=\s*[\"']https?://[^\"']+[\"'][^>]*>")


def _sanitize_kds_html(raw_html: str) -> str:
    """오프라인 표시 안전성을 위해 스크립트/외부 원격 이미지를 정리."""
    if not raw_html:
        return ""
    cleaned = _SCRIPT_OR_FRAME_RE.sub("", raw_html)
    cleaned = _EVENT_ATTR_RE.sub("", cleaned)
    # 폐쇄망 환경에서 깨지는 원격 이미지 링크는 안내 텍스트로 대체
    cleaned = _EXTERNAL_IMG_RE.sub(
        '<span style="display:inline-block; padding:2px 8px; border-radius:4px; '
        'background:var(--color-bg-muted,#eef1f5); color:var(--color-text-muted,#6b7280); '
        'font-size:0.76rem;">[기준 도표/수식 이미지 — KCSC 원문 참조]</span>',
        cleaned,
    )
    return cleaned


def _format_display_code(code_type: str, code: str) -> str:
    """('KDS', '142050') → 'KDS 14 20 50' 표시용 포맷."""
    ctype = "KCS" if str(code_type or "").upper().startswith("KCS") else "KDS"
    digits = re.sub(r"\D", "", str(code or ""))
    if len(digits) == 6:
        return f"{ctype} {digits[0:2]} {digits[2:4]} {digits[4:6]}"
    return f"{ctype} {code}".strip()


def list_cached_kds() -> list[dict[str, Any]]:
    """로컬 `data/kds_cache/index.json`에 동기화된 기준 메타 목록 반환."""
    if not INDEX_PATH.is_file():
        return []
    try:
        data = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        docs = data.get("documents", [])
        return [d for d in docs if isinstance(d, dict)]
    except Exception:
        return []


def load_kds_document(code: str, code_type: str = "KDS") -> dict[str, Any] | None:
    """특정 6자리 KDS/KCS 코드의 로컬 JSON 전문 로드."""
    digits = re.sub(r"\D", "", str(code or ""))
    if len(digits) != 6:
        return None
    ctype = "KCS" if str(code_type or "").upper().startswith("KCS") else "KDS"
    doc_path = CACHE_DIR / f"{ctype}_{digits}.json"
    if not doc_path.is_file():
        return None
    try:
        return json.loads(doc_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def search_kds_clauses(
    query: str,
    codes: list[str] | None = None,
    max_results: int = 30,
) -> list[dict[str, Any]]:
    """오프라인 로컬 KDS 캐시에서 키워드로 조항 본문 검색."""
    q = (query or "").strip().lower()
    if not q:
        return []

    target_digits = {re.sub(r"\D", "", c) for c in codes} if codes else None
    results: list[dict[str, Any]] = []

    for meta in list_cached_kds():
        code = str(meta.get("code") or "")
        ctype = str(meta.get("code_type") or "KDS")
        if target_digits is not None and code not in target_digits:
            continue
        doc = load_kds_document(code, ctype)
        if not doc:
            continue
        for sec in doc.get("sections", []):
            title = str(sec.get("title") or "")
            label = str(sec.get("label") or "")
            plain = str(sec.get("plain_text") or "")
            haystack = f"{label} {title}\n{plain}".lower()
            if q in haystack:
                results.append(
                    {
                        "full_code": doc.get("full_code", f"{ctype} {code}"),
                        "doc_name": doc.get("name", ""),
                        "version": doc.get("version", ""),
                        "label": label,
                        "title": title,
                        "plain_text": plain,
                        "contents_html": sec.get("contents_html", ""),
                    }
                )
                if len(results) >= max_results:
                    return results
    return results


def render_kds_reference_viewer(
    default_codes: list[str] | None = None,
    key_prefix: str = "kds_ref",
) -> None:
    """폐쇄망 호환 KDS 공식 원문 검색 · 열람 컴포넌트 (Streamlit 공용)."""
    docs = list_cached_kds()
    st.markdown(
        '<div class="dw-section-card" style="margin-top:0.9rem; margin-bottom:0.65rem;">'
        '<div class="dw-section-header">'
        '<div class="dw-section-title">📚 국가건설기준(KDS) 공식 원문 조회 (오프라인 로컬 캐시)</div>'
        '<span class="dw-pill-blue">폐쇄망 100% 호환 · 외부 통신 없음</span>'
        "</div></div>",
        unsafe_allow_html=True,
    )

    if not docs:
        st.markdown(
            '<div style="background:var(--color-bg-surface,#ffffff); border:1px solid var(--color-border-default,#e5e7eb); '
            'border-left:4px solid var(--color-brand-primary,#0a4f4d); border-radius:var(--radius-xl,12px); '
            'padding:0.95rem 1.15rem; font-size:0.84rem; color:var(--color-text-body,#1f2937); line-height:1.55;">'
            '<b>ℹ️ 아직 동기화된 KDS 로컬 캐시가 없습니다.</b><br/>'
            '인터넷 연결 PC 터미널에서 <code>python tools/sync_kds_cache.py</code>를 1회 실행해 '
            '<code>data/kds_cache/</code>를 생성하면, 이후 폐쇄망에서도 공식 KDS 원문 조항과 개정일자를 바로 열람할 수 있습니다.'
            "</div>",
            unsafe_allow_html=True,
        )
        return

    # 모듈 관련 코드를 상단에 우선 정렬
    priority_set = [re.sub(r"\D", "", c) for c in (default_codes or [])]
    docs_sorted = sorted(
        docs,
        key=lambda d: (
            0 if str(d.get("code")) in priority_set else 1,
            priority_set.index(str(d.get("code"))) if str(d.get("code")) in priority_set else 999,
            str(d.get("code") or ""),
        ),
    )

    c_sel, c_q = st.columns([1.45, 1.0], gap="small")
    with c_sel:
        selected_idx = st.selectbox(
            "조회할 KDS 기준 선택",
            options=list(range(len(docs_sorted))),
            format_func=lambda i: (
                f"{_format_display_code(docs_sorted[i].get('code_type', 'KDS'), docs_sorted[i].get('code', ''))} "
                f"— {docs_sorted[i].get('name', '')} "
                f"(v.{docs_sorted[i].get('version') or '-'})"
            ),
            key=f"{key_prefix}_doc_select",
        )
    with c_q:
        keyword = st.text_input(
            "조항 본문 키워드 필터",
            placeholder="예: 수축, 1,800, 펀칭, 정착길이, 허용변위",
            key=f"{key_prefix}_keyword",
        ).strip()

    sel_meta = docs_sorted[selected_idx]
    doc = load_kds_document(str(sel_meta.get("code") or ""), str(sel_meta.get("code_type") or "KDS"))
    if not doc:
        st.warning("선택한 KDS 로컬 캐시 파일을 읽을 수 없습니다.")
        return

    disp_code = _format_display_code(str(doc.get("code_type") or "KDS"), str(doc.get("code") or ""))
    upd_raw = str(doc.get("update_date") or "-")
    upd_disp = upd_raw.split("T")[0] if "T" in upd_raw else upd_raw
    st.markdown(
        f'<div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; '
        f'background:var(--color-bg-subtle,#f8f9fa); border:1px solid var(--color-border-default,#e5e7eb); '
        f'border-radius:var(--radius-md,8px); padding:0.5rem 0.85rem; margin-bottom:0.6rem; font-size:0.79rem; '
        f'color:var(--color-text-secondary,#4b5563);">'
        f'<span><b style="color:var(--color-brand-primary,#0a4f4d);">{escape(disp_code)}</b> '
        f'{escape(str(doc.get("name") or ""))}</span>'
        f'<span>버전: <b>{escape(str(doc.get("version") or "-"))}</b> · '
        f'개정/수정일: <b>{escape(upd_disp)}</b> · '
        f'동기화: {escape(str(doc.get("synced_at") or "-"))}</span>'
        f"</div>",
        unsafe_allow_html=True,
    )

    sections = doc.get("sections", [])
    if keyword:
        q_low = keyword.lower()
        filtered = [
            s
            for s in sections
            if q_low in f"{s.get('label', '')} {s.get('title', '')}\n{s.get('plain_text', '')}".lower()
        ]
        st.caption(f"🔍 `{keyword}` 검색 결과: **{len(filtered)}개** 조항 (전체 {len(sections)}개 중)")
    else:
        filtered = sections
        st.caption(f"📑 전체 **{len(sections)}개** 목차 (상위 40개 표시 — 키워드 입력 시 즉시 필터링)")

    display_sections = filtered[:40]
    if not display_sections:
        st.info(f"`{keyword}`와 일치하는 조항이 없습니다. 다른 키워드를 입력하거나 기준을 변경해 보세요.")
        return

    for sec in display_sections:
        lbl = str(sec.get("label") or "").strip()
        title = str(sec.get("title") or "").strip()
        heading = f"{lbl} {title}".strip() or "조항 상세"
        body_html = _sanitize_kds_html(str(sec.get("contents_html") or ""))
        plain_txt = str(sec.get("plain_text") or "").strip()
        with st.expander(heading, expanded=bool(keyword) and len(display_sections) <= 5):
            if body_html.strip():
                st.markdown(
                    f'<div style="font-size:0.84rem; line-height:1.65; color:var(--color-text-body,#1f2937);">'
                    f"{body_html}</div>",
                    unsafe_allow_html=True,
                )
            elif plain_txt:
                st.markdown(plain_txt)
            else:
                st.caption("(상위 목차 헤더 — 하위 세부 조항을 확인하세요)")
