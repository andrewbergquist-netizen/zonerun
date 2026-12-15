"""Web server: serves the touch screen UI and a phone-friendly view over Wi-Fi,
pushes live state over a WebSocket once a second, and offers history exports.
"""

from __future__ import annotations

import asyncio
import html
import contextlib
import logging
import os
import time
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .export import to_csv, to_tcx
from .heart_rate import BleHeartRate, HeartRateSource, SimulatedHeartRate
from .settings import SettingsStore
from .cards import load_cards
from .plans import STARTERS, PlanRunner, layout as plan_layout, clean_plan, planned_seconds
from .storage import Storage
from .treadmill import Treadmill
from .workout import WorkoutEngine
from .zones import zone_for, zone_table

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


def _ui_version() -> str:
    """Changes whenever a file in web/ changes, so screens know to reload after an update."""
    import hashlib

    h = hashlib.sha1()
    for f in sorted(WEB_DIR.iterdir()):
        if f.is_file():
            h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:10]


UI_VERSION = _ui_version()


class ZoneRun:
    """Everything the server needs, wired together."""

    def __init__(self, data_dir: Path, simulate: bool = False) -> None:
        self.settings = SettingsStore(data_dir / "settings.json")
        self.storage = Storage(data_dir / "zonerun.db")
        self.engine = WorkoutEngine()
        self._migrate_single_user()
        self.storage.seed_plans([clean_plan(p) for p in STARTERS])
        self.storage.seed_plans(load_cards(), key="cards_seeded")
        self.selected_plan: dict | None = None   # picked for the next workout
        # Bands heard nearby that nobody has registered yet: address -> {name, rssi, seen}
        self.new_bands: dict[str, dict] = {}
        self.background_tasks: set = set()
        self.ignored_bands: set[str] = set()
        if simulate:
            self.hr: HeartRateSource = SimulatedHeartRate(on_connected=self.on_band_connected,
                                                          on_unknown_bands=self.on_unknown_bands,
                                                          known_bands=self.storage.known_bands)
        else:
            ble = BleHeartRate(on_connected=self.on_band_connected,
                               known_bands=self.storage.known_bands,
                               pinned=lambda: self.engine.state != "idle",
                               on_unknown_bands=self.on_unknown_bands)
            active = self.active_profile
            if active and active["band_address"]:
                ble.address, ble.device_name = active["band_address"], active["band_name"]
            self.hr = ble
        self.hr.on_reading = self.engine.heart_rate
        # Speed and incline come from the treadmill's USB cable when it's plugged in.
        self.treadmill: Treadmill | None = None if simulate else Treadmill()
        self._belt_stopped_since: float | None = None
        self._auto_paused = False        # only undo a pause we made ourselves
        self._wait_for_belt_stop = False  # after End, don't start again until the belt stops
        self.clients: set[WebSocket] = set()
        self.last_saved_id: int | None = None
        self.run_profile_id: int | None = None

    # ---- people ------------------------------------------------------------

    def _migrate_single_user(self) -> None:
        """First start after the multi-user update: turn the old single-user settings into a person."""
        s = self.settings.settings
        if not self.storage.profiles():
            p = self.storage.add_profile("Me", s.age, s.max_hr_override, s.band_address, s.band_name)
            s.active_profile_id = p["id"]
            self.storage.db.execute("UPDATE workouts SET profile_id = ? WHERE profile_id IS NULL", (p["id"],))
            self.storage.db.commit()
            self.settings.save()
        elif self.storage.profile(s.active_profile_id) is None:
            s.active_profile_id = self.storage.profiles()[0]["id"]
            self.settings.save()

    @property
    def active_profile(self) -> dict | None:
        return self.storage.profile(self.settings.settings.active_profile_id)

    def set_active(self, profile_id: int) -> None:
        s = self.settings.settings
        if s.active_profile_id != profile_id:
            s.active_profile_id = profile_id
            self.settings.save()

    def on_band_connected(self, address: str, name: str | None) -> None:
        """A band connected. Switch to its owner; an unregistered band asks who it belongs to."""
        owner = self.storage.profile_for_band(address)
        if owner:
            if self.engine.state == "idle":
                self.set_active(owner["id"])
        else:
            self.on_unknown_bands([{"address": address, "name": name, "rssi": None}])

    def on_unknown_bands(self, bands: list[dict]) -> None:
        now = time.monotonic()
        for b in bands:
            if b["address"] in self.ignored_bands:
                continue
            self.new_bands[b["address"]] = {"address": b["address"], "name": b.get("name") or "Heart rate monitor",
                                           "rssi": b.get("rssi"), "seen": now}

    def pending_bands(self) -> list[dict]:
        """New bands heard in the last 30 seconds, for the registration screen."""
        now = time.monotonic()
        known = self.storage.known_bands()
        out = []
        for addr, b in list(self.new_bands.items()):
            if addr in known or addr in self.ignored_bands or now - b["seen"] > 30:
                continue
            out.append({k: b[k] for k in ("address", "name", "rssi")})
        out.sort(key=lambda b: -(b["rssi"] or 0))
        return out

    async def register_band(self, address: str, name: str | None, profile_id: int | None,
                            new_person: dict | None) -> dict:
        if self.engine.state != "idle":
            raise HTTPException(409, "finish the current workout first")
        name = name or self.new_bands.get(address, {}).get("name")
        if profile_id:
            if self.storage.profile(profile_id) is None:
                raise HTTPException(404, "person not found")
        else:
            np = new_person or {}
            profile_id = self.storage.add_profile(np.get("name", ""), np.get("age", 40),
                                                  np.get("max_hr_override", 0))["id"]
            extra = {k: np[k] for k in ("weight_kg", "sex") if k in np}
            if extra:
                self.storage.update_profile(profile_id, extra)
        p = self.storage.update_profile(profile_id, {"band_address": address, "band_name": name})
        self.new_bands.pop(address, None)
        await self.activate(profile_id)
        return p

    async def activate(self, profile_id: int) -> dict:
        """Pick who's running (before a workout). Connects their band if they have one."""
        p = self.storage.profile(profile_id)
        if p is None:
            raise HTTPException(404, "person not found")
        if self.engine.state != "idle":
            raise HTTPException(409, "finish the current workout first")
        self.set_active(profile_id)
        current = getattr(self.hr, "address", None)
        if p["band_address"]:
            if current != p["band_address"]:
                await self.hr.connect(p["band_address"], p["band_name"])
        elif current and self.storage.profile_for_band(current):
            await self.hr.disconnect()   # someone else's band: don't record it for this person
        return p

    @property
    def max_hr(self) -> int:
        if self.engine.state != "idle":
            return self.engine.max_hr
        p = self.active_profile
        return p["max_hr"] if p else 180

    def state(self) -> dict:
        max_hr = self.max_hr
        bpm = self.hr.fresh_bpm()
        zone = zone_for(bpm, max_hr) if bpm else None
        active = self.active_profile
        return {
            "type": "state",
            "workout": self.engine.snapshot(),
            "bpm": bpm,
            "percent_max": round(bpm / max_hr * 100) if bpm else None,
            "zone": zone.number if zone else None,
            "max_hr": max_hr,
            "zones": zone_table(max_hr),
            "band": self.hr.info(),
            "settings": self.settings.settings.public(),
            "profile": active,
            "profiles": self.storage.profiles(),
            "new_bands": self.pending_bands() if self.engine.state == "idle" else [],
            "last_saved_id": self.last_saved_id,
            "ui_version": UI_VERSION,
            "selected_plan": ({"id": self.selected_plan.get("id"), "name": self.selected_plan["name"],
                               "blocks": len(self.selected_plan["blocks"]),
                               "seconds": planned_seconds(self.selected_plan),
                               "layout": plan_layout(self.selected_plan)} if self.selected_plan else None),
            "treadmill": self.treadmill.info() if self.treadmill else {"status": "simulated"},
        }

    async def broadcast(self) -> None:
        if not self.clients:
            return
        message = self.state()
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def start_workout(self) -> None:
        self.last_saved_id = None
        active = self.active_profile
        self.run_profile_id = active["id"] if active else None
        self.engine.start(self.max_hr, active)
        if self.selected_plan:
            self.engine.plan = PlanRunner(self.selected_plan, self.selected_plan.get("id"))

    def follow_treadmill(self, now: float | None = None) -> None:
        """Copy the belt's speed and incline, start when the belt starts, pause when it stops."""
        t = self.treadmill.info() if self.treadmill else None
        if not t or t["speed_mph"] is None:
            return
        now = time.monotonic() if now is None else now
        e = self.engine
        e.set_speed(t["speed_mph"])
        e.set_incline(t["incline_pct"])
        moving = t["speed_mph"] >= 0.5
        if moving:
            self._belt_stopped_since = None
            if e.state == "idle" and not self._wait_for_belt_stop:
                self.start_workout()
            elif e.state == "paused" and self._auto_paused:
                e.resume()
                self._auto_paused = False
        else:
            self._wait_for_belt_stop = False
            self._belt_stopped_since = self._belt_stopped_since or now
            if e.state == "running" and now - self._belt_stopped_since >= 5:
                e.pause()
                self._auto_paused = True

    async def ticker(self) -> None:
        while True:
            self.follow_treadmill()
            self.engine.tick(self.hr.fresh_bpm(), have_bpm=True)
            await self.broadcast()
            await asyncio.sleep(1)


