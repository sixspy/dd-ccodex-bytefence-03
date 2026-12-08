from backend.bytefence.cut_registry import MODULES, all_cuts


def test_fifteen_cuts_registered():
    book = all_cuts()
    assert len(book) == 15
    assert [item["cut"] for item in book] == list(range(1, 16))


def test_each_cut_pending(authed):
    client, headers = authed
    for mod in MODULES:
        if mod.CUT_NO == 3:
            # 切口 3 已落地（乙路径），不再是空桩；浅样本放行、回包非 pending
            from backend.bytefence.codec.frame import encode_payload_record

            ok_hex = encode_payload_record("CUT3-GUARD", "阈值内", "x").hex()
            done = client.post(
                mod.PATH,
                headers=headers,
                json={"session_code": "DEC-2508A", "hex_body": ok_hex},
            )
            assert done.status_code == 200, done.text
            assert done.json().get("pending") is False
            continue
        if mod.CUT_NO == 15:
            response = client.post(mod.PATH, headers=headers, json={})
        elif mod.CUT_NO == 10:
            response = client.post(mod.PATH, headers=headers, json={"session_code": "DEC-2508A"})
        elif mod.CUT_NO == 14:
            response = client.post(
                mod.PATH,
                headers=headers,
                json={"session_code": "DEC-2508A", "last_block": 2},
            )
        elif mod.CUT_NO in (12, 13):
            response = client.post(
                mod.PATH,
                headers=headers,
                json={"session_code": "DEC-2508A", "stream_id": "cut-test"},
            )
        elif mod.CUT_NO == 2:
            response = client.post(
                mod.PATH,
                headers=headers,
                json={"session_code": "DEC-2508A", "hex_body": "42414430"},
            )
        else:
            response = client.post(
                mod.PATH,
                headers=headers,
                json={"session_code": "DEC-2508A", "hex_body": "424630320100"},
            )
        assert response.status_code == 200, mod.PATH
        data = response.json()
        assert data.get("pending") is True
        assert data.get("wrote") is False