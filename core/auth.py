"""사내 공용 접근 인증 게이트 & 관리자 보안코드 검증 모듈."""

import os
import streamlit as st

ACCESS_CODE = os.environ.get("APP_ACCESS_CODE", "2788")
ADMIN_SECURITY_CODE = os.environ.get(
    "EXCEL_SECURITY_CODE",
    os.environ.get("ADMIN_PRECISION_CODE", "ekaekd"),
)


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
        .block-container {
            max-width: 470px !important;
            padding-top: 5.5rem !important;
        }
        .dw-auth-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 16px;
            padding: 2rem 1.85rem 1.45rem 1.85rem;
            box-shadow: 0 12px 30px rgba(15, 23, 42, 0.07);
            text-align: center;
            margin-bottom: 1rem;
        }
        .dw-auth-brand {
            font-size: 1.8rem;
            font-weight: 900;
            color: #137fec;
            letter-spacing: -0.05em;
            font-style: italic;
            margin-bottom: 0.35rem;
        }
        .dw-auth-title {
            font-size: 1.15rem;
            font-weight: 800;
            color: #111418;
            margin-bottom: 0.4rem;
        }
        .dw-auth-sub {
            font-size: 0.83rem;
            color: #617589;
            margin-bottom: 0.95rem;
            line-height: 1.5;
        }
        .dw-auth-badge {
            display: inline-block;
            background: #eff6ff;
            color: #1d4ed8;
            border: 1px solid #bfdbfe;
            border-radius: 999px;
            padding: 0.24rem 0.8rem;
            font-size: 0.74rem;
            font-weight: 700;
        }
    </style>
    <div class="dw-auth-card">
        <div class="dw-auth-brand">DAEWOO E&C</div>
        <div class="dw-auth-title">건축구조 기술지원 통합 플랫폼</div>
        <div class="dw-auth-sub">RC 보 이어치기 · 골조 건설장비 운행 검토 · 현장 구조지원 모듈<br/>접속을 위해 사내 공용 접근 코드를 입력해 주세요.</div>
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
        submitted = st.form_submit_button("🔓 플랫폼 접속하기", type="primary", use_container_width=True)
        if submitted:
            if input_code.strip() == ACCESS_CODE:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("접근 코드가 일치하지 않습니다. 사내 공용 접근 코드를 다시 확인해 주세요.")

    st.markdown(
        '<div style="text-align:center; font-size:11.5px; color:#94a3b8; margin-top:1.25rem; font-weight:600;">'
        '© (주)대우건설 건축기술팀 · 사내 기술지원 표준화 플랫폼'
        '</div>',
        unsafe_allow_html=True,
    )
    st.stop()


def verify_admin_security_code(code: str) -> bool:
    """보안코드 검증 (엑셀 계산서 다운로드 및 정밀모드 공용)."""
    return (code or "").strip() == ADMIN_SECURITY_CODE
