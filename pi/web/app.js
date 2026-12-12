"use strict";
// ZoneRun touch screen and phone UI. Live state arrives over a WebSocket once a second;
// buttons send small HTTP requests.

const $ = (id) => document.getElementById(id);
const RING_LEN = 326.7;
const WINDOW = 120;
let S = null;            // latest state from the Pi
let metric = false;

// ---------- helpers ----------
const post = (url, body) => fetch(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
}).then((r) => r.json());

function fmtDuration(sec) {
  sec = Math.floor(sec || 0);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return (h ? h + ":" : "") + mm + ":" + String(s).padStart(2, "0");
}
const KM = 1.609344;
const fmtDist = (mi) => (metric ? mi * KM : mi).toFixed(2);
const fmtSpeed = (mph) => (metric ? mph * KM : mph).toFixed(1);
function fmtPace(spm) {
  if (spm == null || !isFinite(spm) || spm >= 3600) return "--:--";
  const v = Math.round(metric ? spm / KM : spm);
  return Math.floor(v / 60) + ":" + String(v % 60).padStart(2, "0");
}
const fmtElev = (ft) => Math.round(metric ? ft * 0.3048 : ft);
const zoneColor = (n) => (S && n ? S.zones[n - 1].color : null);

function setUnits() {
  document.querySelectorAll(".speedUnit").forEach((e) => (e.textContent = metric ? "km/h" : "mph"));
  document.querySelectorAll(".paceUnit").forEach((e) => (e.textContent = metric ? "/km" : "/mi"));
  $("distanceUnit").textContent = metric ? "km" : "mi";
  $("elevUnit").textContent = metric ? "m" : "ft";
  $("unitMi").classList.toggle("on", !metric);
  $("unitKm").classList.toggle("on", metric);
}

// ---------- tabs ----------
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x === b));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + b.dataset.view));
  if (b.dataset.view === "history") loadHistory();
  if (b.dataset.view === "settings") loadInfo();
}));

// ---------- live connection ----------
function connect() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  ws.onopen = () => $("conn").classList.add("ok");
  ws.onclose = () => { $("conn").classList.remove("ok"); setTimeout(connect, 1500); };
  ws.onmessage = (ev) => { S = JSON.parse(ev.data); render(); };
  setInterval(() => ws.readyState === 1 && ws.send("ping"), 20000);
}

// ---------- run screen ----------
function render() {
  const w = S.workout;
  if (metric !== S.settings.metric) { metric = S.settings.metric; setUnits(); }

  // heart rate card
  const color = zoneColor(S.zone);
  $("hrCard").style.background = color || "";
  $("zoneLabel").textContent = S.zone ? `Zone ${S.zone} · ${S.zones[S.zone - 1].name}` : "Heart rate";
  $("pct").textContent = S.percent_max ?? "--";
  $("bpm").textContent = S.bpm ?? "--";
  const frac = Math.min((S.percent_max || 0) / 100, 1);
  $("ringFill").style.strokeDashoffset = RING_LEN * (1 - frac);
  $("time").textContent = fmtDuration(w.elapsed);
  const band = S.band;
  $("bandHint").textContent = band.status === "connected" ? (band.name || "Band connected")
    : band.status === "connecting" ? "Connecting to band…" : "Connect your band in Settings";

  // stats
  $("distance").textContent = fmtDist(w.distance_miles);
  $("pace").textContent = fmtPace(w.pace_s_per_mile);
  $("avgPace").textContent = fmtPace(w.avg_pace_s_per_mile);
  $("speedTile").textContent = $("speedValue").textContent = fmtSpeed(w.speed_mph);
  $("inclineTile").textContent = $("inclineValue").textContent = w.incline_pct.toFixed(1);
  $("elevation").textContent = fmtElev(w.elevation_feet);

  renderZoneBar($("zoneBar"), $("zoneLegend"), w.zone_seconds, S.zones, S.zone);
  $("zoneTotal").textContent = Math.round(w.zone_seconds.reduce((a, b) => a + b, 0) / 60) + " min";
  drawLive();
  renderActions(w.state);
  renderSettings();
}

