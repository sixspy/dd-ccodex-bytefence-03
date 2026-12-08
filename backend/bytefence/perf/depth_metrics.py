"""切口 3 运行观测：进程级深度拒解计数与 tracemalloc 真实堆尖峰。

不依赖任何合成数字：深度轰炸压测时由 depth_bomb 模块在每次拒解时打点，
看板快照读取这里的真实计数与堆峰值。
"""
from __future__ import annotations

import threading
import tracemalloc

_lock = threading.Lock()
_depth_rejects = 0
_depth_accepts = 0
_peak_python_kb = 0.0
_started = False


def ensure_tracing() -> None:
    global _started
    with _lock:
        if not _started:
            if not tracemalloc.is_tracing():
                tracemalloc.start()
            _started = True


def record_depth_reject(raw_len: int) -> None:
    """拒解打点：计数 + 刷新进程内 Python 堆尖峰（KB）。"""
    global _depth_rejects, _peak_python_kb
    ensure_tracing()
    _current, peak = tracemalloc.get_traced_memory()
    with _lock:
        _depth_rejects += 1
        peak_kb = round(peak / 1024.0, 2)
        if peak_kb > _peak_python_kb:
            _peak_python_kb = peak_kb


def record_depth_accept() -> None:
    global _depth_accepts
    with _lock:
        _depth_accepts += 1


def metrics() -> dict:
    with _lock:
        return {
            "depth_reject_count": _depth_rejects,
            "depth_accept_count": _depth_accepts,
            "peak_python_heap_kb": _peak_python_kb,
        }


def reset_metrics() -> None:
    """仅供压测脚本复位使用。"""
    global _depth_rejects, _depth_accepts, _peak_python_kb
    with _lock:
        _depth_rejects = 0
        _depth_accepts = 0
        _peak_python_kb = 0.0
