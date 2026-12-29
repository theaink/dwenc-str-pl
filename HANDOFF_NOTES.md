# 프로젝트 인계 및 이어서 작업하기 노트 (`HANDOFF_NOTES.md`)

다른 PC에서 `git clone https://github.com/theaink/dwenc-str-pl.git` 후 바로 이어서 개발·검토할 수 있도록 현재 구현 상태, 설계 기준, 검증 결과, 다음 작업 후보를 정리한 문서입니다.

- **최종 업데이트:** 2026-12-29 (`main` 브랜치, 최신 커밋 `7446093` 기준)
- **GitHub 저장소:** `https://github.com/theaink/dwenc-str-pl.git`
- **배포 주소:** `https://dwenc-str-pl.streamlit.app/` *(하위 모듈만 수정된 커밋 반영 시 앱 우측 하단 `Manage app → ⋮ → Reboot app` 권장)*
- **테스트 검증 상태:** `pytest -q` → **55 passed, 2 skipped (실패 0건, 100% 통과)** *(standalone 대조 2건은 외부 폴더 부재 시 자동 skip)*

---

## 1. 다른 PC에서 바로 실행하는 방법

```powershell
git clone https://github.com/theaink/dwenc-str-pl.git
cd dwenc-str-pl
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pytest.exe -q
.\.venv\Scripts\streamlit.exe run app.py --server.port 8501
```
- **플랫폼 접속 코드 / 전문가 보안코드:** `core/auth.py` 관리 (사내 공유 코드 사용, 보안코드/MAPI-Key/KCSC API 키는 외부 유출 주의 — `.env`는 `.gitignore` 제외됨).
- **폐쇄망 / 오프라인 호환:** 외부 CDN(`fonts.googleapis.com`, `cdn.jsdelivr.net` 등) 의존성 **0개**. 모든 차트·3D 뷰어·미니 CAD 스케치패드·A4 의견서·KDS 원문 캐시는 100% 오프라인 동작.
- **로컬 KDS 공식 원문 캐시 (`data/kds_cache/`):**
  - 8종 공식 기준 동기화 대상 (`KDS 11 50 05`, `11 50 15`, `14 20 20`, `14 20 22`, `14 20 50`, `14 20 52`, `14 20 70`, `41 12 00` — `tools/sync_kds_cache.py`에 `115005 얕은기초 설계기준` 포함).
  - 기준 개정 시 수동 재동기화: `$env:KCSC_API_KEY="..."; python tools/sync_kds_cache.py; Remove-Item Env:KCSC_API_KEY`

---

## 2. 플랫폼 전체 구성 (3개 활성 모듈)

- **전역 디자인 시스템:** `.streamlit/config.toml` 및 `core/theme.py` 토큰화 (Deep Teal `#0A4F4D` + Corporate Blue `#0D6EFD`, `#F7F8F9` 도트 그리드 캔버스, 순백 사이드바, 로컬 폰트 스택 + `tabular-nums`).

| 모듈 | 경로 | 핵심 기능 | 레이아웃 / 문서 |
| :--- | :--- | :--- | :--- |
| **1. 장비하중 검토** | `modules/equip_load/` | 슬래브 위 건설장비 운행 검토, 장비 DB(1,340+종) | 위→아래 STEP 4열 격자, A4 의견서(독립 문서정보) |
| **2. 보 이어치기 검토** | `modules/beam_joint/` | RC 보 이어치기 전단마찰·철근 검토, DXF 자동 인식 | 위→아래 STEP 4열 격자, A4 의견서(독립 문서정보) |
| **3. 타워크레인 기초** | `modules/tower_crane_pile/` | **PHC 말뚝기초 + 지내력기초(직접기초)** 듀얼 모드 자동 최적 설계, 비정형 CAD 스케치패드, 실시간 KDS 수식 엑셀(.xlsx), MIDAS GEN NX 실서버 연동(말뚝·지내력 모두 지원), A4 의견서, 검토 파일(`.json`) 저장·불러오기 | 상단 접이식 공통 입력 + 1줄 요약/저장·불러오기 바 + 5개 탭 |

- **공통 규칙:**
  - 3개 모듈의 의견서 문서정보(`현장명 / 작성자 / 검토자 / 연락처`)는 **모듈별 독립 유지**.
  - 화면 잠금(`platform_logout_btn`) 시 전문가 모드 권한(`precision_unlocked`, `excel_export_unlocked`) 즉시 초기화.

---

## 3. 모듈 3 (`tower_crane_pile`) 상세 구현 현황 (2026-12-29 고도화 완료)

