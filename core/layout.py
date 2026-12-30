"""플랫폼 전 모듈 공통 레이아웃 컴포넌트 (`ModuleLayout`, `ModuleHeader`, `ModuleTabs`).

모든 구조검토 모듈이 동일한 3단 수직 표준 구조를 따르도록 통일한다:
1) 상단 1줄 콤팩트 헤더 (`ModuleHeader`): 좌측 모듈명 + 적용 KDS 기준 / 우측 검토 저장·불러오기 버튼
2) 메인 탭 영역 (`ModuleTabs`): 헤더 바로 아래 1줄 고정
3) 본문 입력 영역: 탭 바로 아래에서 즉시 STEP 0 → STEP 1 → STEP 2 순차 배치
"""

from __future__ import annotations

from html import escape
from typing import Any, Callable, Sequence

import streamlit as st


def render_project_io_actions(
    *,
    key_prefix: str,
    save_json_str: str,
    save_filename: str,
    save_help: str,
    parse_fn: Callable[[bytes], dict[str, Any]],
    preview_fn: Callable[[dict[str, Any]], str],
    pending_session_key: str,
) -> None:
    """공통 1줄 헤더 우측 `💾 검토 저장` · `📂 불러오기` 액션 버튼 쌍."""
    c_save, c_load = st.columns(2, gap="small")
    with c_save:
        st.download_button(
            label="💾 검토 저장",
            data=save_json_str.encode("utf-8"),
            file_name=save_filename,
            mime="application/json",
            width="stretch",
            key=f"{key_prefix}_proj_save_dl_btn",
            help=save_help,
        )
    with c_load:
        with st.popover("📂 불러오기", width="stretch"):
            st.markdown("##### 📂 저장된 검토 파일 (.json) 불러오기")
            st.caption("이전에 **`💾 검토 저장`**으로 내려받은 `.json` 파일을 선택하면 입력 조건이 즉시 복원됩니다.")
            up_proj = st.file_uploader(
                "검토 프로젝트 파일 선택 (.json)",
                type=["json"],
                key=f"{key_prefix}_proj_load_uploader",
                label_visibility="collapsed",
            )
            if up_proj is not None:
                try:
                    parsed_proj = parse_fn(up_proj.getvalue())
                    st.info(preview_fn(parsed_proj))
                    if st.button(
                        "✅ 이 조건으로 즉시 복원",
                        type="primary",
                        width="stretch",
                        key=f"{key_prefix}_proj_apply_load_btn",
                    ):
                        st.session_state[pending_session_key] = parsed_proj
                        st.rerun()
                except Exception as exc:
                    st.error(f"파일 읽기 오류: {exc}")


class ModuleHeader:
    """모든 모듈 최상단 1줄 콤팩트 헤더 컴포넌트."""

    @staticmethod
    def render(
        title: str,
        kds_caption: str = "",
        *,
        summary_html: str = "",
        right_actions: Callable[[], None] | None = None,
        action_ratio: tuple[float, float] = (4.2, 1.1),
        key: str = "default",
    ) -> None:
        """1줄 콤팩트 헤더를 렌더링한다."""
        title_esc = escape(title)
        sub_html = (
            f'<span class="dw-slim-sub">{escape(kds_caption)}</span>'
            if kds_caption
            else ""
        )

        if right_actions is None:
            right_block = (
                f'<div class="dw-slim-summary">{summary_html}</div>'
                if summary_html
                else ""
            )
            st.markdown(
                f'<div class="dw-slim-header">'
                f'<div class="dw-slim-title-wrap">'
                f'<span class="dw-slim-title">{title_esc}</span>'
                f'{sub_html}'
                f'</div>'
                f'{right_block}'
                f'</div>',
                unsafe_allow_html=True,
            )
            return

        with st.container(border=False, key=f"dw_module_header_{key}"):
            c_left, c_right = st.columns(
                list(action_ratio),
                gap="small",
                vertical_alignment="center",
            )
            with c_left:
                summary_inline = (
                    f'<div class="dw-slim-summary" style="justify-content:flex-start;">{summary_html}</div>'
                    if summary_html
                    else ""
                )
                st.markdown(
                    f'<div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:0.6rem;">'
                    f'<div class="dw-slim-title-wrap">'
                    f'<span class="dw-slim-title">{title_esc}</span>'
                    f'{sub_html}'
                    f'</div>'
                    f'{summary_inline}'
                    f'</div>',
                    unsafe_allow_html=True,
                )
            with c_right:
                right_actions()


class ModuleTabs:
    """헤더 바로 아래 1줄로 고정되는 메인 기능 전환 탭 컴포넌트."""

    @staticmethod
    def render(labels: Sequence[str]):
        return st.tabs(list(labels))


class ModuleLayout:
    """모듈 표준 레이아웃 파사드 (Header · Project I/O · Tabs · Footer Disclaimer)."""

    @staticmethod
    def header(
        title: str,
        kds_caption: str = "",
        *,
        summary_html: str = "",
        right_actions: Callable[[], None] | None = None,
        action_ratio: tuple[float, float] = (4.2, 1.1),
        key: str = "default",
    ) -> None:
        ModuleHeader.render(
            title=title,
            kds_caption=kds_caption,
            summary_html=summary_html,
            right_actions=right_actions,
            action_ratio=action_ratio,
            key=key,
        )

    @staticmethod
    def project_io_actions(
        *,
        key_prefix: str,
        save_json_str: str,
        save_filename: str,
        save_help: str,
        parse_fn: Callable[[bytes], dict[str, Any]],
        preview_fn: Callable[[dict[str, Any]], str],
        pending_session_key: str,
    ) -> None:
        render_project_io_actions(
            key_prefix=key_prefix,
            save_json_str=save_json_str,
            save_filename=save_filename,
            save_help=save_help,
            parse_fn=parse_fn,
            preview_fn=preview_fn,
            pending_session_key=pending_session_key,
        )

    @staticmethod
    def tabs(labels: Sequence[str]):
        return ModuleTabs.render(labels)

    @staticmethod
    def footer_disclaimer(text: str, label: str = "[엔지니어링 면책 고지]") -> None:
        """화면 최하단(Footer) 면책 고지 배너 렌더링."""
        st.markdown(
            f'<div class="dw-footer-disclaimer">'
            f'⚠️ <b>{escape(label)}</b> {escape(text)}'
            f'</div>',
            unsafe_allow_html=True,
        )


def render_module_header(
    title: str,
    kds_caption: str = "",
    *,
    summary_html: str = "",
    right_actions: Callable[[], None] | None = None,
    action_ratio: tuple[float, float] = (4.2, 1.1),
    key: str = "default",
) -> None:
    ModuleHeader.render(
        title=title,
        kds_caption=kds_caption,
        summary_html=summary_html,
        right_actions=right_actions,
        action_ratio=action_ratio,
        key=key,
    )


def render_module_tabs(labels: Sequence[str]):
    return ModuleTabs.render(labels)


def render_module_footer_disclaimer(text: str, label: str = "[엔지니어링 면책 고지]") -> None:
    ModuleLayout.footer_disclaimer(text=text, label=label)
