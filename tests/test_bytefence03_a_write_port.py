"""bytefence-03 失败测①【写口面】：深度炸弹不得写入正式记录。

乙路径口径（当班选定，不许改口）：
- 超深样本只进隔离草稿，正式册在确认前零增；
- 确认动作重解码，炸弹树永远不得升正式；
- 阈内边界样本仍须正常受理，防过度拒解。

失败现象（红）：切口空桩回 pending，既不拒解也不隔离；确认闸门缺失 404。
"""
from tests.depth_bomb_helpers import (
    CONFIRM_PATH,
    CUT3_PATH,
    SESSION,
    bomb_hex,
    boundary_hex,
    count_depth_drafts,
    count_official_bomb_leaves,
    count_official_total,
    load_fixture_meta,
)


def test_fixture_declared_over_threshold():
    meta = load_fixture_meta()
    assert meta["sample_code"] == "SMP-DEPTH-BOMB-03"
    assert meta["bomb_depth"] > meta["threshold_depth"]
    assert meta["over_depth_one"] == meta["threshold_depth"] + 1


def test_depth_bomb_cut_rejects_and_isolates_with_zero_official_growth(authed):
    client, headers = authed
    before = count_official_total()
    drafts_before = count_depth_drafts()

    resp = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_hex()},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()

    # 拒解而非硬啃：不得再回 pending 空桩
    assert data.get("pending") is not True
    assert data["accepted"] is False
    assert data["reason"] == "嵌套深度超限"
    assert data["wrote_official"] is False
    assert data["official_ids"] == []
    assert data["isolated_id"] > 0

    # 正式册零增、炸弹叶一条都不许有；隔离草稿 +1
    assert count_official_total() == before
    assert count_official_bomb_leaves() == 0
    assert count_depth_drafts() == drafts_before + 1


def test_confirm_gate_never_promotes_bomb_tree(authed):
    client, headers = authed
    before = count_official_total()

    parked = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_hex()},
    ).json()
    draft_id = parked["isolated_id"]
    assert count_official_total() == before

    # 确认必须重解码：炸弹草稿确认后仍须拒绝，不得升正式
    confirm = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "isolated_id": draft_id},
    )
    assert confirm.status_code == 200, confirm.text
    verdict = confirm.json()
    assert verdict["promoted"] is False
    assert verdict["reason"] == "嵌套深度超限"
    assert verdict["official_ids"] == []
    assert count_official_total() == before
    assert count_official_bomb_leaves() == 0


def test_boundary_depth_frame_still_accepted(authed):
    """阈内（depth=12）深树不得被过度拒解，主链路照常落正式。"""
    client, headers = authed
    before = count_official_total()

    resp = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": boundary_hex()},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["accepted"] is True
    assert data["wrote_official"] is True
    assert len(data["official_ids"]) >= 1
    assert count_official_total() == before + 1


def test_confirm_gate_promotes_a_valid_parked_draft(authed):
    """确认闸门正向：隔离的完整合法帧经重解码后可升正式并移出草稿。"""
    from backend.bytefence.codec.frame import encode_payload_record
    from tests.depth_bomb_helpers import open_db

    client, headers = authed
    before = count_official_total()
    valid = encode_payload_record("PARKED-OK", "隔离复核合法", "可升正式")

    conn = open_db()
    try:
        conn.execute(
            """
            INSERT INTO isolated_drafts (session_code, reason, hex_preview, isolated_at, byte_len, raw_hex)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (SESSION, "待复核", valid[:120].hex(), "2026-08-03T00:00:00Z", len(valid), valid.hex()),
        )
        draft_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        conn.commit()
    finally:
        conn.close()

    verdict = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "isolated_id": draft_id},
    ).json()
    assert verdict["promoted"] is True
    assert len(verdict["official_ids"]) == 1
    assert count_official_total() == before + 1

    drafts = client.get(
        f"/api/fence/isolated?session_code={SESSION}", headers=headers
    ).json()
    assert all(d["id"] != draft_id for d in drafts)


def test_malformed_inputs_never_crash_process(authed):
    """坏 hex / 坏会话 / 不存在草稿必须 4xx 降级，绝不出 500。"""
    client, headers = authed

    bad_hex = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": "zz-not-hex"},
    )
    assert bad_hex.status_code == 400

    bad_session = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": "NO-SUCH-SESSION", "hex_body": bomb_hex()},
    )
    assert bad_session.status_code == 404

    missing_draft = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "isolated_id": 999999},
    )
    assert missing_draft.status_code == 404

    # 出错后进程仍可响应
    assert client.get("/api/fence/health").status_code == 200