function renderZoneBar(bar, legend, secs, zones, current) {
  const total = secs.reduce((a, b) => a + b, 0);
  bar.innerHTML = total > 0 ? secs.map((s, i) => s > 0
    ? `<div style="flex-grow:${s};background:${zones[i].color}"></div>` : "").join("") : "";
  legend.innerHTML = zones.map((z, i) =>
    `<span style="${current === z.number ? `background:${z.color}55` : ""}"><i style="background:${z.color}"></i>` +
    `<b>Z${z.number}</b> ${fmtDuration(secs[i])}</span>`).join("");
}

let lastActionState = null;
function renderActions(state) {
  if (state === lastActionState) return;
  lastActionState = state;
  const a = $("actions");
  const btn = (label, cls, fn) => { const b = document.createElement("button"); b.textContent = label; b.className = cls; b.onclick = fn; a.appendChild(b); };
  a.innerHTML = "";
  if (state === "idle") btn("Start", "primary", () => post("/api/workout/start"));
  if (state === "running") btn("Pause", "", () => post("/api/workout/pause"));
  if (state === "paused") btn("Resume", "primary", () => post("/api/workout/resume"));
  if (state !== "idle") btn("End", "danger", () => { $("endSheet").hidden = false; });
}

document.querySelectorAll("[data-speed]").forEach((b) => b.addEventListener("click", () =>
  post("/api/speed", { delta: parseFloat(b.dataset.speed) / (metric ? KM : 1) })));
document.querySelectorAll("[data-incline]").forEach((b) => b.addEventListener("click", () =>
  post("/api/incline", { delta: parseFloat(b.dataset.incline) })));

// Tap the speed or incline number for one-tap presets.
document.querySelectorAll("[data-presets]").forEach((b) => b.addEventListener("click", () => {
  const kind = b.dataset.presets;
  const list = kind === "speed" ? S.settings.speed_presets : S.settings.incline_presets;
  $("presetTitle").textContent = kind === "speed" ? `Speed (${metric ? "km/h" : "mph"})` : "Incline (%)";
  $("presetGrid").innerHTML = "";
  list.forEach((v) => {
    const p = document.createElement("button");
    p.textContent = kind === "speed" && metric ? (v * KM).toFixed(1) : v;
    p.onclick = () => {
      post(kind === "speed" ? "/api/speed" : "/api/incline", kind === "speed" ? { mph: v } : { pct: v });
      $("presetSheet").hidden = true;
    };
    $("presetGrid").appendChild(p);
  });
  $("presetSheet").hidden = false;
}));
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => {
  b.closest(".sheet").hidden = true;
}));
$("saveWorkout").onclick = () => { $("endSheet").hidden = true; post("/api/workout/end"); };
$("discardWorkout").onclick = () => { $("endSheet").hidden = true; post("/api/workout/discard"); };

// ---------- live chart (canvas) ----------
function sizeCanvas(c) {
  const r = c.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  if (c.width !== Math.round(r.width * dpr) || c.height !== Math.round(r.height * dpr)) {
    c.width = Math.round(r.width * dpr); c.height = Math.round(r.height * dpr);
  }
  const ctx = c.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: r.width, h: r.height };
}

