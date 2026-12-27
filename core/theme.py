"""DAEWOO E&C 건축구조 기술지원 통합 플랫폼 — 공통 디자인 시스템 & 2단 좌측 패널 CSS."""

import streamlit as st

PLATFORM_CSS = """
<style>
    /* 전체 기본 폰트 통일 (폐쇄망/현장 오프라인 렌더링 지연 방지를 위해 로컬 시스템 폰트 즉시 적용) */
    html, body, .stApp, h1, h2, h3, h4, button, input, textarea, label, p, li, td, th, svg text {
        font-family: 'Pretendard', 'Noto Sans KR', 'Malgun Gothic', '맑은 고딕', 'Apple SD Gothic Neo', sans-serif !important;
        font-variant-numeric: tabular-nums;
    }
    [data-testid="stIconMaterial"], .material-symbols-rounded, .material-symbols-outlined {
        font-family: 'Material Symbols Rounded', 'Material Symbols Outlined' !important;
    }
    .stApp {
        background-color: #eef1f6 !important;
        color: #0f172a !important;
    }
    /* 와이드 화면 전체 활용 */
    .block-container {
        max-width: 100% !important;
        padding: 1.6rem 1.8rem 2.6rem 1.8rem !important;
    }

    /* =====================================================================
       1열 (가장 좌측): 슬림 모듈 변경 전용 레일 (Deep Navy #0f1f38, 232px · 내부 여백 최소화)
       ===================================================================== */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0d1b30 0%, #132744 100%) !important;
        border-right: 1px solid #1e3a5f !important;
        min-width: 232px !important;
        max-width: 232px !important;
        width: 232px !important;
    }
    [data-testid="stSidebar"] > div:first-child,
    [data-testid="stSidebarContent"] {
        padding-top: 0rem !important;
        padding-left: 0rem !important;
        padding-right: 0rem !important;
    }
    [data-testid="stSidebarHeader"] {
        height: 1.9rem !important;
        min-height: 1.9rem !important;
        padding: 0.25rem 0.45rem 0 0.45rem !important;
        margin-bottom: 0 !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {
        padding: 0.15rem 0.62rem 1.8rem 0.62rem !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button {
        color: #94a3b8 !important;
    }
    .dw-sidebar-brand {
        padding: 0.45rem 0.35rem 0.8rem 0.35rem;
        border-bottom: 1px solid rgba(255, 255, 255, 0.10);
        margin-bottom: 0.7rem;
    }
    .dw-sidebar-brand .brand-title {
        font-size: 1.28rem;
        font-weight: 900;
        color: #38bdf8;
        letter-spacing: -0.04em;
        font-style: italic;
        line-height: 1.1;
        white-space: nowrap;
        margin: 0;
    }
    .dw-sidebar-brand .brand-sub {
        font-size: 10.5px;
        color: #94a3b8;
        font-weight: 700;
        margin-top: 4px;
        letter-spacing: 0.01em;
        white-space: nowrap;
    }
    .dw-nav-group-label {
        font-size: 0.68rem;
        font-weight: 800;
        color: #64748b;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        margin: 0.5rem 0 0.28rem 0.2rem;
    }
    /* 좌측 레일 내 비활성/활성 모듈 버튼 (좌우 여백 슬림화 + 줄바꿈 방지) */
    [data-testid="stSidebar"] [data-testid="stButton"] > button {
        width: 100% !important;
        padding-left: 0.55rem !important;
        padding-right: 0.55rem !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"] {
        background-color: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        color: #cbd5e1 !important;
        font-weight: 700 !important;
        font-size: 0.85rem !important;
        border-radius: 10px !important;
        padding: 0.5rem 0.55rem !important;
        transition: all 0.15s ease !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"] p {
        color: #cbd5e1 !important;
        font-size: 0.85rem !important;
        font-weight: 700 !important;
        white-space: nowrap !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"]:hover {
        background-color: rgba(56, 189, 248, 0.16) !important;
        border-color: #38bdf8 !important;
        color: #ffffff !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"]:hover p {
        color: #ffffff !important;
    }
    [data-testid="stSidebar"] button[kind="primary"] {
        background: linear-gradient(135deg, #137fec 0%, #0284c7 100%) !important;
        border: 1px solid #38bdf8 !important;
        color: #ffffff !important;
        font-weight: 800 !important;
        font-size: 0.85rem !important;
        border-radius: 10px !important;
        padding: 0.52rem 0.55rem !important;
        box-shadow: 0 4px 12px rgba(19, 127, 236, 0.35) !important;
    }
    [data-testid="stSidebar"] button[kind="primary"] p {
        color: #ffffff !important;
        font-size: 0.85rem !important;
        font-weight: 800 !important;
        white-space: nowrap !important;
    }
    .dw-sidebar-footer {
        margin-top: 1.1rem;
        padding-top: 0.75rem;
        border-top: 1px solid rgba(255, 255, 255, 0.10);
        font-size: 10.5px;
        color: #64748b;
        text-align: center;
        font-weight: 600;
    }

    /* =====================================================================
       2열 (좌측 서브패널): 모듈별 기본정보 · 공통조건 입력 전용 화이트 패널
       ===================================================================== */
    [data-testid="stVerticalBlockBorderWrapper"]:has(.dw-input-panel-head) {
        background: #ffffff !important;
        border: 1px solid #dbe2ea !important;
        border-radius: 14px !important;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04) !important;
        padding: 1.05rem 0.88rem 1.05rem 0.88rem !important;
    }
    .dw-input-panel-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding-top: 0.15rem;
        padding-bottom: 0.6rem;
        margin-bottom: 0.45rem;
        border-bottom: 2px solid #eff6ff;
        font-size: 0.9rem;
        font-weight: 900;
        color: #0f172a;
        letter-spacing: -0.02em;
        line-height: 1.3;
    }
    .dw-input-panel-tag {
        font-size: 0.68rem;
        font-weight: 800;
        color: #137fec;
        background: #eff6ff;
        border: 1px solid #bfdbfe;
        padding: 2px 7px;
        border-radius: 999px;
    }
    .dw-sidebar-sec-title {
        font-size: 0.81rem;
        font-weight: 800;
        color: #111418;
        padding: 0.44rem 0.68rem;
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-left: 4px solid #137fec;
        border-radius: 8px;
        margin: 0.55rem 0 0.35rem 0;
    }

    /* 상단 헤더 바 및 페이지 타이틀 */
    [data-testid="InputInstructions"],
    div[data-testid="InputInstructions"] {
        display: none !important;
        visibility: hidden !important;
    }
    .dw-topbar {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 0.72rem 1.3rem;
        margin-bottom: 1.0rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.03);
    }
    .dw-topbar-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 0.38rem 0.85rem;
        background-color: #137fec;
        color: #ffffff !important;
        font-size: 0.76rem;
        font-weight: 700;
        border-radius: 9px;
        box-shadow: 0 2px 6px rgba(19, 127, 236, 0.25);
    }
    .dw-topbar-right {
        display: flex;
        align-items: center;
        gap: 12px;
        font-size: 0.83rem;
        font-weight: 600;
        color: #111418;
    }
    .dw-page-header {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-end;
        justify-content: space-between;
        gap: 0.85rem;
        border-bottom: 1px solid #e2e8f0;
        padding-bottom: 0.85rem;
        margin-bottom: 1.05rem;
    }
    .dw-page-header h1 {
        color: #111418 !important;
        font-size: 1.68rem !important;
        font-weight: 900 !important;
        letter-spacing: -0.03em !important;
        line-height: 1.2 !important;
        margin: 0 !important;
    }
    .dw-page-header p {
        color: #617589 !important;
        font-size: 0.9rem !important;
        margin: 0.28rem 0 0 0 !important;
        font-weight: 500;
    }
    .dw-member-pill {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 0.42rem 0.9rem;
        font-size: 0.78rem;
        font-weight: 700;
        color: #334155;
        box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03);
    }

    /* =====================================================================
       플랫폼 홈: 심플 배너 & 픽토그램 모듈 카드
       ===================================================================== */
    .dw-home-wrap {
        max-width: 1320px;
        margin: 0 auto;
    }
    .dw-hero-compact {
        background: linear-gradient(135deg, #0f294a 0%, #137fec 100%);
        border-radius: 15px;
        padding: 1.35rem 1.8rem;
        color: #ffffff;
        margin-bottom: 1.2rem;
        box-shadow: 0 8px 22px rgba(19, 127, 236, 0.16);
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
    }
    .dw-hero-compact h2 {
        margin: 0 0 0.22rem 0 !important;
        font-size: 1.48rem !important;
        font-weight: 900 !important;
        color: #ffffff !important;
        letter-spacing: -0.03em;
    }
    .dw-hero-compact p {
        margin: 0 !important;
        font-size: 0.88rem !important;
        color: rgba(255, 255, 255, 0.88) !important;
    }
    .dw-hero-stats {
        display: flex;
        gap: 10px;
    }
    .dw-hero-stat {
        background: rgba(255, 255, 255, 0.14);
        border: 1px solid rgba(255, 255, 255, 0.24);
        border-radius: 11px;
        padding: 0.52rem 0.95rem;
        min-width: 96px;
        text-align: center;
    }
    .dw-hero-stat .num {
        font-size: 1.28rem;
        font-weight: 900;
        color: #ffffff;
        line-height: 1.1;
    }
    .dw-hero-stat .lbl {
        font-size: 0.7rem;
        color: rgba(255, 255, 255, 0.82);
        font-weight: 600;
        margin-top: 2px;
    }

    .dw-picto-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 14px;
        padding: 1.1rem 1.2rem;
        box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04);
        margin-bottom: 0.55rem;
        display: flex;
        align-items: center;
        gap: 1.05rem;
        min-height: 128px;
    }
    .dw-picto-card.upcoming {
        background: #fafbfc;
        border-style: dashed;
        border-color: #cbd5e1;
        min-height: 104px;
        padding: 0.9rem 1.05rem;
    }
    .dw-picto-thumb {
        width: 124px;
        height: 92px;
        flex-shrink: 0;
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 11px;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 4px;
    }
    .dw-picto-card.upcoming .dw-picto-thumb {
        width: 100px;
        height: 76px;
        background: #f1f5f9;
    }
    .dw-picto-body {
        flex: 1;
        min-width: 0;
    }
    .dw-mod-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 0.35rem;
    }
    .dw-mod-title {
        font-size: 1.08rem;
        font-weight: 800;
        color: #0f172a;
        letter-spacing: -0.02em;
    }
    .dw-mod-desc-short {
        font-size: 0.85rem;
        color: #475569;
        line-height: 1.48;
        margin-bottom: 0.45rem;
    }
    .dw-mod-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
    }
    .dw-mod-tag {
        background: #f1f5f9;
        color: #334155;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 1.5px 7px;
        font-size: 0.71rem;
        font-weight: 700;
    }
    .dw-badge-live {
        background: #dcfce7;
        color: #15803d;
        border: 1px solid #bbf7d0;
        border-radius: 999px;
        padding: 2.5px 9px;
        font-size: 0.71rem;
        font-weight: 800;
        white-space: nowrap;
    }
    .dw-badge-soon {
        background: #f1f5f9;
        color: #64748b;
        border: 1px solid #cbd5e1;
        border-radius: 999px;
        padding: 2.5px 9px;
        font-size: 0.71rem;
        font-weight: 700;
        white-space: nowrap;
    }

    /* 미니멀 1줄 슬림 헤더 (대안 2 톤) */
    .dw-slim-header {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        justify-content: space-between;
        gap: 0.75rem;
        padding-bottom: 0.55rem;
        margin-bottom: 0.65rem;
        border-bottom: 1.5px solid #0b1e3d;
    }
    .dw-slim-title {
        font-size: 1.32rem;
        font-weight: 900;
        color: #0b1e3d;
        letter-spacing: -0.03em;
        line-height: 1.2;
    }
    .dw-slim-sub {
        font-size: 0.78rem;
        font-weight: 600;
        color: #64748b;
        margin-left: 0.55rem;
    }
    .dw-slim-summary {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        gap: 0.5rem;
        font-size: 0.80rem;
        font-weight: 700;
        color: #334155;
    }
    .dw-sum-sep {
        color: #cbd5e1;
        font-weight: 400;
    }
    .dw-sum-ok { color: #15803d; font-weight: 800; }
    .dw-sum-warn { color: #b45309; font-weight: 800; }
    .dw-sum-ng { color: #dc2626; font-weight: 800; }

    /* 섹션 헤더 — 미니멀 화이트 1px 구분선 (대안 2 톤) */
    .dw-section-card {
        background: transparent;
        border-radius: 0;
        border: none;
        border-bottom: 1.5px solid #cbd5e1;
        box-shadow: none;
        overflow: visible;
        margin-top: 0.35rem;
        margin-bottom: 0.6rem;
    }
    .dw-section-header {
        padding: 0.25rem 0.1rem 0.42rem 0.1rem;
        border-bottom: none;
        background: transparent;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.6rem;
    }
    .dw-section-title {
        display: flex;
        align-items: center;
        gap: 8px;
        font-size: 0.96rem;
        font-weight: 800;
        color: #0f172a;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .dw-accent-bar {
        display: none;
    }
    .dw-step-badge {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        background-color: #0b1e3d;
        color: #ffffff;
        border: none;
        font-size: 0.70rem;
        font-weight: 800;
        letter-spacing: 0.03em;
        padding: 2px 8px;
        border-radius: 4px;
        line-height: 1.3;
        flex-shrink: 0;
    }
    .dw-pill-blue {
        background-color: transparent;
        color: #64748b;
        padding: 0;
        border-radius: 0;
        font-size: 0.76rem;
        font-weight: 600;
    }

    /* 보안코드 엑셀 잠금 카드 */
    .dw-lock-box {
        background: #fffbeb;
        border: 1px solid #fde68a;
        border-left: 4px solid #d97706;
        border-radius: 10px;
        padding: 0.9rem 1.15rem;
        margin: 0.5rem 0 0.8rem 0;
        color: #78350f;
        font-size: 0.85rem;
        line-height: 1.5;
    }
    .dw-unlock-box {
        background: #ecfdf5;
        border: 1px solid #a7f3d0;
        border-left: 4px solid #059669;
        border-radius: 10px;
        padding: 0.85rem 1.15rem;
        margin: 0.5rem 0 0.8rem 0;
        color: #065f46;
        font-size: 0.85rem;
        line-height: 1.5;
    }

    /* 입력·선택 컨트롤 전 레이어 순백색(#ffffff) 통일 — BaseWeb(구버전) & React-Aria(Streamlit 1.6x+) 100% 호환
       시각 규칙: 순백색(#ffffff) = 사용자가 직접 입력·선택하는 칸 / 연회색(#eef2f7) = 자동계산·비활성 칸 */
    [data-testid="stTextInput"] div[data-baseweb="input"],
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"],
    [data-testid="stTextArea"] div[data-baseweb="textarea"],
    [data-testid="stTextArea"] div:has(> textarea),
    [data-testid="stNumberInput"] [data-testid="stNumberInputContainer"],
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div,
    [data-testid="stSelectbox"] .react-aria-Group,
    [data-testid="stSelectbox"] div[role="group"],
    [data-testid="stMultiSelect"] div[data-baseweb="select"] > div,
    [data-testid="stMultiSelect"] .react-aria-Group,
    [data-testid="stMultiSelect"] div[role="group"] {
        background-color: #ffffff !important;
        background: #ffffff !important;
        border: 1.5px solid #94a3b8 !important;
        border-radius: 8px !important;
        font-size: 0.86rem !important;
        font-weight: 600 !important;
        color: #0f172a !important;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.05) !important;
        transition: border-color 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease !important;
    }
    [data-testid="stTextInput"] div[data-baseweb="base-input"],
    [data-testid="stTextInput"] input,
    [data-testid="stTextArea"] textarea,
    [data-testid="stNumberInput"] div[data-baseweb="input"],
    [data-testid="stNumberInput"] div[data-baseweb="base-input"],
    [data-testid="stNumberInput"] input,
    [data-testid="stSelectbox"] div[data-baseweb="select"] input,
    [data-testid="stSelectbox"] input,
    [data-testid="stMultiSelect"] input {
        background-color: transparent !important;
        background: transparent !important;
        color: #0f172a !important;
        font-weight: 600 !important;
    }
    [data-testid="stNumberInput"] div[data-baseweb="input"] {
        border: none !important;
        box-shadow: none !important;
    }
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepDown"],
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepUp"] {
        background-color: #ffffff !important;
        color: #334155 !important;
        border-left: 1px solid #e2e8f0 !important;
    }
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepDown"]:hover,
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepUp"]:hover {
        background-color: #f1f5f9 !important;
    }
    [data-testid="stTextInput"] div[data-baseweb="input"]:hover,
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"]:hover,
    [data-testid="stTextArea"] div[data-baseweb="textarea"]:hover,
    [data-testid="stTextArea"] div:has(> textarea):hover,
    [data-testid="stNumberInput"] [data-testid="stNumberInputContainer"]:hover,
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div:hover,
    [data-testid="stSelectbox"] .react-aria-Group:hover,
    [data-testid="stSelectbox"] div[role="group"]:hover,
    [data-testid="stMultiSelect"] div[data-baseweb="select"] > div:hover,
    [data-testid="stMultiSelect"] .react-aria-Group:hover,
    [data-testid="stMultiSelect"] div[role="group"]:hover {
        background-color: #ffffff !important;
        border-color: #137fec !important;
    }
    [data-testid="stTextInput"] div[data-baseweb="input"]:focus-within,
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"]:focus-within,
    [data-testid="stTextArea"] div[data-baseweb="textarea"]:focus-within,
    [data-testid="stTextArea"] div:has(> textarea):focus-within,
    [data-testid="stNumberInput"] [data-testid="stNumberInputContainer"]:focus-within,
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div:focus-within,
    [data-testid="stSelectbox"] .react-aria-Group:focus-within,
    [data-testid="stSelectbox"] .react-aria-Group[data-focus-within],
    [data-testid="stSelectbox"] div[role="group"]:focus-within,
    [data-testid="stMultiSelect"] div[data-baseweb="select"] > div:focus-within,
    [data-testid="stMultiSelect"] .react-aria-Group:focus-within,
    [data-testid="stMultiSelect"] div[role="group"]:focus-within {
        border-color: #137fec !important;
        background-color: #ffffff !important;
        box-shadow: 0 0 0 3px rgba(19, 127, 236, 0.18) !important;
    }
    /* 비활성(disabled) 입력칸만 연회색(#eef2f7)으로 자동 구분 */
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"]:has(input:disabled),
    [data-testid="stNumberInput"] [data-testid="stNumberInputContainer"]:has(input:disabled),
    [data-testid="stSelectbox"] .react-aria-Group:has(input:disabled),
    [data-testid="stSelectbox"] div[role="group"]:has(input:disabled) {
        background-color: #eef2f7 !important;
        background: #eef2f7 !important;
        border-color: #cbd5e1 !important;
    }
    .stNumberInput label, .stSelectbox label, .stTextInput label, .stRadio > label {
        color: #0f172a !important;
        font-weight: 800 !important;
        font-size: 0.82rem !important;
    }

    /* 메인 데이터 입력 표(st.data_editor / stDataFrame) — 회색 배경 위 선명한 흰색 카드 대비 */
    [data-testid="stDataFrame"] {
        background: #ffffff !important;
        border: 1.5px solid #cbd5e1 !important;
        border-radius: 8px !important;
        box-shadow: 0 1px 4px rgba(15, 23, 42, 0.06) !important;
        overflow: hidden !important;
    }

    /* STEP 1 · STEP 2 단일 네이티브 HTML <table> 커스텀 컴포넌트 래퍼 */
    [class*="st-key-dw_step1_table_wrap"],
    [class*="st-key-dw_step1_table_wrap"] [data-testid="stVerticalBlock"],
    [class*="st-key-dw_step2_table_wrap"],
    [class*="st-key-dw_step2_table_wrap"] [data-testid="stVerticalBlock"] {
        gap: 0 !important;
    }
    [class*="st-key-dw_step1_table_wrap"] [data-testid="stElementContainer"],
    [class*="st-key-dw_step2_table_wrap"] [data-testid="stElementContainer"] {
        margin-bottom: 0 !important;
    }
    [class*="st-key-dw_step1_table_wrap"] iframe,
    [class*="st-key-dw_step2_table_wrap"] iframe {
        display: block !important;
        width: 100% !important;
        border: none !important;
        margin: 0 !important;
    }

    /* STEP 3 내부 소분류 헤더 · 구분선 · 보조 박스 */
    .dw-subsec-hdr {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.6rem;
        background: #f4f7fb;
        border: 1px solid #dde6f0;
        border-left: 3.5px solid #334155;
        border-radius: 6px;
        padding: 0.42rem 0.80rem;
        margin-bottom: 0.55rem;
    }
    .dw-subsec-title {
        font-size: 0.84rem;
        font-weight: 800;
        color: #0f172a;
        letter-spacing: -0.01em;
    }
    .dw-subsec-divider {
        border: none;
        border-top: 1px dashed #cbd5e1;
        margin: 0.95rem 0 0.85rem 0;
    }
    .dw-subsec-box {
        background: #f8fafc;
        border: 1px solid #dbe3ee;
        border-radius: 8px;
        padding: 0.45rem 0.85rem;
        margin-bottom: 0.15rem;
    }

    /* STEP 3 구조계산서 양식 (beST / MIDAS 스타일 심플 테두리 · 등호/수치 열 정렬) */
    .dw-eng-fset {
        border: 1px solid #334155;
        border-radius: 2px;
        background: #ffffff;
        padding: 0.45rem 1.05rem 0.65rem 1.05rem;
        margin: 0.15rem 0 0.70rem 0;
    }
    .dw-eng-fset:last-child {
        margin-bottom: 0.15rem;
    }
    .dw-eng-legend {
        font-family: 'Pretendard', 'Malgun Gothic', '맑은 고딕', sans-serif;
        font-size: 0.88rem;
        font-weight: 800;
        color: #0f172a;
        padding: 0 6px;
        letter-spacing: -0.01em;
    }
    .dw-eng-sub {
        font-family: 'Pretendard', 'Malgun Gothic', '맑은 고딕', sans-serif;
        font-size: 0.83rem;
        font-weight: 700;
        color: #0f172a;
        margin: 0.50rem 0 0.12rem 0;
    }
    .dw-eng-sub.first {
        margin-top: 0.10rem;
    }
    table.dw-eng-tbl {
        border-collapse: collapse;
        margin: 0 0 0.15rem 1.0rem;
        width: auto;
        font-family: 'Consolas', 'D2Coding', 'SFMono-Regular', 'Pretendard', monospace;
        font-size: 0.82rem;
        font-variant-numeric: tabular-nums;
        line-height: 1.55;
        color: #111827;
    }
    table.dw-eng-tbl td {
        border: none !important;
        background: transparent !important;
        padding: 1px 0;
        vertical-align: baseline;
        white-space: nowrap;
    }
    table.dw-eng-tbl sub {
        font-size: 0.72em;
        line-height: 0;
    }
    table.dw-eng-tbl td.c-sym  { width: 58px; min-width: 58px; text-align: left; }
    table.dw-eng-tbl td.c-eq   { width: 20px; min-width: 20px; text-align: center; }
    table.dw-eng-tbl td.c-num  { width: 64px; min-width: 64px; text-align: right; font-weight: 600; }
    table.dw-eng-tbl td.c-unit { width: 68px; min-width: 68px; padding-left: 5px; text-align: left; }
    table.dw-eng-tbl td.c-cmp  { width: 36px; min-width: 36px; text-align: center; font-weight: 700; }
    table.dw-eng-tbl td.c-res  { padding-left: 12px; text-align: left; font-weight: 700; }
    table.dw-eng-tbl td.c-note { padding-left: 8px; text-align: left; color: #475569; font-family: 'Pretendard', 'Malgun Gothic', sans-serif; font-size: 0.79rem; }
    table.dw-eng-tbl tr.chk-ok td    { color: #1d4ed8; }
    table.dw-eng-tbl tr.chk-ng td    { color: #dc2626; }
    table.dw-eng-tbl tr.chk-warn td  { color: #b45309; }
    table.dw-eng-tbl tr.chk-muted td { color: #475569; }

    /* STEP 2 내부 신규 장비 추가 바 (공식 st-key 클래스 적용 — Streamlit 전 버전 100% 호환) */
    [class*="st-key-dw_add_bar"] {
        background: #f4f7fb !important;
        border: 1px solid #d5e0ec !important;
        border-radius: 8px !important;
        padding: 0.65rem 0.85rem 0.50rem 0.85rem !important;
        margin-bottom: 0.65rem !important;
        box-shadow: none !important;
    }

    /* STEP 0 · 1 · 2 · 3 각 단계 외곽 구분 박스 — 엑셀 셀 선택 느낌의 선명한 2px 블루 + 소프트 네온 글로우 */
    [class*="st-key-dw_step_box"] {
        background: #ffffff !important;
        border: 2px solid #3b82f6 !important;
        border-radius: 10px !important;
        padding: 0.90rem 1.05rem 1.0rem 1.05rem !important;
        margin-bottom: 0.95rem !important;
        box-shadow: 0 0 0 2.5px rgba(59, 130, 246, 0.16), 0 4px 12px rgba(19, 127, 236, 0.10) !important;
        transition: box-shadow 0.16s ease, border-color 0.16s ease !important;
    }
    /* STEP 박스 내 커스텀 HTML 블록의 기본 -1rem(-16px) 음수 마진 제거 → 하단 요소/테두리 겹침 방지 */
    [class*="st-key-dw_step_box"] [data-testid="stElementContainer"]:last-child [data-testid="stMarkdownContainer"],
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-subsec-hdr),
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-subsec-box),
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-eng-fset) {
        margin-bottom: 0 !important;
    }
    [class*="st-key-dw_step_box"]:hover {
        border-color: #137fec !important;
        box-shadow: 0 0 0 3.5px rgba(19, 127, 236, 0.22), 0 5px 14px rgba(19, 127, 236, 0.14) !important;
    }
    .dw-cond-strip-marker,
    .dw-add-bar-marker {
        font-size: 0.76rem;
        font-weight: 800;
        color: #0b1e3d;
        letter-spacing: -0.01em;
        margin-bottom: 0.22rem;
    }
    div[role="radiogroup"] label,
    div[role="radiogroup"] label p {
        font-size: 0.88rem !important;
        font-weight: 500 !important;
        line-height: 1.5 !important;
        color: #1e293b !important;
    }
    .main button[kind="primary"],
    section.stMain button[kind="primary"] {
        background-color: #137fec !important;
        border-color: #137fec !important;
        color: #ffffff !important;
        font-weight: 700 !important;
        border-radius: 10px !important;
        box-shadow: 0 4px 10px rgba(19, 127, 236, 0.22) !important;
        transition: all 0.15s ease !important;
    }
    .main button[kind="primary"]:hover,
    section.stMain button[kind="primary"]:hover {
        background-color: #0c6bce !important;
        border-color: #0c6bce !important;
    }

    /* 1단계 메인 탭 — 미니멀 밑줄형 (대안 2 톤) */
    [data-testid="stTabs"] [role="tablist"],
    [data-baseweb="tab-list"] {
        display: flex !important;
        width: 100% !important;
        gap: 20px !important;
        background: transparent !important;
        padding: 0 !important;
        border-radius: 0 !important;
        border: none !important;
        border-bottom: 1px solid #e2e8f0 !important;
        margin-top: 0.15rem !important;
        margin-bottom: 0.85rem !important;
        box-shadow: none !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"],
    [data-testid="stTabs"] [role="tab"] {
        flex: 0 1 auto !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        height: auto !important;
        min-height: 36px !important;
        border-radius: 0 !important;
        padding: 0.45rem 0.35rem 0.55rem 0.35rem !important;
        background: transparent !important;
        border: none !important;
        border-bottom: 2.5px solid transparent !important;
        color: #64748b !important;
        cursor: pointer !important;
        transition: color 0.15s ease, border-color 0.15s ease !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"] > :not(:first-child),
    [data-testid="stTabs"] [role="tab"] > :not(:first-child),
    [data-baseweb="tab-highlight"],
    [data-baseweb="tab-border"] {
        display: none !important;
        height: 0 !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"] p,
    [data-testid="stTabs"] [role="tab"] p {
        font-size: 0.88rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.02em !important;
        color: inherit !important;
        margin: 0 !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"]:hover,
    [data-testid="stTabs"] [role="tab"]:hover {
        background: transparent !important;
        border-bottom-color: #94a3b8 !important;
        color: #0f172a !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
    [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"],
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        background: transparent !important;
        border-bottom: 2.5px solid #0b1e3d !important;
        color: #0b1e3d !important;
        box-shadow: none !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] p,
    [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"] p,
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] p {
        color: #0b1e3d !important;
        font-weight: 800 !important;
    }

    /* 2단계 하위 세부 탭 */
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tablist"],
    [data-baseweb="tab-panel"] [data-baseweb="tab-list"] {
        width: 100% !important;
        gap: 10px !important;
        background: #ffffff !important;
        padding: 7px 9px !important;
        border-radius: 11px !important;
        border: 1px solid #e2e8f0 !important;
        margin-top: 0.1rem !important;
        margin-bottom: 0.85rem !important;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.03) !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"] {
        flex: 0 1 auto !important;
        min-height: 35px !important;
        padding: 0.4rem 1.05rem !important;
        border-radius: 8px !important;
        background: #f8fafc !important;
        border: 1px solid #e2e8f0 !important;
        color: #475569 !important;
        box-shadow: none !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"] p {
        font-size: 0.84rem !important;
        font-weight: 700 !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        background: #eff6ff !important;
        border: 1.5px solid #137fec !important;
        color: #137fec !important;
        box-shadow: 0 2px 6px rgba(19, 127, 236, 0.12) !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-selected="true"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"][aria-selected="true"] p {
        color: #137fec !important;
        font-weight: 800 !important;
    }

    /* KPI 카드 */
    .dw-kpi-card {
        background: #ffffff;
        border-radius: 12px;
        border: 1px solid #e2e8f0;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
        overflow: hidden;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        height: 100%;
        margin-bottom: 0.7rem;
    }
    .dw-kpi-top {
        padding: 0.95rem 1.05rem 0.75rem 1.05rem;
    }
    .dw-kpi-label {
        font-size: 0.74rem;
        font-weight: 700;
        color: #64748b;
        letter-spacing: -0.01em;
        margin-bottom: 0.25rem;
    }
    .dw-kpi-val {
        font-size: 1.52rem;
        font-weight: 900;
        color: #111418;
        letter-spacing: -0.03em;
        line-height: 1.15;
    }
    .dw-kpi-foot {
        background: #f8fafc;
        border-top: 1px solid #f1f5f9;
        padding: 0.5rem 1.05rem;
        font-size: 0.74rem;
        font-weight: 700;
        display: flex;
        align-items: center;
        justify-content: space-between;
    }

    /* 최하위(leaf) KPI/status-card 행만 좌우 높이 자동 통일 (외곽 2단 레이아웃에 영향 없음!) */
    [data-testid="stHorizontalBlock"]:not(:has([data-testid="stHorizontalBlock"])):has(.status-card),
    [data-testid="stHorizontalBlock"]:not(:has([data-testid="stHorizontalBlock"])):has(.dw-kpi-card) {
        align-items: stretch !important;
    }
    [data-testid="stHorizontalBlock"]:not(:has([data-testid="stHorizontalBlock"])):has(.status-card) > [data-testid="stColumn"],
    [data-testid="stHorizontalBlock"]:not(:has([data-testid="stHorizontalBlock"])):has(.dw-kpi-card) > [data-testid="stColumn"] {
        display: flex !important;
        flex-direction: column !important;
    }

    /* 상세 구조검토 카드 */
    .status-card {
        border-radius: 12px;
        border: 1px solid #e2e8f0;
        background: #ffffff;
        box-shadow: 0 1px 3px rgba(0, 0, 0, 0.04);
        margin-bottom: 0.85rem;
        overflow: hidden;
        height: 100%;
        display: flex;
        flex-direction: column;
    }
    .status-card h4 {
        margin: 0;
        padding: 0.82rem 1.25rem;
        background: rgba(248, 250, 252, 0.8);
        border-bottom: 1px solid #f1f5f9;
        font-size: 0.96rem;
        font-weight: 800;
        color: #1e293b;
        display: flex;
        align-items: center;
        justify-content: space-between;
    }
    .status-card ul {
        list-style: none;
        margin: 0;
        padding: 0.5rem 1.25rem 0.8rem 1.25rem;
        flex: 1;
    }
    .status-card li {
        padding: 0.5rem 0;
        border-bottom: 1px dashed #f1f5f9;
        font-size: 0.86rem;
        color: #334155;
        line-height: 1.55;
    }
    .status-card li:last-child {
        border-bottom: none;
    }
    .badge-ok {
        background-color: #dbeafe;
        color: #1d4ed8;
        padding: 0.22rem 0.7rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-pass {
        background-color: #dcfce7;
        color: #15803d;
        padding: 0.22rem 0.7rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-ng {
        background-color: #fee2e2;
        color: #dc2626;
        padding: 0.22rem 0.7rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-warn {
        background-color: #fef3c7;
        color: #b45309;
        padding: 0.22rem 0.7rem;
        border-radius: 999px;
        font-weight: 700;
        font-size: 0.76rem;
        display: inline-block;
    }

    /* 최종 판정 배너 */
    .dw-conclusion-ok {
        background: #eff6ff;
        border: 1px solid #bfdbfe;
        border-radius: 12px;
        padding: 1.05rem 1.4rem;
        margin: 0.65rem 0 1.0rem 0;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
    }
    .dw-conclusion-ng {
        background: #fef2f2;
        border: 1px solid #fecaca;
        border-radius: 12px;
        padding: 1.05rem 1.4rem;
        margin: 0.65rem 0 1.0rem 0;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
    }
    .dw-decision-pill-ok {
        padding: 0.58rem 1.35rem;
        border-radius: 12px;
        background: #137fec;
        color: #ffffff;
        font-weight: 900;
        font-size: 0.96rem;
        box-shadow: 0 4px 10px rgba(19, 127, 236, 0.25);
        white-space: nowrap;
    }
    .dw-decision-pill-ng {
        padding: 0.58rem 1.35rem;
        border-radius: 12px;
        background: #dc2626;
        color: #ffffff;
        font-weight: 900;
        font-size: 0.96rem;
        box-shadow: 0 4px 10px rgba(220, 38, 38, 0.25);
        white-space: nowrap;
    }

    /* 인라인 코드·수치 칩 고대비 시인성 개선 (흐릿한 기본 초록 고정폭 폰트 제거) */
    .stMarkdown code,
    [data-testid="stMarkdownContainer"] code {
        font-family: 'Pretendard', 'Noto Sans KR', 'Malgun Gothic', sans-serif !important;
        font-size: 0.87rem !important;
        font-weight: 700 !important;
        color: #0b1e3d !important;
        background-color: #e8f1fd !important;
        border: 1px solid #bfdbfe !important;
        border-radius: 5px !important;
        padding: 1px 6px !important;
        font-variant-numeric: tabular-nums !important;
    }
    .dw-calc-list {
        list-style: none;
        margin: 0;
        padding: 0.25rem 0.2rem;
    }
    .dw-calc-list li {
        padding: 0.52rem 0.4rem;
        border-bottom: 1px dashed #e2e8f0;
        font-size: 0.90rem;
        color: #0f172a;
        line-height: 1.65;
    }
    .dw-calc-list li:last-child {
        border-bottom: none;
    }
    .dw-calc-label {
        font-weight: 800;
        color: #0b1e3d;
        margin-right: 4px;
    }
    .dw-val-chip {
        display: inline-block;
        font-weight: 800;
        font-size: 0.86rem;
        color: #0b1e3d;
        background: #eff6ff;
        border: 1px solid #bfdbfe;
        border-radius: 5px;
        padding: 0 6px;
        margin: 0 1px;
        font-variant-numeric: tabular-nums;
    }
    .dw-val-strong {
        display: inline-block;
        font-weight: 900;
        font-size: 0.88rem;
        color: #1d4ed8;
        background: #dbeafe;
        border: 1px solid #93c5fd;
        border-radius: 5px;
        padding: 0 7px;
        margin: 0 1px;
        font-variant-numeric: tabular-nums;
    }

    /* Expander 아코디언 카드 디자인 */
    div[data-testid="stExpander"] {
        background: #ffffff !important;
        border: 1px solid #e2e8f0 !important;
        border-radius: 12px !important;
        box-shadow: 0 1px 2px rgba(0, 0, 0, 0.03) !important;
        overflow: hidden !important;
    }
    div[data-testid="stExpander"] summary {
        background: #f8fafc !important;
        padding: 0.7rem 1.05rem !important;
        font-weight: 700 !important;
        color: #1e293b !important;
        display: flex !important;
        align-items: center !important;
        gap: 8px !important;
    }
    div[data-testid="stExpander"] summary [data-testid="stIconMaterial"] {
        display: none !important;
    }
    div[data-testid="stExpander"] details > summary::before {
        content: "▶";
        font-size: 0.74rem;
        color: #137fec;
        margin-right: 6px;
        transition: transform 0.15s ease;
        display: inline-block;
    }
    div[data-testid="stExpander"] details[open] > summary::before {
        content: "▼";
    }

    /* 1) Streamlit 상단 고정 헤더 배경 투명화 (사이드바 토글 버튼은 유지) */
    header[data-testid="stHeader"] {
        background: transparent !important;
        height: 2.2rem !important;
        pointer-events: none;
    }
    header[data-testid="stHeader"] button {
        pointer-events: auto;
    }

    /* 2) 우측 Fork / GitHub / ⋮ 메뉴 및 상단 장식선 숨김 */
    [data-testid="stToolbar"],
    [data-testid="stDecoration"],
    #MainMenu {
        display: none !important;
    }

    /* 3) 본문·사이드바 상단 여백 확보 (제목·버튼 잘림 방지) */
    .block-container {
        padding-top: 1.6rem !important;
    }
    section[data-testid="stSidebar"] > div:first-child {
        padding-top: 1.4rem !important;
    }
</style>
"""


