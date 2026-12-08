import base64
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


def depth_bomb(depth: int = 20, record_id: str = "REC-DEPTH-BOMB-03") -> bytes:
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


def shallow_nested(depth: int = 2, record_id: str = "REC-SHALLOW-OK") -> bytes:
    inner = pack_tlv(
        TAG_PAYLOAD,
        json.dumps(
            {"record_id": record_id, "title": "浅树", "body": "阈内"},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8"),
    )
    for _ in range(depth - 1):
        inner = pack_tlv(TAG_NESTED, inner)
    return encode_container(1, [(TAG_NESTED, inner)])


def wide_bomb(depth: int = 4, branch: int = 20) -> bytes:
    value = pack_tlv(TAG_PAYLOAD, b'{"record_id":"REC-WIDE"}')
    for _ in range(depth):
        value = b"".join(pack_tlv(TAG_NESTED, value) for _ in range(branch))
    return encode_container(1, [(TAG_NESTED, value)])


@pytest.fixture()
def shift_depth(monkeypatch):
    monkeypatch.setenv("BYTEFENCE_SHIFT_MAX_DEPTH", "12")


def _official_count(client, headers, code="DEC-2508A"):
    return len(client.get(f"/api/fence/records?session_code={code}", headers=headers).json())


def _post_cut(client, headers, raw, code="DEC-2508A"):
    return client.post(
        "/api/fence/codec/depth-bomb/limit",
        headers=headers,
        json={"session_code": code, "hex_body": raw.hex()},
    )


def test_depth_bomb_rejected_without_crashing(shift_depth):
    bomb = depth_bomb()
    parsed = decode_container(bomb)
    assert isinstance(parsed, DecodeReject)
    assert parsed.reason == "嵌套深度超限"
    # 拒解但不崩：同进程后续正常帧仍可解析。
    ok = decode_container(encode_payload_record("REC-AFTER", "拒解后", "响应"))
    assert not isinstance(ok, DecodeReject)


def test_athreshold_shallow_tree_decodes(shift_depth):
    parsed = decode_container(shallow_nested(2))
    assert not isinstance(parsed, DecodeReject)
    assert parsed.records[0]["record_id"] == "REC-SHALLOW-OK"


def test_cut_endpoint_zero_official_and_isolates(authed):
    client, headers = authed
    before = _official_count(client, headers)
    response = _post_cut(client, headers, depth_bomb())
    assert response.status_code == 200
    body = response.json()
    assert body["pending"] is False
    assert body["wrote"] is False
    assert body["ok"] is False
    assert body["depth_bomb"] is True
    assert body["reject_reason"] == "嵌套深度超限"
    assert body["official_records_added"] == 0
    assert body["isolated_id"] is not None
    assert body["staged"] is True
    assert _official_count(client, headers) == before
    drafts = client.get("/api/fence/isolated?session_code=DEC-2508A", headers=headers).json()
    assert any(d["id"] == body["isolated_id"] and d["reason"] == "嵌套深度超限" for d in drafts)


def test_cut_endpoint_shallow_does_not_isolate(authed):
    client, headers = authed
    before = _official_count(client, headers)
    response = _post_cut(client, headers, shallow_nested(2))
    body = response.json()
    assert body["ok"] is True
    assert body["depth_bomb"] is False
    assert body["official_records_added"] == 0
    assert body["isolated_id"] is None
    assert _official_count(client, headers) == before


def test_chunk_ingest_depth_bomb_no_official(authed):
    client, headers = authed
    bomb = depth_bomb()
    stream = "depth-bomb-chunk"
    for chunk in (bomb[:7], bomb[7:]):
        response = client.post(
            "/api/fence/ingest/chunk",
            headers=headers,
            json={"session_code": "DEC-2508A", "stream_id": stream, "body": chunk.hex()},
        )
        assert response.status_code == 200
    last = response.json()
    assert last["frames_ok"] == 0
    assert last["depth_bomb"] is True
    assert last["official_ids"] == []
    assert _official_count(client, headers) == 1


def test_oneshot_depth_bomb_no_official(authed):
    client, headers = authed
    response = client.post(
        "/api/fence/ingest/oneshot",
        headers=headers,
        json={"session_code": "DEC-2508A", "body": depth_bomb().hex()},
    )
    body = response.json()
    assert body["ok"] is False
    assert body["staged"] is True
    assert body["official_ids"] == []
    assert _official_count(client, headers) == 1


def test_confirm_never_promotes_bomb(authed):
    client, headers = authed
    cut = _post_cut(client, headers, depth_bomb(record_id="REC-NEVER-PROMOTE")).json()
    draft_id = cut["isolated_id"]
    before = _official_count(client, headers)
    response = client.post(
        "/api/fence/confirmations/confirm",
        headers=headers,
        json={"session_code": "DEC-2508A", "draft_id": draft_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "blocked"
    assert body["promoted"] is False
    assert body["official_records_added"] == 0
    assert _official_count(client, headers) == before
    records = client.get("/api/fence/records?session_code=DEC-2508A", headers=headers).json()
    assert all(r["record_id"] != "REC-NEVER-PROMOTE" for r in records)


def test_preview_depth_bomb_rejects(authed):
    client, headers = authed
    response = client.post(
        "/api/fence/decode/preview",
        headers=headers,
        json={"session_code": "DEC-2508A", "body": depth_bomb().hex()},
    )
    body = response.json()
    assert body["ok"] is False
    assert body["reason"] == "嵌套深度超限"
    assert "tree" not in body


def test_base64_depth_bomb_rejected(authed):
    client, headers = authed
    response = client.post(
        "/api/fence/decode/preview",
        headers=headers,
        json={
            "session_code": "DEC-2508A",
            "body": base64.b64encode(depth_bomb()).decode(),
            "encoding": "base64",
        },
    )
    body = response.json()
    assert body["ok"] is False
    assert body["reason"] == "嵌套深度超限"


def test_stability_board_not_green_after_bombs(authed):
    client, headers = authed
    for _ in range(3):
        _post_cut(client, headers, depth_bomb(record_id="REC-GREEN-BOMB"))
    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["bombs_seen"] >= 3
    assert snap["budget"]["budget_green"] is False
    assert snap["green_blocked_by"]


def test_memory_budget_wide_and_zip_bombs(shift_depth, authed):
    client, headers = authed
    # 宽树炸弹：过去会硬啃出 153 MB 峰值；现在须预算拒解。
    wide = wide_bomb(4, 20)
    parsed = decode_container(wide)
    assert isinstance(parsed, DecodeReject)
    # zip 炸弹：deflate 展开 20 MB，须被展开预算拦住。
    import zlib

    zip_raw = encode_container(1, [(TAG_DEFLATE, zlib.compress(b"A" * (20 * 1024 * 1024), 9))])
    t0 = time.perf_counter()
    parsed = decode_container(zip_raw)
    elapsed = time.perf_counter() - t0
    assert isinstance(parsed, DecodeReject)
    assert elapsed < 1.0
    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["peak_heap_kb"] <= snap["peak_limit_kb"]
    assert snap["decode_heap_kb"] <= snap["heap_limit_kb"]


def test_concurrent_depth_bombs_never_write_official(authed):
    client, headers = authed
    before = _official_count(client, headers)

    import threading

    results = []

    def fire(idx):
        raw = depth_bomb(record_id=f"REC-RACE-{idx}")
        resp = _post_cut(client, headers, raw)
        results.append(resp.json())

    threads = [threading.Thread(target=fire, args=(i,)) for i in range(6)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert len(results) == 6
    assert all(r["official_records_added"] == 0 for r in results)
    assert all(r["isolated_id"] is not None for r in results)
    assert _official_count(client, headers) == before
