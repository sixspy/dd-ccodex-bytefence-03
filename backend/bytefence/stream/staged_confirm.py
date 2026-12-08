"""隔离草稿的确认待办：炸弹树确认也不得升正式。"""

from __future__ import annotations

from backend.bytefence.clock import now_text
from backend.bytefence.db import one
from backend.bytefence.lookup import Missing, require_session
from backend.bytefence.shift import DEPTH_REJECT_REASON, shift_policy


def list_confirmations(conn, session_code: str | None = None) -> list[dict]:
    if session_code:
        rows = conn.execute(
            """
            SELECT c.id, c.session_code, c.draft_id, c.status, c.reason, c.staged_at,
                   c.confirmed_at, c.blocked_reason, d.hex_preview, d.byte_len
            FROM staged_confirmations c
            LEFT JOIN isolated_drafts d ON d.id = c.draft_id
            WHERE c.session_code = ? ORDER BY c.id DESC LIMIT 200
            """,
            (session_code,),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT c.id, c.session_code, c.draft_id, c.status, c.reason, c.staged_at,
                   c.confirmed_at, c.blocked_reason, d.hex_preview, d.byte_len
            FROM staged_confirmations c
            LEFT JOIN isolated_drafts d ON d.id = c.draft_id
            ORDER BY c.id DESC LIMIT 200
            """
        ).fetchall()
    return [dict(r) for r in rows]


def confirm_staged(conn, session_code: str, draft_id: int, *, operator: str) -> dict:
    """对隔离草稿做确认：永远不写正式册；深度炸弹一律 blocked。"""
    require_session(conn, session_code)
    row = one(
        conn,
        "SELECT id, session_code, reason FROM staged_confirmations WHERE draft_id = ?",
        (draft_id,),
    )
    if row is None:
        raise Missing(f"隔离草稿 {draft_id} 不在确认待办中")
    if row["session_code"] != session_code:
        raise Missing(f"隔离草稿 {draft_id} 不属于会话 {session_code}")

    official_before = int(
        one(conn, "SELECT COUNT(*) AS c FROM official_records WHERE session_code = ?", (session_code,))["c"]
    )

    bomb = row["reason"] == DEPTH_REJECT_REASON
    status = "blocked" if bomb else "confirmed"
    blocked_reason = "深度炸弹树不得升正式" if bomb else ""
    conn.execute(
        """
        UPDATE staged_confirmations
        SET status = ?, confirmed_at = ?, blocked_reason = ?
        WHERE draft_id = ?
        """,
        (status, now_text(), blocked_reason, draft_id),
    )

    official_after = int(
        one(conn, "SELECT COUNT(*) AS c FROM official_records WHERE session_code = ?", (session_code,))["c"]
    )
    return {
        "cut": 3,
        "draft_id": draft_id,
        "session_code": session_code,
        "status": status,
        "promoted": False,
        "official_records_added": max(0, official_after - official_before),
        "blocked_reason": blocked_reason,
        "operator": operator,
        "shift_policy": shift_policy(),
    }
