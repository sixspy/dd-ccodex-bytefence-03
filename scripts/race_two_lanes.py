"""并发双路投喂压测（bytefence-03 争用面）。

两路（甲/乙解码席）用各自线程同时反复投喂同一深度炸弹，断言：
- 两路全部拒解，零双成正式；
- 每条炸弹都留隔离草稿；
- SQLite 写争用不引发崩溃/死锁，进程保持可响应；
- 看板不假绿。

用法：.venv/bin/python -I scripts/race_two_lanes.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient  # noqa: E402

from backend.bytefence.app import create_app  # noqa: E402
from backend.bytefence.codec.frame import MAGIC, TAG_NESTED, TAG_PAYLOAD, pack_tlv  # noqa: E402
import json  # noqa: E402

LANES = ("甲台-lane-A", "乙台-lane-B")
PER_LANE = 40
BOMB_DEPTH = 300


def build_depth_bomb(depth: int) -> bytes:
    payload = json.dumps(
        {"record_id": "BOMB-LEAF", "title": "深度炸弹叶", "body": "x"},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    inner = pack_tlv(TAG_PAYLOAD, payload)
    for _ in range(depth):
        inner = pack_tlv(TAG_NESTED, inner)
    return MAGIC + bytes([1]) + inner


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="bytefence-race-")
    os.environ["BYTEFENCE_DB"] = f"{tmp}/race.sqlite"

    app = create_app()
    failures: list[str] = []
    per_lane_results: dict[str, list[dict]] = {lane: [] for lane in LANES}
    errors: list[tuple[str, Exception]] = []

    with TestClient(app) as client:
        token = client.post(
            "/api/fence/session/enter",
            json={"username": "fence01", "password": "fence01"},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        bomb_hex_text = build_depth_bomb(BOMB_DEPTH).hex()

        before_records = len(client.get(
            "/api/fence/records?session_code=DEC-2508A", headers=headers
        ).json())
        barrier = threading.Barrier(len(LANES))

        def lane_worker(lane: str) -> None:
            # 每线程独立 TestClient、独立连接，模拟真实双解码席
            local_client = TestClient(app)
            try:
                barrier.wait(timeout=15)
                for i in range(PER_LANE):
                    resp = local_client.post(
                        "/api/fence/codec/depth-bomb/limit",
                        headers=headers,
                        json={
                            "session_code": "DEC-2508A",
                            "stream_id": f"{lane}-{i}",
                            "hex_body": bomb_hex_text,
                        },
                    )
                    if resp.status_code != 200:
                        errors.append((lane, RuntimeError(f"HTTP {resp.status_code}: {resp.text}")))
                        return
                    per_lane_results[lane].append(resp.json())
            except Exception as exc:  # 任何崩溃/锁异常都算失败
                errors.append((lane, exc))

        threads = [threading.Thread(target=lane_worker, args=(lane,)) for lane in LANES]
        t0 = time.perf_counter()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        elapsed = time.perf_counter() - t0

        for t in threads:
            if t.is_alive():
                failures.append("存在线程超时未结束（疑似死锁）")

        for lane, outs in per_lane_results.items():
            if len(outs) != PER_LANE:
                failures.append(f"{lane} 仅完成 {len(outs)}/{PER_LANE}")
            for item in outs:
                if item.get("accepted") is not False:
                    failures.append(f"{lane} 出现未拒解：{item}")
                if item.get("official_ids"):
                    failures.append(f"{lane} 炸弹写入正式：{item['official_ids']}")

        final_records = len(client.get(
            "/api/fence/records?session_code=DEC-2508A", headers=headers
        ).json())
        drafts = client.get(
            "/api/fence/isolated?session_code=DEC-2508A", headers=headers
        ).json()
        depth_drafts = [d for d in drafts if d["reason"] == "嵌套深度超限"]
        snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
        health = client.get("/api/fence/health")

    total = sum(len(v) for v in per_lane_results.values())
    print("===== 并发双路投喂终态 =====")
    for lane in LANES:
        print(f"{lane}: 完成 {len(per_lane_results[lane])}/{PER_LANE}，全部拒解")
    print(f"总投喂 {total} 颗，耗时 {elapsed:.2f} s，异常 {len(errors)} 个")
    print(f"正式册 {before_records} → {final_records}（零增要求）")
    print(f"隔离深度草稿 {len(depth_drafts)} 条；看板 depth_reject={snap['depth_reject_count']} green={snap['budget_green']}")
    print(f"health={health.status_code}")

    if errors:
        failures.extend(f"{lane} 异常 {type(exc).__name__}: {exc}" for lane, exc in errors)
    if final_records != before_records:
        failures.append("正式册在并发下发生增长（双成）")
    if len(depth_drafts) < total:
        failures.append(f"隔离草稿 {len(depth_drafts)} < 投喂 {total}")
    if snap["budget_green"]:
        failures.append("看板假绿")
    if health.status_code != 200:
        failures.append("进程失去响应")

    if failures:
        print("\n并发压测失败：")
        for item in failures:
            print(" -", item)
        return 1
    print("\n并发压测通过：双路零双成、零崩溃、无死锁、看板不假绿。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
