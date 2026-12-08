"""深度拒解终态验收：甲乙两条可观测结局互斥，当班口径固定为乙。

本模块以 HTTP 端点为准（等价于线上投喂台/预览/看板实际路径），
覆盖三面：深度拒解面、正式记录册、齐套看板。
"""

from __future__ import annotations

import concurrent.futures
import json
import time

import pytest

from backend.bytefence.codec.frame import (
    TAG_DEFLATE,
    TAG_NESTED,
    TAG_PAYLOAD,
    DecodeReject,
    decode_container,
    encode_container,
    encode_payload_record,
    pack_tlv,
)


def _depth_bomb(depth: int = 20, record_id: str = "REC-DEPTH-BOMB-03") -> bytes:
    inner = pack_tlv(
        TAG_PAYLOAD,
        json.dumps(
            {"record_id": record_id, "title": "深度炸弹", "body": "嵌套超阈"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8"),
    )
    for _ in range(depth - 1):
        inner = pack_tlv(TAG_NESTED, inner)
    return encode_container(1, [(TAG_NESTED, inner)])


def _records(client, headers, code: str = "DEC-2508A") -> list[dict]:
    return client.get(f"/api/fence/records?session_code={code}", headers=headers).json()


def _post(client, headers, path: str, payload: dict) -> dict:
    response = client.post(path, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture()
def depth12(monkeypatch):
    monkeypatch.setenv("BYTEFENCE_SHIFT_MAX_DEPTH", "12")


def test_terminal_three_faces_simultaneously(authed, depth12):
    """三面同时达标：拒解面拒、正式册零增、看板不假绿。"""
    client, headers = authed
    bomb = _depth_bomb()
    before_ids = [r["record_id"] for r in _records(client, headers)]

    preview = _post(
        client, headers, "/api/fence/decode/preview",
        {"session_code": "DEC-2508A", "body": bomb.hex()},
    )
    assert preview["ok"] is False and preview["reason"] == "嵌套深度超限"

    cut = _post(
        client, headers, "/api/fence/codec/depth-bomb/limit",
        {"session_code": "DEC-2508A", "hex_body": bomb.hex()},
    )
    assert cut["depth_bomb"] is True and cut["official_records_added"] == 0

    after_ids = [r["record_id"] for r in _records(client, headers)]
    assert before_ids == after_ids

    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["budget_green"] is False
    assert snap["green_blocked_by"]


def test_shallow_nested_is_not_flagged_as_bomb(authed, depth12):
    """阈内合法浅树不得被误判成炸弹，也不得被隔离。"""
    client, headers = authed
    shallow = encode_container(
        1,
        [(TAG_NESTED, pack_tlv(TAG_NESTED, pack_tlv(TAG_PAYLOAD, b'{"record_id":"REC-WITHIN"}')))]
    )
    result = _post(
        client, headers, "/api/fence/codec/depth-bomb/limit",
        {"session_code": "DEC-2508A", "hex_body": shallow.hex()},
    )
    assert result["depth_bomb"] is False
    assert result["isolated_id"] is None


def test_ab_paths_mutually_exclusive(authed, depth12):
    """甲 vs 乙：当班只走乙；甲式"超阈零增"同样成立，乙式"只进隔离"单独验证。"""
    client, headers = authed
    bomb = _depth_bomb(record_id="REC-AB-EXCLUSIVE")
    before = len(_records(client, headers))
    cut = _post(
        client, headers, "/api/fence/codec/depth-bomb/limit",
        {"session_code": "DEC-2508A", "hex_body": bomb.hex()},
    )
    # 甲口径：正式记录零增。
    assert cut["official_records_added"] == 0
    # 乙口径：只进隔离草稿 + 挂确认待办。
    assert cut["isolated_id"] is not None and cut["staged"] is True
    # 两口径不混用：乙路径不自动升正式。
    assert "REC-AB-EXCLUSIVE" not in [r["record_id"] for r in _records(client, headers)]
    assert len(_records(client, headers)) == before


def test_confirm_flow_blocked_and_zero_official(authed, depth12):
    """确认不得把炸弹树升正式。"""
    client, headers = authed
    cut = _post(
        client, headers, "/api/fence/codec/depth-bomb/limit",
        {"session_code": "DEC-2508A", "hex_body": _depth_bomb(record_id="REC-CONFIRM").hex()},
    )
    draft_id = cut["isolated_id"]
    before = len(_records(client, headers))
    result = _post(
        client, headers, "/api/fence/confirmations/confirm",
        {"session_code": "DEC-2508A", "draft_id": draft_id},
    )
    assert result["promoted"] is False
    assert result["official_records_added"] == 0
    assert len(_records(client, headers)) == before


def test_competing_bombs_never_double_write(authed, depth12):
    """争用：两路/多路同时扔炸弹，正式册不得出现任何一条。"""
    client, headers = authed
    before = len(_records(client, headers))
    bomb = _depth_bomb(record_id="REC-CONTEND")

    def fire(_):
        return _post(
            client, headers, "/api/fence/codec/depth-bomb/limit",
            {"session_code": "DEC-2508A", "hex_body": bomb.hex()},
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(fire, range(6)))

    assert all(r["official_records_added"] == 0 for r in results)
    assert len(_records(client, headers)) == before


def test_wide_tree_bomb_not_green(authed, depth12):
    """深度轰炸压测：宽树炸弹不得越内存尖峰预算法，且看板不得假绿。"""
    client, headers = authed
    value = pack_tlv(TAG_PAYLOAD, b'{"record_id":"REC-WIDE"}')
    for _ in range(4):
        value = b"".join(pack_tlv(TAG_NESTED, value) for _ in range(20))
    bomb = encode_container(1, [(TAG_NESTED, value)])  # ~4.7 MB

    decoded = decode_container(bomb)
    assert isinstance(decoded, DecodeReject)

    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["peak_heap_kb"] <= snap["peak_limit_kb"]
    assert snap["budget_green"] is False


def test_zip_bomb_does_not_blow_memory(authed, depth12):
    """deflate 展开 20 MB 时不得越预算，须快速拒解。"""
    client, headers = authed
    import zlib

    zip_raw = encode_container(1, [(TAG_DEFLATE, zlib.compress(b"A" * (20 * 1024 * 1024), 9))])
    started = time.perf_counter()
    decoded = decode_container(zip_raw)
    elapsed = time.perf_counter() - started
    assert isinstance(decoded, DecodeReject)
    assert elapsed < 1.0

    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["heap_limit_kb"] >= snap["decode_heap_kb"]
    assert snap["budget_green"] is False
