"""Web server: serves the touch screen UI and a phone-friendly view over Wi-Fi,
pushes live state over a WebSocket once a second, and offers history exports.
"""

from __future__ import annotations

import asyncio
import html
import contextlib
import logging
import os
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from .export import to_csv, to_tcx
from .heart_rate import BleHeartRate, HeartRateSource, SimulatedHeartRate
from .settings import SettingsStore
from .storage import Storage
from .workout import WorkoutEngine
from .zones import zone_for, zone_table

log = logging.getLogger(__name__)
WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class ZoneRun:
    """Everything the server needs, wired together."""

    def __init__(self, data_dir: Path, simulate: bool = False) -> None:
        self.settings = SettingsStore(data_dir / "settings.json")
        self.storage = Storage(data_dir / "zonerun.db")
        self.engine = WorkoutEngine()
        s = self.settings.settings
        self.hr: HeartRateSource = SimulatedHeartRate() if simulate else BleHeartRate(
            s.band_address, s.band_name, on_connected=self._remember_band)
        self.hr.on_reading = self.engine.heart_rate
        self.clients: set[WebSocket] = set()
        self.last_saved_id: int | None = None

    def _remember_band(self, address: str, name: str | None) -> None:
        s = self.settings.settings
        if s.band_address != address or s.band_name != name:
            s.band_address, s.band_name = address, name
            self.settings.save()

    def state(self) -> dict:
        s = self.settings.settings
        max_hr = self.engine.max_hr if self.engine.state != "idle" else s.max_hr
        bpm = self.hr.fresh_bpm()
        zone = zone_for(bpm, max_hr) if bpm else None
        return {
            "type": "state",
            "workout": self.engine.snapshot(),
            "bpm": bpm,
            "percent_max": round(bpm / max_hr * 100) if bpm else None,
            "zone": zone.number if zone else None,
            "max_hr": max_hr,
            "zones": zone_table(max_hr),
            "band": self.hr.info(),
            "settings": s.public(),
            "last_saved_id": self.last_saved_id,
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

    async def ticker(self) -> None:
        while True:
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
            zr.last_saved_id = None
            e.start(zr.settings.settings.max_hr)
        elif action == "pause":
            e.pause()
        elif action == "resume":
            e.resume()
        elif action == "end":
            finished = e.finish()
            zr.last_saved_id = zr.storage.save(finished) if finished else None
        elif action == "discard":
            e.discard()
        else:
            raise HTTPException(404, "unknown action")
        await zr.broadcast()
        return {"ok": True, "saved_id": zr.last_saved_id if action == "end" else None}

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
        if body.get("forget"):
            s = zr.settings.settings
            s.band_address = s.band_name = None
            zr.settings.save()
        return {"ok": True}

    # ---- settings ----------------------------------------------------------

    @app.get("/api/settings")
    def get_settings():
        s = zr.settings.settings
        return {**s.public(), "zones": zone_table(s.max_hr)}

    @app.post("/api/settings")
    async def update_settings(body: dict = Body(...)):
        s = zr.settings.update(body)
        await zr.broadcast()
        return {**s.public(), "zones": zone_table(s.max_hr)}

    # ---- history and exports -----------------------------------------------

    @app.get("/api/workouts")
    def list_workouts():
        return {"workouts": zr.storage.list(), "week": zr.storage.week_totals()}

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

    @app.get("/")
    def index():
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
