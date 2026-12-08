"""解码内存预算与稳定看板遥测。

每次 `decode_container` 调用都会记账：本次工作字节、耗时、是否拒解、
是否命中深度炸弹。看板据此显示真实堆/尖峰，深度炸弹一旦出现，
齐套绿不得点亮。
"""

from __future__ import annotations

import threading

HEAP_LIMIT_KB = 8192
PEAK_LIMIT_KB = 12288
TTFB_LIMIT_MS = 340.0

_lock = threading.Lock()
_state: dict = {
    "decodes": 0,
    "ok_decodes": 0,
    "rejects": 0,
    "bombs": 0,
    "last_heap_kb": 0.0,
    "peak_heap_kb": 0.0,
    "last_ttfb_ms": 0.0,
    "max_ttfb_ms": 0.0,
    "last_ok": False,
    "last_reason": "",
}


def note_decode(
    *,
    raw_len: int,
    value_bytes: int,
    expanded_bytes: int,
    nodes: int,
    rejected: bool,
    bomb: bool,
    elapsed_ms: float,
    reason: str = "",
) -> None:
    work_kb = (max(0, raw_len) + max(0, value_bytes) + max(0, expanded_bytes) + max(0, nodes) * 48) / 1024.0
    peak_kb = round(work_kb * 1.35, 2)
    with _lock:
        _state["decodes"] += 1
        if rejected:
            _state["rejects"] += 1
        else:
            _state["ok_decodes"] += 1
        if bomb:
            _state["bombs"] += 1
        _state["last_heap_kb"] = round(work_kb, 2)
        if peak_kb > _state["peak_heap_kb"]:
            _state["peak_heap_kb"] = peak_kb
        _state["last_ttfb_ms"] = round(elapsed_ms, 2)
        if elapsed_ms > _state["max_ttfb_ms"]:
            _state["max_ttfb_ms"] = round(elapsed_ms, 2)
        _state["last_ok"] = not rejected
        _state["last_reason"] = reason


def telemetry() -> dict | None:
    with _lock:
        if _state["decodes"] == 0:
            return None
        return dict(_state)