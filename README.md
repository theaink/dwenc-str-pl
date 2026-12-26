# DAEWOO E&C 건축구조 기술지원 통합 플랫폼

㈜대우건설 건축기술팀의 현장 구조검토 업무를 웹 기반으로 표준화·자동화하는 **모듈형 기술지원 플랫폼**입니다.

## 실행 방법
- **사내 공유 실행:** `사내공유_서버실행.bat` 더블클릭
- **터미널 실행:** `python -m streamlit run app.py`
- **접근 코드:** 공용 접속 `2788` (환경변수 `APP_ACCESS_CODE`로 변경 가능) / 엑셀·정밀모드 보안코드 `ekaekd` (환경변수 `ADMIN_PRECISION_CODE`로 변경 가능)

## 현재 탑재 모듈
1. **RC 보 이어치기 보강 검토** (`modules/beam_joint/`) — CAD(DXF) 보 일람표 파싱 + KDS 수직/수평 이어치기 전단마찰 보강 + 정착길이 검토 + HTML 계산서
2. **골조 건설장비 운행 구조검토** (`modules/equip_load/`) — 3단계 구조검토(1차 보·기둥 / 2차 슬래브 실제 휨강도 `φMn` / 3차 펀칭전단 `φVc` + 내수압 지압강도) + 3모드 J/S 보강 + KCESI 1,422종 DB(대표장비 사용자 지정) + A4 HTML 의견서(갑지) + 보안코드 잠금 엑셀 다운로드
3. **타워크레인 PHC 말뚝기초 검토** (`modules/tower_crane_pile/`) — 360° 선회 반력 + 다층 1D Winkler FEM + 중심 1본·외곽 1.25D 자동 최적 설계(Top 3) + KDS 14 20 기초판 전단·배근 + 담당자 보안코드(전문가 모드) 기반 엑셀 리포트 & MIDAS GEN NX REST API 자동 모델링 연동

## 향후 새 검토 모듈 추가 방법 (3단계)
1. `modules/<모듈명>/page.py` 파일 생성 및 `def render():` 함수 구현
2. `modules/registry.py`의 `ACTIVE_MODULES` 리스트에 `PlatformModule(...)` 항목 1개 추가
3. 앱 재실행 시 홈 대시보드 카드와 좌측 사이드바 메뉴에 자동 등록됩니다.
