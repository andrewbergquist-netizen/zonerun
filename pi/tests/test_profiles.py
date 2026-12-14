import json

from fastapi.testclient import TestClient

from zonerun.server import create_app


def test_upgrade_turns_old_settings_into_first_person(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"age": 30, "max_hr_override": 0, "metric": False, "band_address": "AA:BB", "band_name": "OTbeat Core"}))
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:
        st = c.get("/api/state").json()
        assert [p["name"] for p in st["profiles"]] == ["Me"]
        assert st["profile"]["band_address"] == "AA:BB" and st["max_hr"] == 187


def test_register_new_band_to_new_and_existing_person(tmp_path):
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    zr = app.state.zr
    with TestClient(app) as c:
        zr.on_unknown_bands([{"address": "SIM:02", "name": "OTbeat Burn 2002", "rssi": -50}])
        assert c.get("/api/state").json()["new_bands"][0]["address"] == "SIM:02"

        p = c.post("/api/bands/register", json={"address": "SIM:02", "new_person": {"name": "Sam", "age": 50}}).json()
        assert p["name"] == "Sam" and p["band_address"] == "SIM:02" and p["max_hr"] == 173
        st = c.get("/api/state").json()
        assert st["new_bands"] == [] and st["profile"]["name"] == "Sam"

        # A band moves to another person when re-registered
        me = next(x for x in st["profiles"] if x["name"] == "Me")
        c.post("/api/bands/register", json={"address": "SIM:02", "profile_id": me["id"]})
        profiles = {x["name"]: x for x in c.get("/api/profiles").json()["profiles"]}
        assert profiles["Me"]["band_address"] == "SIM:02" and profiles["Sam"]["band_address"] is None

        # Ignored bands stop asking
        zr.on_unknown_bands([{"address": "XX:01", "name": "Other band"}])
        c.post("/api/bands/ignore", json={"address": "XX:01"})
        assert c.get("/api/state").json()["new_bands"] == []


def test_band_connection_switches_person_and_history_is_per_person(tmp_path):
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    zr = app.state.zr
    with TestClient(app) as c:
        sam = c.post("/api/profiles", json={"name": "Sam", "age": 50}).json()
        c.patch(f"/api/profiles/{sam['id']}", json={"band_address": "SIM:02", "band_name": "Burn"})
        me = next(x for x in c.get("/api/profiles").json()["profiles"] if x["name"] == "Me")
        c.post(f"/api/profiles/{me['id']}/activate")
        assert c.get("/api/state").json()["profile"]["name"] == "Me"

        zr.on_band_connected("SIM:02", "Burn")        # Sam puts on his band
        assert c.get("/api/state").json()["profile"]["name"] == "Sam"

        c.post("/api/workout/start")
        assert c.post(f"/api/profiles/{me['id']}/activate").status_code == 409   # locked during a run
        zr.engine.elapsed = 60
        saved = c.post("/api/workout/end").json()["saved_id"]
        assert saved
        assert len(c.get(f"/api/workouts?profile_id={sam['id']}").json()["workouts"]) == 1
        assert c.get(f"/api/workouts?profile_id={me['id']}").json()["workouts"] == []

        assert c.delete(f"/api/profiles/{sam['id']}").json()["ok"]
        assert c.get("/api/workouts").json()["workouts"][0]["profile_id"] is None   # history kept
        assert c.delete(f"/api/profiles/{me['id']}").status_code == 400            # keep one person
