# AI 작업 지침 (dwenc-str-pl)

## 1. 프로젝트 핵심 구조
- 스택: Python, Streamlit, HTML/CSS (A4 계산서/의견서 렌더링)
- 진입점: `app.py` (모듈 등록은 `modules/registry.py`의 `ACTIVE_MODULES` 사용)
- 주요 모듈: `modules/equip_load/` (건설장비 운행 검토), `modules/beam_joint/` (RC 보 이어치기), `modules/tower_crane_pile/` (타워크레인 PHC 말뚝기초 자동 설계 · MIDAS GEN NX 연동)
- 인계/작업 요약 문서: `HANDOFF_NOTES.md` (다른 PC 작업 시 최신 현황 및 다음 TODO 확인)
- 로컬 KDS 공식 기준 캐시: `data/kds_cache/` (동기화 `tools/sync_kds_cache.py`, 오프라인 조회/뷰어 `core/kds_store.py`)
- 새 모듈 추가 시: `modules/<모듈명>/page.py`에 `def render():` 구현 후 `registry.py`에 등록

## 2. 코딩 규칙
- UI 코드와 KDS 구조계산 로직은 분리 유지.
- KDS 설계기준·수식 검증 시 웹 검색보다 `data/kds_cache/` 로컬 공식 원문(`core/kds_store.py`)을 최우선 참조.
- UI 텍스트·주석·계산서 항목은 한국어, 변수/함수명은 영문 스네이크 케이스 사용.
- 기존 정상 작동하는 수식, DB 연동, 보안코드 로직은 요청 없이 임의로 리팩토링 금지.

## 3. 토큰 절약 및 작업 방식
- 사용자가 지정한 파일(`@파일명`)과 함수 위주로만 읽고 수정하며, 불필요한 전체 프로젝트 탐색 금지.
- 여러 파일에 걸친 수정은 코드 작성 전 3~5줄로 수정 계획을 먼저 보고하고 승인 후 진행.
- 답변은 핵심 변경 사항 위주로 간결하게 작성.