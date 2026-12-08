"""切口 3：嵌套 TLV 深度炸弹须拒解不崩。

当班口径为 **乙路径**（见 `backend.bytefence.shift`）：
深度超阈时正式记录册零增，样本只落隔离草稿（并进入确认待办），
确认环节也不得把炸弹树升正式；解码进程保持可响应。
"""

from __future__ import annotations

from backend.bytefence.clock import now_text
from backend.bytefence.codec.frame import (
    HEADER_LEN,
    MAGIC,
    TAG_DEFLATE,
    TAG_NESTED,
    DecodeReject,
    decode_container,
)
from backend.bytefence.db import one
from backend.bytefence.lookup import require_session
from backend.bytefence.shift import (
    DEPTH_REJECT_REASON,
    shift_max_depth,
    shift_policy,
)
from backend.bytefence.stream.decode_ingest import _isolate, _log_reject, _stage_confirmation
from backend.bytefence.codec.frame import body_from_text

CUT_NO = 3
TITLE = "嵌套 TLV 深度炸弹须拒解不崩"
PATH = "/api/fence/codec/depth-bomb/limit"


def probe_depth(data: bytes, limit: int) -> dict:
    """不建树的迭代深度探针：只为判定超阈，不硬啃出整棵树。"""
    if len(data) < HEADER_LEN or data[:4] != MAGIC:
        return {"ok_scan": False, "reason": "魔数不是 BF02", "depth_seen": 0, "bomb": False}

    depth_seen = 0
    # 栈保存 (buf, pos, depth, value_end)；只看 0x0002 嵌套链。
    stack: list[tuple[bytes, int, int]] = [(data[HEADER_LEN:], 0, 0)]
    steps = 0
    while stack:
        buf, pos, depth = stack.pop()
        while pos + 6 <= len(buf):
            steps += 1
            if steps > 4096:
                return {"ok_scan": True, "depth_seen": depth_seen, "bomb": depth_seen > limit,
                        "reason": DEPTH_REJECT_REASON if depth_seen > limit else ""}
            tag = int.from_bytes(buf[pos:pos + 2], "big")
            length = int.from_bytes(buf[pos + 2:pos + 6], "big")
            pos += 6
            if length > len(buf) - pos:
                return {"ok_scan": True, "depth_seen": depth_seen, "bomb": depth_seen > limit,
                        "reason": "声明长度超出缓冲"}
            if tag == TAG_NESTED:
                next_depth = depth + 1
                if next_depth > depth_seen:
                    depth_seen = next_depth
                if next_depth > limit:
                    return {"ok_scan": True, "depth_seen": depth_seen, "bomb": True,
                            "reason": DEPTH_REJECT_REASON}
                stack.append((buf[pos:pos + length], 0, next_depth))
            elif tag == TAG_DEFLATE:
                # 压缩内层不展开：展开由主解码器受预算约束，探针只认嵌套深度。
                pass
            pos += length
    return {"ok_scan": True, "depth_seen": depth_seen, "bomb": depth_seen > limit,
            "reason": DEPTH_REJECT_REASON if depth_seen > limit else ""}


def limit_depth_bomb(conn, session_code: str, hex_body: str, *, operator: str) -> dict:
    require_session(conn, session_code)
    limit = shift_max_depth()
    try:
        raw = body_from_text(hex_body or "", "hex")
    except ValueError as exc:
        return {
            "pending": False,
            "cut": CUT_NO,
            "title": TITLE,
            "wrote": False,
            "ok": False,
            "depth_bomb": False,
            "depth_seen": 0,
            "threshold": limit,
            "reject_reason": f"样本无法解析：{exc}",
            "isolated_id": None,
            "staged": False,
            "official_records_added": 0,
            "observation": {
                "session_code": session_code,
                "hex_len": len(hex_body or ""),
                "operator": operator,
                "recorded_at": now_text(),
                "process_responsive": True,
            },
            "shift_policy": shift_policy(),
        }
    before = int(
        one(conn, "SELECT COUNT(*) AS c FROM official_records WHERE session_code = ?", (session_code,))["c"]
    )

    scan = probe_depth(raw, limit)
    decoded = decode_container(raw, max_depth=limit)
    rejected = isinstance(decoded, DecodeReject)

    isolated_id = None
    staged = False
    if rejected and raw:
        _log_reject(conn, session_code, "cut-3-depth", decoded.reason, decoded.byte_len)
        isolated_id = _isolate(conn, session_code, decoded.reason, raw)
        if decoded.reason == DEPTH_REJECT_REASON:
            _stage_confirmation(conn, session_code, isolated_id, decoded.reason)
            staged = True

    after = int(
        one(conn, "SELECT COUNT(*) AS c FROM official_records WHERE session_code = ?", (session_code,))["c"]
    )
    official_added = after - before
    if official_added < 0:  # 理论上不会发生，防御性回正
        official_added = 0

    return {
        "pending": False,
        "cut": CUT_NO,
        "title": TITLE,
        "wrote": False,
        "ok": not rejected,
        "depth_bomb": bool(scan["bomb"] or (rejected and decoded.reason == DEPTH_REJECT_REASON)),
        "depth_seen": scan["depth_seen"],
        "threshold": limit,
        "reject_reason": decoded.reason if rejected else "",
        "isolated_id": isolated_id,
        "staged": staged,
        "official_records_added": official_added,
        "observation": {
            "session_code": session_code,
            "hex_len": len(hex_body or ""),
            "operator": operator,
            "recorded_at": now_text(),
            "process_responsive": True,
        },
        "shift_policy": shift_policy(),
    }