def create_app(data_dir: Path | None = None, simulate: bool | None = None, background: bool = True) -> FastAPI:
    data_dir = data_dir or Path(os.environ.get("ZONERUN_DATA", Path.home() / ".local/share/zonerun"))
    simulate = simulate if simulate is not None else os.environ.get("ZONERUN_SIMULATE") == "1"
    zr = ZoneRun(Path(data_dir), simulate=simulate)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        tasks = []
        if background:
            tasks = [asyncio.create_task(zr.hr.run()), asyncio.create_task(zr.ticker())]
            if zr.treadmill:
                tasks.append(asyncio.create_task(zr.treadmill.run()))
        yield
        for t in tasks:
            t.cancel()
        with contextlib.suppress(Exception):
            await zr.hr.disconnect()

    app = FastAPI(title="ZoneRun", lifespan=lifespan)
    app.state.zr = zr

    # ---- live --------------------------------------------------------------

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        zr.clients.add(websocket)
        try:
            await websocket.send_json(zr.state())
            while True:
                await websocket.receive_text()   # keepalive; commands go over HTTP
        except WebSocketDisconnect:
            pass
        finally:
            zr.clients.discard(websocket)

    @app.get("/api/state")
    def get_state():
        return zr.state()

    @app.post("/api/kiosk/exit")
    async def kiosk_exit(request: Request):
        """Close the full-screen browser on the Pi's own screen. Only the Pi itself may ask."""
        host = request.client.host if request.client else ""
        if host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "only the Pi's own screen can exit")

        async def close_browser():
            await asyncio.sleep(0.5)   # let this reply reach the page first
            with contextlib.suppress(OSError):
                proc = await asyncio.create_subprocess_exec("pkill", "-f", "app=http://localhost:")
                await proc.wait()

        task = asyncio.get_running_loop().create_task(close_browser())
        zr.background_tasks.add(task)
        task.add_done_callback(zr.background_tasks.discard)
        return {"ok": True}

    @app.get("/api/info")
    def info():
        """Addresses a phone on the same Wi-Fi can use to open ZoneRun."""
        import socket

        port = int(os.environ.get("ZONERUN_PORT", "8080"))
        urls = [f"http://{socket.gethostname()}.local:{port}"]
        with contextlib.suppress(OSError):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))   # no packet is sent; picks the LAN interface
            urls.append(f"http://{s.getsockname()[0]}:{port}")
            s.close()
        return {"urls": urls}

    # ---- workout controls --------------------------------------------------

    @app.post("/api/workout/{action}")
    async def workout_action(action: str):
        e = zr.engine
        if action == "start":
            zr.start_workout()
        elif action == "pause":
            e.pause()
        elif action == "resume":
            e.resume()
        elif action == "end":
            finished = e.finish()
            zr.last_saved_id = zr.storage.save(finished, zr.run_profile_id) if finished else None
        elif action == "discard":
            e.discard()
        else:
            raise HTTPException(404, "unknown action")
        zr._auto_paused = False
        if action in ("end", "discard"):
            e.plan = None
            zr.selected_plan = None
            zr._wait_for_belt_stop = True   # a cool-down walk after End shouldn't start a new workout
        await zr.broadcast()
        return {"ok": True, "saved_id": zr.last_saved_id if action == "end" else None}

    # ---- planned workouts --------------------------------------------------

    def _with_length(p: dict) -> dict:
        return {**p, "seconds": planned_seconds(p)}

    @app.get("/api/plans")
    def list_plans():
        return {"plans": [_with_length(p) for p in zr.storage.plans()]}

    @app.get("/api/plans/{plan_id}")
    def get_plan(plan_id: int):
        p = zr.storage.plan(plan_id)
        if p is None:
            raise HTTPException(404, "workout not found")
        return _with_length(p)

    def _clean(body: dict) -> dict:
        try:
            return clean_plan(body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/plans")
    def add_plan(body: dict = Body(...)):
        return _with_length(zr.storage.add_plan(_clean(body)))

    @app.put("/api/plans/{plan_id}")
    async def put_plan(plan_id: int, body: dict = Body(...)):
        p = zr.storage.update_plan(plan_id, _clean(body))
        if p is None:
            raise HTTPException(404, "workout not found")
        if zr.selected_plan and zr.selected_plan.get("id") == plan_id:
            zr.selected_plan = p
        await zr.broadcast()
        return _with_length(p)

    @app.delete("/api/plans/{plan_id}")
    async def delete_plan(plan_id: int):
        if not zr.storage.delete_plan(plan_id):
            raise HTTPException(404, "workout not found")
        if zr.selected_plan and zr.selected_plan.get("id") == plan_id:
            zr.selected_plan = None
        await zr.broadcast()
        return {"ok": True}

    @app.post("/api/plans/{plan_id}/select")
    async def select_plan(plan_id: int):
        """Pick the workout for the next run. Start (or the belt starting) begins it."""
        if zr.engine.state != "idle":
            raise HTTPException(409, "finish the current workout first")
        p = zr.storage.plan(plan_id)
        if p is None:
            raise HTTPException(404, "workout not found")
        zr.selected_plan = p
        await zr.broadcast()
        return {"ok": True}

    @app.post("/api/plan/{action}")
    async def plan_action(action: str):
        """clear (idle: no planned workout), next, back (during a workout)."""
        e = zr.engine
        if action == "clear":
            if e.state != "idle":
                e.plan = None
            zr.selected_plan = None
        elif action in ("next", "back") and e.plan:
            e.plan.next() if action == "next" else e.plan.back()
        elif action not in ("next", "back"):
            raise HTTPException(404, "unknown action")
        await zr.broadcast()
        return {"ok": True}

    @app.post("/api/speed")
    async def set_speed(body: dict = Body(...)):
        e = zr.engine
        if "mph" in body:
            e.set_speed(float(body["mph"]))
        elif "delta" in body:
            e.set_speed(e.speed_mph + float(body["delta"]))
        await zr.broadcast()
        return {"speed_mph": e.speed_mph}

    @app.post("/api/incline")
    async def set_incline(body: dict = Body(...)):
        e = zr.engine
        if "pct" in body:
            e.set_incline(float(body["pct"]))
        elif "delta" in body:
            e.set_incline(e.incline_pct + float(body["delta"]))
        await zr.broadcast()
        return {"incline_pct": e.incline_pct}

    # ---- band --------------------------------------------------------------

    @app.post("/api/band/scan")
    async def band_scan():
        return {"devices": await zr.hr.scan()}

    @app.post("/api/band/connect")
    async def band_connect(body: dict = Body(...)):
        await zr.hr.connect(str(body["address"]), body.get("name"))
        return {"ok": True}

    @app.post("/api/band/disconnect")
    async def band_disconnect(body: dict = Body(default={})):
        await zr.hr.disconnect()
        active = zr.active_profile
        if body.get("forget") and active:
            zr.storage.update_profile(active["id"], {"band_address": None, "band_name": None})
        await zr.broadcast()
        return {"ok": True}

    # ---- settings ----------------------------------------------------------

    @app.get("/api/settings")
    def get_settings():
        return {**zr.settings.settings.public(), "profile": zr.active_profile, "zones": zone_table(zr.max_hr)}

    @app.post("/api/settings")
    async def update_settings(body: dict = Body(...)):
        zr.settings.update(body)
        # age and max heart rate belong to whoever is selected
        person = {k: body[k] for k in ("age", "max_hr_override", "name", "weight_kg", "sex") if k in body}
        active = zr.active_profile
        if person and active:
            zr.storage.update_profile(active["id"], person)
        await zr.broadcast()
        return get_settings()

    # ---- people ------------------------------------------------------------

    @app.get("/api/profiles")
    def list_profiles():
        return {"profiles": zr.storage.profiles(), "active_profile_id": zr.settings.settings.active_profile_id}

    @app.post("/api/profiles")
    async def add_profile(body: dict = Body(...)):
        p = zr.storage.add_profile(body.get("name", ""), body.get("age", 40), body.get("max_hr_override", 0))
        body_fields = {k: body[k] for k in ("weight_kg", "sex") if k in body}
        if body_fields:
            p = zr.storage.update_profile(p["id"], body_fields)
        if body.get("activate", True) and zr.engine.state == "idle":
            await zr.activate(p["id"])
        await zr.broadcast()
        return p

    @app.patch("/api/profiles/{profile_id}")
    async def update_profile(profile_id: int, body: dict = Body(...)):
        p = zr.storage.update_profile(profile_id, body)
        if p is None:
            raise HTTPException(404, "person not found")
        await zr.broadcast()
        return p

    @app.delete("/api/profiles/{profile_id}")
    async def delete_profile(profile_id: int):
        if len(zr.storage.profiles()) <= 1:
            raise HTTPException(400, "keep at least one person")
        if zr.engine.state != "idle" and zr.run_profile_id == profile_id:
            raise HTTPException(409, "finish the current workout first")
        if not zr.storage.delete_profile(profile_id):
            raise HTTPException(404, "person not found")
        if zr.settings.settings.active_profile_id == profile_id:
            zr.set_active(zr.storage.profiles()[0]["id"])
        await zr.broadcast()
        return {"ok": True}

    @app.post("/api/bands/register")
    async def register_band(body: dict = Body(...)):
        """Give a newly detected band to an existing person (profile_id) or a new one (new_person)."""
        p = await zr.register_band(str(body["address"]), body.get("name"), body.get("profile_id"),
                                   body.get("new_person"))
        await zr.broadcast()
        return p

    @app.post("/api/bands/ignore")
    async def ignore_band(body: dict = Body(...)):
        zr.ignored_bands.add(str(body["address"]))
        await zr.broadcast()
        return {"ok": True}

    @app.post("/api/profiles/{profile_id}/activate")
    async def activate_profile(profile_id: int):
        p = await zr.activate(profile_id)
        await zr.broadcast()
        return p

    # ---- history and exports -----------------------------------------------

    @app.get("/api/workouts")
    def list_workouts(profile_id: int | None = None):
        return {"workouts": zr.storage.list(profile_id=profile_id),
                "week": zr.storage.week_totals(profile_id=profile_id)}

    def _get(workout_id: int) -> dict:
        w = zr.storage.get(workout_id)
        if w is None:
            raise HTTPException(404, "workout not found")
        return w

    @app.get("/api/workouts/{workout_id}")
    def get_workout(workout_id: int):
        return _get(workout_id)

    @app.delete("/api/workouts/{workout_id}")
    def delete_workout(workout_id: int):
        if not zr.storage.delete(workout_id):
            raise HTTPException(404, "workout not found")
        return {"ok": True}

    def _filename(w: dict, ext: str) -> str:
        return f"zonerun-{w['start'][:16].replace(':', '').replace('T', '-')}.{ext}"

    @app.get("/api/workouts/{workout_id}/export.csv")
    def export_csv(workout_id: int):
        w = _get(workout_id)
        return PlainTextResponse(to_csv(w), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="{_filename(w, "csv")}"'})

    @app.get("/api/workouts/{workout_id}/export.tcx")
    def export_tcx(workout_id: int):
        w = _get(workout_id)
        return Response(to_tcx(w), media_type="application/vnd.garmin.tcx+xml", headers={
            "Content-Disposition": f'attachment; filename="{_filename(w, "tcx")}"'})

    # ---- treadmill captures (tools/treadmill_capture.sh) --------------------

    captures_dir = Path(os.environ.get("ZONERUN_CAPTURES", Path.home() / "zonerun-captures"))

    @app.get("/captures", response_class=HTMLResponse)
    def list_captures():
        files = sorted(captures_dir.glob("*.tar.gz"), reverse=True) if captures_dir.exists() else []
        rows = "".join(
            f'<li><a href="/captures/{html.escape(f.name)}">{html.escape(f.name)}</a> '
            f"({f.stat().st_size / 1024:.0f} KB)</li>" for f in files) or "<li>No captures yet.</li>"
        return (
            "<!doctype html><meta name=viewport content='width=device-width'>"
            "<title>Treadmill captures</title>"
            "<body style='font-family:system-ui;background:#0f1115;color:#f2f4f8;padding:16px'>"
            "<h2>Treadmill captures</h2><ul style='line-height:2'>" + rows.replace("<a ", "<a style='color:#2ec4b6' ")
            + "</ul></body>")

    @app.get("/captures/{name}")
    def download_capture(name: str):
        path = captures_dir / name
        if "/" in name or not name.endswith(".tar.gz") or not path.is_file():
            raise HTTPException(404, "capture not found")
        return FileResponse(path, media_type="application/gzip", filename=name)

    # ---- web UI ------------------------------------------------------------

    # Browsers (the kiosk too) cache app.js and app.css. Tag them with a version so an update
    # is picked up, and tell open screens to reload when the version changes.
    @app.get("/")
    def index():
        page = (WEB_DIR / "index.html").read_text()
        for name in ("app.js", "app.css"):
            page = page.replace(f"/static/{name}\"", f"/static/{name}?v={UI_VERSION}\"")
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    @app.middleware("http")
    async def no_stale_static(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
