"""当班口径：深度炸弹的处理路径与阈值。

当班选定 **乙路径**，本进程内不得改口：
超深样本只进隔离草稿，正式记录册在确认前零增，确认也不得把炸弹树升为正式。

阈值由 `BYTEFENCE_SHIFT_MAX_DEPTH` 固定在本班进程里（默认 12），
解码、预览、投喂、切口判定共用同一阈值。
"""

from __future__ import annotations

import os

# 乙路径：隔离草稿持有超深样本，确认环节拒绝升正式。
SHIFT_PATH = "乙"
SHIFT_POLICY_LABEL = "超深样本只进隔离草稿，确认不得升正式"
SHIFT_POLICY_DETAIL = "正式册确认前零增；确认一律不把深度炸弹树升正式"

DEPTH_REJECT_REASON = "嵌套深度超限"
DEFAULT_SHIFT_MAX_DEPTH = 12
MIN_SHIFT_MAX_DEPTH = 2
MAX_SHIFT_MAX_DEPTH = 32


def shift_max_depth() -> int:
    """本班固定的嵌套深度阈值；越界即拒解。"""
    raw = os.environ.get("BYTEFENCE_SHIFT_MAX_DEPTH")
    if not raw:
        return DEFAULT_SHIFT_MAX_DEPTH
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_SHIFT_MAX_DEPTH
    return max(MIN_SHIFT_MAX_DEPTH, min(MAX_SHIFT_MAX_DEPTH, value))


def shift_policy() -> dict:
    return {
        "path": SHIFT_PATH,
        "path_label": SHIFT_POLICY_LABEL,
        "detail": SHIFT_POLICY_DETAIL,
        "max_depth": shift_max_depth(),
        "reject_reason": DEPTH_REJECT_REASON,
    }


def is_depth_bomb_reason(reason: str | None) -> bool:
    return reason == DEPTH_REJECT_REASON
