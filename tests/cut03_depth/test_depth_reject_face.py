"""见红面 1/3 · 深度拒解面（bytefence-03）。

盯：超阈深度样本经切口必须拒解并落隔离草稿，不得回 pending 空桩，
不得硬啃出半棵树；阈值内合法深树不得被误伤；进程保持可响应。
"""

from tests.cut03_depth._bomb_factory import (
    LIMIT_PATH,
    SESSION,
    bomb_over_threshold,
    bomb_within_threshold,
)


def test_limit_endpoint_rejects_depth_bomb_instead_of_pending(authed):
    """空桩纪律破除：切口不再回 pending，超深样本须明确拒解。"""
    client, headers = authed
    bomb = bomb_over_threshold().hex()
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data.get("pending") is False, "深度炸弹仍走空桩 pending，未真正拒解"
    assert data.get("wrote") is False, "拒解路径不得声明正式写入"
    assert data.get("accepted") is False
    assert data.get("reason") == "嵌套深度超限"
    assert data.get("depth_seen")
    assert data["depth_seen"] > data["depth_limit"]


def test_rejected_bomb_only_enters_isolated_draft(authed):
    """乙路径：超深样本只进隔离草稿，带原因与字节数，不产出半截树。"""
    client, headers = authed
    before = client.get(f"/api/fence/isolated?session_code={SESSION}", headers=headers).json()
    bomb_bytes = bomb_over_threshold()
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_bytes.hex()},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("isolated_id"), "拒解样本须落隔离草稿台"
    after = client.get(f"/api/fence/isolated?session_code={SESSION}", headers=headers).json()
    assert len(after) == len(before) + 1
    draft = next(d for d in after if d["id"] == data["isolated_id"])
    assert draft["reason"] == "嵌套深度超限"
    assert draft["byte_len"] == len(bomb_bytes)
    assert draft["hex_preview"]  # 留痕可追溯


def test_limit_endpoint_accepts_tree_within_threshold(authed):
    """对照：阈值内的合法深树不得被深度炸弹防线误伤。"""
    client, headers = authed
    ok_raw = bomb_within_threshold().hex()
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": ok_raw},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data.get("accepted") is True
    assert data.get("reason") is None


def test_depth_bomb_does_not_crash_process(authed):
    """第二目标：连续投喂超深样本，进程持续可响应（健康检查始终 200）。"""
    client, headers = authed
    for _ in range(5):
        bomb = bomb_over_threshold(over_by=20).hex()
        resp = client.post(
            LIMIT_PATH,
            headers=headers,
            json={"session_code": SESSION, "hex_body": bomb},
        )
        assert resp.status_code == 200
        assert client.get("/api/fence/health").status_code == 200
