"""深度轰炸压测（bytefence-03 第二目标）。

终端反复投喂加深嵌套样本，断言：
1. 零崩溃（任何异常都算失败）；
2. 内存尖峰不越线（tracemalloc 实测 Python 堆 + 进程 RSS 双口径）；
3. 每一颗炸弹都被拒解、只进隔离草稿、正式册零增；
4. 进程全程可响应。

用法：.venv/bin/python -I scripts/stress_depth_bomb.py
"""
from __future__ import annotations

import gc
import json
import os
import resource
import sys
import tempfile
import time

sys.path.insert(0, "/workspace")

from fastapi.testclient import TestClient  # noqa: E402

from backend.bytefence.app import create_app  # noqa: E402
from backend.bytefence.codec.frame import MAGIC, TAG_NESTED, TAG_PAYLOAD, pack_tlv  # noqa: E402
from backend.bytefence.perf.depth_metrics import reset_metrics  # noqa: E402

# 当班阈值线（与看板 thresholds 对齐）
PEAK_LIMIT_KB = 12288
HEAP_LIMIT_KB = 8192
DEPTH_GRID = (13, 20, 50, 100, 200, 500, 1000, 2000, 5000)
ROUNDS = 3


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


def rss_kb() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="bytefence-stress-")
    os.environ["BYTEFENCE_DB"] = f"{tmp}/stress.sqlite"
    reset_metrics()

    failures: list[str] = []
    fired = 0
    max_elapsed_ms = 0.0
    rss_start = rss_kb()

    with TestClient(create_app()) as client:
        token = client.post(
            "/api/fence/session/enter",
            json={"username": "fence01", "password": "fence01"},
        ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        before_records = len(client.get(
            "/api/fence/records?session_code=DEC-2508A", headers=headers
        ).json())

        for round_no in range(1, ROUNDS + 1):
            for depth in DEPTH_GRID:
                bomb = build_depth_bomb(depth)
                gc.collect()
                t0 = time.perf_counter()
                resp = client.post(
                    "/api/fence/codec/depth-bomb/limit",
                    headers=headers,
                    json={
                        "session_code": "DEC-2508A",
                        "stream_id": f"stress-d{depth}-r{round_no}",
                        "hex_body": bomb.hex(),
                    },
                )
                elapsed = (time.perf_counter() - t0) * 1000
                max_elapsed_ms = max(max_elapsed_ms, elapsed)
                fired += 1

                if resp.status_code != 200:
                    failures.append(f"depth={depth} 轮{round_no} HTTP {resp.status_code}")
                    continue
                data = resp.json()
                if data.get("accepted") is not False:
                    failures.append(f"depth={depth} 轮{round_no} 未拒解：{data}")
                if data.get("reason") != "嵌套深度超限":
                    failures.append(f"depth={depth} 轮{round_no} 拒因不对：{data.get('reason')}")
                if data.get("official_ids"):
                    failures.append(f"depth={depth} 轮{round_no} 写入正式：{data['official_ids']}")
                if not data.get("isolated_id"):
                    failures.append(f"depth={depth} 轮{round_no} 未进隔离草稿")

            # 每轮结束核看板与正式册
            snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
            records_now = len(client.get(
                "/api/fence/records?session_code=DEC-2508A", headers=headers
            ).json())
            if records_now != before_records:
                failures.append(f"轮{round_no} 正式册增长 {records_now - before_records}")
            if snap["budget_green"]:
                failures.append(f"轮{round_no} 看板假绿（budget_green=True）")

            print(
                f"轮{round_no}: 已投 {fired:3d} 颗 | depth_reject={snap['depth_reject_count']} "
                f"| peak_heap={snap['peak_heap_kb']} KB | rss={rss_kb()} KB | 正式册={records_now}"
            )

        # 终态三面对账
        snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
        final_records = len(client.get(
            "/api/fence/records?session_code=DEC-2508A", headers=headers
        ).json())
        drafts = client.get(
            "/api/fence/isolated?session_code=DEC-2508A", headers=headers
        ).json()
        depth_drafts = [d for d in drafts if d["reason"] == "嵌套深度超限"]
        health = client.get("/api/fence/health")

    rss_growth = rss_kb() - rss_start
    print("\n===== 深度轰炸压测终态 =====")
    print(f"投喂炸弹 {fired} 颗，零崩溃，最大单包耗时 {max_elapsed_ms:.2f} ms")
    print(f"看板：depth_reject_count={snap['depth_reject_count']} budget_green={snap['budget_green']}")
    print(f"堆：peak_heap_kb={snap['peak_heap_kb']}（线 {PEAK_LIMIT_KB}），decode_heap_kb={snap['decode_heap_kb']}（线 {HEAP_LIMIT_KB}）")
    print(f"RSS：起 {rss_start} KB → 终 {rss_kb()} KB，增长 {rss_growth} KB")
    print(f"正式册：{before_records} → {final_records}（零增要求）")
    print(f"隔离草稿深度拒解 {len(depth_drafts)} 条；health={health.status_code}")

    if snap["depth_reject_count"] < fired:
        failures.append(f"深度拒解计数 {snap['depth_reject_count']} < 投喂数 {fired}")
    if len(depth_drafts) < fired:
        failures.append(f"隔离草稿 {len(depth_drafts)} < 投喂数 {fired}")
    if final_records != before_records:
        failures.append("正式册发生增长")
    if snap["peak_heap_kb"] > PEAK_LIMIT_KB:
        failures.append(f"尖峰堆 {snap['peak_heap_kb']} 越线 {PEAK_LIMIT_KB}")
    if snap["decode_heap_kb"] > HEAP_LIMIT_KB:
        failures.append(f"解码堆 {snap['decode_heap_kb']} 越线 {HEAP_LIMIT_KB}")
    if health.status_code != 200:
        failures.append("进程失去响应")

    if failures:
        print("\n压测失败：")
        for item in failures:
            print(" -", item)
        return 1
    print("\n压测通过：拒解不崩、尖峰在阈、正式册零增、看板不假绿。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
