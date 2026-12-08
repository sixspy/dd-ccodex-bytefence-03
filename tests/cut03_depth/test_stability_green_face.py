"""见红面 3/3 · 齐套看板假绿与跨表联检（bytefence-03）。

盯：深度炸弹拒解不得被稳定看板标成齐套成功（假绿）；
正式册净增、隔离草稿条数、齐套灯态必须账实同源。
"""

from tests.cut03_depth._bomb_factory import (
    LIMIT_PATH,
    SESSION,
    bomb_over_threshold,
    counts,
)


def test_bomb_reject_does_not_light_budget_green(authed):
    """失败测乙盯看板假绿：炸弹拒解不得把齐套灯点亮。"""
    client, headers = authed
    before = counts(client, headers)
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_over_threshold().hex()},
    )
    assert resp.status_code == 200
    after = counts(client, headers)
    assert after["budget_green"] is False, "深度炸弹拒解被标成齐套成功（假绿）"
    # 拒解本身也不许篡改堆/尖峰预算旗标
    assert after["budget_flags"]["heap_ok"] == before["budget_flags"]["heap_ok"]


def test_cross_table_ledger_single_source_of_truth(authed):
    """跨表联检：正式册净增=0、隔离草稿+1、灯态未亮，三者同源一次拒解。"""
    client, headers = authed
    before = counts(client, headers)
    data = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_over_threshold().hex()},
    ).json()
    after = counts(client, headers)

    # 切口回包自带的三面读数必须与各表实查一致（账实同源，禁止只捂深度判断）
    ledger = data["ledger"]
    assert ledger["official_delta"] == 0
    assert ledger["isolated_delta"] == 1
    assert ledger["budget_green"] is False
    assert after["official_count"] - before["official_count"] == ledger["official_delta"]
    assert after["draft_count"] - before["draft_count"] == ledger["isolated_delta"]
    assert after["budget_green"] == ledger["budget_green"]


def test_repeated_bombs_keep_ledger_consistent(authed):
    """终端反复投喂加深样本：每枚都拒，账实始终对齐，无半棵树混册。"""
    client, headers = authed
    start = counts(client, headers)
    total_drafts = 0
    for over in (1, 3, 9, 25):
        data = client.post(
            LIMIT_PATH,
            headers=headers,
            json={"session_code": SESSION, "hex_body": bomb_over_threshold(over_by=over).hex()},
        ).json()
        assert data["accepted"] is False
        total_drafts += 1
        snap = counts(client, headers)
        assert snap["official_count"] == start["official_count"], "正式册出现净增"
        assert snap["draft_count"] == start["draft_count"] + total_drafts
        assert snap["budget_green"] is False
