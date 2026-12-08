"""bytefence-03 切口测试共享夹具：嵌套 TLV 深度炸弹构造。

仅测试使用；与生产代码分目录，不进入解释器导入路径的业务包。
"""

from __future__ import annotations

from backend.bytefence.codec.frame import (
    DEFAULT_MAX_DEPTH,
    TAG_NESTED,
    TAG_PAYLOAD,
    encode_container,
    pack_tlv,
)

BOMB_LEAF_RECORD = "BOMB-LEAF-03"
LIMIT_PATH = "/api/fence/codec/depth-bomb/limit"
CONFIRM_PATH = "/api/fence/codec/depth-bomb/confirm"
SESSION = "DEC-2508A"


def build_depth_bomb(depth: int) -> bytes:
    """构造嵌套深度为 depth 的 BF02 容器（每层一个 0x0002 嵌套）。"""
    body = pack_tlv(
        TAG_PAYLOAD,
        f'{{"record_id":"{BOMB_LEAF_RECORD}","title":"炸弹叶","body":"x"}}'.encode("utf-8"),
    )
    for _ in range(depth):
        body = pack_tlv(TAG_NESTED, body)
    return encode_container(1, [(TAG_NESTED, body)])


def bomb_over_threshold(over_by: int = 5) -> bytes:
    """当班阈值 DEFAULT_MAX_DEPTH 之外的超深样本（复现夹具 SMP-DEPTH-BOMB-03）。"""
    return build_depth_bomb(DEFAULT_MAX_DEPTH + over_by)


def bomb_within_threshold() -> bytes:
    """阈值内的合法深树，用于对照：不得被误伤。"""
    return build_depth_bomb(max(1, DEFAULT_MAX_DEPTH - 2))


def counts(client, headers) -> dict:
    """三面账实同源读数：正式册净增基线、隔离草稿条数、齐套灯态。"""
    records = client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()
    drafts = client.get(f"/api/fence/isolated?session_code={SESSION}", headers=headers).json()
    snap = client.get("/api/fence/perf/snapshot", headers=headers).json()
    return {
        "official_count": len(records),
        "draft_count": len(drafts),
        "budget_green": bool(snap["budget_green"]),
        "budget_flags": snap["budget"],
    }
