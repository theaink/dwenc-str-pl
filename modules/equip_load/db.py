"""건설장비 제원 DB 로더 및 다중 사용자 원자적(Atomic) 설정 저장 모듈."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Tuple

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
BASE_DB_PATH = DATA_DIR / "equip_db.json"
USER_PREFS_PATH = DATA_DIR / "user_equip_prefs.json"

_THREAD_LOCK = threading.RLock()
_CTRL_WS_RE = re.compile(r"[\r\n\t\u3000]+")


def _clean_text(val: Any) -> str:
    s = _CTRL_WS_RE.sub(" ", str(val or "")).strip()
    return re.sub(r" {2,}", " ", s)


class _InterProcessFileLock:
    """Windows/POSIX 공용 원자적 락파일 컨텍스트 매니저 (다중 스레드·프로세스 동시 쓰기 보호)."""

    def __init__(self, lock_path: Path, timeout_s: float = 10.0) -> None:
        self.lock_path = lock_path
        self.timeout_s = timeout_s
        self._fd: int | None = None

    def __enter__(self) -> "_InterProcessFileLock":
        _THREAD_LOCK.acquire()
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.timeout_s
        while True:
            try:
                self._fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
                os.write(self._fd, str(os.getpid()).encode("ascii"))
                return self
            except FileExistsError:
                # 오래된 비정상 잔류 락파일(15초 초과) 자동 회수
                try:
                    if time.time() - self.lock_path.stat().st_mtime > 15.0:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                except OSError:
                    pass
                if time.monotonic() >= deadline:
                    # 타임아웃 시 강제 해제 후 재시도
                    try:
                        self.lock_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                time.sleep(0.015)

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        try:
            if self._fd is not None:
                os.close(self._fd)
                self._fd = None
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass
        finally:
            _THREAD_LOCK.release()


def _prefs_lock_path() -> Path:
    return USER_PREFS_PATH.with_suffix(".json.lock")


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    for attempt in range(4):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            if attempt < 3:
                time.sleep(0.01)
    return default


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(prefix=path.stem + "_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            fp.write(raw)
            fp.flush()
            os.fsync(fp.fileno())
        for attempt in range(6):
            try:
                os.replace(tmp_name, str(path))
                tmp_name = ""
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.015)
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def load_user_prefs() -> Dict[str, Any]:
    prefs = _read_json(USER_PREFS_PATH, {})
    if not isinstance(prefs, dict):
        prefs = {}
    prefs.setdefault("rep_overrides", {})
    prefs.setdefault("custom_models", [])
    return prefs


def save_user_prefs(rep_overrides: Dict[str, bool], custom_models: List[Dict[str, Any]]) -> None:
    """단일 전체 저장 (원자적 임시파일 교체 + 프로세스/스레드 락 보호)."""
    with _InterProcessFileLock(_prefs_lock_path()):
        payload = {
            "rep_overrides": dict(rep_overrides or {}),
            "custom_models": list(custom_models or []),
        }
        _atomic_write_json(USER_PREFS_PATH, payload)


def mutate_user_prefs(mutator: Callable[[Dict[str, bool], List[Dict[str, Any]]], None]) -> Dict[str, Any]:
    """다중 사용자 환경에서 Read-Modify-Write 경합(Lost Update)을 원천 차단하는 원자적 갱신 헬퍼."""
    with _InterProcessFileLock(_prefs_lock_path()):
        prefs = load_user_prefs()
        rep_ovr: Dict[str, bool] = dict(prefs.get("rep_overrides", {}))
        customs: List[Dict[str, Any]] = [dict(x) for x in prefs.get("custom_models", [])]
        mutator(rep_ovr, customs)
        payload = {"rep_overrides": rep_ovr, "custom_models": customs}
        _atomic_write_json(USER_PREFS_PATH, payload)
        return payload


def upsert_custom_model(new_item: Dict[str, Any], set_rep: bool | None = None) -> None:
    """사용자 특수장비 원자적 추가/수정 (자체중량·총중량 검증 포함)."""
    m_name = _clean_text(new_item.get("model", ""))
    if not m_name:
        raise ValueError("장비형식명을 입력해 주세요.")
    w_kg = float(new_item.get("weight_kg", 0.0) or 0.0)
    gw_kg = float(new_item.get("gross_kg", 0.0) or 0.0)
    if w_kg <= 0:
        raise ValueError("자체중량(kg)은 0보다 커야 합니다.")
    if gw_kg < w_kg:
        raise ValueError("총중량(적재포함, kg)은 자체중량 이상이어야 합니다.")

    clean_item = {
        **new_item,
        "model": m_name,
        "category": _clean_text(new_item.get("category", "기타")) or "기타",
        "sub_category": _clean_text(new_item.get("sub_category", "사용자 등록")) or "사용자 등록",
        "maker": _clean_text(new_item.get("maker", "현장직접입력")) or "현장직접입력",
        "weight_kg": w_kg,
        "gross_kg": gw_kg,
        "source": "사용자추가",
    }

    def _apply(rep_ovr: Dict[str, bool], customs: List[Dict[str, Any]]) -> None:
        replaced = False
        for i, existing in enumerate(customs):
            if _clean_text(existing.get("model", "")) == m_name:
                customs[i] = clean_item
                replaced = True
                break
        if not replaced:
            customs.append(clean_item)
        if set_rep is not None:
            rep_ovr[m_name] = bool(set_rep)

    mutate_user_prefs(_apply)


def delete_custom_model(model_name: str) -> bool:
    """사용자 추가 특수장비 삭제."""
    target = _clean_text(model_name)
    removed = {"ok": False}

    def _apply(rep_ovr: Dict[str, bool], customs: List[Dict[str, Any]]) -> None:
        before = len(customs)
        customs[:] = [x for x in customs if _clean_text(x.get("model", "")) != target]
        rep_ovr.pop(target, None)
        removed["ok"] = len(customs) < before

    mutate_user_prefs(_apply)
    return removed["ok"]


def _sanitize_db_record(raw: Dict[str, Any], is_custom: bool) -> Dict[str, Any] | None:
    item = dict(raw)
    m = _clean_text(item.get("model", ""))
    if not m:
        return None
    cat = _clean_text(item.get("category", ""))
    # 고정식 타워크레인(주행 바퀴/트랙 없음 또는 중량 0/단위 오기입)은 슬래브 주행 장비 DB에서 제외 (모듈 3에서 전용 관리)
    w_kg = float(item.get("weight_kg", 0.0) or 0.0)
    gw_kg = float(item.get("gross_kg", 0.0) or 0.0)
    wb_mm = float(item.get("wheelbase_mm", 0.0) or 0.0)
    len_mm = float(item.get("length_mm", 0.0) or 0.0)
    if cat == "타워크레인" and (wb_mm <= 0 and len_mm <= 0):
        return None
    if w_kg <= 0:
        return None
    if gw_kg < w_kg:
        gw_kg = w_kg

    item["model"] = m
    item["category"] = cat
    item["sub_category"] = _clean_text(item.get("sub_category", ""))
    item["maker"] = _clean_text(item.get("maker", ""))
    item["unit"] = _clean_text(item.get("unit", ""))
    item["weight_kg"] = w_kg
    item["gross_kg"] = gw_kg
    item["is_custom"] = is_custom
    return item


def load_equipment_db() -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """공식 KCESI 주행 건설장비 + 사용자 커스텀 장비 및 대표지정 반영 후 정렬 반환."""
    base_list: List[Dict[str, Any]] = _read_json(BASE_DB_PATH, [])
    prefs = load_user_prefs()
    rep_overrides: Dict[str, bool] = prefs.get("rep_overrides", {})
    custom_models: List[Dict[str, Any]] = prefs.get("custom_models", [])

    merged: List[Dict[str, Any]] = []
    seen = set()

    for raw in base_list:
        item = _sanitize_db_record(raw, is_custom=False)
        if item is None or item["model"] in seen:
            continue
        m = item["model"]
        seen.add(m)
        item["is_rep"] = bool(rep_overrides[m]) if m in rep_overrides else bool(item.get("is_rep", False))
        merged.append(item)

    for raw in custom_models:
        item = _sanitize_db_record(raw, is_custom=True)
        if item is None or item["model"] in seen:
            continue
        m = item["model"]
        seen.add(m)
        item["is_rep"] = bool(rep_overrides[m]) if m in rep_overrides else bool(item.get("is_rep", True))
        merged.append(item)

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
