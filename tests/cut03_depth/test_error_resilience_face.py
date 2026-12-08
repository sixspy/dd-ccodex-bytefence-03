"""见红面 5 · 错误面与进程韧性（bytefence-03）。

盯：坏会话/坏 hex/缺草稿/未认证都须返回受控错误码，不得 500 崩进程；
空输入走结构拒解而非崩溃。
"""

from tests.cut03_depth._bomb_factory import CONFIRM_PATH, LIMIT_PATH


def test_bad_session_returns_404(authed):
    client, headers = authed
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": "NO-SUCH-SESSION", "hex_body": "4246"},
    )
    assert resp.status_code == 404


def test_malformed_hex_returns_400_not_500(authed):
    client, headers = authed
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": "DEC-2508A", "hex_body": "abc"},
    )
    assert resp.status_code == 400
    assert client.get("/api/fence/health").status_code == 200


def test_empty_body_is_structural_reject(authed):
    client, headers = authed
    resp = client.post(
        LIMIT_PATH,
        headers=headers,
        json={"session_code": "DEC-2508A", "hex_body": ""},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["accepted"] is False
    assert data["depth_seen"] == 0


def test_confirm_missing_draft_returns_404(authed):
    client, headers = authed
    resp = client.post(
        CONFIRM_PATH,
        headers=headers,
        json={"session_code": "DEC-2508A", "draft_id": 999999, "promote": True},
    )
    assert resp.status_code == 404


def test_limit_requires_auth(client):
    resp = client.post(
        LIMIT_PATH,
        json={"session_code": "DEC-2508A", "hex_body": "42"},
    )
    assert resp.status_code == 401
