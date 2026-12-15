from fastapi.testclient import TestClient

from zonerun.plans import STARTERS, PlanRunner, clean_plan, planned_seconds
from zonerun.server import create_app
from zonerun.workout import WorkoutEngine

MI = 1609.344


def run(r, seconds, mph=0.0):
    for _ in range(int(seconds)):
        r.advance(1.0, mph / 3600)


def test_starters_are_valid():
    plans = [clean_plan(p) for p in STARTERS]
    assert len(plans) == 4
    assert planned_seconds(plans[0]) == 720 + 90 + 720 + 90 + 720 + 60


def test_repeats_then_after_steps():
    p = clean_plan(STARTERS[0])
    r = PlanRunner(p)
    s = r.snapshot()
    assert s["cards"][0]["state"] == "now" and s["round"] == 1 and s["step_left_s"] == 120
    run(r, 60)
    assert r.snapshot()["cards"][0]["progress"] == 0.5
    run(r, 60)
    assert r.current()["effort"] == "base"
    run(r, 60 + 3 * 180)          # rounds 2-4
    assert r.phase == "after" and r.current()["effort"] == "walk"
    run(r, 90)
    assert r.block == 1 and r.phase == "steps" and r.round == 1


def test_until_time_is_called_and_distance_steps():
    p = clean_plan({"name": "x", "blocks": [
        {"name": "b", "cap_s": 600, "repeat": 0,
         "steps": [{"effort": "push", "measure": "distance", "value": 0.2 * MI},
                   {"effort": "walk", "measure": "ready"}],
         "after": [{"effort": "walk", "measure": "time", "value": 90}]}]})
    r = PlanRunner(p)
    run(r, 120, mph=6)             # 0.2 mi at 6 mph = 120 s
    assert r.current()["measure"] == "ready"
    run(r, 30)
    assert r.current()["measure"] == "ready"   # waits for Next
    r.next()
    assert r.round == 2 and r.current()["effort"] == "push"
    run(r, 450, mph=1)             # time is called at 600 s
    assert r.phase == "after"
    run(r, 90)
    assert r.done and r.block_distances and r.block_distances[0] > 0.2 * MI


def test_engine_runs_the_plan_and_records_the_name():
    t = [0.0]
    e = WorkoutEngine(clock=lambda: t[0])
    e.plan = PlanRunner(clean_plan(STARTERS[3]))
    e.start(180)
    e.set_speed(6)
    for _ in range(400):
        t[0] += 1
        e.tick()
    assert e.snapshot()["plan"]["cards"][1]["state"] == "now"   # walk after 6 min
    assert e.finish().plan_name == "One long block"


def test_plan_api(tmp_path):
    app = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app) as c:
        plans = c.get("/api/plans").json()["plans"]
        assert len(plans) == 85
        pid = plans[0]["id"]
        assert c.post(f"/api/plans/{pid}/select").json()["ok"]
        assert c.get("/api/state").json()["selected_plan"]["id"] == pid
        c.post("/api/workout/start")
        st = c.get("/api/state").json()
        assert st["workout"]["plan"]["name"] == plans[0]["name"]
        c.post("/api/plan/next")
        assert c.get("/api/state").json()["workout"]["plan"]["cards"][1]["state"] == "now"
        assert c.post(f"/api/plans/{pid}/select").status_code == 409
        c.post("/api/workout/discard")
        assert c.get("/api/state").json()["selected_plan"] is None
        new = c.post("/api/plans", json={"name": "Mine", "blocks": [
            {"steps": [{"effort": "push", "measure": "time", "value": 60}]}]}).json()
        assert new["seconds"] == 60
        assert c.put(f"/api/plans/{new['id']}", json={**new, "name": "Mine 2"}).json()["name"] == "Mine 2"
        assert c.post("/api/plans", json={"name": "empty", "blocks": []}).status_code == 400
        assert c.delete(f"/api/plans/{new['id']}").json()["ok"]
    # starters aren't added back after a restart
    app2 = create_app(data_dir=tmp_path, simulate=True, background=False)
    with TestClient(app2) as c:
        assert len(c.get("/api/plans").json()["plans"]) == 85


def test_cards_parse():
    from zonerun.cards import load_cards, parse_cards
    cards = load_cards()
    assert len(cards) == 81
    names = [c["name"] for c in cards]
    assert names[0] == "Card 1" and len(set(names)) == len(names)
    one = parse_cards("# 7\nB Block 1 | 12:00 | until | Go\nS push d0.25 | PW\nS base k0.16\nA walk r\n"
                      "S custom[Speed surge] t0:30\nC Block 2 | 1 | Again\n")[0]
    b1, b2 = one["blocks"]
    assert b1["cap_s"] == 720 and b1["repeat"] == 0
    assert b1["steps"][0] == {"effort": "push", "measure": "distance", "value": 402.3, "note": "PW"}
    assert b1["steps"][1]["value"] == 160.0
    assert b1["steps"][2]["label"] == "Speed surge"
    assert b1["after"][0]["measure"] == "ready"
    assert b2["name"] == "Block 2" and b2["goal"] == "Again" and b2["steps"] == b1["steps"]


def test_next_part():
    plan = clean_plan({"name": "x", "blocks": [
        {"cap_s": 100, "repeat": 0, "steps": [
            {"effort": "push", "measure": "distance", "value": 400}, {"effort": "base", "measure": "time", "value": 60}],
         "after": [{"effort": "walk", "measure": "ready"}]},
        {"repeat": 1, "steps": [{"effort": "all_out", "measure": "time", "value": 30}]}]})
    r = PlanRunner(plan)
    n = r.snapshot()["next_part"]
    assert n["label"] == "Base" and n["in_m"] == 400 and n["in_s"] is None and n["cap_left_s"] == 100
    run(r, 60, 12)                       # 12 mph for 60 s is about 322 m
    assert round(r.next_part()["in_m"]) == 78
    run(r, 15, 12)                       # past 400 m at 75 s: now on the base step
    n = r.next_part()
    assert r.current()["effort"] == "base"
    assert n["in_s"] == 25 and n["label"] == "Walk recovery"   # the 100 s cap ends before the 60 s base
    run(r, 25)
    n = r.next_part()
    assert r.current()["effort"] == "walk" and n["measure"] == "ready" and n["label"] == "All out"
    r.next()
    assert r.next_part()["label"] == "Finish"
