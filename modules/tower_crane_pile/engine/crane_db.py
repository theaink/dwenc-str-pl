"""타워크레인 고유 기종별 제원 DB 로드·저장·수정·삭제 (원자적 파일 락 기반 동시성 안전).

관리 항목:
- 고유 기종명 (model_name)
- 형식 (crane_type: "L" 러핑 / "T" T형)
- 정격 용량 (capacity_ton)
- JIB 길이 (jib_length_m)
- 마스트 베이스 가로×세로 치수 (mast_width_x_m, mast_width_y_m)
- 가동시·비가동시 다중 하중표 (in_service_cases, out_of_service_cases)
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

_BASE_DIR = Path(__file__).resolve().parent.parent
BUILTIN_CRANE_DB_PATH = _BASE_DIR / "data" / "tower_crane_db.json"
USER_CRANE_PREFS_PATH = _BASE_DIR.parent.parent / "data" / "user_tower_crane_prefs.json"
_LOCK_PATH = USER_CRANE_PREFS_PATH.with_suffix(".json.lock")
_THREAD_LOCK = threading.RLock()

CRANE_TYPE_LABELS: Dict[str, str] = {
    "L": "L (러핑)",
    "T": "T (T형)",
}


def normalize_crane_type(raw_type: Any) -> str:
    """Normalize any crane type label to compact 'L' (Luffing) or 'T' (Hammerhead/T-type)."""
    s = str(raw_type or "").strip().upper()
    if s in ("T", "T형") or s.startswith("T ") or "HAMMER" in s or "T형" in s:
        return "T"
    return "L"


def format_crane_type_label(code: str) -> str:
    c = normalize_crane_type(code)
    return CRANE_TYPE_LABELS.get(c, c)


class _InterProcessFileLock:
    """Cross-thread & cross-process lockfile for safe multi-user JSON persistence."""

    def __init__(self, lock_path: Path, timeout_sec: float = 5.0) -> None:
        self._lock_path = lock_path
        self._timeout_sec = timeout_sec
        self._fd: Optional[int] = None

    def __enter__(self) -> "_InterProcessFileLock":
        _THREAD_LOCK.acquire()
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self._timeout_sec
        while True:
            try:
                self._fd = os.open(str(self._lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(self._fd, f"{os.getpid()}:{time.time():.3f}".encode("ascii"))
                return self
            except FileExistsError:
                try:
                    age = time.time() - self._lock_path.stat().st_mtime
                    if age > 10.0:
                        self._lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    return self
                time.sleep(0.015)

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self._fd is not None:
                os.close(self._fd)
                self._fd = None
                self._lock_path.unlink(missing_ok=True)
        except OSError:
            pass
        finally:
            _THREAD_LOCK.release()


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".tc_prefs_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as fp:
            json.dump(payload, fp, ensure_ascii=False, indent=2)
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp_name, str(path))
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _sanitize_case(raw: Dict[str, Any], default_label: str = "") -> Dict[str, Any]:
    return {
        "label": str(raw.get("label") or default_label).strip(),
        "M_overturning_kNm": float(raw.get("M_overturning_kNm", 0.0)),
        "P_vertical_kN": max(float(raw.get("P_vertical_kN", 1.0)), 1.0),
        "H_horizontal_kN": max(float(raw.get("H_horizontal_kN", 0.0)), 0.0),
        "T_torsion_kNm": float(raw.get("T_torsion_kNm", 0.0)),
    }


def _sanitize_crane_record(raw: Dict[str, Any], source_default: str = "기본DB") -> Dict[str, Any]:
    model_name = " ".join(str(raw.get("model_name", "")).split()).strip()
    if not model_name:
        raise ValueError("타워크레인 고유 기종명(model_name)은 필수입니다.")

    in_cases_raw = raw.get("in_service_cases")
    if isinstance(in_cases_raw, list) and len(in_cases_raw) > 0:
        in_cases = [_sanitize_case(c, f"가동 {i + 1}") for i, c in enumerate(in_cases_raw)]
    else:
        in_cases = [_sanitize_case(raw.get("in_service") or {}, "대표 가동")]

    out_cases_raw = raw.get("out_of_service_cases")
    if isinstance(out_cases_raw, list) and len(out_cases_raw) > 0:
        out_cases = [_sanitize_case(c, f"비가동 {i + 1}") for i, c in enumerate(out_cases_raw)]
    else:
        out_cases = [_sanitize_case(raw.get("out_of_service") or {}, "태풍/비가동")]

    gov_out = max(out_cases, key=lambda c: abs(c["M_overturning_kNm"]))

    cap_ton = max(float(raw.get("capacity_ton", 12.0)), 0.5)
    jib_m = max(float(raw.get("jib_length_m", 50.0)), 10.0)

    # 마스트 베이스 가로×세로 치수 (기존 단일 mast_base_width_m 하위호환 지원)
    fallback_w = max(float(raw.get("mast_base_width_m", 2.0)), 0.5)
    mw_x = max(float(raw.get("mast_width_x_m", fallback_w)), 0.5)
    mw_y = max(float(raw.get("mast_width_y_m", mw_x)), 0.5)
    mw_rep = max(mw_x, mw_y)

    raw_id = str(raw.get("id") or "").strip()
    if not raw_id:
        slug = re.sub(r"[^0-9A-Za-z가-힣_-]+", "_", model_name).strip("_")[:48] or "crane"
        raw_id = f"custom_{slug}"

    ctype = normalize_crane_type(raw.get("crane_type", "L"))

    return {
        "id": raw_id,
        "model_name": model_name,
        "crane_type": ctype,
        "capacity_ton": round(cap_ton, 2),
        "jib_length_m": round(jib_m, 2),
        "mast_width_x_m": round(mw_x, 3),
        "mast_width_y_m": round(mw_y, 3),
        "mast_base_width_m": round(mw_rep, 3),
        "is_factored": bool(raw.get("is_factored", False)),
        "in_service_cases": in_cases,
        "out_of_service_cases": out_cases,
        "out_of_service": gov_out,
        "note": str(raw.get("note") or "").strip(),
        "source": str(raw.get("source") or source_default),
    }


def _read_user_prefs_unlocked(prefs_path: Path = USER_CRANE_PREFS_PATH) -> Dict[str, Any]:
    default_prefs: Dict[str, Any] = {"favorites": [], "custom_cranes": []}
    if not prefs_path.exists():
        return default_prefs
    try:
        loaded = json.loads(prefs_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            return default_prefs
        return {
            "favorites": list(loaded.get("favorites") or []),
            "custom_cranes": list(loaded.get("custom_cranes") or []),
        }
    except Exception:
        return default_prefs


def load_user_crane_prefs(prefs_path: Path = USER_CRANE_PREFS_PATH) -> Dict[str, Any]:
    lock_p = prefs_path.with_suffix(".json.lock")
    with _InterProcessFileLock(lock_p):
        return _read_user_prefs_unlocked(prefs_path)


def mutate_user_crane_prefs(
    mutator: Callable[[Dict[str, Any]], None],
    prefs_path: Path = USER_CRANE_PREFS_PATH,
) -> Dict[str, Any]:
    lock_p = prefs_path.with_suffix(".json.lock")
    with _InterProcessFileLock(lock_p):
        prefs = _read_user_prefs_unlocked(prefs_path)
        mutator(prefs)
        _atomic_write_json(prefs_path, prefs)
        return prefs


def load_tower_crane_db(
    builtin_path: Path = BUILTIN_CRANE_DB_PATH,
    prefs_path: Path = USER_CRANE_PREFS_PATH,
) -> List[Dict[str, Any]]:
    """Load built-in + user-registered Tower Crane models ordered with favorites first."""
    builtin_raw: List[Dict[str, Any]] = []
    if builtin_path.exists():
        try:
            loaded = json.loads(builtin_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                builtin_raw = loaded
        except Exception:
            builtin_raw = []

    prefs = load_user_crane_prefs(prefs_path)
    fav_set = set(prefs.get("favorites") or [])

    records_by_id: Dict[str, Dict[str, Any]] = {}
    for item in builtin_raw:
        try:
            rec = _sanitize_crane_record(item, source_default="기본DB")
            rec["is_favorite"] = rec["id"] in fav_set
            records_by_id[rec["id"]] = rec
        except Exception:
            continue

    for item in prefs.get("custom_cranes") or []:
        try:
            rec = _sanitize_crane_record(item, source_default="사용자추가")
            rec["source"] = "사용자추가"
            rec["is_favorite"] = rec["id"] in fav_set
            records_by_id[rec["id"]] = rec
        except Exception:
            continue

    ordered = list(records_by_id.values())
    ordered.sort(key=lambda r: (0 if r.get("is_favorite") else 1, 0 if r["source"] == "사용자추가" else 1, r["model_name"]))
    return ordered


def upsert_custom_crane(
    crane_record: Dict[str, Any],
    original_id: Optional[str] = None,
    prefs_path: Path = USER_CRANE_PREFS_PATH,
) -> Dict[str, Any]:
    """Create or update a user-registered Tower Crane preset in SI units."""
    clean = _sanitize_crane_record(crane_record, source_default="사용자추가")
    clean["source"] = "사용자추가"
    target_id = original_id or clean["id"]

    def _apply(prefs: Dict[str, Any]) -> None:
        customs = [c for c in prefs.get("custom_cranes", []) if c.get("id") not in (target_id, clean["id"])]
        customs.append(clean)
        prefs["custom_cranes"] = customs

    mutate_user_crane_prefs(_apply, prefs_path=prefs_path)
    return clean


def delete_custom_crane(
    crane_id: str,
    prefs_path: Path = USER_CRANE_PREFS_PATH,
) -> bool:
    """Delete a user-registered Tower Crane preset by ID."""
    deleted = False

    def _apply(prefs: Dict[str, Any]) -> None:
        nonlocal deleted
        before = list(prefs.get("custom_cranes", []))
        after = [c for c in before if c.get("id") != crane_id]
        deleted = len(after) < len(before)
        prefs["custom_cranes"] = after
        prefs["favorites"] = [fid for fid in prefs.get("favorites", []) if fid != crane_id]

    mutate_user_crane_prefs(_apply, prefs_path=prefs_path)
    return deleted


def toggle_crane_favorite(
    crane_id: str,
    prefs_path: Path = USER_CRANE_PREFS_PATH,
) -> bool:
    """Toggle favorite star status for a crane ID and return new state."""
    is_now_fav = False

    def _apply(prefs: Dict[str, Any]) -> None:
        nonlocal is_now_fav
        favs = list(prefs.get("favorites", []))
        if crane_id in favs:
            favs.remove(crane_id)
            is_now_fav = False
        else:
            favs.append(crane_id)
            is_now_fav = True
        prefs["favorites"] = favs

    mutate_user_crane_prefs(_apply, prefs_path=prefs_path)
    return is_now_fav
