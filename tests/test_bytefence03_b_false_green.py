"""bytefence-03 失败测②【假绿面】：深度拒解不得被齐套看板标成成功。

假绿三角终态三处须同时达标，缺一处仍算假绿、视为未完成：
1. 深度拒解面：切口回包承认拒解（accepted=False，原因=嵌套深度超限）；
2. 正式记录册：官方计数零增；
3. 齐套看板：拒解后快照 budget_green 不得亮，且深度拒解计数可观测。
"""
from tests.depth_bomb_helpers import (
    CUT3_PATH,
    SESSION,
    bomb_hex,
    count_official_total,
)


def test_depth_reject_keeps_board_red_across_three_faces(authed):
    client, headers = authed
    before = count_official_total()

    cut = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_hex()},
    ).json()

    # 面 1：深度拒解面
    assert cut["accepted"] is False
    assert cut["reason"] == "嵌套深度超限"

    # 面 2：正式记录册
    assert count_official_total() == before

    # 面 3：齐套/内存看板
    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["budget_green"] is False
    assert snap["budget"]["all_ok"] is True or snap["budget_green"] is False
    # 深度拒解须在看板可观测，不能静默吞掉
    assert snap["depth_reject_count"] >= 1
    assert snap["rejects_count"] >= 1
    # 内存读数须仍在阈值线内（拒解不硬啃，尖峰不得越线）
    assert snap["peak_heap_kb"] <= snap["peak_limit_kb"]
    assert snap["decode_heap_kb"] <= snap["heap_limit_kb"]


def test_board_does_not_turn_green_under_repeated_bomb_barrage(authed):
    client, headers = authed
    for _ in range(5):
        resp = client.post(
            CUT3_PATH,
            headers=headers,
            json={"session_code": SESSION, "hex_body": bomb_hex()},
        )
        assert resp.json()["accepted"] is False

    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    assert snap["budget_green"] is False
    assert snap["depth_reject_count"] >= 5
    flags = snap["budget"]
    # 绿旗与堆/尖峰/首包必须一致：任何一项越阈都不许 all_ok
    assert flags["all_ok"] == (flags["heap_ok"] and flags["peak_ok"] and flags["ttfb_ok"])
