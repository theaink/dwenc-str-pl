"""DAEWOO E&C 건축구조 기술지원 통합 플랫폼 — 메인 진입점.

레이아웃 구조:
- 1열 (가장 좌측 st.sidebar, 210px 딥네이비 레일): 오직 '모듈 변경' 네비게이션만 배치
- 2열 (모듈 내부 좌측 패널): 해당 모듈의 '기본정보 · 공통조건 입력' 전용 화이트 패널
- 3열 (우측 메인 영역): 구조검토 테이블 · SVG 도식 · 보고서 출력 화면
"""

import streamlit as st

st.set_page_config(
    page_title="DAEWOO E&C 건축구조 기술지원 플랫폼",
    page_icon="🏗️",
    layout="wide",
    initial_sidebar_state="expanded",
)

import importlib
import core.theme as _theme_mod  # noqa: E402
import modules.registry as _reg_mod  # noqa: E402
import core.home as _home_mod  # noqa: E402
importlib.reload(_theme_mod)
importlib.reload(_reg_mod)
importlib.reload(_home_mod)
from core.auth import require_authentication  # noqa: E402
from core.home import render_home  # noqa: E402
from core.theme import inject_platform_css  # noqa: E402
from modules.registry import ACTIVE_MODULES, get_module_by_id  # noqa: E402

inject_platform_css()
require_authentication()

if "active_module" not in st.session_state:
    st.session_state.active_module = "home"
if "precision_unlocked" not in st.session_state:
    st.session_state.precision_unlocked = False

# =============================================================================
# 1열 (가장 좌측): 모듈 변경 전용 슬림 레일 (입력 폼 일체 혼합 없음!)
# =============================================================================
with st.sidebar:
    st.markdown(
        '<div class="dw-sidebar-brand">'
        '<div class="brand-title">DAEWOO E&amp;C</div>'
        '<div class="brand-sub">구조 기술지원 플랫폼</div>'
        '</div>'
        '<div class="dw-nav-group-label">MAIN</div>',
        unsafe_allow_html=True,
    )

    is_home = st.session_state.active_module == "home"
    if st.button(
        "🏠 플랫폼 홈",
        key="nav_home",
        type="primary" if is_home else "secondary",
        use_container_width=True,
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
            use_container_width=True,
        ):
            st.session_state.active_module = mod.id
            st.rerun()

    st.markdown('<div style="margin-top:1.8rem;"></div>', unsafe_allow_html=True)
    if st.button("🔒 화면 잠금", key="platform_logout_btn", use_container_width=True):
        st.session_state.authenticated = False
        st.session_state.precision_unlocked = False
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
