from fastapi.testclient import TestClient

from zonerun.server import create_app


def test_api_flow(tmp_path):
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:
        assert c.get("/").status_code == 200
        assert c.get("/static/app.js").status_code == 200
        st = c.get("/api/state").json()
        assert st["workout"]["state"] == "idle" and len(st["zones"]) == 5
        assert c.post("/api/speed", json={"mph": 6}).json()["speed_mph"] == 6.0
        assert c.post("/api/incline", json={"delta": 0.5}).json()["incline_pct"] == 0.5
        s = c.post("/api/settings", json={"age": 30, "metric": True}).json()
        assert s["profile"]["max_hr"] == 187 and s["metric"] is True
        assert c.post("/api/workout/start").json()["ok"]
        assert c.post("/api/workout/end").json()["saved_id"] is None  # under 30 s
        assert c.get("/api/workouts").json()["workouts"] == []
        assert c.get("/api/workouts/1").status_code == 404
        assert "simulated" in c.post("/api/band/scan").json()["devices"][0]["name"]
        assert c.get("/api/info").json()["urls"]
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "state"


def test_captures(tmp_path, monkeypatch):
    caps = tmp_path / "caps"
    caps.mkdir()
    (caps / "20261212-1200-treadmill-capture.tar.gz").write_bytes(b"x" * 10)
    monkeypatch.setenv("ZONERUN_CAPTURES", str(caps))
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:
        assert "20261212-1200-treadmill-capture.tar.gz" in c.get("/captures").text
        assert c.get("/captures/20261212-1200-treadmill-capture.tar.gz").content == b"x" * 10
        assert c.get("/captures/..%2Fsettings.json").status_code == 404
        assert c.get("/captures/nope.tar.gz").status_code == 404


def test_kiosk_exit_only_from_the_pi(tmp_path, monkeypatch):
    calls = []

    async def fake_exec(*args, **kw):
        calls.append(args)

        class P:
            async def wait(self):
                return 0
        return P()

    monkeypatch.setattr("asyncio.create_subprocess_exec", fake_exec)
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:   # a phone on the Wi-Fi
        assert c.post("/api/kiosk/exit").status_code == 403
    with TestClient(app, client=("127.0.0.1", 50000)) as c:   # the Pi's own screen
        assert c.post("/api/kiosk/exit").json()["ok"]
        import time
        time.sleep(0.8)
    assert calls and calls[0][0] == "pkill"


def test_ui_is_versioned_so_updates_reach_the_screen(tmp_path):
    from zonerun.server import UI_VERSION

    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:
        page = c.get("/").text
        assert f"/static/app.js?v={UI_VERSION}" in page and f"/static/app.css?v={UI_VERSION}" in page
        assert c.get("/static/app.js").headers["cache-control"] == "no-cache"
        assert c.get("/api/state").json()["ui_version"] == UI_VERSION
