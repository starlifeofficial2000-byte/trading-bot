import json

from fastapi.testclient import TestClient

from app import config as C, main, stream


def test_parse_finnhub_trades():
    msg = json.dumps({"type": "trade", "data": [{"s": "OANDA:GBP_USD", "p": 1.27012, "t": 1796983200123, "v": 0}]})
    assert stream.parse(msg) == [(1796983200.123, 1.27012)]
    assert stream.parse('{"type":"ping"}') == []
    assert stream.parse("not json") == []
    stream.parse('{"type":"error","msg":"Subscribing to too many symbols"}')
    assert "too many" in stream.STATUS["error"]


def test_stream_symbol_from_pair():
    assert C.STREAM_SYMBOL == "OANDA:GBP_USD"


def test_sse_sends_live_price(monkeypatch):
    monkeypatch.setattr(C, "DASHBOARD_PASSWORD", "pw")
    main._set_price(1.2701, 1796983200.0)
    c = TestClient(main.app)
    tok = c.post("/api/login", json={"username": "daniel", "password": "pw"}).json()["token"]
    with c.stream("GET", "/api/stream", headers={"Authorization": f"Bearer {tok}"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                break
    assert ev["p"] == 1.2701 and ev["live"] is False


def test_localhost_may_call_api_for_chrome_testing():
    c = TestClient(main.app)
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    ok = c.options("/api/login", headers={"Origin": "http://localhost:53122", **pre})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:53122"
    bad = c.options("/api/login", headers={"Origin": "http://evil.example", **pre})
    assert "access-control-allow-origin" not in bad.headers
