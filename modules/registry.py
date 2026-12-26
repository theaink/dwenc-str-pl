"""플랫폼 모듈 레지스트리 — 픽토그램(SVG) + 1~2줄 요약 기반 확장형 구조."""

from dataclasses import dataclass
from typing import Callable, List


# =============================================================================
# 운영 모듈 공학 픽토그램 SVG (116 x 84 벡터 다이어그램)
# =============================================================================
PICTO_EQUIP_LOAD = """
<svg viewBox="0 0 116 84" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:100%;">
  <rect x="10" y="46" width="96" height="11" rx="1.5" fill="#dbeafe" stroke="#137fec" stroke-width="1.6"/>
  <line x1="15" y1="53" x2="101" y2="53" stroke="#1e3a8a" stroke-width="1.3" stroke-dasharray="4,2"/>
  <rect x="12" y="57" width="11" height="20" fill="#cbd5e1" stroke="#64748b" stroke-width="1.3"/>
  <rect x="93" y="57" width="11" height="20" fill="#cbd5e1" stroke="#64748b" stroke-width="1.3"/>
  <line x1="58" y1="57" x2="58" y2="77" stroke="#0284c7" stroke-width="2.8"/>
  <line x1="52" y1="58" x2="64" y2="58" stroke="#0369a1" stroke-width="2"/>
  <line x1="52" y1="76" x2="64" y2="76" stroke="#0369a1" stroke-width="2"/>
  <line x1="8" y1="77" x2="108" y2="77" stroke="#94a3b8" stroke-width="1.3" stroke-dasharray="3,2"/>
  <rect x="33" y="21" width="28" height="15" rx="3" fill="#1e3a8a"/>
  <path d="M40 21 L44 12 L56 12 L58 21" fill="none" stroke="#1e3a8a" stroke-width="2"/>
  <line x1="65" y1="10" x2="65" y2="38" stroke="#0f172a" stroke-width="2.4"/>
  <line x1="65" y1="34" x2="79" y2="34" stroke="#0f172a" stroke-width="2.2"/>
  <rect x="68" y="23" width="10" height="9" rx="1.5" fill="#38bdf8" stroke="#0284c7" stroke-width="1.2"/>
  <circle cx="40" cy="39" r="5" fill="#334155"/>
  <circle cx="57" cy="39" r="5" fill="#334155"/>
  <line x1="40" y1="41" x2="40" y2="45" stroke="#dc2626" stroke-width="2"/>
  <line x1="57" y1="41" x2="57" y2="45" stroke="#dc2626" stroke-width="2"/>
</svg>
"""

PICTO_BEAM_JOINT = """
<svg viewBox="0 0 116 84" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:100%;">
  <rect x="10" y="22" width="48" height="40" rx="2" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.5"/>
  <rect x="58" y="22" width="48" height="40" rx="2" fill="#f8fafc" stroke="#64748b" stroke-width="1.5" stroke-dasharray="4,2"/>
  <line x1="15" y1="29" x2="101" y2="29" stroke="#1e3a8a" stroke-width="2"/>
  <line x1="15" y1="55" x2="101" y2="55" stroke="#1e3a8a" stroke-width="2"/>
  <line x1="24" y1="27" x2="24" y2="57" stroke="#64748b" stroke-width="1.3"/>
  <line x1="40" y1="27" x2="40" y2="57" stroke="#64748b" stroke-width="1.3"/>
  <line x1="76" y1="27" x2="76" y2="57" stroke="#94a3b8" stroke-width="1.3"/>
  <line x1="92" y1="27" x2="92" y2="57" stroke="#94a3b8" stroke-width="1.3"/>
  <path d="M58 20 L58 35 L53 39 L63 45 L58 49 L58 64" fill="none" stroke="#137fec" stroke-width="2.4"/>
  <line x1="45" y1="37" x2="71" y2="37" stroke="#dc2626" stroke-width="2.3"/>
  <line x1="45" y1="47" x2="71" y2="47" stroke="#dc2626" stroke-width="2.3"/>
  <line x1="58" y1="7" x2="58" y2="18" stroke="#dc2626" stroke-width="2"/>
  <polygon points="58,20 54,14 62,14" fill="#dc2626"/>
</svg>
"""


