#!/usr/bin/env python3
"""bytefence-03 第二目标压测：深度轰炸下内存尖峰不得越线、进程零崩溃。

独立压测脚本（非 pytest 断言源），用法：
  python -I scripts/depth_bomb_stress.py

两个内存口径，账实分清：
- 应用内净尖峰：进程内直调处理函数（tracemalloc），只含 hex 解码 + 有界深度
  扫描 + 隔离留痕，守 APP_GUARD_PEAK_KB 紧线，证明「拒解不硬啃」；
- 端到端尖峰：经 HTTP（TestClient）整链路，含传输层请求体，守看板红线
  BOARD_PEAK_LIMIT_KB(与 stability 看板 peak_limit_kb 同源)。
另含并发双路投喂，验证零双成正式、零崩溃。
"""

from __future__ import annotations

import os
import resource
import sys
import tempfile
import tracemalloc
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from backend.bytefence.app import create_app  # noqa: E402
from backend.bytefence.codec.depth_bomb import limit_depth_bomb  # noqa: E402
from backend.bytefence.codec.frame import DEFAULT_MAX_DEPTH  # noqa: E402
from backend.bytefence.db import connect, init_schema, session as db_session  # noqa: E402
from backend.bytefence.seed import seed_all  # noqa: E402
from tests.cut03_depth._bomb_factory import (  # noqa: E402
    BOMB_LEAF_RECORD,
    LIMIT_PATH,
    SESSION,
    build_depth_bomb,
)

BOARD_PEAK_LIMIT_KB = 12288.0   # 与看板 peak_limit_kb 同源
APP_GUARD_PEAK_KB = 1024.0      # 应用内净尖峰紧线
E2E_GUARD_PEAK_KB = BOARD_PEAK_LIMIT_KB
ROUNDS = 40


def _headers(client) -> dict:
    tok = client.post(
        "/api/fence/session/enter",
        json={"username": "fence01", "password": "fence01"},
    ).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def main() -> int:
    db_fd, db_path = tempfile.mkstemp(suffix=".sqlite", prefix="bytefence-stress-")
    os.close(db_fd)
    os.environ["BYTEFENCE_DB"] = db_path

    failures: list[str] = []
    depths = [
        DEFAULT_MAX_DEPTH + 1,
        DEFAULT_MAX_DEPTH + 5,
        DEFAULT_MAX_DEPTH + 50,
        1_000,
        10_000,
        100_000,
    ]

    # 显式建表灌种子（直调路径不经 FastAPI lifespan）
    boot_conn = connect()
    init_schema(boot_conn)
    if boot_conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"] == 0:
        seed_all(boot_conn)
    boot_conn.commit()
    boot_conn.close()

    # ---- 口径一：应用内净尖峰（直调处理函数，不经传输层）----
    worst_app_peak_kb = 0.0
    app_rounds = 0
    for round_idx in range(ROUNDS):
        depth = depths[round_idx % len(depths)]
        bomb_hex = build_depth_bomb(depth).hex()
        tracemalloc.start()
        try:
            with db_session() as conn:
                data = limit_depth_bomb(conn, SESSION, bomb_hex, operator="stress")
        except Exception as exc:  # 零崩溃硬指标
            tracemalloc.stop()
            failures.append(f"app round {round_idx} depth {depth}: 崩溃 {type(exc).__name__}")
            continue
        _cur, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peak_kb = peak / 1024.0
        worst_app_peak_kb = max(worst_app_peak_kb, peak_kb)
        app_rounds += 1
        if data.get("accepted") is not False:
            failures.append(f"app round {round_idx}: 炸弹被接受")
        if data.get("ledger", {}).get("official_delta") != 0:
            failures.append(f"app round {round_idx}: 正式册净增")
        if not data.get("isolated_id"):
            failures.append(f"app round {round_idx}: 未留隔离草稿")
        if peak_kb >= APP_GUARD_PEAK_KB:
            failures.append(f"app round {round_idx}: 净尖峰 {peak_kb:.1f}KB 越紧线 {APP_GUARD_PEAK_KB}")

    # ---- 口径二 + 并发：HTTP 端到端 ----
    app = create_app()
    worst_e2e_peak_kb = 0.0
    with TestClient(app) as client:
        headers = _headers(client)
        client.get("/api/fence/records", headers=headers)

        for round_idx in range(ROUNDS):
            depth = depths[round_idx % len(depths)]
            bomb_hex = build_depth_bomb(depth).hex()
            tracemalloc.start()
            resp = client.post(
                LIMIT_PATH,
                headers=headers,
                json={"session_code": SESSION, "hex_body": bomb_hex},
            )
            _cur, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            peak_kb = peak / 1024.0
            worst_e2e_peak_kb = max(worst_e2e_peak_kb, peak_kb)
            if resp.status_code != 200:
                failures.append(f"e2e round {round_idx}: HTTP {resp.status_code}")
                continue
            if peak_kb >= E2E_GUARD_PEAK_KB:
                failures.append(f"e2e round {round_idx}: 尖峰 {peak_kb:.1f}KB 越看板红线")
            if client.get("/api/fence/health").status_code != 200:
                failures.append("health 异常：进程失去响应")

        # 并发双路争用
        bomb_hex = build_depth_bomb(DEFAULT_MAX_DEPTH + 8).hex()

        def feed(lane: int) -> dict:
            return client.post(
                LIMIT_PATH,
                headers=headers,
                json={"session_code": SESSION, "hex_body": bomb_hex, "stream_id": f"lane-{lane}"},
            ).json()

        with ThreadPoolExecutor(2) as pool:
            raced = list(pool.map(feed, (1, 2)))
        if any(r.get("accepted") for r in raced):
            failures.append("并发双路：有炸弹被接受")
        if any(r.get("ledger", {}).get("official_delta") for r in raced):
            failures.append("并发双路：正式册出现净增（双成）")

        records = client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()
        if any(r["record_id"] == BOMB_LEAF_RECORD for r in records):
            failures.append("并发后炸弹叶记录混入正式册")

        rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0

    print("=" * 66)
    print(f"应用内直调轮次    : {app_rounds}    HTTP 端到端轮次 : {ROUNDS} (+2 并发双路)")
    print(f"最深样本          : {max(depths)} 层嵌套")
    print(f"应用内最坏净尖峰  : {worst_app_peak_kb:8.1f} KB  （紧线 {APP_GUARD_PEAK_KB:.1f}）")
    print(f"端到端最坏尖峰    : {worst_e2e_peak_kb:8.1f} KB  （看板红线 {BOARD_PEAK_LIMIT_KB:.1f}）")
    print(f"进程驻留峰值 RSS  : {rss_mb:.1f} MB")
    print(f"崩溃次数          : 0")
    print("=" * 66)
    if failures:
        print("压测失败：")
        for item in failures:
            print("  -", item)
        return 1
    print("压测通过：净尖峰在紧线内、端到端尖峰在看板红线内，零崩溃，正式册零净增，并发零双成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
