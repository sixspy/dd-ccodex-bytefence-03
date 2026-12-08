"""bytefence-03 深度炸弹测试共享辅助：夹具构造与库内直查。

三份失败测（甲/假绿/争用）分文件独立，仅共用本构造器。
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from backend.bytefence.codec.frame import (
    DEFAULT_MAX_DEPTH,
    MAGIC,
    TAG_NESTED,
    TAG_PAYLOAD,
    pack_tlv,
)

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "depth_bomb_samples.json"
CUT3_PATH = "/api/fence/codec/depth-bomb/limit"
CONFIRM_PATH = "/api/fence/codec/depth-bomb/confirm-draft"
SESSION = "DEC-2508A"
BOMB_RECORD_ID = "BOMB-LEAF"
REASON_DEPTH = "嵌套深度超限"


def load_fixture_meta() -> dict:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def build_depth_bomb(depth: int, record_id: str = BOMB_RECORD_ID) -> bytes:
    """depth 层 0x0002 嵌套，最内层一个 JSON 载荷。"""
    payload = json.dumps(
        {"record_id": record_id, "title": "深度炸弹叶", "body": "x"},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    inner = pack_tlv(TAG_PAYLOAD, payload)
    for _ in range(depth):
        inner = pack_tlv(TAG_NESTED, inner)
    return MAGIC + bytes([1]) + inner


def bomb_hex(depth: int | None = None) -> str:
    meta = load_fixture_meta()
    return build_depth_bomb(depth or meta["bomb_depth"]).hex()


def boundary_hex() -> str:
    return build_depth_bomb(DEFAULT_MAX_DEPTH).hex()


def open_db():
    import sqlite3

    conn = sqlite3.connect(os.environ["BYTEFENCE_DB"])
    conn.row_factory = sqlite3.Row
    return conn


def count_official_bomb_leaves() -> int:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM official_records WHERE record_id = ?",
            (BOMB_RECORD_ID,),
        ).fetchone()
        return int(row["c"])
    finally:
        conn.close()


def count_official_total() -> int:
    conn = open_db()
    try:
        row = conn.execute("SELECT COUNT(*) AS c FROM official_records").fetchone()
        return int(row["c"])
    finally:
        conn.close()


def count_depth_drafts() -> int:
    conn = open_db()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS c FROM isolated_drafts WHERE reason = ?",
            (REASON_DEPTH,),
        ).fetchone()
        return int(row["c"])
    finally:
        conn.close()


def login(client):
    resp = client.post(
        "/api/fence/session/enter",
        json={"username": "fence01", "password": "fence01"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}