# =============================================================================
# 추가 예정 모듈 3종 픽토그램 SVG (동바리 존치 / 호이스트 기초 / 타워크레인 기초)
# =============================================================================
PICTO_SHORING_RETENTION = """
<svg viewBox="0 0 116 84" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:100%;">
  <!-- 좌·우 기둥 -->
  <rect x="14" y="16" width="8" height="60" fill="#cbd5e1" stroke="#64748b" stroke-width="1.2"/>
  <rect x="94" y="16" width="8" height="60" fill="#cbd5e1" stroke="#64748b" stroke-width="1.2"/>
  <!-- 3개 층 슬래브 (상부 타설층 + 하부 존치 2개 층) -->
  <rect x="14" y="18" width="88" height="7" fill="#bfdbfe" stroke="#137fec" stroke-width="1.4"/>
  <rect x="14" y="44" width="88" height="7" fill="#dbeafe" stroke="#1d4ed8" stroke-width="1.3"/>
  <rect x="14" y="70" width="88" height="6" fill="#e2e8f0" stroke="#64748b" stroke-width="1.2"/>
  <!-- 상부 타설 하중 화살표 -->
  <path d="M36 8 L36 16 M58 8 L58 16 M80 8 L80 16" stroke="#dc2626" stroke-width="1.8"/>
  <polygon points="36,17 33,13 39,13" fill="#dc2626"/>
  <polygon points="58,17 55,13 61,13" fill="#dc2626"/>
  <polygon points="80,17 77,13 83,13" fill="#dc2626"/>
  <!-- 층간 동바리(시스템 서포트) 존치 -->
  <line x1="36" y1="25" x2="36" y2="44" stroke="#0284c7" stroke-width="2.3"/>
  <line x1="58" y1="25" x2="58" y2="44" stroke="#0284c7" stroke-width="2.3"/>
  <line x1="80" y1="25" x2="80" y2="44" stroke="#0284c7" stroke-width="2.3"/>
  <line x1="36" y1="51" x2="36" y2="70" stroke="#0284c7" stroke-width="2.3"/>
  <line x1="58" y1="51" x2="58" y2="70" stroke="#0284c7" stroke-width="2.3"/>
  <line x1="80" y1="51" x2="80" y2="70" stroke="#0284c7" stroke-width="2.3"/>
</svg>
"""

PICTO_HOIST_FDN = """
<svg viewBox="0 0 116 84" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:100%;">
  <!-- 건물 외벽 & 월타이 -->
  <rect x="16" y="10" width="16" height="50" fill="#cbd5e1" stroke="#475569" stroke-width="1.3"/>
  <line x1="32" y1="22" x2="54" y2="22" stroke="#64748b" stroke-width="1.8"/>
  <line x1="32" y1="42" x2="54" y2="42" stroke="#64748b" stroke-width="1.8"/>
  <!-- 호이스트 마스트 & 케이지 -->
  <rect x="54" y="8" width="8" height="52" fill="#eff6ff" stroke="#1e3a8a" stroke-width="1.6"/>
  <line x1="54" y1="18" x2="62" y2="26" stroke="#1e3a8a" stroke-width="1.2"/>
  <line x1="62" y1="26" x2="54" y2="34" stroke="#1e3a8a" stroke-width="1.2"/>
  <line x1="54" y1="34" x2="62" y2="42" stroke="#1e3a8a" stroke-width="1.2"/>
  <rect x="64" y="24" width="22" height="18" rx="2" fill="#137fec" stroke="#1e3a8a" stroke-width="1.4"/>
  <rect x="68" y="28" width="6" height="6" fill="#e0f2fe"/>
  <!-- 하부 기초 슬래브 & 보강 서포트 -->
  <rect x="12" y="60" width="92" height="10" rx="1.5" fill="#dbeafe" stroke="#137fec" stroke-width="1.6"/>
  <line x1="58" y1="52" x2="58" y2="59" stroke="#dc2626" stroke-width="2.4"/>
  <polygon points="58,60 54,55 62,55" fill="#dc2626"/>
  <line x1="58" y1="70" x2="58" y2="80" stroke="#0284c7" stroke-width="2.8"/>
  <line x1="74" y1="70" x2="74" y2="80" stroke="#0284c7" stroke-width="2.8"/>
</svg>
"""

PICTO_TOWER_CRANE_FDN = """
<svg viewBox="0 0 116 84" xmlns="http://www.w3.org/2000/svg" style="width:100%; height:100%;">
  <!-- 타워크레인 마스트 · 지브 · 카운터웨이트 -->
  <rect x="46" y="14" width="10" height="42" fill="#eff6ff" stroke="#1e3a8a" stroke-width="1.6"/>
  <line x1="46" y1="22" x2="56" y2="30" stroke="#1e3a8a" stroke-width="1.2"/>
  <line x1="56" y1="30" x2="46" y2="38" stroke="#1e3a8a" stroke-width="1.2"/>
  <line x1="46" y1="38" x2="56" y2="46" stroke="#1e3a8a" stroke-width="1.2"/>
  <line x1="22" y1="18" x2="98" y2="18" stroke="#1e3a8a" stroke-width="2.4"/>
  <line x1="51" y1="8" x2="28" y2="18" stroke="#64748b" stroke-width="1.2"/>
  <line x1="51" y1="8" x2="86" y2="18" stroke="#64748b" stroke-width="1.2"/>
  <line x1="51" y1="8" x2="51" y2="14" stroke="#1e3a8a" stroke-width="2"/>
  <rect x="20" y="15" width="9" height="8" fill="#475569"/>
  <line x1="88" y1="18" x2="88" y2="30" stroke="#dc2626" stroke-width="1.6"/>
  <rect x="84" y="30" width="8" height="6" fill="#dc2626"/>
  <!-- 전도모멘트 화살표 -->
  <path d="M63 36 A 10 10 0 0 1 68 48" fill="none" stroke="#dc2626" stroke-width="1.8"/>
  <polygon points="68,50 64,45 71,45" fill="#dc2626"/>
  <!-- 매트 기초판 & 말뚝/지반 반력 -->
  <rect x="24" y="56" width="56" height="13" rx="2" fill="#dbeafe" stroke="#137fec" stroke-width="1.6"/>
  <line x1="34" y1="69" x2="34" y2="79" stroke="#475569" stroke-width="2.6"/>
  <line x1="52" y1="69" x2="52" y2="79" stroke="#475569" stroke-width="2.6"/>
  <line x1="70" y1="69" x2="70" y2="79" stroke="#475569" stroke-width="2.6"/>
</svg>
"""


