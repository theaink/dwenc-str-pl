"""사내 공용 접근 인증 게이트 & 관리자(전문가) 보안코드 검증 모듈."""

import os
import streamlit as st

ACCESS_CODE = os.environ.get("APP_ACCESS_CODE", "2788")
ADMIN_SECURITY_CODE = os.environ.get(
    "EXCEL_SECURITY_CODE",
    os.environ.get("ADMIN_PRECISION_CODE", "ekaekd"),
)


def is_admin_unlocked() -> bool:
    """관리자/전문가 보안코드 해제 상태 단일 조회 (전 모듈 공용)."""
    return bool(
        st.session_state.get("precision_unlocked", False)
        or st.session_state.get("excel_export_unlocked", False)
    )


def unlock_admin_mode() -> None:
    """관리자/전문가 모드 일괄 활성화."""
    st.session_state.precision_unlocked = True
    st.session_state.excel_export_unlocked = True


def lock_admin_mode() -> None:
    """관리자/전문가 모드 일괄 잠금."""
    st.session_state.precision_unlocked = False
    st.session_state.excel_export_unlocked = False


def lock_platform_session() -> None:
    """플랫폼 화면 잠금 시 공용 인증 및 모든 관리자/전문가 권한 플래그를 완전 초기화."""
    st.session_state.authenticated = False
    lock_admin_mode()


def require_authentication() -> None:
    """미인증 시 로그인 화면 렌더링 후 실행 중단."""
    if st.session_state.get("authenticated", False):
        return

    st.markdown(
        """
    <style>
        [data-testid="stSidebar"], [data-testid="collapsedControl"] {
            display: none !important;
        }
        .stApp,
        [data-testid="stAppViewContainer"] {
            background-color: var(--color-bg-canvas, #f7f8f9) !important;
            background-image:
                radial-gradient(circle at 50% 42%, rgba(255, 255, 255, 0.92) 0%, rgba(247, 248, 249, 0.2) 48%, rgba(247, 248, 249, 0) 72%),
                radial-gradient(rgba(17, 24, 39, 0.07) 1px, transparent 1px) !important;
            background-size: 100% 100%, 16px 16px !important;
        }
        .block-container {
            max-width: 470px !important;
            padding-top: 5.5rem !important;
        }
        .dw-auth-card {
            background: var(--color-bg-surface, #ffffff);
            border: 1px solid var(--color-border-default, #e5e7eb);
            border-top: 3px solid var(--color-brand-primary, #0a4f4d);
            border-radius: var(--radius-xl, 12px);
            padding: 2.1rem 1.85rem 1.55rem 1.85rem;
            box-shadow: var(--shadow-prompt, 0 10px 28px -6px rgba(17, 24, 39, 0.08), 0 2px 6px rgba(17, 24, 39, 0.04));
            text-align: center;
            margin-bottom: 1rem;
        }
        .dw-auth-brand {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 9px;
            font-size: 1.55rem;
            font-weight: 800;
            color: var(--color-brand-primary, #0a4f4d);
            letter-spacing: -0.03em;
            margin-bottom: 0.45rem;
        }
        .dw-auth-title {
            font-size: 1.15rem;
            font-weight: 800;
            color: var(--color-text-primary, #111827);
            margin-bottom: 0.4rem;
            letter-spacing: -0.02em;
        }
        .dw-auth-sub {
            font-size: 0.83rem;
            color: var(--color-text-muted, #6b7280);
            margin-bottom: 1rem;
            line-height: 1.55;
        }
        .dw-auth-badge {
            display: inline-block;
            background: var(--color-brand-primary-soft, #e6f0ef);
            color: var(--color-brand-primary, #0a4f4d);
            border: 1px solid rgba(10, 79, 77, 0.22);
            border-radius: var(--radius-pill, 9999px);
            padding: 0.25rem 0.85rem;
            font-size: 0.74rem;
            font-weight: 700;
        }
        [data-testid="stForm"] {
            background: var(--color-bg-surface, #ffffff) !important;
            border: 1px solid var(--color-border-default, #e5e7eb) !important;
            border-radius: var(--radius-xl, 12px) !important;
            box-shadow: var(--shadow-xs, 0 1px 2px rgba(17, 24, 39, 0.05)) !important;
            padding: 1.15rem 1.25rem !important;
        }
        [data-testid="InputInstructions"],
        div[data-testid="InputInstructions"] {
            display: none !important;
            visibility: hidden !important;
        }
    </style>
    <div class="dw-auth-card">
        <div class="dw-auth-brand">
            <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
                <circle cx="14" cy="14" r="13" fill="#0A4F4D"/>
                <path d="M9 19V9h5.2c3.2 0 5.3 1.95 5.3 5s-2.1 5-5.3 5H9zm2.6-2.2h2.45c1.72 0 2.78-1.02 2.78-2.8s-1.06-2.8-2.78-2.8H11.6v5.6z" fill="#FFFFFF"/>
            </svg>
            <span>DAEWOO E&amp;C</span>
        </div>
        <div class="dw-auth-title">건축구조 기술지원 통합 플랫폼</div>
        <div class="dw-auth-sub">골조 건설장비 운행 · RC 보 이어치기 · 타워크레인 말뚝기초 검토<br/>접속을 위해 사내 공용 접근 코드를 입력해 주세요.</div>
        <span class="dw-auth-badge">🔒 사내 공용 접근 인증</span>
    </div>
    """,
        unsafe_allow_html=True,
    )

    with st.form("dw_platform_access_form", clear_on_submit=False):
        input_code = st.text_input(
            "공용 접근 코드",
            type="password",
            placeholder="접근 코드 입력 후 Enter 또는 접속하기 클릭",
            max_chars=24,
        )
        submitted = st.form_submit_button("🔓 플랫폼 접속하기", type="primary", width="stretch")
        if submitted:
            if input_code.strip() == ACCESS_CODE:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("접근 코드가 일치하지 않습니다. 사내 공용 접근 코드를 다시 확인해 주세요.")

    st.markdown(
        '<div style="text-align:center; font-size:11.5px; color:var(--color-text-tertiary, #8c959f); margin-top:1.25rem; font-weight:600;">'
        '© (주)대우건설 건축기술팀 · 사내 기술지원 표준화 플랫폼'
        '</div>',
        unsafe_allow_html=True,
    )
    st.stop()


def verify_admin_security_code(code: str) -> bool:
    """보안코드 검증 (엑셀 계산서 다운로드 · 정밀모드 · MIDAS 전문가모드 공용)."""
    return (code or "").strip() == ADMIN_SECURITY_CODE
