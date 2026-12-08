"""见红面 4 · 复现夹具 SMP-DEPTH-BOMB-03 端到端闭环（bytefence-03）。

验证：样本目录登记的深度炸弹夹具，经切口 limit 必拒、隔离留痕、
正式册零增，再经 confirm 禁升；与种子/样本目录同源。
"""

from tests.cut03_depth._bomb_factory import (
    BOMB_LEAF_RECORD,
    CONFIRM_PATH,
    LIMIT_PATH,
    SESSION,
)

FIXTURE_CODE = "SMP-DEPTH-BOMB-03"


def test_fixture_registered_in_catalog(authed):
    client, headers = authed
    samples = client.get("/api/fence/samples", headers=headers).json()
    hit = next((s for s in samples if s["sample_code"] == FIXTURE_CODE), None)
    assert hit is not None, "复现夹具未登记进样本目录"
    assert hit["hex_preview"], "夹具须带可投喂的十六进制预览"


def test_catalog_fixture_rejected_end_to_end(authed):
    client, headers = authed
    samples = client.get("/api/fence/samples", headers=headers).json()
    fixture = next(s for s in samples if s["sample_code"] == FIXTURE_CODE)
    baseline = len(client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json())

    limited = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": SESSION, "hex_body": fixture["hex_preview"]},
    )
    assert limited.status_code == 200
    data = limited.json()
    assert data["accepted"] is False
    assert data["reason"] == "嵌套深度超限"
    assert data["depth_seen"] > data["depth_limit"]
    assert data["isolated_id"]

    # 正式册零增
    records = client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()
    assert len(records) == baseline
    assert all(r["record_id"] != BOMB_LEAF_RECORD for r in records)

    # 确认禁升
    confirm = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": SESSION, "draft_id": data["isolated_id"], "promote": True},
    )
    assert confirm.json()["promoted"] is False
    assert confirm.json()["blocked"] is True
    assert len(client.get(f"/api/fence/records?session_code={SESSION}", headers=headers).json()) == baseline