@dataclass(frozen=True)
class PlatformModule:
    id: str
    name: str
    short_name: str
    category: str
    icon: str
    version: str
    summary: str
    kds_refs: List[str]
    pictogram_svg: str
    render_loader: Callable[[], Callable[[], None]]


def _load_beam_joint():
    import importlib
    import modules.beam_joint.page as mod
    importlib.reload(mod)
    return mod.render


def _load_equip_load():
    import importlib
    import modules.equip_load.db as edb
    import modules.equip_load.engine as eng
    import modules.equip_load.diagram as diag
    import modules.equip_load.report as rep
    import modules.equip_load.page as mod
    importlib.reload(edb)
    importlib.reload(eng)
    importlib.reload(diag)
    importlib.reload(rep)
    importlib.reload(mod)
    return mod.render


def _load_tower_crane_pile():
    import importlib
    import modules.tower_crane_pile.page as mod
    importlib.reload(mod)
    return mod.render


ACTIVE_MODULES: List[PlatformModule] = [
    PlatformModule(
        id="equip_load",
        name="골조 건설장비 운행 구조검토",
        short_name="장비하중 검토",
        category="시공·가설 검토",
        icon="🚜",
        version="v2.1",
        summary="슬래브 상부 건설장비 운행(상·하부 휨, 펀칭, 보 여유) 및 아웃리거 지압 안전성을 판정합니다.",
        kds_refs=["KDS 41 10 15", "KDS 14 20 20/22", "1,422종 DB"],
        pictogram_svg=PICTO_EQUIP_LOAD,
        render_loader=_load_equip_load,
    ),
    PlatformModule(
        id="beam_joint",
        name="RC 보 이어치기 보강 검토",
        short_name="보 이어치기 검토",
        category="골조·타설 검토",
        icon="🏗️",
        version="v1.5",
        summary="DXF 보 일람표 자동 인식 또는 직접 입력으로 수직·수평 이어치기 전단마찰 보강근과 정착길이를 산정합니다.",
        kds_refs=["KDS 14 20 22", "KDS 14 20 52", "DXF 자동인식"],
        pictogram_svg=PICTO_BEAM_JOINT,
        render_loader=_load_beam_joint,
    ),
    PlatformModule(
        id="tower_crane_pile",
        name="타워크레인 PHC 말뚝기초 검토",
        short_name="타워크레인 기초",
        category="가설·기초 검토",
        icon="🏗️",
        version="v1.0",
        summary="타워크레인 360° 선회하중(M, V, H, Mt)에 대한 PHC 말뚝 최적 배치, KDS 기초판 전단·배근 및 MIDAS GEN NX 연동을 수행합니다.",
        kds_refs=["KDS 14 20", "KDS 11 50", "MIDAS GEN NX"],
        pictogram_svg=PICTO_TOWER_CRANE_FDN,
        render_loader=_load_tower_crane_pile,
    ),
]


UPCOMING_MODULES = [
    {
        "name": "동바리 존치 검토",
        "summary": "상부층 타설 시 하부층 슬래브 분담하중 및 동바리 존치 층수·기간 적정성 검토.",
        "tags": ["가설·타설하중", "층별 분담률"],
        "pictogram_svg": PICTO_SHORING_RETENTION,
    },
    {
        "name": "호이스트 기초 검토",
        "summary": "건설용 호이스트 설치 구간의 슬래브·기초 반력, 펀칭전단 및 하부 서포트 보강 검토.",
        "tags": ["가설양중", "슬래브·기초 반력"],
        "pictogram_svg": PICTO_HOIST_FDN,
    },
]


def get_module_by_id(mod_id: str) -> PlatformModule | None:
    for m in ACTIVE_MODULES:
        if m.id == mod_id:
            return m
    return None
