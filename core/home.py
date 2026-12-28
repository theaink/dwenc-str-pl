"""플랫폼 홈 대시보드 — 픽토그램(SVG) + 1~2줄 간결 요약 런처."""

import streamlit as st
from core.theme import render_topbar
from modules.registry import ACTIVE_MODULES, UPCOMING_MODULES


def _compact_html(raw: str) -> str:
    """CommonMark 4칸 들여쓰기 코드블록 오인식 방지."""
    return "\n".join(line.strip() for line in raw.splitlines() if line.strip())


def render_home() -> None:
    st.markdown('<div class="dw-home-wrap">', unsafe_allow_html=True)

    render_topbar(
        badge_text="DAEWOO E&C 기술지원 통합 플랫폼",
        status_text=f"운영 모듈 {len(ACTIVE_MODULES)}종 · 확장 예정 {len(UPCOMING_MODULES)}종",
    )

    st.markdown(
        _compact_html(
            f"""
            <div class="dw-hero-compact">
                <div>
                    <div class="dw-hero-brand-row">
                        <svg width="22" height="22" viewBox="0 0 28 28" fill="none" aria-hidden="true">
                            <circle cx="14" cy="14" r="13" fill="#0A4F4D"/>
                            <path d="M9 19V9h5.2c3.2 0 5.3 1.95 5.3 5s-2.1 5-5.3 5H9zm2.6-2.2h2.45c1.72 0 2.78-1.02 2.78-2.8s-1.06-2.8-2.78-2.8H11.6v5.6z" fill="#FFFFFF"/>
                        </svg>
                        <span class="dw-hero-wordmark">DAEWOO E&amp;C · STRUCTURAL CODE</span>
                    </div>
                    <h2>건축구조 기술지원 통합 플랫폼</h2>
                    <p>현장 구조검토 모듈을 선택해 KDS 기준 자동 검토와 기술검토 의견서를 즉시 출력하세요.</p>
                </div>
                <div class="dw-hero-stats">
                    <div class="dw-hero-stat">
                        <div class="num">{len(ACTIVE_MODULES)}</div>
                        <div class="lbl">운영 모듈</div>
                    </div>
                    <div class="dw-hero-stat">
                        <div class="num">1,422</div>
                        <div class="lbl">장비 DB</div>
                    </div>
                    <div class="dw-hero-stat">
                        <div class="num">{len(UPCOMING_MODULES)}</div>
                        <div class="lbl">확장 예정</div>
                    </div>
                </div>
            </div>
            """
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="dw-section-card" style="margin-bottom:0.7rem;">'
        '<div class="dw-section-header">'
        '<div class="dw-section-title"><span class="dw-accent-bar"></span>구조검토 시스템 선택</div>'
        '<span class="dw-pill-blue">클릭 시 즉시 실행</span>'
        '</div></div>',
        unsafe_allow_html=True,
    )

    cols = st.columns(2, gap="medium")
    for idx, mod in enumerate(ACTIVE_MODULES):
        with cols[idx % 2]:
            tags_html = "".join(f'<span class="dw-mod-tag">{t}</span>' for t in mod.kds_refs)
            picto = _compact_html(mod.pictogram_svg)
            st.markdown(
                _compact_html(
                    f"""
                    <div class="dw-picto-card">
                        <div class="dw-picto-thumb">{picto}</div>
                        <div class="dw-picto-body">
                            <div class="dw-mod-head">
                                <div class="dw-mod-title">{mod.name}</div>
                                <span class="dw-badge-live">● 운영중</span>
                            </div>
                            <div class="dw-mod-desc-short">{mod.summary}</div>
                            <div class="dw-mod-tags">{tags_html}</div>
                        </div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )
            if st.button(
                f"{mod.short_name} 시작하기 →",
                key=f"launch_{mod.id}",
                type="primary",
                width="stretch",
            ):
                st.session_state.active_module = mod.id
                st.rerun()

    st.markdown('<div style="height:0.9rem;"></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="dw-section-card" style="margin-bottom:0.7rem;">'
        '<div class="dw-section-header">'
        '<div class="dw-section-title"><span class="dw-accent-bar"></span>추가 예정 모듈 (로드맵)</div>'
        '<span class="dw-pill-blue">순차 탑재 예정</span>'
        '</div></div>',
        unsafe_allow_html=True,
    )

    u_cols = st.columns(min(max(len(UPCOMING_MODULES), 1), 3), gap="medium")
    for idx, up in enumerate(UPCOMING_MODULES):
        with u_cols[idx % len(u_cols)]:
            tags_html = "".join(f'<span class="dw-mod-tag">{t}</span>' for t in up["tags"])
            picto = _compact_html(up["pictogram_svg"])
            st.markdown(
                _compact_html(
                    f"""
                    <div class="dw-picto-card upcoming">
                        <div class="dw-picto-thumb">{picto}</div>
                        <div class="dw-picto-body">
                            <div class="dw-mod-head">
                                <div class="dw-mod-title" style="font-size:0.97rem; color:var(--color-text-secondary);">{up['name']}</div>
                                <span class="dw-badge-soon">예정</span>
                            </div>
                            <div class="dw-mod-desc-short" style="font-size:0.81rem; margin-bottom:0.35rem;">{up['summary']}</div>
                            <div class="dw-mod-tags">{tags_html}</div>
                        </div>
                    </div>
                    """
                ),
                unsafe_allow_html=True,
            )

    st.markdown("</div>", unsafe_allow_html=True)