### 3-1. 상단 공통 입력 · 프로젝트 저장/불러오기 · 5개 탭 구조
- **상단 1줄 요약 바 & 프로젝트 저장/불러오기 (`project_io.py`, `page.py`):**
  - 현재 기초 형식·기종·지반/말뚝 조건·가동/비가동 하중·`fck`·`1.2D+1.6TC` 적용 배지가 상시 1줄로 표시됨.
  - 우측 **`💾 검토 저장`** / **`📂 불러오기`**로 모든 입력 조건(하중·지반·말뚝·피복·`1.6TC`·비정형 CAD 다각형·수동 말뚝 좌표·인접 기둥 하중·MIDAS 설정·의견서 문구)을 단일 `.json` 파일로 저장·1클릭 복원 가능 *(보안상 `MAPI-Key`·담당자 암호 제외)*.
- **접이식 공통 입력 (`STEP 0 · STEP 1`):** 탭 상단 고정 위치로 승격되어, `2. 전문가 모드`에서 탭 왕복 없이 바로 펼쳐 하중·지내력·피복·`1.2D+1.6TC` 옵션을 수정하고 즉시 재검토 가능.
  - **기초 형식 전환:** `🔩 PHC 말뚝기초` ↔ `🧱 지내력기초 (직접기초)` 1-클릭 전환.
  - **피복두께 자동 전환 및 사용자 편집:** 말뚝기초(`하부 150 / 상부 50 mm`) ↔ 지내력기초(`하부 80 / 상부 50 mm`) 자동 세팅 및 수정 가능 (`d = H - cover`).
  - **철근 규격별 항복강도 자동 구분:** `D10·D13` = **SD500 (`500 MPa`)**, `D16 이상` = **SD600 (`600 MPa`)** (`fy_small_MPa` / `fy_MPa`).
  - **선택 비교 하중조합 (`1.2D+1.6TC`):** 체크 시 KDS 기본 조합(`1.2D+1.3W`, `0.9D+1.3W`, `1.2D+1.4L`)에 외부 계산서 비교용 `1.2D+1.6TC`(가동/비가동)를 추가 포락하고, 요약 바·배너·한국어 조합표·A4 의견서 헤더에 적용 배지 표시.
- **5개 탭 구성:**
  1. **`1. 자동 최적 설계 · 판정`:** 상단 계산 실행 바 + Top 3 비교표 + 5 KPI 카드(하부/상부 배근 1줄 정리) + CAD 평면도 & 60fps 인터랙티브 3D 타워 선회·360° 포락도 연동 뷰어(말뚝·지내력 동일 마우스 조작) + 한국어 조합명 상세 검토표.
  2. **`2. 전문가 모드 (수동배치 · 엑셀 · MIDAS)`:** 보안코드 해제 시 탭 이동 없이 제자리 유지.
     - **수동 치수 · 비정형 다각형 CAD 검증 (`visuals/cad_sketchpad.py`):** PHC 말뚝기초·지내력기초 모두 직사각형/비정형 다각형 지원. AutoCAD식 **직접 거리·좌표 입력**(`7.5`, `@dx,dy`, `x,y`, `c` + Enter), **기초판 전체 선택 이동(드래그 / `ΔX, ΔY` / `🎯 중심정렬`)**, 말뚝 클릭 배치·드래그·삭제 및 인접 기둥 축하중(`ExtraColumnLoad`) 입력 지원.
     - **MIDAS GEN NX 연동 (`adapters/midas_gen_nx.py`):** PHC 말뚝기초(Beam+Plate+다층 스프링) + **지내력기초(Thick Plate + 압축전담 무인장 `COMP` `Dz-` 스프링)** 모두 실서버 연동 구현 완료.
     - **KDS 실시간 수식 엑셀 계산서 (`.xlsx`, `reports/excel_exporter.py`):** PHC 말뚝(4시트) · 지내력기초(3시트) 모두 값 덤프가 아닌 **실시간 엑셀 `=` 수식 계산서**(파란색 수식 셀 클릭 시 KDS 전단·휨·안정성 산정식 및 `OK/NG` 판정 직접 검증 가능)로 전면 개편.
  3. **`3. 타워 기종 DB 관리`:** 고유 기종 DB 영구 JSON 관리 (`data/tower_crane_db.json`).
  4. **`4. 구조검토의견서(갑지)`:** PHC 말뚝기초(`opinion_report.py`) · 지내력기초(`spread_opinion_report.py`) 각각 A4 갑지 + 별첨 1·2(표 헤더 통일, 한국어 조합명, 담당자 직접 편집).
  5. **`5. KDS 설계기준 안내`:** KDS 요약표 + 로컬 공식 원문 오프라인 검색 뷰어(`core/kds_store.py`).

