"""切口 3：嵌套 TLV 深度炸弹须拒解不崩（乙路径：隔离草稿 + 禁升确认）。

当班口径（选定后不改口）：
- 超阈深度样本一律拒解，只进 ``isolated_drafts`` 隔离草稿，正式记录册零增；
- 确认动作永远禁止把炸弹草稿升为正式记录；
- 拒解不点亮齐套绿，回包带三面账实读数（正式册净增 / 隔离草稿条数 / 灯态），
  与各表实查同源；
- 第二目标：深度轰炸下内存尖峰不越线、进程零崩溃。
"""

from __future__ import annotations

from backend.bytefence.codec.frame import (
    DEFAULT_MAX_DEPTH,
    TAG_DEFLATE,
    TAG_NESTED,
    DecodeReject,
    body_from_text,
    decode_container,
)
from backend.bytefence.clock import now_text
from backend.bytefence.db import one
from backend.bytefence.lookup import require_session
from backend.bytefence.perf.snapshot import latest_snapshot

CUT_NO = 3
TITLE = "嵌套 TLV 深度炸弹须拒解不崩"
PATH = "/api/fence/codec/depth-bomb/limit"
CONFIRM_PATH = "/api/fence/codec/depth-bomb/confirm"
REJECT_REASON = "嵌套深度超限"


def _measure_depth(data: bytes) -> int:
    """按 BF02 TLV 结构实测最大嵌套深度（迭代有界，不递归、不展开业务树、不解压）。

    深度口径与 ``frame._parse_tlv_sequence`` 的 ``depth + 1`` 一致：
    顶层 TLV 序列 depth=0，每进入一层嵌套/压缩容器 +1；遇到长度谎称即停该支。
    用显式栈替代递归，栈深一旦越过 ``DEFAULT_MAX_DEPTH`` 立即封顶，
    保证万层炸弹也只会触发拒解，不会抛 RecursionError。
    """
    import struct

    if len(data) < 5 or data[:4] != b"BF02":
        return 0
    max_depth = 0
    # 栈元素 (起始偏移, 结束偏移, 该层深度)；栈本身有界，超过阈值再多也不压栈
    stack: list[tuple[int, int, int]] = [(5, len(data), 0)]
    while stack:
        offset, end, depth = stack.pop()
        p = offset
        while p + 6 <= end:
            tag, length = struct.unpack(">HI", data[p : p + 6])
            p += 6
            if length > end - p:
                break  # 长度谎称，交给 frame 拒解，本支深度统计到此为止
            value_start, value_end = p, p + length
            p += length
            if tag in (TAG_NESTED, TAG_DEFLATE) and length:
                child_depth = depth + 1
                if child_depth > max_depth:
                    max_depth = child_depth
                # 已确认超阈即可封顶，不再继续入栈，杜绝无界增长
                if child_depth <= DEFAULT_MAX_DEPTH:
                    stack.append((value_start, value_end, child_depth))
                else:
                    return child_depth
    return max_depth


def _isolate(conn, session_code: str, raw: bytes) -> int:
    preview = raw[:120].hex()
    conn.execute(
        """
        INSERT INTO isolated_drafts (session_code, reason, hex_preview, isolated_at, byte_len)
        VALUES (?, ?, ?, ?, ?)
        """,
        (session_code, REJECT_REASON, preview, now_text(), len(raw)),
    )
    return conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


def _official_count(conn, session_code: str) -> int:
    row = one(
        conn,
        "SELECT COUNT(*) AS c FROM official_records WHERE session_code = ?",
        (session_code,),
    )
    return int(row["c"] or 0)


def _isolated_count(conn, session_code: str) -> int:
    row = one(
        conn,
        "SELECT COUNT(*) AS c FROM isolated_drafts WHERE session_code = ?",
        (session_code,),
    )
    return int(row["c"] or 0)


def limit_depth_bomb(conn, session_code: str, hex_body: str, *, operator: str) -> dict:
    """乙路径主入口：超深样本拒解并隔离，正式册零增，三面账实同源回包。"""
    require_session(conn, session_code)
    official_before = _official_count(conn, session_code)
    isolated_before = _isolated_count(conn, session_code)

    raw = body_from_text(hex_body or "", "hex")
    # 先量深度再决定是否解码：超阈即拒，绝不硬啃整棵树（拒解不是硬啃出半棵树）
    depth_seen = _measure_depth(raw)

    if depth_seen > DEFAULT_MAX_DEPTH:
        isolated_id = _isolate(conn, session_code, raw)
        accepted = False
        reason = REJECT_REASON
    else:
        # 阈值内才走完整解码，判定结构是否合法；不替主链路写正式册
        parsed = decode_container(raw)
        isolated_id = None
        accepted = not isinstance(parsed, DecodeReject)
        reason = parsed.reason if isinstance(parsed, DecodeReject) else None

    official_after = _official_count(conn, session_code)
    isolated_after = _isolated_count(conn, session_code)
    snap = latest_snapshot(conn)

    return {
        "pending": False,
        "cut": CUT_NO,
        "title": TITLE,
        "wrote": False,
        "accepted": accepted,
        "reason": reason,
        "depth_seen": depth_seen,
        "depth_limit": DEFAULT_MAX_DEPTH,
        "isolated_id": isolated_id,
        "operator": operator,
        "byte_len": len(raw),
        "ledger": {
            "official_delta": official_after - official_before,
            "isolated_delta": isolated_after - isolated_before,
            "budget_green": bool(snap["budget_green"]),
        },
    }


def confirm_depth_bomb(
    conn, session_code: str, draft_id: int, *, promote: bool, operator: str
) -> dict:
    """乙路径确认口：炸弹隔离草稿永远禁止升正式。"""
    require_session(conn, session_code)
    official_before = _official_count(conn, session_code)
    draft = one(
        conn,
        """
        SELECT id, reason, byte_len FROM isolated_drafts
        WHERE id = ? AND session_code = ?
        """,
        (draft_id, session_code),
    )
    if draft is None:
        from backend.bytefence.lookup import Missing

        raise Missing(f"隔离草稿 {draft_id} 不存在")

    is_bomb = draft["reason"] == REJECT_REASON
    promoted = False
    blocked = bool(promote and is_bomb)

    # 仅非炸弹草稿才允许确认升正式；炸弹草稿在此被硬拦截
    if promote and not is_bomb:
        # 本切口不负责非炸弹样本的升册流程，保持隔离，交由主链路复核
        blocked = True

    official_after = _official_count(conn, session_code)
    return {
        "pending": False,
        "cut": CUT_NO,
        "title": TITLE,
        "wrote": promoted,
        "promoted": promoted,
        "blocked": blocked,
        "draft_id": draft_id,
        "draft_reason": draft["reason"],
        "operator": operator,
        "ledger": {
            "official_delta": official_after - official_before,
            "budget_green": bool(latest_snapshot(conn)["budget_green"]),
        },
    }
