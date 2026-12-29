"""DAEWOO E&C 건축구조 기술지원 통합 플랫폼 — 메인 진입점.

레이아웃 구조:
- 1열 (가장 좌측 st.sidebar, 236px 순백 레일): 오직 '모듈 변경' 네비게이션 및 화면 잠금만 배치
- 2열 (모듈 내부 좌측 패널): 해당 모듈의 '기본정보 · 공통조건 입력' 전용 화이트 패널
- 3열 (우측 메인 영역): 도트 그리드 캔버스 위 구조검토 테이블 · SVG/차트 도식 · 보고서 출력 화면
"""
# Streamlit Cloud entrypoint sync: 2026-12-29 (타워크레인 지내력기초·비정형 CAD·수식 엑셀·1.2D+1.6TC 표기 반영)

import streamlit as st

st.set_page_config(
    page_title="DAEWOO E&C 건축구조 기술지원 플랫폼",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded",
)

from core.auth import lock_platform_session, require_authentication  # noqa: E402
from core.home import render_home  # noqa: E402
from core.theme import inject_platform_css  # noqa: E402
from modules.registry import ACTIVE_MODULES, get_module_by_id  # noqa: E402

inject_platform_css()
require_authentication()

if "active_module" not in st.session_state:
    st.session_state.active_module = "home"
if "precision_unlocked" not in st.session_state:
    st.session_state.precision_unlocked = False
if "excel_export_unlocked" not in st.session_state:
    st.session_state.excel_export_unlocked = False

# =============================================================================
# 1열 (가장 좌측): 모듈 변경 전용 슬림 레일 (입력 폼 일체 혼합 없음!)
# =============================================================================
with st.sidebar:
    st.markdown(
        '<div class="dw-sidebar-brand">'
        '<div class="dw-brand-lockup">'
        '<svg width="24" height="24" viewBox="0 0 28 28" fill="none" aria-hidden="true">'
        '<circle cx="14" cy="14" r="13" fill="#0A4F4D"/>'
        '<path d="M9 19V9h5.2c3.2 0 5.3 1.95 5.3 5s-2.1 5-5.3 5H9zm2.6-2.2h2.45c1.72 0 2.78-1.02 2.78-2.8s-1.06-2.8-2.78-2.8H11.6v5.6z" fill="#FFFFFF"/>'
        '</svg>'
        '<div>'
        '<div class="brand-title">DAEWOO E&amp;C</div>'
        '<div class="brand-sub">건축구조 기술지원 플랫폼</div>'
        '</div>'
        '</div>'
        '</div>'
        '<div class="dw-nav-group-label">MAIN</div>',
        unsafe_allow_html=True,
    )

    is_home = st.session_state.active_module == "home"
    if st.button(
        "🏠 플랫폼 홈",
        key="nav_home",
        type="primary" if is_home else "secondary",
        width="stretch",
    ):
        st.session_state.active_module = "home"
        st.rerun()

    st.markdown('<div class="dw-nav-group-label" style="margin-top:0.75rem;">MODULES</div>', unsafe_allow_html=True)
    for mod in ACTIVE_MODULES:
        is_active = st.session_state.active_module == mod.id
        if st.button(
            f"{mod.icon} {mod.short_name}",
            key=f"nav_{mod.id}",
            type="primary" if is_active else "secondary",
            width="stretch",
        ):
            st.session_state.active_module = mod.id
            st.rerun()

    st.markdown('<div style="margin-top:1.8rem;"></div>', unsafe_allow_html=True)
    if st.button("🔒 화면 잠금", key="platform_logout_btn", width="stretch"):
        lock_platform_session()
        st.rerun()
    st.markdown('<div class="dw-sidebar-footer">© ㈜대우건설 건축기술팀</div>', unsafe_allow_html=True)

# =============================================================================
# 선택된 화면 렌더링
# =============================================================================
active_id = st.session_state.active_module
if active_id == "home":
    render_home()
else:
    mod = get_module_by_id(active_id)
    if mod is None:
        st.session_state.active_module = "home"
        render_home()
    else:
        render_fn = mod.render_loader()
        render_fn()
