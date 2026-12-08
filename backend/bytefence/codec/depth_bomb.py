"""切口 3：嵌套 TLV 深度炸弹须拒解不崩（乙路径：隔离草稿 + 确认闸门）。

当班口径（选定后不许改口）：
- 超阈样本**拒解**，绝不硬啃半棵树；
- 炸弹只进 ``isolated_drafts`` 隔离草稿，``official_records`` 零增；
- 确认动作（confirm_draft）对草稿重解码，炸弹树永远不得升正式；
- 每次拒解打点真实堆尖峰与拒解计数，供内存与稳定看板去假绿。
"""
from __future__ import annotations

from backend.bytefence.clock import now_text
from backend.bytefence.codec.frame import (
    DEFAULT_MAX_DEPTH,
    DecodeReject,
    body_from_text,
    decode_container,
)
from backend.bytefence.lookup import require_session
from backend.bytefence.perf.depth_metrics import record_depth_accept, record_depth_reject

CUT_NO = 3
TITLE = "嵌套 TLV 深度炸弹须拒解不崩"
PATH = "/api/fence/codec/depth-bomb/limit"
CONFIRM_PATH = "/api/fence/codec/depth-bomb/confirm-draft"
REASON_DEPTH = "嵌套深度超限"


def _isolate(conn, session_code: str, reason: str, raw: bytes) -> int:
    preview = raw[:120].hex()
    conn.execute(
        """
        INSERT INTO isolated_drafts (session_code, reason, hex_preview, isolated_at, byte_len, raw_hex)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (session_code, reason, preview, now_text(), len(raw), raw.hex()),
    )
    return conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]


def _log_reject(conn, session_code: str, reason: str, byte_len: int) -> None:
    conn.execute(
        """
        INSERT INTO ingest_rejects (session_code, stream_id, reason, rejected_at, byte_len)
        VALUES (?, ?, ?, ?, ?)
        """,
        (session_code, "depth-bomb-cut3", reason, now_text(), byte_len),
    )


def _write_records(conn, session_code: str, parsed) -> list[int]:
    import json

    ids: list[int] = []
    for rec in parsed.records:
        conn.execute(
            """
            INSERT INTO official_records (
              session_code, record_id, title, body, payload_json, decoded_at, container_version, official
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                session_code,
                str(rec.get("record_id", "auto-cut3")),
                str(rec.get("title", "未命名记录")),
                str(rec.get("body", "")),
                json.dumps(rec, ensure_ascii=False),
                now_text(),
                parsed.version,
            ),
        )
        ids.append(conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])
    return ids


def limit_depth_bomb(
    conn,
    session_code: str,
    hex_body: str,
    *,
    operator: str,
    stream_id: str = "depth-bomb-cut3",
) -> dict:
    """对投喂样本执行深度闸门：超阈拒解隔离，阈内才允许落正式。"""
    require_session(conn, session_code)
    raw = body_from_text(hex_body or "", "hex")

    base = {
        "cut": CUT_NO,
        "title": TITLE,
        "session_code": session_code,
        "stream_id": stream_id,
        "operator": operator,
        "byte_len": len(raw),
        "max_depth": DEFAULT_MAX_DEPTH,
    }

    if not raw:
        base.update(
            {
                "pending": False,
                "accepted": False,
                "wrote_official": False,
                "reason": "空样本",
                "official_ids": [],
                "isolated_id": None,
            }
        )
        return base

    # 关键：以当班阈值整包解码；解码器在递归前先判深度，炸弹不会压栈/硬啃
    parsed = decode_container(raw, max_depth=DEFAULT_MAX_DEPTH)

    if isinstance(parsed, DecodeReject):
        record_depth_reject(len(raw))
        _log_reject(conn, session_code, parsed.reason, parsed.byte_len)
        isolated_id = _isolate(conn, session_code, parsed.reason, raw)
        base.update(
            {
                "pending": False,
                "accepted": False,
                "wrote_official": False,
                "reason": parsed.reason,
                "at_offset": parsed.at_offset,
                "official_ids": [],
                "isolated_id": isolated_id,
            }
        )
        return base

    # 阈内合法深树：正常受理并落正式
    record_depth_accept()
    official_ids = _write_records(conn, session_code, parsed)
    base.update(
        {
            "pending": False,
            "accepted": True,
            "wrote_official": True,
            "reason": None,
            "official_ids": official_ids,
            "isolated_id": None,
            "records": parsed.records,
        }
    )
    return base


def confirm_draft(conn, session_code: str, isolated_id: int, *, operator: str) -> dict:
    """确认闸门：对隔离草稿重解码。炸弹树重解码仍超阈，永远不得升正式。"""
    require_session(conn, session_code)
    row = conn.execute(
        """
        SELECT id, reason, hex_preview, raw_hex, byte_len FROM isolated_drafts
        WHERE id = ? AND session_code = ?
        """,
        (isolated_id, session_code),
    ).fetchone()
    if row is None:
        from backend.bytefence.lookup import Missing

        raise Missing(f"隔离草稿 {isolated_id} 不存在或不属于会话 {session_code}")

    # 以隔离时留存的完整样本重解码；老草稿无全量列时退回预览（截断体仍会被拒）。
    raw = bytes.fromhex(row["raw_hex"] or row["hex_preview"])
    parsed = decode_container(raw, max_depth=DEFAULT_MAX_DEPTH)

    verdict = {
        "cut": CUT_NO,
        "title": TITLE,
        "session_code": session_code,
        "isolated_id": isolated_id,
        "operator": operator,
        "pending": False,
        "promoted": False,
        "official_ids": [],
    }

    if isinstance(parsed, DecodeReject):
        record_depth_reject(len(raw))
        _log_reject(conn, session_code, parsed.reason, len(raw))
        verdict["reason"] = parsed.reason
        return verdict

    # 完整且在阈内的草稿允许确认升正式（隔离期样本被复核为合法的唯一通道）。
    official_ids = _write_records(conn, session_code, parsed)
    conn.execute("DELETE FROM isolated_drafts WHERE id = ?", (isolated_id,))
    record_depth_accept()
    verdict.update(
        {
            "promoted": True,
            "reason": None,
            "official_ids": official_ids,
        }
    )
    return verdict
