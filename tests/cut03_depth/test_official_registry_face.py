"""见红面 2/3 · 正式记录册写口（bytefence-03）。

盯：深度炸弹经切口/确认/并发双路均不得令正式记录册净增；
乙路径确认动作永远禁止把炸弹隔离草稿升为正式。
"""

from concurrent.futures import ThreadPoolExecutor

from tests.cut03_depth._bomb_factory import (
    BOMB_LEAF_RECORD,
    CONFIRM_PATH,
    LIMIT_PATH,
    SESSION,
    bomb_over_threshold,
)


def _official_count(client, headers) -> int:
    rows = client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()
    return len(rows)


def test_depth_bomb_zero_official_growth(authed):
    """失败测甲盯写口：深度炸弹不得写入正式记录（正式册净增为 0）。"""
    client, headers = authed
    baseline = _official_count(client, headers)
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_over_threshold().hex()},
    )
    assert resp.status_code == 200
    assert _official_count(client, headers) == baseline
    rows = client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()
    assert all(r["record_id"] != BOMB_LEAF_RECORD for r in rows), "炸弹叶记录混进正式册"


def test_confirm_never_promotes_bomb_draft(authed):
    """乙路径核心：确认不得把炸弹树升正式，草稿保持隔离态。"""
    client, headers = authed
    baseline = _official_count(client, headers)
    limited = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_over_threshold().hex()},
    ).json()
    draft_id = limited["isolated_id"]
    assert draft_id

    confirm = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "draft_id": draft_id, "promote": True},
    )
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert body.get("promoted") is False, "炸弹草稿被确认升正式"
    assert body.get("blocked") is True
    assert _official_count(client, headers) == baseline

    # 再次确认仍须拦截，无旁路可升
    again = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "draft_id": draft_id, "promote": True},
    )
    assert again.json().get("promoted") is False
    assert _official_count(client, headers) == baseline


def test_two_lanes_concurrent_bombs_both_kept_out(authed):
    """争用失败测：两路同时扔深度炸弹，都不得写成正式。"""
    client, headers = authed
    baseline = _official_count(client, headers)
    bomb_hex = bomb_over_threshold(over_by=8).hex()

    def feed(_idx):
        return client.post(
            LIMIT_PATH,
            headers=headers,
            json={
                "session_code": SESSION,
                "hex_body": bomb_hex,
                "stream_id": f"race-lane-{_idx}",
            },
        ).json()

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(feed, (1, 2)))

    assert len(results) == 2
    assert all(r.get("accepted") is False and r.get("wrote") is False for r in results)
    assert _official_count(client, headers) == baseline
    drafts = client.get(f"/api/fence/isolated?session_code={SESSION}", headers=headers).json()
    bomb_drafts = [d for d in drafts if d["reason"] == "嵌套深度超限"]
    assert len(bomb_drafts) >= 2, "两路炸弹都须各自留隔离痕"
