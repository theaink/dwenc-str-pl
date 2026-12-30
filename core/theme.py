"""DAEWOO E&C 건축구조 기술지원 통합 플랫폼 — 공통 디자인 시스템 & 2단 좌측 패널 CSS.

Barodap AI / PRUGIO CODE 디자인 토큰 기반 (폐쇄망·오프라인 100% 호환).
"""

import streamlit as st

PLATFORM_CSS = """
<style>
    /* =====================================================================
       0. Barodap AI / PRUGIO CODE Design Tokens (:root)
       ===================================================================== */
    :root {
        /* 1. Brand & Primary Accents (Dual Accent) */
        --color-brand-primary: #0a4f4d;
        --color-brand-primary-hover: #073d3b;
        --color-brand-primary-active: #052e2d;
        --color-brand-primary-soft: #e6f0ef;
        --color-brand-primary-muted: #2d7370;

        /* Admin / Create / Management Accent (Corporate Blue) */
        --color-admin-primary: #0d6efd;
        --color-admin-primary-hover: #0b5ed7;
        --color-admin-primary-active: #0a58ca;
        --color-admin-primary-soft: #e7f1ff;

        /* 2. Neutrals & Surfaces */
        --color-bg-canvas: #f7f8f9;
        --color-bg-surface: #ffffff;
        --color-bg-subtle: #f8f9fa;
        --color-bg-muted: #eef1f5;
        --color-bg-hover: #f3f4f6;
        --color-bg-active: #ebeff3;

        --color-border-subtle: #edf0f3;
        --color-border-default: #e5e7eb;
        --color-border-strong: #d1d5db;

        /* 3. Text Hierarchy */
        --color-text-primary: #111827;
        --color-text-body: #1f2937;
        --color-text-secondary: #4b5563;
        --color-text-muted: #6b7280;
        --color-text-tertiary: #8c959f;
        --color-text-inverse: #ffffff;

        /* 4. Semantic & Status Colors */
        --color-folder-amber: #d49b4b;
        --color-folder-amber-soft: #fdf4e7;
        --color-folder-blue: #4a90d9;
        --color-folder-blue-soft: #e8f2fc;

        --color-danger: #dc3545;
        --color-danger-soft: #fce8ec;
        --color-danger-text: #b83b5e;
        --color-disclaimer: #c97a6a;

        --color-info-bg: #d8ecfa;
        --color-info-text: #2c6fa8;

        --color-success: #16a34a;
        --color-success-bg: #e7f6ec;
        --color-success-text: #15803d;

        --color-warning: #d97706;
        --color-warning-bg: #fef3c7;
        --color-warning-text: #b45309;

        --color-accent-purple: #8b5cf6;
        --color-accent-purple-soft: #f3e8ff;

        /* 5. Typography (폐쇄망/오프라인 로컬 폰트 스택) */
        --font-sans: "Pretendard Variable", "Pretendard", "Malgun Gothic",
            "Apple SD Gothic Neo", "Noto Sans KR", sans-serif;
        --font-mono: "JetBrains Mono", "D2Coding", "Consolas", monospace;

        --text-xs: 0.75rem;
        --text-sm: 0.8125rem;
        --text-base: 0.875rem;
        --text-md: 0.9375rem;
        --text-lg: 1rem;
        --text-xl: 1.25rem;
        --text-2xl: 1.5rem;
        --text-hero: 2.125rem;

        --fw-regular: 400;
        --fw-medium: 500;
        --fw-semibold: 600;
        --fw-bold: 700;
        --fw-extrabold: 800;

        --lh-tight: 1.25;
        --lh-snug: 1.4;
        --lh-normal: 1.55;
        --lh-relaxed: 1.7;

        /* 6. Spacing Scale */
        --space-1: 4px;
        --space-2: 8px;
        --space-3: 12px;
        --space-4: 16px;
        --space-5: 20px;
        --space-6: 24px;
        --space-8: 32px;
        --space-10: 40px;
        --space-12: 48px;

        /* 7. Border Radius */
        --radius-xs: 4px;
        --radius-sm: 6px;
        --radius-md: 8px;
        --radius-lg: 10px;
        --radius-xl: 12px;
        --radius-2xl: 16px;
        --radius-pill: 9999px;

        /* 8. Elevation / Shadows */
        --shadow-none: none;
        --shadow-xs: 0 1px 2px rgba(17, 24, 39, 0.05);
        --shadow-sm: 0 1px 3px rgba(17, 24, 39, 0.08), 0 1px 2px rgba(17, 24, 39, 0.04);
        --shadow-md: 0 4px 12px rgba(17, 24, 39, 0.06), 0 1px 3px rgba(17, 24, 39, 0.04);
        --shadow-prompt: 0 10px 28px -6px rgba(17, 24, 39, 0.08),
            0 2px 6px rgba(17, 24, 39, 0.04);
        --shadow-modal: 0 20px 50px -12px rgba(17, 24, 39, 0.18);

        /* 9. Motion */
        --ease-standard: cubic-bezier(0.2, 0.8, 0.2, 1);
        --duration-fast: 120ms;
        --duration-normal: 200ms;
    }

    /* 전체 기본 폰트 통일 (폐쇄망/현장 오프라인 렌더링 지연 방지) */
    html, body, .stApp, h1, h2, h3, h4, button, input, textarea, label, p, li, td, th, svg text {
        font-family: var(--font-sans) !important;
        font-variant-numeric: tabular-nums;
    }
    [data-testid="stIconMaterial"], .material-symbols-rounded, .material-symbols-outlined {
        font-family: 'Material Symbols Rounded', 'Material Symbols Outlined' !important;
    }

    /* Quiet Technical Workspace — 도트 그리드 메인 캔버스 */
    .bg-drafting-grid,
    .stApp,
    [data-testid="stAppViewContainer"] {
        background-color: var(--color-bg-canvas) !important;
        background-image:
            radial-gradient(circle at 50% 42%, rgba(255, 255, 255, 0.90) 0%, rgba(247, 248, 249, 0.22) 48%, rgba(247, 248, 249, 0) 72%),
            radial-gradient(rgba(17, 24, 39, 0.07) 1px, transparent 1px) !important;
        background-size: 100% 100%, 16px 16px !important;
        color: var(--color-text-primary) !important;
    }
    [data-testid="stMain"],
    section.stMain {
        background: transparent !important;
    }

    /* 와이드 화면 전체 활용 */
    .block-container {
        max-width: 100% !important;
        padding: 1.6rem 1.8rem 2.6rem 1.8rem !important;
    }

    /* =====================================================================
       1열 (가장 좌측): 순백 슬림 네비게이션 사이드바 (#FFFFFF + 1px #E5E7EB)
       ===================================================================== */
    [data-testid="stSidebar"] {
        background: var(--color-bg-surface) !important;
        border-right: 1px solid var(--color-border-default) !important;
        min-width: 236px !important;
        max-width: 236px !important;
        width: 236px !important;
    }
    [data-testid="stSidebar"] > div:first-child,
    [data-testid="stSidebarContent"] {
        background: var(--color-bg-surface) !important;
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
        padding: 0.15rem 0.72rem 1.8rem 0.72rem !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button {
        color: var(--color-text-muted) !important;
    }
    [data-testid="stSidebar"] [data-testid="stSidebarCollapseButton"] button:hover {
        background-color: var(--color-bg-hover) !important;
        color: var(--color-text-primary) !important;
    }
    .dw-sidebar-brand {
        padding: 0.45rem 0.3rem 0.85rem 0.3rem;
        border-bottom: 1px solid var(--color-border-subtle);
        margin-bottom: 0.75rem;
    }
    .dw-brand-lockup {
        display: flex;
        align-items: center;
        gap: 9px;
    }
    .dw-brand-lockup svg {
        flex-shrink: 0;
    }
    .dw-sidebar-brand .brand-title {
        font-size: 1.08rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-brand-primary);
        letter-spacing: -0.03em;
        line-height: 1.15;
        white-space: nowrap;
        margin: 0;
    }
    .dw-sidebar-brand .brand-sub {
        font-size: 11px;
        color: var(--color-text-muted);
        font-weight: var(--fw-semibold);
        margin-top: 2px;
        letter-spacing: -0.01em;
        white-space: nowrap;
    }
    .dw-nav-group-label {
        font-size: 0.68rem;
        font-weight: var(--fw-bold);
        color: var(--color-text-tertiary);
        letter-spacing: 0.06em;
        text-transform: uppercase;
        margin: 0.55rem 0 0.3rem 0.35rem;
    }

    /* 좌측 사이드바 메뉴 버튼 — Deep Teal / Soft Teal 활성 상태 (완전 좌측 정렬) */
    [data-testid="stSidebar"] [data-testid="stButton"] > button {
        width: 100% !important;
        padding-left: 0.6rem !important;
        padding-right: 0.55rem !important;
        justify-content: flex-start !important;
        text-align: left !important;
    }
    [data-testid="stSidebar"] [data-testid="stButton"] > button > div,
    [data-testid="stSidebar"] [data-testid="stButton"] > button [data-testid="stMarkdownContainer"] {
        width: 100% !important;
        display: flex !important;
        justify-content: flex-start !important;
        text-align: left !important;
    }
    [data-testid="stSidebar"] [data-testid="stButton"] > button p {
        text-align: left !important;
        width: 100% !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"] {
        background-color: transparent !important;
        border: 1px solid transparent !important;
        color: var(--color-text-body) !important;
        font-weight: var(--fw-semibold) !important;
        font-size: 0.81rem !important;
        border-radius: var(--radius-md) !important;
        padding: 0.48rem 0.55rem !important;
        box-shadow: none !important;
        transition: background var(--duration-fast) var(--ease-standard),
            color var(--duration-fast) var(--ease-standard),
            border-color var(--duration-fast) var(--ease-standard) !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"] p {
        color: var(--color-text-body) !important;
        font-size: 0.80rem !important;
        font-weight: var(--fw-semibold) !important;
        white-space: nowrap !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"]:hover {
        background-color: var(--color-bg-hover) !important;
        border-color: var(--color-border-subtle) !important;
        color: var(--color-brand-primary) !important;
    }
    [data-testid="stSidebar"] button[kind="secondary"]:hover p {
        color: var(--color-brand-primary) !important;
    }
    [data-testid="stSidebar"] button[kind="primary"] {
        background: var(--color-brand-primary-soft) !important;
        border: 1px solid rgba(10, 79, 77, 0.28) !important;
        color: var(--color-brand-primary) !important;
        font-weight: var(--fw-extrabold) !important;
        font-size: 0.81rem !important;
        border-radius: var(--radius-md) !important;
        padding: 0.50rem 0.55rem !important;
        box-shadow: var(--shadow-xs) !important;
    }
    [data-testid="stSidebar"] button[kind="primary"] p {
        color: var(--color-brand-primary) !important;
        font-size: 0.80rem !important;
        font-weight: var(--fw-extrabold) !important;
        white-space: nowrap !important;
    }
    [data-testid="stSidebar"] button[kind="primary"]:hover {
        background: #d8e8e6 !important;
        border-color: var(--color-brand-primary) !important;
    }
    /* 화면 잠금 버튼은 유틸리티 스타일로 구분 */
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button,
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button > div,
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button [data-testid="stMarkdownContainer"] {
        justify-content: center !important;
        text-align: center !important;
    }
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button {
        background-color: var(--color-bg-subtle) !important;
        border: 1px solid var(--color-border-default) !important;
        color: var(--color-text-secondary) !important;
    }
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button p {
        color: var(--color-text-secondary) !important;
        text-align: center !important;
    }
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button:hover {
        background-color: var(--color-danger-soft) !important;
        border-color: rgba(220, 53, 69, 0.35) !important;
        color: var(--color-danger-text) !important;
    }
    [data-testid="stSidebar"] [class*="st-key-platform_logout_btn"] button:hover p {
        color: var(--color-danger-text) !important;
    }
    .dw-sidebar-footer {
        margin-top: 1.0rem;
        padding-top: 0.75rem;
        border-top: 1px solid var(--color-border-subtle);
        font-size: 11px;
        color: var(--color-text-tertiary);
        text-align: center;
        font-weight: var(--fw-medium);
    }

    /* =====================================================================
       2열 (좌측 서브패널): 모듈별 기본정보 · 공통조건 입력 전용 화이트 패널
       ===================================================================== */
    [data-testid="stVerticalBlockBorderWrapper"]:has(.dw-input-panel-head) {
        background: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        border-radius: var(--radius-xl) !important;
        box-shadow: var(--shadow-xs) !important;
        padding: 1.05rem 0.92rem 1.05rem 0.92rem !important;
    }
    .dw-input-panel-head {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding-top: 0.1rem;
        padding-bottom: 0.65rem;
        margin-bottom: 0.5rem;
        border-bottom: 1px solid var(--color-border-default);
        font-size: 0.9rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        letter-spacing: -0.02em;
        line-height: 1.3;
    }
    .dw-input-panel-tag {
        font-size: 0.68rem;
        font-weight: var(--fw-bold);
        color: var(--color-brand-primary);
        background: var(--color-brand-primary-soft);
        border: 1px solid rgba(10, 79, 77, 0.22);
        padding: 2px 8px;
        border-radius: var(--radius-pill);
    }
    .dw-sidebar-sec-title {
        font-size: 0.81rem;
        font-weight: var(--fw-bold);
        color: var(--color-text-primary);
        padding: 0.44rem 0.7rem;
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-left: 3px solid var(--color-brand-primary);
        border-radius: var(--radius-md);
        margin: 0.55rem 0 0.35rem 0;
    }

    /* Press Enter to submit form 안내 문구 숨김 (기존 유지) */
    [data-testid="InputInstructions"],
    div[data-testid="InputInstructions"] {
        display: none !important;
        visibility: hidden !important;
    }

    /* 상단 헤더 바 및 페이지 타이틀 */
    .dw-topbar {
        background: var(--color-bg-surface);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-xl);
        padding: 0.7rem 1.25rem;
        margin-bottom: 1.0rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        box-shadow: var(--shadow-xs);
    }
    .dw-topbar-badge {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        padding: 0.36rem 0.85rem;
        background-color: var(--color-brand-primary);
        color: var(--color-text-inverse) !important;
        font-size: 0.76rem;
        font-weight: var(--fw-bold);
        border-radius: var(--radius-md);
        box-shadow: var(--shadow-xs);
    }
    .dw-topbar-right {
        display: flex;
        align-items: center;
        gap: 12px;
        font-size: 0.82rem;
        font-weight: var(--fw-semibold);
        color: var(--color-text-body);
    }
    .dw-page-header {
        display: flex;
        flex-wrap: wrap;
        align-items: flex-end;
        justify-content: space-between;
        gap: 0.85rem;
        border-bottom: 1px solid var(--color-border-default);
        padding-bottom: 0.85rem;
        margin-bottom: 1.05rem;
    }
    .dw-page-header h1 {
        color: var(--color-text-primary) !important;
        font-size: 1.62rem !important;
        font-weight: var(--fw-extrabold) !important;
        letter-spacing: -0.03em !important;
        line-height: 1.2 !important;
        margin: 0 !important;
    }
    .dw-page-header p {
        color: var(--color-text-muted) !important;
        font-size: 0.88rem !important;
        margin: 0.28rem 0 0 0 !important;
        font-weight: var(--fw-medium);
    }
    .dw-member-pill {
        background: var(--color-bg-surface);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-xl);
        padding: 0.42rem 0.9rem;
        font-size: 0.78rem;
        font-weight: var(--fw-bold);
        color: var(--color-text-secondary);
        box-shadow: var(--shadow-xs);
    }

    /* =====================================================================
       플랫폼 홈: PRUGIO CODE 톤 히어로 & 픽토그램 모듈 카드
       ===================================================================== */
    .dw-home-wrap {
        max-width: 1320px;
        margin: 0 auto;
    }
    .dw-hero-compact {
        background: var(--color-bg-surface);
        border: 1px solid var(--color-border-default);
        border-top: 3px solid var(--color-brand-primary);
        border-radius: var(--radius-2xl);
        padding: 1.65rem 1.9rem;
        color: var(--color-text-primary);
        margin-bottom: 1.35rem;
        box-shadow: var(--shadow-prompt);
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1.25rem;
    }
    .dw-hero-brand-row {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        margin-bottom: 0.45rem;
    }
    .dw-hero-wordmark {
        font-size: 0.82rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-brand-primary);
        letter-spacing: 0.04em;
        background: var(--color-brand-primary-soft);
        border: 1px solid rgba(10, 79, 77, 0.2);
        padding: 3px 10px;
        border-radius: var(--radius-pill);
    }
    .dw-hero-compact h2 {
        margin: 0 0 0.3rem 0 !important;
        font-size: 1.62rem !important;
        font-weight: var(--fw-extrabold) !important;
        color: var(--color-text-primary) !important;
        letter-spacing: -0.03em;
    }
    .dw-hero-compact p {
        margin: 0 !important;
        font-size: 0.9rem !important;
        color: var(--color-text-muted) !important;
    }
    .dw-hero-stats {
        display: flex;
        gap: 10px;
    }
    .dw-hero-stat {
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-xl);
        padding: 0.62rem 1.05rem;
        min-width: 98px;
        text-align: center;
    }
    .dw-hero-stat .num {
        font-family: var(--font-mono);
        font-size: 1.3rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-brand-primary);
        font-variant-numeric: tabular-nums;
        line-height: 1.15;
    }
    .dw-hero-stat .lbl {
        font-size: 0.72rem;
        color: var(--color-text-muted);
        font-weight: var(--fw-semibold);
        margin-top: 3px;
    }

    .dw-picto-card {
        background: var(--color-bg-surface);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-xl);
        padding: 1.15rem 1.25rem;
        box-shadow: var(--shadow-xs);
        margin-bottom: 0.55rem;
        display: flex;
        align-items: center;
        gap: 1.1rem;
        min-height: 132px;
        transition: border-color var(--duration-fast) var(--ease-standard),
            box-shadow var(--duration-fast) var(--ease-standard);
    }
    .dw-picto-card:hover {
        border-color: var(--color-brand-primary-muted);
        box-shadow: var(--shadow-sm);
    }
    .dw-picto-card.upcoming {
        background: var(--color-bg-subtle);
        border-style: dashed;
        border-color: var(--color-border-strong);
        min-height: 104px;
        padding: 0.92rem 1.05rem;
        box-shadow: none;
    }
    .dw-picto-card.upcoming:hover {
        border-color: var(--color-border-strong);
        box-shadow: none;
    }
    .dw-picto-thumb {
        width: 124px;
        height: 92px;
        flex-shrink: 0;
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-lg);
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 4px;
    }
    .dw-picto-card.upcoming .dw-picto-thumb {
        width: 100px;
        height: 76px;
        background: var(--color-bg-muted);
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
        font-size: 1.05rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        letter-spacing: -0.02em;
    }
    .dw-mod-desc-short {
        font-size: 0.84rem;
        color: var(--color-text-secondary);
        line-height: 1.5;
        margin-bottom: 0.48rem;
    }
    .dw-mod-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
    }
    .dw-mod-tag {
        background: var(--color-bg-subtle);
        color: var(--color-text-secondary);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-sm);
        padding: 2px 7px;
        font-size: 0.71rem;
        font-weight: var(--fw-semibold);
    }
    .dw-badge-live {
        background: var(--color-success-bg);
        color: var(--color-success-text);
        border: 1px solid rgba(22, 163, 74, 0.25);
        border-radius: var(--radius-pill);
        padding: 2.5px 9px;
        font-size: 0.71rem;
        font-weight: var(--fw-bold);
        white-space: nowrap;
    }
    .dw-badge-soon {
        background: var(--color-bg-muted);
        color: var(--color-text-muted);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-pill);
        padding: 2.5px 9px;
        font-size: 0.71rem;
        font-weight: var(--fw-semibold);
        white-space: nowrap;
    }

    /* 미니멀 1줄 슬림 헤더 (공통 ModuleHeader) */
    .dw-slim-header {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        justify-content: space-between;
        gap: 0.75rem;
        padding-bottom: 0.55rem;
        margin-bottom: 0.7rem;
        border-bottom: 1.5px solid var(--color-brand-primary);
    }
    .dw-slim-title-wrap {
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        gap: 0.5rem;
        min-width: 0;
    }
    .dw-slim-title {
        font-size: 1.54rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        letter-spacing: -0.03em;
        line-height: 1.18;
        white-space: nowrap;
    }
    .dw-slim-sub {
        font-size: 0.80rem;
        font-weight: var(--fw-semibold);
        color: var(--color-text-muted);
        white-space: nowrap;
    }
    .dw-slim-summary {
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: flex-end;
        gap: 0.48rem;
        font-size: 0.80rem;
        font-weight: var(--fw-bold);
        color: var(--color-text-secondary);
        font-variant-numeric: tabular-nums;
    }
    .dw-slim-chip {
        display: inline-flex;
        align-items: center;
        gap: 4px;
        padding: 2px 9px;
        border-radius: var(--radius-pill);
        font-size: 0.74rem;
        font-weight: var(--fw-extrabold);
        line-height: 1.35;
        white-space: nowrap;
        background: var(--color-bg-subtle);
        color: var(--color-text-secondary);
        border: 1px solid var(--color-border-default);
    }
    .dw-slim-chip.teal {
        background: var(--color-brand-primary-soft);
        color: var(--color-brand-primary);
        border-color: rgba(10, 79, 77, 0.25);
    }
    .dw-slim-chip.blue {
        background: #EFF6FF;
        color: #1D4ED8;
        border-color: #93C5FD;
    }
    .dw-slim-chip.amber {
        background: #FEF3C7;
        color: #92400E;
        border-color: #F59E0B;
    }
    /* 액션 버튼(저장/불러오기 등)이 포함된 1줄 공통 헤더 래퍼 */
    [class*="st-key-dw_module_header"] {
        padding-bottom: 0.48rem !important;
        margin-bottom: 0.65rem !important;
        border-bottom: 1.5px solid var(--color-brand-primary) !important;
    }
    [class*="st-key-dw_module_header"] [data-testid="stHorizontalBlock"] {
        align-items: center !important;
    }
    [class*="st-key-dw_module_header"] [data-testid="stElementContainer"] {
        margin-bottom: 0 !important;
    }
    [class*="st-key-dw_module_header"] button {
        min-height: 1.78rem !important;
        height: 1.82rem !important;
        padding: 0.12rem 0.5rem !important;
        font-size: 0.74rem !important;
        line-height: 1.2 !important;
        font-weight: var(--fw-bold) !important;
        border-radius: var(--radius-md) !important;
        white-space: nowrap !important;
    }
    [class*="st-key-dw_module_header"] button p {
        font-size: 0.74rem !important;
        line-height: 1.2 !important;
    }
    .dw-sum-sep {
        color: var(--color-border-strong);
        font-weight: 400;
    }
    .dw-sum-ok { color: var(--color-success-text); font-weight: var(--fw-extrabold); }
    .dw-sum-warn { color: var(--color-warning-text); font-weight: var(--fw-extrabold); }
    .dw-sum-ng { color: var(--color-danger); font-weight: var(--fw-extrabold); }

    /* 공통 최하단(Footer) 엔지니어링 면책 고지 */
    .dw-footer-disclaimer {
        margin-top: 1.35rem;
        padding: 0.58rem 0.95rem;
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-left: 3px solid var(--color-warning);
        border-radius: var(--radius-md);
        color: var(--color-text-secondary);
        font-size: 0.76rem;
        font-weight: var(--fw-medium);
        line-height: 1.48;
    }
    .dw-footer-disclaimer b {
        color: var(--color-warning-text);
        font-weight: var(--fw-bold);
    }

    /* 섹션 헤더 — 미니멀 구분선 */
    .dw-section-card {
        background: transparent;
        border-radius: 0;
        border: none;
        border-bottom: 1px solid var(--color-border-default);
        box-shadow: none;
        overflow: visible;
        margin-top: 0.35rem;
        margin-bottom: 0.6rem;
    }
    .dw-section-header {
        padding: 0.25rem 0.1rem 0.45rem 0.1rem;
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
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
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
        background-color: var(--color-brand-primary);
        color: var(--color-text-inverse);
        border: none;
        font-size: 0.70rem;
        font-weight: var(--fw-extrabold);
        letter-spacing: 0.03em;
        padding: 2px 8px;
        border-radius: var(--radius-xs);
        line-height: 1.35;
        flex-shrink: 0;
    }
    .dw-pill-blue {
        background-color: transparent;
        color: var(--color-text-muted);
        padding: 0;
        border-radius: 0;
        font-size: 0.76rem;
        font-weight: var(--fw-semibold);
    }

    /* 보안코드 엑셀 잠금/해제 카드 */
    .dw-lock-box {
        background: var(--color-warning-bg);
        border: 1px solid rgba(217, 119, 6, 0.28);
        border-left: 4px solid var(--color-warning);
        border-radius: var(--radius-lg);
        padding: 0.9rem 1.15rem;
        margin: 0.5rem 0 0.8rem 0;
        color: var(--color-warning-text);
        font-size: 0.85rem;
        line-height: 1.5;
    }
    .dw-unlock-box {
        background: var(--color-success-bg);
        border: 1px solid rgba(22, 163, 74, 0.28);
        border-left: 4px solid var(--color-success);
        border-radius: var(--radius-lg);
        padding: 0.85rem 1.15rem;
        margin: 0.5rem 0 0.8rem 0;
        color: var(--color-success-text);
        font-size: 0.85rem;
        line-height: 1.5;
    }

    /* =====================================================================
       입력·선택 컨트롤: #F8F9FA 기본 → 포커스 시 #FFFFFF + #0A4F4D 포커스 링
       (BaseWeb & React-Aria Streamlit 1.6x+ 100% 호환)
       ===================================================================== */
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
        background-color: var(--color-bg-subtle) !important;
        background: var(--color-bg-subtle) !important;
        border: 1px solid var(--color-border-default) !important;
        border-radius: var(--radius-md) !important;
        font-size: 0.86rem !important;
        font-weight: var(--fw-semibold) !important;
        color: var(--color-text-primary) !important;
        box-shadow: none !important;
        transition: border-color var(--duration-fast) var(--ease-standard),
            box-shadow var(--duration-fast) var(--ease-standard),
            background-color var(--duration-fast) var(--ease-standard) !important;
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
        color: var(--color-text-primary) !important;
        font-weight: var(--fw-semibold) !important;
    }
    [data-testid="stNumberInput"] input {
        font-variant-numeric: tabular-nums !important;
    }
    [data-testid="stNumberInput"] div[data-baseweb="input"] {
        border: none !important;
        box-shadow: none !important;
    }
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepDown"],
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepUp"] {
        background-color: var(--color-bg-subtle) !important;
        color: var(--color-text-secondary) !important;
        border-left: 1px solid var(--color-border-default) !important;
    }
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepDown"]:hover,
    [data-testid="stNumberInput"] button[data-testid="stNumberInputStepUp"]:hover {
        background-color: var(--color-bg-hover) !important;
        color: var(--color-brand-primary) !important;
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
        background-color: var(--color-bg-surface) !important;
        border-color: var(--color-border-strong) !important;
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
        border-color: var(--color-brand-primary) !important;
        background-color: var(--color-bg-surface) !important;
        box-shadow: 0 0 0 3px rgba(10, 79, 77, 0.12) !important;
    }
    /* 비활성(disabled) 입력칸 구분 */
    [data-testid="stTextInput"] [data-testid="stTextInputRootElement"]:has(input:disabled),
    [data-testid="stNumberInput"] [data-testid="stNumberInputContainer"]:has(input:disabled),
    [data-testid="stSelectbox"] .react-aria-Group:has(input:disabled),
    [data-testid="stSelectbox"] div[role="group"]:has(input:disabled) {
        background-color: var(--color-bg-muted) !important;
        background: var(--color-bg-muted) !important;
        border-color: var(--color-border-default) !important;
        color: var(--color-text-muted) !important;
    }
    .stNumberInput label, .stSelectbox label, .stTextInput label, .stRadio > label {
        color: var(--color-text-body) !important;
        font-weight: var(--fw-bold) !important;
        font-size: 0.81rem !important;
    }

    /* 데이터 표 (st.data_editor / stDataFrame) */
    [data-testid="stDataFrame"] {
        background: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        border-radius: var(--radius-xl) !important;
        box-shadow: var(--shadow-xs) !important;
        overflow: hidden !important;
        font-variant-numeric: tabular-nums !important;
        transition: border-color var(--duration-fast) var(--ease-standard),
            box-shadow var(--duration-fast) var(--ease-standard) !important;
    }
    [data-testid="stDataFrame"]:focus-within {
        border-color: var(--color-brand-primary) !important;
        box-shadow: 0 0 0 3px rgba(10, 79, 77, 0.12) !important;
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
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-left: 3px solid var(--color-brand-primary);
        border-radius: var(--radius-md);
        padding: 0.44rem 0.82rem;
        margin-bottom: 0.55rem;
    }
    .dw-subsec-title {
        font-size: 0.84rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        letter-spacing: -0.01em;
    }
    .dw-subsec-divider {
        border: none;
        border-top: 1px dashed var(--color-border-strong);
        margin: 0.95rem 0 0.85rem 0;
    }
    .dw-subsec-box {
        background: var(--color-bg-subtle);
        border: 1px solid var(--color-border-default);
        border-radius: var(--radius-md);
        padding: 0.45rem 0.85rem;
        margin-bottom: 0.15rem;
    }

    /* STEP 3 구조계산서 양식 (등호/수치 열 정렬 · 모노스페이스 폴백) */
    .dw-eng-fset {
        border: 1px solid var(--color-border-strong);
        border-radius: var(--radius-md);
        background: var(--color-bg-surface);
        padding: 0.5rem 1.05rem 0.7rem 1.05rem;
        margin: 0.15rem 0 0.70rem 0;
    }
    .dw-eng-fset:last-child {
        margin-bottom: 0.15rem;
    }
    .dw-eng-legend {
        font-family: var(--font-sans);
        font-size: 0.88rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-brand-primary);
        padding: 0 6px;
        letter-spacing: -0.01em;
    }
    .dw-eng-sub {
        font-family: var(--font-sans);
        font-size: 0.83rem;
        font-weight: var(--fw-bold);
        color: var(--color-text-primary);
        margin: 0.50rem 0 0.12rem 0;
    }
    .dw-eng-sub.first {
        margin-top: 0.10rem;
    }
    table.dw-eng-tbl {
        border-collapse: collapse;
        margin: 0 0 0.15rem 1.0rem;
        width: auto;
        font-family: var(--font-mono) !important;
        font-size: 0.82rem;
        font-variant-numeric: tabular-nums;
        line-height: 1.55;
        color: var(--color-text-primary);
    }
    table.dw-eng-tbl td {
        border: none !important;
        background: transparent !important;
        padding: 1px 0;
        vertical-align: baseline;
        white-space: nowrap;
        font-family: var(--font-mono) !important;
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
    table.dw-eng-tbl td.c-note { padding-left: 8px; text-align: left; color: var(--color-text-secondary); font-family: var(--font-sans) !important; font-size: 0.79rem; }
    table.dw-eng-tbl tr.chk-ok td    { color: var(--color-brand-primary); }
    table.dw-eng-tbl tr.chk-ng td    { color: var(--color-danger); }
    table.dw-eng-tbl tr.chk-warn td  { color: var(--color-warning-text); }
    table.dw-eng-tbl tr.chk-muted td { color: var(--color-text-secondary); }

    /* STEP 2 내부 신규 장비 추가 바 (Corporate Blue 보조 강조) */
    [class*="st-key-dw_add_bar"] {
        background: var(--color-bg-subtle) !important;
        border: 1px solid var(--color-border-default) !important;
        border-left: 3px solid var(--color-admin-primary) !important;
        border-radius: var(--radius-xl) !important;
        padding: 0.7rem 0.9rem 0.55rem 0.9rem !important;
        margin-bottom: 0.7rem !important;
        box-shadow: none !important;
    }

    /* STEP 0 · 1 · 2 · 3 각 단계 카드 — 순백 + 1px #E5E7EB + 라운딩 12px + shadow-xs */
    [class*="st-key-dw_step_box"] {
        background: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        border-radius: var(--radius-xl) !important;
        padding: 0.95rem 1.1rem 1.05rem 1.1rem !important;
        margin-bottom: 0.95rem !important;
        box-shadow: var(--shadow-xs) !important;
        transition: box-shadow var(--duration-fast) var(--ease-standard),
            border-color var(--duration-fast) var(--ease-standard) !important;
    }
    [class*="st-key-dw_step_box"] [data-testid="stElementContainer"]:last-child [data-testid="stMarkdownContainer"],
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-subsec-hdr),
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-subsec-box),
    [class*="st-key-dw_step_box"] [data-testid="stMarkdownContainer"]:has(.dw-eng-fset) {
        margin-bottom: 0 !important;
    }
    [class*="st-key-dw_step_box"]:hover {
        border-color: var(--color-border-strong) !important;
        box-shadow: var(--shadow-sm) !important;
    }
    .dw-cond-strip-marker,
    .dw-add-bar-marker {
        font-size: 0.76rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-admin-primary);
        letter-spacing: -0.01em;
        margin-bottom: 0.25rem;
    }

    /* 라디오 버튼 */
    div[role="radiogroup"] label,
    div[role="radiogroup"] label p {
        font-size: 0.87rem !important;
        font-weight: var(--fw-medium) !important;
        line-height: 1.5 !important;
        color: var(--color-text-body) !important;
    }

    /* =====================================================================
       버튼 이원화 액센트 (주요 실행: Deep Teal / 추가·생성·관리 CTA: Corporate Blue)
       ===================================================================== */
    .main button[kind="primary"],
    section.stMain button[kind="primary"] {
        background-color: var(--color-brand-primary) !important;
        border: 1px solid var(--color-brand-primary) !important;
        color: var(--color-text-inverse) !important;
        font-weight: var(--fw-bold) !important;
        border-radius: var(--radius-md) !important;
        box-shadow: var(--shadow-xs) !important;
        transition: background-color var(--duration-fast) var(--ease-standard),
            border-color var(--duration-fast) var(--ease-standard),
            box-shadow var(--duration-fast) var(--ease-standard) !important;
    }
    .main button[kind="primary"]:hover,
    section.stMain button[kind="primary"]:hover {
        background-color: var(--color-brand-primary-hover) !important;
        border-color: var(--color-brand-primary-hover) !important;
        box-shadow: var(--shadow-sm) !important;
    }
    .main button[kind="secondary"],
    section.stMain button[kind="secondary"] {
        background-color: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        color: var(--color-text-body) !important;
        font-weight: var(--fw-semibold) !important;
        border-radius: var(--radius-md) !important;
        box-shadow: var(--shadow-xs) !important;
        transition: all var(--duration-fast) var(--ease-standard) !important;
    }
    .main button[kind="secondary"]:hover,
    section.stMain button[kind="secondary"]:hover {
        background-color: var(--color-bg-hover) !important;
        border-color: var(--color-border-strong) !important;
        color: var(--color-brand-primary) !important;
    }

    /* 추가 · 생성 · 관리성 CTA (Corporate Blue #0D6EFD) */
    [class*="st-key-dw_add_bar"] button[kind="primary"],
    [class*="st-key-add_"] button[kind="primary"],
    [class*="st-key-midas_"] button[kind="primary"],
    [class*="st-key-tc_midas_"] button[kind="primary"] {
        background-color: var(--color-admin-primary) !important;
        border-color: var(--color-admin-primary) !important;
        color: var(--color-text-inverse) !important;
    }
    [class*="st-key-dw_add_bar"] button[kind="primary"]:hover,
    [class*="st-key-add_"] button[kind="primary"]:hover,
    [class*="st-key-midas_"] button[kind="primary"]:hover,
    [class*="st-key-tc_midas_"] button[kind="primary"]:hover {
        background-color: var(--color-admin-primary-hover) !important;
        border-color: var(--color-admin-primary-hover) !important;
    }

    /* =====================================================================
       1단계 메인 탭 — 미니멀 언더라인 (Deep Teal 활성)
       ===================================================================== */
    [data-testid="stTabs"] [role="tablist"],
    [data-baseweb="tab-list"] {
        display: flex !important;
        width: 100% !important;
        gap: 20px !important;
        background: transparent !important;
        padding: 0 !important;
        border-radius: 0 !important;
        border: none !important;
        border-bottom: 1px solid var(--color-border-default) !important;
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
        color: var(--color-text-muted) !important;
        cursor: pointer !important;
        transition: color var(--duration-fast) var(--ease-standard),
            border-color var(--duration-fast) var(--ease-standard) !important;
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
        font-weight: var(--fw-bold) !important;
        letter-spacing: -0.02em !important;
        color: inherit !important;
        margin: 0 !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"]:hover,
    [data-testid="stTabs"] [role="tab"]:hover {
        background: transparent !important;
        border-bottom-color: var(--color-border-strong) !important;
        color: var(--color-text-primary) !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
    [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"],
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        background: transparent !important;
        border-bottom: 2.5px solid var(--color-brand-primary) !important;
        color: var(--color-brand-primary) !important;
        box-shadow: none !important;
    }
    [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] p,
    [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"] p,
    [data-testid="stTabs"] [role="tab"][aria-selected="true"] p {
        color: var(--color-brand-primary) !important;
        font-weight: var(--fw-extrabold) !important;
    }

    /* =====================================================================
       2단계 하위 세부 탭 — Barodap 세그먼트 트랙 스타일 (#EEF1F5)
       ===================================================================== */
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tablist"],
    [data-baseweb="tab-panel"] [data-baseweb="tab-list"] {
        width: 100% !important;
        gap: 6px !important;
        background: var(--color-bg-muted) !important;
        padding: 4px !important;
        border-radius: var(--radius-lg) !important;
        border: 1px solid var(--color-border-default) !important;
        margin-top: 0.1rem !important;
        margin-bottom: 0.85rem !important;
        box-shadow: none !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"] {
        flex: 0 1 auto !important;
        min-height: 33px !important;
        padding: 0.36rem 0.95rem !important;
        border-radius: var(--radius-sm) !important;
        background: transparent !important;
        border: 1px solid transparent !important;
        color: var(--color-text-muted) !important;
        box-shadow: none !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"] p {
        font-size: 0.82rem !important;
        font-weight: var(--fw-semibold) !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"]:hover,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"]:hover {
        color: var(--color-text-primary) !important;
        border-color: transparent !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"],
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"][aria-selected="true"] {
        background: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        color: var(--color-brand-primary) !important;
        box-shadow: var(--shadow-xs) !important;
    }
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][aria-selected="true"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [data-testid="stTab"][data-selected="true"] p,
    [data-testid="stTabPanel"] [data-testid="stTabs"] [role="tab"][aria-selected="true"] p {
        color: var(--color-brand-primary) !important;
        font-weight: var(--fw-bold) !important;
    }

    /* =====================================================================
       KPI 카드 & 상세 구조검토 카드
       ===================================================================== */
    .dw-kpi-card {
        background: var(--color-bg-surface);
        border-radius: var(--radius-xl);
        border: 1px solid var(--color-border-default);
        box-shadow: var(--shadow-xs);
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
        font-weight: var(--fw-bold);
        color: var(--color-text-muted);
        letter-spacing: -0.01em;
        margin-bottom: 0.25rem;
    }
    .dw-kpi-val {
        font-size: 1.5rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        letter-spacing: -0.03em;
        line-height: 1.15;
        font-variant-numeric: tabular-nums;
    }
    .dw-kpi-foot {
        background: var(--color-bg-subtle);
        border-top: 1px solid var(--color-border-subtle);
        padding: 0.5rem 1.05rem;
        font-size: 0.74rem;
        font-weight: var(--fw-bold);
        display: flex;
        align-items: center;
        justify-content: space-between;
    }

    /* 최하위(leaf) KPI/status-card 행 좌우 높이 자동 통일 */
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
        border-radius: var(--radius-xl);
        border: 1px solid var(--color-border-default);
        background: var(--color-bg-surface);
        box-shadow: var(--shadow-xs);
        margin-bottom: 0.85rem;
        overflow: hidden;
        height: 100%;
        display: flex;
        flex-direction: column;
    }
    .status-card h4 {
        margin: 0;
        padding: 0.82rem 1.25rem;
        background: var(--color-bg-subtle);
        border-bottom: 1px solid var(--color-border-subtle);
        font-size: 0.95rem;
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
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
        border-bottom: 1px dashed var(--color-border-subtle);
        font-size: 0.86rem;
        color: var(--color-text-body);
        line-height: 1.55;
    }
    .status-card li:last-child {
        border-bottom: none;
    }

    /* 상태 배지 */
    .badge-ok {
        background-color: var(--color-brand-primary-soft);
        color: var(--color-brand-primary);
        padding: 0.22rem 0.7rem;
        border-radius: var(--radius-pill);
        font-weight: var(--fw-bold);
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-pass {
        background-color: var(--color-success-bg);
        color: var(--color-success-text);
        padding: 0.22rem 0.7rem;
        border-radius: var(--radius-pill);
        font-weight: var(--fw-bold);
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-ng {
        background-color: var(--color-danger-soft);
        color: var(--color-danger-text);
        padding: 0.22rem 0.7rem;
        border-radius: var(--radius-pill);
        font-weight: var(--fw-bold);
        font-size: 0.76rem;
        display: inline-block;
    }
    .badge-warn {
        background-color: var(--color-warning-bg);
        color: var(--color-warning-text);
        padding: 0.22rem 0.7rem;
        border-radius: var(--radius-pill);
        font-weight: var(--fw-bold);
        font-size: 0.76rem;
        display: inline-block;
    }

    /* 최종 판정 배너 */
    .dw-conclusion-ok {
        background: var(--color-brand-primary-soft);
        border: 1px solid rgba(10, 79, 77, 0.25);
        border-radius: var(--radius-xl);
        padding: 1.05rem 1.4rem;
        margin: 0.65rem 0 1.0rem 0;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
    }
    .dw-conclusion-ng {
        background: var(--color-danger-soft);
        border: 1px solid rgba(220, 53, 69, 0.28);
        border-radius: var(--radius-xl);
        padding: 1.05rem 1.4rem;
        margin: 0.65rem 0 1.0rem 0;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 1rem;
    }
    .dw-decision-pill-ok {
        padding: 0.56rem 1.3rem;
        border-radius: var(--radius-lg);
        background: var(--color-brand-primary);
        color: var(--color-text-inverse);
        font-weight: var(--fw-extrabold);
        font-size: 0.94rem;
        box-shadow: var(--shadow-xs);
        white-space: nowrap;
    }
    .dw-decision-pill-ng {
        padding: 0.56rem 1.3rem;
        border-radius: var(--radius-lg);
        background: var(--color-danger);
        color: var(--color-text-inverse);
        font-weight: var(--fw-extrabold);
        font-size: 0.94rem;
        box-shadow: var(--shadow-xs);
        white-space: nowrap;
    }

    /* 인라인 코드·수치 칩 고대비 시인성 개선 */
    .stMarkdown code,
    [data-testid="stMarkdownContainer"] code {
        font-family: var(--font-mono) !important;
        font-size: 0.84rem !important;
        font-weight: var(--fw-bold) !important;
        color: var(--color-brand-primary) !important;
        background-color: var(--color-brand-primary-soft) !important;
        border: 1px solid rgba(10, 79, 77, 0.22) !important;
        border-radius: var(--radius-sm) !important;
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
        border-bottom: 1px dashed var(--color-border-default);
        font-size: 0.90rem;
        color: var(--color-text-primary);
        line-height: 1.65;
    }
    .dw-calc-list li:last-child {
        border-bottom: none;
    }
    .dw-calc-label {
        font-weight: var(--fw-extrabold);
        color: var(--color-text-primary);
        margin-right: 4px;
    }
    .dw-val-chip {
        display: inline-block;
        font-family: var(--font-mono);
        font-weight: var(--fw-bold);
        font-size: 0.84rem;
        color: var(--color-brand-primary);
        background: var(--color-brand-primary-soft);
        border: 1px solid rgba(10, 79, 77, 0.22);
        border-radius: var(--radius-xs);
        padding: 0 6px;
        margin: 0 1px;
        font-variant-numeric: tabular-nums;
    }
    .dw-val-strong {
        display: inline-block;
        font-family: var(--font-mono);
        font-weight: var(--fw-extrabold);
        font-size: 0.86rem;
        color: var(--color-admin-primary);
        background: var(--color-admin-primary-soft);
        border: 1px solid rgba(13, 110, 253, 0.25);
        border-radius: var(--radius-xs);
        padding: 0 7px;
        margin: 0 1px;
        font-variant-numeric: tabular-nums;
    }

    /* Expander 아코디언 카드 디자인 */
    div[data-testid="stExpander"] {
        background: var(--color-bg-surface) !important;
        border: 1px solid var(--color-border-default) !important;
        border-radius: var(--radius-xl) !important;
        box-shadow: var(--shadow-xs) !important;
        overflow: hidden !important;
    }
    div[data-testid="stExpander"] summary {
        background: var(--color-bg-subtle) !important;
        padding: 0.7rem 1.05rem !important;
        font-weight: var(--fw-bold) !important;
        color: var(--color-text-primary) !important;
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
        color: var(--color-brand-primary);
        margin-right: 6px;
        transition: transform var(--duration-fast) var(--ease-standard);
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

    /* 3) 본문·사이드바 상단 여백 확보 */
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
        f'<span style="color:var(--color-text-muted); font-size:0.8rem;">{status_text}</span>'
        f'<span style="color:var(--color-border-strong);">|</span>'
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


def render_html_preview(html_doc: str, height: int = 1300, scrolling: bool = False) -> None:
    """A4 HTML 보고서 실시간 미리보기 렌더링 (scrolling=True 시 components.html로 잘림 방지)."""
    if scrolling or not hasattr(st, "iframe"):
        import streamlit.components.v1 as components
        components.html(html_doc, height=height, scrolling=scrolling)
    else:
        st.iframe(html_doc, height=height)