// Newest reading on the left (x = 0 = now), older to the right.
// Heart rate uses the right-hand scale; speed (red) uses the left-hand scale.
function drawLive() {
  const c = $("liveChart");
  const { ctx, w, h } = sizeCanvas(c);
  if (w < 10 || h < 10) return;
  const pad = { l: 30, r: 34, t: 6, b: 18 };
  const pw = w - pad.l - pad.r, ph = h - pad.t - pad.b;
  const hr = S.workout.hr_history, sp = S.workout.speed_history;
  const maxHr = S.max_hr;
  const bpms = hr.map((p) => p[1]);
  const lo = Math.min(0.5 * maxHr, bpms.length ? Math.min(...bpms) - 5 : Infinity);
  const hi = Math.max(maxHr + 5, bpms.length ? Math.max(...bpms) + 5 : -Infinity);
  const X = (ago) => pad.l + (ago / WINDOW) * pw;
  const Y = (bpm) => pad.t + (1 - (bpm - lo) / (hi - lo)) * ph;
  const speedTop = metric ? 20 : 12;
  const YS = (mph) => pad.t + (1 - Math.min((metric ? mph * KM : mph) / speedTop, 1)) * ph;

  ctx.clearRect(0, 0, w, h);
  ctx.save();
  ctx.beginPath(); ctx.rect(pad.l, pad.t, pw, ph); ctx.clip();
  // zone bands with a solid edge where each zone starts
  S.zones.forEach((z, i) => {
    const low = Math.max(z.low, lo), high = i + 1 < S.zones.length ? S.zones[i + 1].low : hi;
    ctx.fillStyle = z.color + "61"; // ~38% alpha
    ctx.fillRect(pad.l, Y(high), pw, Y(low) - Y(high));
    if (i > 0) { ctx.fillStyle = z.color; ctx.fillRect(pad.l, Y(z.low) - 0.75, pw, 1.5); }
  });
  // vertical guides
  ctx.strokeStyle = "rgba(255,255,255,0.12)"; ctx.lineWidth = 1;
  [30, 60, 90].forEach((s) => { ctx.beginPath(); ctx.moveTo(X(s), pad.t); ctx.lineTo(X(s), pad.t + ph); ctx.stroke(); });

  const line = (pts, x, y, color, width) => {
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineJoin = ctx.lineCap = "round";
    ctx.beginPath();
    let prevAgo = null;
    pts.forEach(([ago, v]) => {
      if (prevAgo === null || Math.abs(ago - prevAgo) > 5) ctx.moveTo(x(ago), y(v)); else ctx.lineTo(x(ago), y(v));
      prevAgo = ago;
    });
    ctx.stroke();
  };
  // speed: dark halo then red, so it stays visible over the red top zone
  line(sp, X, YS, "rgba(15,17,21,0.9)", 7);
  line(sp, X, YS, "#ff2d2d", 3.5);
  // heart rate on top
  line(hr, X, Y, "rgba(15,17,21,0.6)", 6);
  line(hr, X, Y, "#ffffff", 3);
  const last = hr[hr.length - 1];
  if (last && last[0] < 5) {
    ctx.fillStyle = zoneColor(S.zone) || "#fff"; ctx.strokeStyle = "#fff"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(X(last[0]), Y(last[1]), 6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
  }
  ctx.restore();

  // axes
  ctx.font = "11px system-ui"; ctx.textBaseline = "middle";
  ctx.fillStyle = "#9aa3b2"; ctx.textAlign = "left";
  const step = (hi - lo) > 80 ? 20 : 10;
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ctx.fillText(v, pad.l + pw + 4, Y(v));
  ctx.fillStyle = "#ff5a5a"; ctx.textAlign = "right";
  const sStep = metric ? 5 : 3;
  for (let v = 0; v <= speedTop; v += sStep) ctx.fillText(v, pad.l - 4, pad.t + (1 - v / speedTop) * ph);
  ctx.fillStyle = "#9aa3b2"; ctx.textAlign = "center"; ctx.textBaseline = "top";
  [0, 30, 60, 90, 120].forEach((s) => ctx.fillText(s === 0 ? "now" : s + "s", X(s), pad.t + ph + 4));
  if (!hr.length && !sp.length) {
    ctx.textBaseline = "middle"; ctx.fillStyle = "#9aa3b2"; ctx.font = "14px system-ui";
    ctx.fillText("Connect your band to see heart rate here", pad.l + pw / 2, pad.t + ph / 2);
  }
}
window.addEventListener("resize", () => S && drawLive());

// ---------- history ----------
let selectedId = null;
async function loadHistory() {
  const data = await fetch("/api/workouts").then((r) => r.json());
  const list = $("historyList");
  const wk = data.week;
  list.innerHTML = `<div class="card week"><b>Last 7 days</b><div class="muted">${wk.count} workouts · ` +
    `${fmtDist(wk.distance_miles)} ${metric ? "km" : "mi"} · ${fmtDuration(wk.duration)} · ` +
    `${Math.round(wk.hard_seconds / 60)} min in zones 4–5</div></div>`;
  if (!data.workouts.length) list.innerHTML += `<p class="muted">No workouts yet. Finished runs show up here.</p>`;
  data.workouts.forEach((w) => {
    const b = document.createElement("button");
    b.className = "item" + (w.id === selectedId ? " sel" : "");
    const d = new Date(w.start);
    b.innerHTML = `<div class="when">${d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })} ` +
      `${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</div>` +
      `<div class="meta">${fmtDuration(w.duration)} · ${fmtDist(w.distance_miles)} ${metric ? "km" : "mi"}` +
      `${w.avg_bpm ? " · " + w.avg_bpm + " bpm avg" : ""}</div>`;
    b.onclick = () => { selectedId = w.id; loadHistory(); showWorkout(w.id); };
    list.appendChild(b);
  });
  if (!selectedId && data.workouts.length) { selectedId = data.workouts[0].id; showWorkout(selectedId); loadHistoryMarks(); }
}
function loadHistoryMarks() {
  document.querySelectorAll(".history-list .item").forEach((el, i) => el.classList.toggle("sel", i === 0));
}

async function showWorkout(id) {
  const w = await fetch(`/api/workouts/${id}`).then((r) => r.json());
  const zones = S ? S.zones : [];
  const d = new Date(w.start);
  const det = $("historyDetail");
  const tile = (l, v, u) => `<div class="tile"><label>${l}</label><b>${v}</b><small>${u || ""}</small></div>`;
  det.innerHTML = `<h2>${d.toLocaleString(undefined, { weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</h2>
    <div class="detail-stats">
      ${tile("Time", fmtDuration(w.duration))}
      ${tile("Distance", fmtDist(w.distance_miles), metric ? "km" : "mi")}
      ${tile("Avg pace", fmtPace(w.distance_miles > 0.01 ? w.duration / w.distance_miles : null), metric ? "/km" : "/mi")}
      ${tile("Elevation", fmtElev(w.elevation_feet), metric ? "m" : "ft")}
      ${tile("Avg HR", w.avg_bpm ?? "--", "bpm")}
      ${tile("Max HR", w.max_bpm ?? "--", "bpm")}
    </div>
    <div class="card zone-card"><div class="zone-head"><span>Time in zones</span></div>
      <div class="zone-bar" id="dZoneBar"></div><div class="zone-legend" id="dZoneLegend"></div></div>
    <p class="muted small">Heart rate (white) and speed (red) over the workout</p>
    <canvas id="detailChart"></canvas>
    <div class="export-row">
      <a href="/api/workouts/${id}/export.tcx">Download TCX (Strava, Garmin)</a>
      <a href="/api/workouts/${id}/export.csv">Download CSV</a>
      <button class="danger" id="deleteWorkout">Delete</button>
    </div>`;
  if (zones.length) renderZoneBar($("dZoneBar"), $("dZoneLegend"), w.zone_seconds, zones, null);
  drawDetail($("detailChart"), w, zones);
  $("deleteWorkout").onclick = async () => {
    if (!confirmDelete()) return;
    await fetch(`/api/workouts/${id}`, { method: "DELETE" });
    selectedId = null; det.innerHTML = '<p class="muted">Pick a workout.</p>'; loadHistory();
  };
}
// Two taps to delete, without a browser dialog (dialogs don't work well in kiosk mode).
let deleteArmed = 0;
function confirmDelete() {
  if (Date.now() - deleteArmed < 3000) return true;
  deleteArmed = Date.now();
  $("deleteWorkout").textContent = "Tap again to delete";
  return false;
}

function drawDetail(c, w, zones) {
  const { ctx, w: cw, h } = sizeCanvas(c);
  const pad = { l: 30, r: 34, t: 8, b: 18 };
  const pw = cw - pad.l - pad.r, ph = h - pad.t - pad.b;
  const s = w.samples;
  if (!s.length) return;
  const T = s[s.length - 1].t || 1;
  const bpms = s.filter((p) => p.bpm).map((p) => p.bpm);
  const lo = Math.min(0.5 * w.max_hr, bpms.length ? Math.min(...bpms) - 5 : Infinity);
  const hi = Math.max(w.max_hr + 5, bpms.length ? Math.max(...bpms) + 5 : -Infinity);
  const X = (t) => pad.l + (t / T) * pw, Y = (b) => pad.t + (1 - (b - lo) / (hi - lo)) * ph;
  const speedTop = metric ? 20 : 12;
  const YS = (mph) => pad.t + (1 - Math.min((metric ? mph * KM : mph) / speedTop, 1)) * ph;
  ctx.clearRect(0, 0, cw, h);
  zones.forEach((z, i) => {
    const low = Math.round(z.lower_fraction * w.max_hr);
    const high = i + 1 < zones.length ? Math.round(zones[i + 1].lower_fraction * w.max_hr) : hi;
    ctx.fillStyle = z.color + "4d";
    ctx.fillRect(pad.l, Y(high), pw, Y(Math.max(low, lo)) - Y(high));
  });
  const path = (get, y, color, width) => {
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.beginPath();
    let started = false;
    s.forEach((p) => { const v = get(p); if (v == null) { started = false; return; }
      if (!started) { ctx.moveTo(X(p.t), y(v)); started = true; } else ctx.lineTo(X(p.t), y(v)); });
    ctx.stroke();
  };
  path((p) => p.speed_mph, YS, "#ff2d2d", 2.5);
  path((p) => p.bpm, Y, "#ffffff", 2);
  ctx.font = "11px system-ui"; ctx.fillStyle = "#9aa3b2"; ctx.textAlign = "center"; ctx.textBaseline = "top";
  const mins = T / 60, step = mins > 40 ? 10 : 5;
  for (let m = 0; m <= mins; m += step) ctx.fillText(m + "m", X(m * 60), pad.t + ph + 4);
}

// ---------- settings ----------
function renderSettings() {
  const st = S.settings;
  $("age").textContent = st.age;
  $("maxOverride").textContent = st.max_hr_override > 0 ? st.max_hr_override : "off";
  $("maxHrUsed").textContent = st.max_hr;
  $("zoneTable").innerHTML = S.zones.map((z) =>
    `<i style="background:${z.color}"></i><span>Zone ${z.number}, ${z.name}</span><b>${z.low}${z.high ? "–" + z.high : "+"}</b>`).join("");
  const b = S.band;
  $("bandStatus").textContent = b.status === "connected" ? `Connected to ${b.name || "band"}${b.battery != null ? ` · battery ${b.battery}%` : ""}`
    : b.status === "connecting" ? `Connecting to ${b.name || "band"}…` : b.status === "scanning" ? "Looking for bands…"
    : b.status === "unavailable" ? "Bluetooth is off or unavailable" : "Not connected";
}
document.querySelectorAll("[data-age]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { age: S.settings.age + parseInt(b.dataset.age, 10) })));
document.querySelectorAll("[data-maxhr]").forEach((b) => b.addEventListener("click", () => {
  const cur = S.settings.max_hr_override > 0 ? S.settings.max_hr_override : S.settings.estimated_max_hr;
  post("/api/settings", { max_hr_override: cur + parseInt(b.dataset.maxhr, 10) });
}));
$("clearMax").onclick = () => post("/api/settings", { max_hr_override: 0 });
document.querySelectorAll("[data-metric]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { metric: b.dataset.metric === "true" })));

$("scanBand").onclick = async () => {
  $("bandList").innerHTML = '<p class="muted">Looking for bands…</p>';
  const { devices } = await post("/api/band/scan");
  $("bandList").innerHTML = devices.length ? "" : '<p class="muted">No bands found. Wear it and try again.</p>';
  devices.forEach((d) => {
    const btn = document.createElement("button");
    btn.textContent = `${d.name}${d.address === S.settings.band_address ? " (last used)" : ""}`;
    btn.onclick = () => { post("/api/band/connect", { address: d.address, name: d.name }); $("bandList").innerHTML = ""; };
    $("bandList").appendChild(btn);
  });
};
$("disconnectBand").onclick = () => post("/api/band/disconnect");
$("forgetBand").onclick = () => post("/api/band/disconnect", { forget: true });

async function loadInfo() {
  try {
    const info = await fetch("/api/info").then((r) => r.json());
    $("phoneUrl").textContent = info.urls.join("  or  ");
  } catch (e) { /* keep default text */ }
}

setUnits();
connect();