def inject_platform_css() -> None:
    """대우건설 기술지원 플랫폼 공통 CSS 주입."""
    st.markdown(PLATFORM_CSS, unsafe_allow_html=True)


def render_input_panel_header(title: str = "기본정보 · 조건 입력", tag: str = "INPUT") -> None:
    """좌측 2열(기본정보 입력 패널) 상단 헤더."""
    st.markdown(
        f'<div class="dw-input-panel-head">'
        f'<span>⚙️ {title}</span>'
        f'<span class="dw-input-panel-tag">{tag}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_topbar(badge_text: str, status_text: str, team_text: str = "대우건설 건축기술팀") -> None:
    """상단 공통 상태 바 렌더링."""
    st.markdown(
        f'<div class="dw-topbar">'
        f'<div><span class="dw-topbar-badge">{badge_text}</span></div>'
        f'<div class="dw-topbar-right">'
        f'<span style="color:#617589; font-size:0.8rem;">{status_text}</span>'
        f'<span style="color:#cbd5e1;">|</span>'
        f'<span>{team_text}</span>'
        f'</div></div>',
        unsafe_allow_html=True,
    )


def render_page_header(title: str, subtitle: str, right_pill_html: str = "") -> None:
    """모듈별 상단 페이지 헤더 렌더링."""
    pill = f'<div class="dw-member-pill">{right_pill_html}</div>' if right_pill_html else ""
    st.markdown(
        f'<div class="dw-page-header">'
        f'<div><h1>{title}</h1><p>{subtitle}</p></div>'
        f'{pill}'
        f'</div>',
        unsafe_allow_html=True,
    )


def render_section_header(title: str, right_badge: str = "", step_label: str = "") -> None:
    """섹션 카드 상단 바."""
    step_html = f'<span class="dw-step-badge">{step_label}</span>' if step_label else ""
    right_html = f'<span class="dw-pill-blue">{right_badge}</span>' if right_badge else ""
    st.markdown(
        f'<div class="dw-section-card" style="margin-bottom:0.65rem;">'
        f'<div class="dw-section-header">'
        f'<div class="dw-section-title"><span class="dw-accent-bar"></span>{step_html}{title}</div>'
        f'{right_html}'
        f'</div></div>',
        unsafe_allow_html=True,
    )


def render_html_preview(html_doc: str, height: int = 1300) -> None:
    """A4 HTML 보고서 실시간 미리보기 렌더링 (Streamlit 1.6x st.iframe 우선 사용, 하위 버전 호환)."""
    if hasattr(st, "iframe"):
        st.iframe(html_doc, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(html_doc, height=height, scrolling=True)