### 3-2. 지내력기초(직접기초) 설계 엔진 (`engine/spread_footing.py`, `visuals/spread_view.py`)
- **2D 무인장 평형 해 (`24×24` 격자 + 비정형 다각형 마스킹):** 360° 전 방향 선회 시 인장 들뜸 영역 접지압=0 처리 후 Newton-Armijo 평형 수렴. 기초판 상면 수평력에 의한 저면 추가 전도모멘트($H \times H_{\text{cap}}$) 물리적 정확 반영.
- **KDS 11 50 05 안정성 기준:**
  - **지반 프리셋:** 풍화토 `200`, 풍화토 `300`, 풍화암 `500`, 연암 `1,000 kN/m²` + 직접 입력.
  - **허용지내력 할증 미적용 (`1.0×qa`)**, 기초 저면 마찰계수 `μ`(`?` 안내 팝업 포함, 기본 `0.45~0.50`).
  - **가동시:** 편심 $e \le B/4$ (전도 $FS \ge 2.0$), 유효접지율 $\ge 75\%$.
  - **비가동시:** 편심 $e \le B/3$ (전도 $FS \ge 1.5$), 유효접지율 $\ge 50\%$.
  - **활동:** $FS \ge 1.5$ (수동토압 미고려).
- **KDS 14 20 기초판 단면 검토:** 마스트 2방향 펀칭전단(`KDS 14 20 22`), 1방향 전단, 상·하부 휨배근(D13↓ SD500 / D16↑ SD600), 중앙 주열대 75% 휨집중 및 불균형모멘트 전달 검토.

---

## 4. MIDAS GEN NX 실서버 연동 검증 메모 (`adapters/midas_gen_nx.py`)

- **지내력기초 실서버 검증 완료 (2026-12-29):**
  - **재질/두께명 16자 제한:** `/db/MATL` 명칭은 영문 16자 이내 필수 (`CONC_fck24`, `CAP_H1750` 적용 완료).
  - **압축전담 무인장 스프링(`/db/NSPR`):** `ID=1 LINEAR` 수평 안정 스프링(`kh/kv`, 강체 이동·회전 방지) + `ID=2 COMP` (`DIR: 5` = `Dz-`, 하향 침하만 압축 저항) 실서버 통과 확인.
  - **동시 재하 정적 케이스(`/db/STLD` + `/db/BODF` + `/db/CNLD`):** 비선형 `COMP` 스프링은 선형 중첩 불가하므로, `2방위(0°/45°)` 또는 `8방위(0°~315°, 비정형/인접기둥 시 자동 기본값)` 각각의 사용·계수 조합에 자중 계수(`-1.0/-1.2/-0.9`)와 크레인 하중을 동시 재하하고 포락 조합(`ENV_SVC`, `ENV_ULT`)을 별도 생성.
  - **Streamlit Cloud(Linux) → Windows PC 저장 경로:** `/doc/SAVEAS` 기본 경로를 `C:\Users\Public\Documents\tc_spread_...mgbx` (PHC는 `tc_pile_...mgbx`)로 지정하고 UI에서 직접 변경 가능하도록 처리 완료.
  - **`/post/TABLE` 결과 파싱 및 2차 FEM 보강근(ADD):** `PLATEFORCEUL` 중복·빈 헤더 자동 고유화 처리 완료. `DISPLACEMENTG`에서 $q_{\max} = k_v \cdot \delta_{z,\max}$ 및 면적 가중 접지율 역산, `PLATEFORCEUL`에서 Wood-Armer($M \pm |M_{xy}|$) 기반 하부/상부 X·Y 2차 FEM 휨철근 및 중앙 주열대 보강근(`+D16@200` 등) 자동 산정.
- **연결 트러블슈팅:** `HTTP 404: client does not exist` 발생 시 PC의 MIDAS GEN NX → `Apps → API Settings`에서 `Connected` 상태 확인 및 최신 `MAPI-Key` 재복사 필요.

---

## 5. 다음 작업 후보 (우선순위 순)

1. **지내력기초 MIDAS GEN NX 실서버 결과 정밀 대조 확인 (다음 출근 시 바로 확인):**
   - `7446093` 반영 후 실제 GEN NX에서 받아온 `DISPLACEMENTG`($q_{\max}$, 접지율) 및 `PLATEFORCEUL`(Wood-Armer 2차 FEM 보강근 `ADD`) 수치가 MIDAS 화면 컨투어와 일치하는지 교차 확인.
2. **PHC 말뚝기초에도 `2방위/8방위` 및 `PLATEFORCEUL` 2차 FEM 보강근 산정 확장 (선택):**
   - 지내력기초에 적용된 `evaluate_spread_fem_add_rebar` 패턴을 PHC 말뚝기초 MIDAS 연동 탭에도 확장 적용.
3. **로컬 KDS 캐시 `KDS 11 50 05` (얕은기초 설계기준) 1회 동기화:**
   - `tools/sync_kds_cache.py`에 코드가 추가되어 있으므로, 필요 시 KCSC 인증키로 1회 실행해 `data/kds_cache/`에 얕은기초 공식 원문 추가 적재.
4. **타워 기종 DB 실무 기종 추가 및 사내 배포 점검:**
   - 현장 실무 러핑/T형 기종 지속 등록 및 `사내공유_서버실행.bat` 다중 접속 테스트.
