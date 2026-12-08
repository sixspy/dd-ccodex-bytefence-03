"""bytefence-03 失败测③【争用面】：两路并发投喂深度炸弹，禁双成正式。

两路（不同 stream_id，模拟双解码席）同时把同一深度炸弹打到切口，
终态须：两路均拒解、零条正式、两路各自留隔离痕迹，且进程存活可继续服务。
"""
import threading

from tests.depth_bomb_helpers import (
    CUT3_PATH,
    SESSION,
    bomb_hex,
    count_depth_drafts,
    count_official_bomb_leaves,
    count_official_total,
)


def test_two_lanes_concurrent_bomb_never_double_written(authed):
    client, headers = authed
    before = count_official_total()
    drafts_before = count_depth_drafts()
    payload = {"session_code": SESSION, "hex_body": bomb_hex()}

    results: list[dict] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def fire(lane: int) -> None:
        body = dict(payload)
        body["stream_id"] = f"race-lane-{lane}"
        try:
            barrier.wait(timeout=10)
            resp = client.post(CUT3_PATH, headers=headers, json=body)
            results.append({"lane": lane, "status": resp.status_code, "json": resp.json()})
        except Exception as exc:  # 进程崩/连接断都算失败
            errors.append(exc)

    t1 = threading.Thread(target=fire, args=(1,))
    t2 = threading.Thread(target=fire, args=(2,))
    t1.start()
    t2.start()
    t1.join(timeout=30)
    t2.join(timeout=30)

    assert not errors, f"并发投喂出现异常：{errors}"
    assert len(results) == 2
    for item in results:
        assert item["status"] == 200
        body = item["json"]
        assert body["accepted"] is False
        assert body["reason"] == "嵌套深度超限"
        assert body["wrote_official"] is False
        assert body["official_ids"] == []
        assert body["isolated_id"] > 0

    # 零双成：正式册零增、炸弹叶为零；两路各留一条隔离
    assert count_official_total() == before
    assert count_official_bomb_leaves() == 0
    assert count_depth_drafts() == drafts_before + 2

    # 进程保持可响应：争用后健康检查与后续请求仍正常
    health = client.get("/api/fence/health")
    assert health.status_code == 200
    again = client.post(
        CUT3_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": bomb_hex()},
    )
    assert again.status_code == 200
    assert again.json()["accepted"] is False
