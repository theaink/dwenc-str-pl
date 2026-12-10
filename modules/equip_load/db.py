"""건설장비 제원 DB 로더 및 사용자 대표장비 설정 영구 저장 모듈."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
BASE_DB_PATH = DATA_DIR / "equip_db.json"
USER_PREFS_PATH = DATA_DIR / "user_equip_prefs.json"


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_user_prefs() -> Dict[str, Any]:
    prefs = _read_json(USER_PREFS_PATH, {})
    if not isinstance(prefs, dict):
        prefs = {}
    prefs.setdefault("rep_overrides", {})
    prefs.setdefault("custom_models", [])
    return prefs


def save_user_prefs(rep_overrides: Dict[str, bool], custom_models: List[Dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "rep_overrides": rep_overrides,
        "custom_models": custom_models,
    }
    USER_PREFS_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_equipment_db() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """공식 KCESI 1,422종 + 사용자 커스텀 장비 및 대표지정 반영 후 정렬 반환."""
    base_list: List[Dict[str, Any]] = _read_json(BASE_DB_PATH, [])
    prefs = load_user_prefs()
    rep_overrides: Dict[str, bool] = prefs.get("rep_overrides", {})
    custom_models: List[Dict[str, Any]] = prefs.get("custom_models", [])

    merged: List[Dict[str, Any]] = []
    seen = set()

    for raw in base_list:
        item = dict(raw)
        m = str(item.get("model", "")).strip()
        if not m or m in seen:
            continue
        seen.add(m)
        if m in rep_overrides:
            item["is_rep"] = bool(rep_overrides[m])
        else:
            item["is_rep"] = bool(item.get("is_rep", False))
        item["is_custom"] = False
        merged.append(item)

    for raw in custom_models:
        item = dict(raw)
        m = str(item.get("model", "")).strip()
        if not m or m in seen:
            continue
        seen.add(m)
        if m in rep_overrides:
            item["is_rep"] = bool(rep_overrides[m])
        else:
            item["is_rep"] = bool(item.get("is_rep", True))
        item["is_custom"] = True
        merged.append(item)

    # 대표장비 최상단 우선 배치 (기존 순서 유지)
    rep_items = [x for x in merged if x.get("is_rep")]
    other_items = [x for x in merged if not x.get("is_rep")]
    ordered = rep_items + other_items
    by_name = {x["model"]: x for x in ordered}
    return ordered, by_name


def get_dropdown_models(ordered_db: List[Dict[str, Any]], scope: str = "대표+전체") -> List[str]:
    """드롭다운 표시 목록 반환 ('대표만' 또는 '대표+전체')."""
    if scope == "대표만":
        reps = [x["model"] for x in ordered_db if x.get("is_rep")]
        return reps if reps else [x["model"] for x in ordered_db[:30]]
    return [x["model"] for x in ordered_db]
