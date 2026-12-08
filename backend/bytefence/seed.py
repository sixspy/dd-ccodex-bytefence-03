"""从 fixtures 冷灌库。"""

import json
import zlib
from pathlib import Path

from backend.bytefence.auth import hash_password
from backend.bytefence.clock import now_text
from backend.bytefence.codec.frame import (
    MAGIC,
    TAG_DEFLATE,
    TAG_DICT_ENTRY,
    TAG_DICT_REF,
    TAG_NESTED,
    TAG_PAYLOAD,
    encode_container,
    encode_payload_record,
    encode_with_dict_entry,
    pack_tlv,
)
from backend.bytefence.perf.snapshot import capture_snapshot

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _build_sample_hex(sample_code: str) -> str:
    if sample_code == "SMP-VALID-01":
        return encode_payload_record("REC-VALID-01", "合法单载荷", "整包一次解码").hex()
    if sample_code == "SMP-NEST-02":
        inner_json = json.dumps(
            {"record_id": "REC-NEST-01", "title": "嵌套内层", "body": "一层 0x0002 包裹"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        inner_body = pack_tlv(TAG_PAYLOAD, inner_json)
        outer_payload = json.dumps(
            {"record_id": "REC-NEST-02", "title": "嵌套外框", "body": "外层"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return encode_container(
            1,
            [(TAG_NESTED, inner_body), (TAG_PAYLOAD, outer_payload)],
        ).hex()
    if sample_code == "SMP-DEFL-03":
        inner_payload = json.dumps(
            {"record_id": "REC-DEFL-01", "title": "压缩内层", "body": "deflate 展开"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        inner_tlv = pack_tlv(TAG_PAYLOAD, inner_payload)
        compressed = zlib.compress(inner_tlv)
        return encode_container(1, [(TAG_DEFLATE, compressed)]).hex()
    if sample_code == "SMP-STRESS-07":
        return encode_with_dict_entry(
            1,
            b"dict-bytes",
            {"record_id": "REC-DICT-01", "title": "字典引用样例", "body": "0x0005 指向 0x0004"},
        ).hex()
    if sample_code == "SMP-DEPTH-BOMB-03":
        # 20 层 0x0002 嵌套（完整 197 字节，落在目录 240 字符预览内），
        # 超当班阈值 12，UI 载入即可稳定命中“嵌套深度超限”，须拒解不崩、只进隔离草稿
        depth = 20
        leaf = json.dumps(
            {"record_id": "BOMB-LEAF", "title": "深度炸弹叶", "body": "x"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        nested = pack_tlv(TAG_PAYLOAD, leaf)
        for _ in range(depth):
            nested = pack_tlv(TAG_NESTED, nested)
        return (MAGIC + bytes([1]) + nested).hex()
    return ""


def seed_all(conn) -> None:
    for user in _load("users.json"):
        conn.execute(
            """
            INSERT INTO users (username, password_hash, display_name, role_name, bench_lane)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                user["username"],
                hash_password(user["password"]),
                user["display_name"],
                user["role_name"],
                user["bench_lane"],
            ),
        )

    for sess in _load("decode_sessions.json"):
        conn.execute(
            """
            INSERT INTO decode_sessions (session_code, label, operator_name, opened_at, closed_at, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                sess["session_code"],
                sess["label"],
                sess["operator_name"],
                sess["opened_at"],
                sess.get("closed_at"),
                sess["status"],
            ),
        )

    for sample in _load("samples.json"):
        hex_preview = sample.get("hex_preview") or ""
        if not hex_preview:
            hex_preview = _build_sample_hex(sample["sample_code"])
        # 深度炸弹夹具须存完整 hex，使投喂台载入的样本能稳定命中“嵌套深度超限”
        # 而非截断造成的“声明长度超出缓冲”；其余样本沿用 240 字符预览上限
        preview_limit = 2000 if sample["sample_code"] == "SMP-DEPTH-BOMB-03" else 240
        conn.execute(
            """
            INSERT INTO sample_catalog (sample_code, title, kind, note, hex_preview)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                sample["sample_code"],
                sample["title"],
                sample["kind"],
                sample.get("note", ""),
                hex_preview[:preview_limit],
            ),
        )

    for rec in _load("official_records.json"):
        conn.execute(
            """
            INSERT INTO official_records (
              session_code, record_id, title, body, payload_json, decoded_at, container_version, official
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
            """,
            (
                rec["session_code"],
                rec["record_id"],
                rec["title"],
                rec["body"],
                rec["payload_json"],
                rec["decoded_at"],
                rec["container_version"],
            ),
        )

    for draft in _load("isolated_drafts.json"):
        conn.execute(
            """
            INSERT INTO isolated_drafts (session_code, reason, hex_preview, isolated_at, byte_len)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                draft["session_code"],
                draft["reason"],
                draft["hex_preview"],
                draft["isolated_at"],
                draft["byte_len"],
            ),
        )

    for buf in _load("ingest_buffers.json"):
        raw = bytes.fromhex(buf["hex"])
        conn.execute(
            """
            INSERT INTO ingest_buffer (session_code, stream_id, raw_bytes, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (buf["session_code"], buf["stream_id"], raw, buf["updated_at"]),
        )

    capture_snapshot(
        conn,
        decode_heap_kb=1980.0,
        peak_heap_kb=3520.0,
        samples_decoded=9,
        rejects_count=2,
        budget_green=False,
        ttfb_ms=248.0,
        notes="seed-bytefence",
    )

    conn.execute(
        """
        INSERT INTO ingest_rejects (session_code, stream_id, reason, rejected_at, byte_len)
        VALUES (?, ?, ?, ?, ?)
        """,
        ("DEC-2508A", "seed-bad-magic", "魔数不是 BF02", now_text(), 8),
    )