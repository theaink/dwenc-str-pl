"""외부 API 없이 100% 로컬 Python + Streamlit으로 동작하는 경량 미니 사용 도우미.

- st.popover("💬 사용 도우미") 기반 (구버전 Streamlit은 st.expander 폴백)
- 모듈별 KDS 구현 기준 추천 질문 버튼 (2열 배치)
- 키워드 점수 매칭 검색 폼 (최근 대화 최대 4건 session_state 유지)
- 모듈별(equip_load / beam_joint / tower_crane_pile) 맞춤형 NG 원인 자동 진단 및 조치 가이드
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

import streamlit as st


# =============================================================================
# 1. 모듈별 로컬 지식베이스 (실제 구현된 KDS 로직 100% 기준)
# =============================================================================
_KNOWLEDGE_BASE: Dict[str, List[Dict[str, object]]] = {
    "equip_load": [
        {
            "id": "qa_input",
            "btn": "기초 허용지내력(qa) 입력법",
            "title": "기초 허용지내력(qa) 및 1차 45° 하중분산",
            "keywords": [
                "기초", "내수압", "허용지내력", "지내력", "qa", "50", "45", "하중분산",
                "접지압", "weq", "활하중", "step1",
            ],
            "answer": (
                "**1) 입력 방법:** STEP 1에서 구조형식을 `기초(내수압포함)`으로 선택하면 활하중(`L`) 열이 **허용지내력 `qa` 기본 `50.0 kN/㎡`**로 자동 전환되며, 지반조사서 기준값으로 직접 수정할 수 있습니다.\n"
                "**2) 1차 검토식:** 기초 두께 $h$에 대한 45° 하중분산 면적 `Aeq = (Lw + 2h)(Bw + 2h)`로 등가 접지압 `weq = Pd / Aeq`를 산정해 `weq ≤ qa`를 검토합니다.\n"
                "**3) 초과 시:** `NG (지내력 초과)`로 분리 판정되며, 장비 적재 감량·기초 두께 확인 또는 실제 지반 허용지내력(`qa`) 재입력이 필요합니다."
            ),
        },
        {
            "id": "early_age",
            "btn": "초기재령(5~10 MPa) 검토법",
            "title": "기초 초기재령(5~10 MPa) 바퀴 지압 vs 펀칭",
            "keywords": [
                "초기재령", "초기", "5", "10", "mpa", "양생", "양생강도", "바퀴", "지압",
                "22.1", "펀칭", "step0", "fck", "fck_min", "200",
            ],
            "answer": (
                "**1) 입력 조건:** STEP 0 최소 양생강도(`fck_min`) 하한이 **`5.0 MPa`**까지 열려 있으며, STEP 1 콘크리트 강도(`fck`)도 5~10 MPa 초기재령 값을 자유롭게 입력할 수 있습니다.\n"
                "**2) 아웃리거 미전개 시 3차 검토:** 타이어 접지면 `200×200 mm`, 보수적 지압계수($\\sqrt{A_2/A_1}=1.0$)를 적용한 **바퀴 지압강도 `φPn,w = 0.65×0.85×fck×200²/1000 = 22.1·fck (kN)`**와 2방향 펀칭(`φVc`) 중 **작은 값(`min`)**으로 `Vu`를 판정합니다.\n"
                "**3) 판정 연동:** 초기재령에서는 바퀴 지압이 먼저 지배해 `NG (기초 바퀴지압 초과)`로 차단되며, 엑셀·의견서에도 동일 반영됩니다."
            ),
        },
        {
            "id": "outrigger_js",
            "btn": "아웃리거 · J/S 보강 설정",
            "title": "아웃리거(0.7P · 지압판 B) 및 J/S 보강 모드",
            "keywords": [
                "아웃리거", "0.7", "0.7p", "지압판", "b", "js", "j/s", "잭서포트",
                "보강", "보 중앙", "슬래브 직하부", "지지간격", "조건부",
            ],
            "answer": (
                "**1) 아웃리거 산정:** 전개(`검토`) 시 최대 축력 `P_out = 0.7·P`, 계수하중 `Pu = 1.6·P_out`을 적용하며, 지압판 `B×B` 기준 요구강도 `fck,req = Pu / (0.65×0.85×B²/1000)`을 검토합니다. 지압판 `B`를 확대하면 요구강도가 `1/B²`로 급감합니다.\n"
                "**2) J/S 보강 3모드(STEP 0):**\n"
                "- `미보강`: 1차(보·기둥) 원스팬 + 2차(슬래브) 원스팬 `Ls`\n"
                "- `보 중앙 J/S`: 1차 하부 직접전달(`OK`) + 2차 원스팬 `Ls` 유지\n"
                "- `슬래브 직하부 J/S`: 1차 `OK` + 2차 유효스팬 `Leff = min(Ls, L_js)` 축소\n"
                "**3) 공중 슬래브 아웃리거:** 전개 시 기둥·벽체 직상부 배치 또는 기초까지 하부 J/S 설치가 필수(`조건부OK`)."
            ),
        },
        {
            "id": "ng_actions",
            "btn": "NG 원인별 조치 순서",
            "title": "NG 유형별 현장 조치 우선순위",
            "keywords": [
                "ng", "조치", "해결", "보강", "강도미달", "초과", "휨", "펀칭",
                "보", "기둥", "대처", "운행불가",
            ],
            "answer": (
                "**1) 강도미달 (`fck < fck_min`):** 양생기간 확보 후 현장 슈미트/공시체 강도 확인 또는 STEP 0 최소 양생강도 조건 재확인.\n"
                "**2) 기초 지내력 초과:** 장비 적재 감량, 기초 두께 확인 또는 지반조사서 허용지내력(`qa`) 반영.\n"
                "**3) 기초 바퀴지압 / 아웃리거 지압 초과:** 강재 지압판 `B` 확대(예: 600→900 mm), 복공판/철판 하중분산, 양생강도 상향.\n"
                "**4) 보·기둥 / 슬래브 휨 / 펀칭 초과:** ① 적재하중 감량(STEP 2 적재조정) ② `보 중앙 J/S` 또는 `슬래브 직하부 J/S` 보강 ③ 기둥·보 직상부 운행경로 제한."
            ),
        },
        {
            "id": "extra_loads_report",
            "btn": "",
            "title": "충격계수(Im)·잔여하중·추가적재 및 관리자 모드",
            "keywords": [
                "충격계수", "im", "잔여", "drem", "추가적재", "d+", "마감",
                "엑셀", "관리자", "보안코드", "보고서", "의견서", "편집", "삭제",
            ],
            "answer": (
                "- **충격계수(`Im`):** STEP 0에서 설정(KDS 41 10 15 기본 `1.30`, 서행 시 `1.20`).\n"
                "- **잔여고정하중(`D`) / 추가적재(`D+`):** 미시공 잔여하중 `D`는 1차 여유하중(`L + 0.75D`)에 가산되고, 기시공 마감·추가적재 `D+`는 2차 휨 고정하중 `wD`에 가산됩니다.\n"
                "- **커스텀 장비 관리:** `2. 장비 DB 관리` 탭에서 직접 추가한 현장 특수장비는 언제든 수정·삭제할 수 있습니다.\n"
                "- **관리자 모드:** `3. 검토의견서` 탭에서 보안코드 인증 시 **수식 연동 엑셀(.xlsx) 다운로드** 및 **유의사항·의견 문구 직접 편집**이 열립니다."
            ),
        },
    ],
    "beam_joint": [
        {
            "id": "v_vs_h",
            "btn": "수직 vs 수평 이어치기 차이",
            "title": "수직 이어치기 vs 수평 이어치기 검토 원리",
            "keywords": [
                "수직", "수평", "차이", "비교", "전단마찰", "원리", "개념",
                "avf", "ast", "vnh", "0.20", "하한",
            ],
            "answer": (
                "**1) 수직 이어치기(보 길이방향 타설 중단면):** 계수전단력 `Vu`에 대해 보유 인장주근(`Ast`)의 전단마찰 내력을 검토합니다(`Avf = Vu / (φ·fy·μ)`). 2차 본사 검토 시 위치 감소계수는 보수적 하한 **`0.20`**을 적용합니다.\n"
                "**2) 수평 이어치기(보 춤 중간 수평 타설면):** 단위길이당 수평전단력 `Vnh,1m = αq·Vn·(1000/d)`에 대해 기존 스터럽(`Asv,1m,eq`) 부족분을 다우얼바로 보강하고, 상·하부 타설 구간별 **정착길이(`ld`, 90° 갈고리 `ldh`)**를 함께 만족해야 최종 `OK` 판정됩니다."
            ),
        },
        {
            "id": "dxf_manual",
            "btn": "DXF 업로드 · 직접 입력",
            "title": "DXF 보 일람표 자동 분석(D35·다단배근 지원) 및 통합 의견서",
            "keywords": [
                "dxf", "도면", "업로드", "일람표", "직접", "입력", "이종직경", "d35",
                "bot_dia", "하부직경", "검토의견서", "다중", "여러개", "검색",
            ],
            "answer": (
                "**1) DXF 도면 로드:** 좌측 패널에 CAD `.dxf` 보 일람표를 올리면 층별 부호·단면(`END`/`CENTER`)·상/하부 주근(`D10~D35`, 이종직경 및 2~3단 배근 포함)·스터럽을 자동 추출합니다.\n"
                "**2) 직접 입력:** 도면 없이도 STEP 1에서 단면·주근·스터럽을 바로 수정해 검토할 수 있으며, 수직↔수평 탭 간 제원이 자동 동기화됩니다.\n"
                "**3) 다중 부재 의견서:** `검토의견서 · 관리자 모드` 탭에서 부호를 검색해 여러 부재를 한 번에 선택하면 **갑지(요약) + 별첨(부재별 상세·NG 위치안내도)** A4 의견서로 출력됩니다."
            ),
        },
        {
            "id": "h_std_prec",
            "btn": "수평 일반 vs 정밀모드 (T형보)",
            "title": "수평 일반모드 vs 정밀모드 · 독립보 체크박스",
            "keywords": [
                "일반", "정밀", "정밀모드", "t형보", "t형", "독립보", "직사각형",
                "체크박스", "+m", "-m", "포락", "압축대", "전단흐름", "αq", "타설높이",
            ],
            "answer": (
                "**1) 일반모드(기본):** 타설 높이와 무관하게 최대 균일 전단흐름(`αq = 1.00`)을 보수적으로 적용합니다.\n"
                "**2) 정밀모드(관리자 인증):** 모멘트 방향(`-M` / `+M` / 양방향 포락)과 타설 높이(`h_joint`)에 따라 균열단면 압축대 내부의 전단흐름 저감(`αq`)을 반영합니다.\n"
                "**3) T형보 기본 & 독립보 토글:** 기본(체크 해제)은 **슬래브 일체 T형보**로 `+M` 상부압축대 저감을 금지(`αq = 1.00`)합니다. 상부 슬래브가 없는 테두리보·독립보일 때만 **`독립보(직사각형 단면)`** 체크박스를 켜세요."
            ),
        },
        {
            "id": "crushing_ng",
            "btn": "콘크리트 압괴 상한 NG 대처",
            "title": "전단마찰 콘크리트 압괴 상한 초과(NG) 대처법",
            "keywords": [
                "압괴", "상한", "상한강도", "초과", "ng", "대처", "조치",
                "vn_sf_max", "vnh_max", "500", "8.4", "fck", "fy", "fyt",
            ],
            "answer": (
                "**1) 발생 원인:** KDS 14 20 22 전단마찰 상한(거칠기 처리면 `min(0.2fck, 3.3+0.08fck, 11.0)·Ac`, 미처리면 `μ=0.6`은 `min(0.2fck, 5.5)·Ac`) 초과 시 철근 보강만으로는 해결 불가하므로 **NG** 판정됩니다.\n"
                "**2) 대처 순서:**\n"
                "- ① 과보수 `ΦVn` 가정 대신 **구조계산서 실제 계수전단력 `Vu`** 입력 적용\n"
                "- ② 수직은 이어치기 위치를 단부에서 이격(2차 검토 `x ≥ x_safe`), 수평은 표면 거칠기(`μ ≥ 1.0`) 확보 또는 타설 높이 조정\n"
                "- ③ 불가 시 보 단면(`bw`, `H`) 확대 또는 콘크리트 강도(`fck`) 상향 검토"
            ),
        },
        {
            "id": "anchorage_detail",
            "btn": "",
            "title": "수평 보강근 정착길이(ld·90° 갈고리·SD600 강도계수)",
            "keywords": [
                "정착", "정착길이", "갈고리", "90", "0.7", "피복", "초과철근",
                "다우얼", "다웰", "ld", "ldh", "d16", "스터럽", "sd600",
            ],
            "answer": (
                "- **일자(`ld`) vs 90° 갈고리(`ldh`):** 상·하부 타설 구간 가용 깊이(`h - c`)를 개별 판정하며 KDS 14 20 52 강도보정계수(`ψg`: SD400=1.0, SD500=1.15, SD600=1.30)를 반영합니다.\n"
                "- **90° 갈고리 0.7 저감:** 측면 피복 `≥ 65 mm`·단부 피복 `≥ 50 mm` 확보 시 적용 가능합니다.\n"
                "- **타설면 위치 주의:** 타설면이 순피복(`h_joint ≤ cover` 또는 `≥ H - cover`) 내부에 걸치면 폐쇄형 스터럽이 관통하지 못하므로 기존 스터럽 저항을 인정하지 않습니다."
            ),
        },
    ],
    "tower_crane_pile": [
        {
            "id": "phc_uplift_rule",
            "btn": "PHC 허용압축 · 인발 10% 기준",
            "title": "PHC D500/D600 허용압축지지력 및 인발 10% 자동 연동",
            "keywords": [
                "phc", "d500", "d600", "압축", "인발", "10%", "지지력", "배치", "중심", "2.5d", "1.25d",
            ],
            "answer": (
                "**1) PHC 말뚝 제원:** `PHC D500`(기본 압축 `2,100 kN`) 및 `PHC D600`(기본 압축 `2,800 kN`) 전용이며, **허용인발지지력은 허용압축지지력의 `10%`**로 자동 연동됩니다.\n"
                "**2) 배치 원칙:** 기초 중심 `(0, 0)`에 1본을 필수 배치하고(`5/7/9/11/13본`), 최소 중심간격 **`2.5D`**, 외곽 연단거리 **`1.25D`**를 우선 확보하며 기초판 폭은 `0.1m` 단위로 올림합니다."
            ),
        },
        {
            "id": "crane_db_and_loads",
            "btn": "타워 기종 DB · 다중 지브각",
            "title": "타워크레인 기종별 제원 DB 저장/불러오기 및 다중 지브각 포락",
            "keywords": [
                "기종", "db", "불러오기", "저장", "하중", "제원표", "지브", "러핑", "m", "v", "h", "mt", "토션",
            ],
            "answer": (
                "**1) 타워 기종 DB:** 좌측 패널 상단 `저장된 타워 기종 불러오기` 또는 `3. 타워 기종 DB 관리` 탭에서 기종·용량·지브 길이별 하중을 즉시 불러오거나 새로 저장해 재사용할 수 있습니다.\n"
                "**2) 다중 지브각 제원표:** 러핑 크레인처럼 지브 각도(`16°~85°`, 역모멘트 포함)별 하중이 여러 줄인 경우 `가동시 다중 지브각 제원표 입력`을 켜면 전 각도·360° 선회를 자동 포락 검토합니다."
            ),
        },
        {
            "id": "pile_len_tip",
            "btn": "말뚝 길이 L · 풍화암 1m 근입",
            "title": "모델링 말뚝 길이 L 및 선단 지지층 프리셋",
            "keywords": [
                "길이", "말뚝길이", "풍화암", "연암", "풍화토", "선단", "근입", "스프링", "kv", "구속",
            ],
            "answer": (
                "**1) 말뚝 길이 L 설정:** 좌측 패널에서 `모델링 말뚝 길이 L (m)`(기본 `12.0 m`, 예: `7.0 m`)을 지정하면 1D Winkler FEM과 MIDAS 말뚝 Beam 요소에 동일 적용됩니다.\n"
                "**2) 선단 지지층:** 기본값은 길이와 무관하게 **하부 1m 풍화암 근입(`kh = 120,000 kN/m³`, 선단 연직 구속 `Dz`)**이며, 비암반 현장(`풍화토`, `별도 암반 근입 없음`) 선택 시 KDS 약산식 연직 스프링(`Kv`)을 자동 권장합니다."
            ),
        },
        {
            "id": "opinion_and_midas",
            "btn": "A4 의견서 · MIDAS 전문가 모드",
            "title": "A4 구조검토의견서(갑지) 상시 출력 및 담당자 전문가 모드",
            "keywords": [
                "의견서", "갑지", "보안코드", "담당코드", "전문가", "엑셀", "midas", "마이다스", "api", "mapi", "dry-run",
            ],
            "answer": (
                "**1) A4 검토의견서(갑지):** `4. 구조검토의견서(갑지)` 탭에서 보안코드 없이 언제든 현장 회신용 HTML 의견서를 미리보고 다운로드할 수 있습니다.\n"
                "**2) 전문가 모드(담당자 보안코드):** 인증 시 **원본 엑셀(`.xlsx`) 다운로드**, **의견서 문구 직접 편집**, **`5. MIDAS GEN NX 연동` 탭**(`.mgbx` 모델 생성·실서버 해석·Phase 1 vs GEN NX 비교표)이 열립니다."
            ),
        },
    ],
}


# =============================================================================
# 2. 모듈별 NG 상태 자동 진단 및 키워드 점수 매칭 헬퍼
# =============================================================================
def _build_ng_diagnosis(module_key: str, ng_statuses: List[str]) -> str:
    """모듈 도메인에 맞는 NG 원인 및 체크 포인트를 정확히 생성."""
    unique_ordered = list(dict.fromkeys(str(s).strip() for s in ng_statuses if str(s).strip()))
    counts: Dict[str, int] = {}
    for s in ng_statuses:
        k = str(s).strip()
        if k:
            counts[k] = counts.get(k, 0) + 1

    summary_parts = [f"`{k}` ({counts[k]}건)" for k in unique_ordered]
    lines = [f"**현재 NG 총 {len(ng_statuses)}건 감지:** " + ", ".join(summary_parts)]
    joined = " ".join(unique_ordered)
    checks: List[str] = []

    if module_key == "tower_crane_pile":
        if "인발" in joined:
            checks.append("• **말뚝 인발지지력(압축의 10%) 초과:** 말뚝 간격(`max_pile_spacing_m`) 및 기초판 폭(`max_cap_width_m`)·두께(`max_cap_thickness_m`)를 확대해 자중과 저항 팔길이를 늘리거나, 말뚝 본수(7~13본) 또는 설계 허용압축지지력을 상향하세요.")
        if "압축지지력" in joined:
            checks.append("• **말뚝 압축지지력 초과:** `PHC D600` 후보를 활성화하거나, 다수 본수 배치가 가능하도록 최대 기초판 폭을 완화하세요.")
        if "수평변위" in joined or "말뚝 허용 휨모멘트" in joined or "말뚝 휨" in joined or "말뚝 전단" in joined:
            checks.append("• **말뚝 수평거동(변위·휨모멘트·전단) 초과:** `PHC D600` 적용, 말뚝 본수 증가(수평분담력 감소), 두부 고정(`Fixed`) 적용, 또는 실제 지반조사서의 상부 `kh` 값을 반영하세요.")
        if "기초판" in joined and ("펀칭" in joined or "전단" in joined):
            checks.append("• **기초판 전단 / 2방향 펀칭전단 부족:** 기초판 두께(`H_cap`) 또는 콘크리트 설계기준압축강도(`fck`)를 상향하세요.")
        if "기초판" in joined and ("휨" in joined or "철근" in joined):
            checks.append("• **기초판 휨강도 / 배근 한계 부족:** 기초판 두께(`H_cap`)를 키우거나 철근 항복강도(`fy`)·콘크리트 강도(`fck`)를 상향하세요.")
        if "폭" in joined or "마스트" in joined:
            checks.append("• **기초판 폭 기하 제약:** 마스트 폭 및 외곽 `1.25D` 연단거리를 수용할 수 있도록 `최대 기초판 폭(max_cap_width_m)`을 확대하세요.")
        if not checks:
            checks.append("• **기초 제원 조정 필요:** 상세 검토 결과표에서 D/C > 1.0인 지배 항목을 확인하고 말뚝 본수·간격·기초판 두께를 확대하세요.")

    elif module_key == "beam_joint":
        if "압괴" in joined or "상한" in joined:
            checks.append("• **콘크리트 압괴 상한 초과:** 철근 추가만으로 해결 불가합니다. 실제 구조계산서 `Vu` 입력, 단부 이격(`x ≥ x_safe`), 표면 거칠기(`μ ≥ 1.0`) 확보 또는 단면·`fck` 상향을 검토하세요.")
        if "정착" in joined:
            checks.append("• **보강근 정착길이 부족:** 90° 표준갈고리(`ldh`) 및 측면·단부 피복 확보(`0.7` 저감), 작은 직경 다우얼(D13/D16) 다수 배근, 또는 타설면 높이(`h_joint`) 조정을 검토하세요.")
        if "전단마찰" in joined or "보강" in joined:
            checks.append("• **전단마찰 철근량 부족:** 산정된 추가 보강근(수직 다우얼 / 수평 `EA/m` 다우얼)을 이어치기면에 정착길이 이상 매립 시공하세요.")
        if not checks:
            checks.append("• **보 이어치기 상세 확인:** 단면 상세 카드에서 전단강도·전단마찰·정착길이 중 미달 항목을 확인하세요.")

    else:
        if "강도미달" in joined:
            checks.append("• **강도미달:** STEP 1 구역 `fck`가 STEP 0 최소 양생강도(`fck_min`) 미만입니다. 양생기간 확보 또는 현장 강도 조건을 확인하세요.")
        if "지내력" in joined:
            checks.append("• **기초 지내력 초과:** 45° 분산 접지압(`weq`) > 허용지내력(`qa`). 장비 적재 감량, 기초 두께 또는 지반조사서 실제 `qa` 값을 확인하세요.")
        if "바퀴지압" in joined:
            checks.append("• **기초 바퀴지압 초과:** 초기재령 `22.1·fck` 지압강도 초과. 양생강도 확보, 강재 복공판/철판 하중분산 또는 적재 감량이 필요합니다.")
        if "기초 지압" in joined:
            checks.append("• **기초 아웃리거 지압 초과:** STEP 0 지압판 크기 `B`를 확대(예: 600→900 mm)하거나 기초 콘크리트 강도를 상향하세요.")
        if "펀칭" in joined:
            checks.append("• **펀칭전단 초과:** 최대 윤하중(`Vu`) > `φVc`. 적재 감량, 차체 중량이 작은 장비로 변경 또는 철판 하중분산을 검토하세요.")
        if "휨" in joined:
            checks.append("• **슬래브 휨 초과:** STEP 0 J/S 모드를 `슬래브 직하부 J/S`로 전환해 유효스팬(`Leff`)을 줄이거나 적재하중을 감량하세요.")
        if "보·기둥" in joined:
            checks.append("• **보·기둥 여유하중 초과:** STEP 0에서 `보 중앙 J/S` 이상 보강을 적용하거나 적재하중 감량·운행경로 조정이 필요합니다.")
        if not checks:
            checks.append("• **일반 보강 필요:** STEP 3 상세 산정근거에서 초과 항목의 D/C 비를 확인하고 보강(J/S) 또는 하중 감량을 적용하세요.")

    return "\n".join(lines + [""] + checks)


def _search_knowledge(module_key: str, query: str) -> Tuple[str, str]:
    """입력 키워드와 지식베이스 항목 간 점수 매칭으로 최적 답변 반환."""
    entries = _KNOWLEDGE_BASE.get(module_key, [])
    q_norm = re.sub(r"\s+", " ", str(query or "").strip().lower())
    tokens = [t for t in re.split(r"[\s,./()·+\-]+", q_norm) if t]

    best_entry: Optional[Dict[str, object]] = None
    best_score = 0

    for item in entries:
        score = 0
        title_l = str(item["title"]).lower()
        ans_l = str(item["answer"]).lower()
        kws = [str(k).lower() for k in item["keywords"]]  # type: ignore[index]

        if q_norm and q_norm in title_l:
            score += 8
        for kw in kws:
            if kw in q_norm:
                score += 6
            for tok in tokens:
                if len(tok) >= 2 and (tok == kw or tok in kw or kw in tok):
                    score += 3
        for tok in tokens:
            if len(tok) >= 2:
                if tok in title_l:
                    score += 2
                elif tok in ans_l:
                    score += 1

        if score > best_score:
            best_score = score
            best_entry = item

    if best_entry is not None and best_score > 0:
        return str(best_entry["title"]), str(best_entry["answer"])

    hint_btns = [str(e["btn"]) for e in entries if e.get("btn")]
    return (
        "관련 항목 안내",
        "입력하신 키워드와 정확히 일치하는 항목이 없습니다. 위 추천 버튼을 누르거나 아래 키워드로 검색해 보세요:\n"
        + " · ".join(f"`{b}`" for b in hint_btns),
    )


def _push_history(hist_key: str, q_label: str, title: str, answer: str) -> None:
    hist: List[Dict[str, str]] = list(st.session_state.get(hist_key, []))
    hist.insert(0, {"q": q_label, "title": title, "a": answer})
    st.session_state[hist_key] = hist[:4]


# =============================================================================
# 3. 공개 렌더링 함수
# =============================================================================
def render_mini_helper(
    module_key: str,
    title: str = "사용 도우미",
    current_ng_statuses: Optional[List[str]] = None,
) -> None:
    """모듈 사이드바/상단에 배치하는 로컬 경량 사용 도우미."""
    hist_key = f"mini_helper_hist_{module_key}"
    if hist_key not in st.session_state:
        st.session_state[hist_key] = []

    ng_list = [str(s).strip() for s in (current_ng_statuses or []) if str(s).strip()]
    pop_label = f"💬 사용 도우미 (NG {len(ng_list)})" if ng_list else "💬 사용 도우미"

    container_ctx = (
        st.popover(pop_label, width="stretch")
        if hasattr(st, "popover")
        else st.expander(pop_label, expanded=False)
    )

    with container_ctx:
        st.markdown(f"**📘 {title}**")
        st.caption("외부 API 미사용 · KDS 구현 기준 로컬 안내")

        if ng_list:
            if st.button(
                f"🔍 현재 NG({len(ng_list)}건) 원인 바로 보기",
                type="primary",
                width="stretch",
                key=f"mh_{module_key}_ng_diag_btn",
            ):
                _push_history(
                    hist_key,
                    f"현재 NG({len(ng_list)}건) 원인 진단",
                    "현재 NG 원인 및 체크 포인트",
                    _build_ng_diagnosis(module_key, ng_list),
                )

        faq_items = [e for e in _KNOWLEDGE_BASE.get(module_key, []) if e.get("btn")]
        for i in range(0, len(faq_items), 2):
            c1, c2 = st.columns(2, gap="small")
            for col, item in zip((c1, c2), faq_items[i : i + 2]):
                with col:
                    if st.button(
                        str(item["btn"]),
                        width="stretch",
                        key=f"mh_{module_key}_faq_{item['id']}",
                    ):
                        _push_history(
                            hist_key,
                            str(item["btn"]),
                            str(item["title"]),
                            str(item["answer"]),
                        )

        with st.form(key=f"mh_{module_key}_search_form", clear_on_submit=True):
            q_col, b_col = st.columns([3.0, 1.1], gap="small")
            with q_col:
                q_in = st.text_input(
                    "키워드 검색",
                    placeholder="예: 인발, 풍화암, 지내력, 압괴...",
                    label_visibility="collapsed",
                    key=f"mh_{module_key}_search_in",
                )
            with b_col:
                submitted = st.form_submit_button("검색", width="stretch")
            if submitted and q_in.strip():
                t_res, a_res = _search_knowledge(module_key, q_in.strip())
                _push_history(hist_key, q_in.strip(), t_res, a_res)

        history: List[Dict[str, str]] = st.session_state.get(hist_key, [])
        if history:
            st.markdown("---")
            h_top1, h_top2 = st.columns([2.5, 1.0])
            with h_top1:
                st.caption(f"최근 안내 ({len(history)}/4)")
            with h_top2:
                if st.button("지우기", key=f"mh_{module_key}_clear_btn", width="stretch"):
                    st.session_state[hist_key] = []
                    st.rerun()

            for entry in history:
                st.markdown(f"**Q. {entry['q']}** — *{entry['title']}*")
                st.markdown(entry["a"])
                st.markdown("")
