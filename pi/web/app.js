"use strict";
// ZoneRun touch screen and phone UI. Live state arrives over a WebSocket once a second;
// buttons send small HTTP requests.

const $ = (id) => document.getElementById(id);
const RING_LEN = 326.7;
const WINDOW = 120;
let S = null;            // latest state from the Pi
let metric = false;
// The version this page was loaded with (from app.js?v=...). After an update the Pi
// reports a new one and the screen reloads itself.
const UI_VERSION = new URL(document.currentScript.src).searchParams.get("v");

// ---------- helpers ----------
const send = (method, url, body) => fetch(url, {
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
}).then((r) => r.json());
const post = (url, body) => send("POST", url, body);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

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
// Weight is stored in kg; shown and stepped in whole pounds or half kilos.
const LB = 2.20462;
const fmtWeight = (kg) => (metric ? (Math.round((kg || 75) * 2) / 2).toFixed(1) : Math.round((kg || 75) * LB));
const stepWeight = (kg, dir) => metric ? Math.round(((kg || 75) + dir * 0.5) * 2) / 2
  : (Math.round((kg || 75) * LB) + dir) / LB;
const fmtElev = (ft) => Math.round(metric ? ft * 0.3048 : ft);
const zoneColor = (n) => (S && n ? S.zones[n - 1].color : null);

function setUnits() {
  document.querySelectorAll(".speedUnit").forEach((e) => (e.textContent = metric ? "km/h" : "mph"));
  document.querySelectorAll(".paceUnit").forEach((e) => (e.textContent = metric ? "/km" : "/mi"));
  $("distanceUnit").textContent = metric ? "km" : "mi";
  $("elevUnit").textContent = metric ? "m" : "ft";
  document.querySelectorAll(".weightUnit").forEach((e) => (e.textContent = metric ? "kg" : "lb"));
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
  ws.onmessage = (ev) => {
    S = JSON.parse(ev.data);
    if (UI_VERSION && S.ui_version && S.ui_version !== UI_VERSION && S.workout.state === "idle") {
      location.reload();
      return;
    }
    render();
  };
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
  $("whoName").textContent = S.profile ? S.profile.name : "Pick a runner";
  $("who").disabled = w.state !== "idle";
  $("bandHint").textContent = band.status === "connected" ? (band.name || "Band connected")
    : band.status === "connecting" ? "Connecting to band…" : "Connect your band in Settings";

  drawTrack(w.distance_miles);

  // stats
  $("distance").textContent = fmtDist(w.distance_miles);
  $("pace").textContent = fmtPace(w.pace_s_per_mile);
  $("avgPace").textContent = fmtPace(w.avg_pace_s_per_mile);
  $("speedTile").textContent = fmtSpeed(w.speed_mph);
  $("inclineTile").textContent = w.incline_pct.toFixed(1);
  $("calories").textContent = Math.round(w.calories || 0);
  $("elevation").textContent = fmtElev(w.elevation_feet);

  renderZoneBar($("zoneBar"), $("zoneLegend"), w.zone_seconds, S.zones, S.zone);
  $("zoneTotal").textContent = Math.round(w.zone_seconds.reduce((a, b) => a + b, 0) / 60) + " min";
  drawLive();
  renderActions(w.state);
  renderSettings();
  renderPeople();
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

document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => {
  b.closest(".sheet").hidden = true;
}));
$("saveWorkout").onclick = () => { $("endSheet").hidden = true; post("/api/workout/end"); };
$("discardWorkout").onclick = () => { $("endSheet").hidden = true; post("/api/workout/discard"); };

// ---------- 400 m track around the heart rate card ----------
// A stadium outline that fills as you go round. It starts at the middle of the bottom
// edge and runs counterclockwise, like a real track. Each 400 m starts a new lap.
const LAP_M = 400, M_PER_MI = 1609.344;
let trackSize = "";
function layoutTrack() {
  const svg = $("track"), r = svg.getBoundingClientRect();
  const key = `${Math.round(r.width)}x${Math.round(r.height)}`;
  if (key === trackSize || r.width < 20) return;
  trackSize = key;
  const inset = 7, w = r.width - 2 * inset, h = r.height - 2 * inset;
  const rad = Math.min(w, h) * 0.22, x0 = inset, y0 = inset, x1 = x0 + w, y1 = y0 + h, cx = x0 + w / 2;
  // bottom middle -> right -> up -> top -> left -> down -> back to bottom middle
  const d = `M ${cx} ${y1} H ${x1 - rad} A ${rad} ${rad} 0 0 0 ${x1} ${y1 - rad} V ${y0 + rad} ` +
    `A ${rad} ${rad} 0 0 0 ${x1 - rad} ${y0} H ${x0 + rad} A ${rad} ${rad} 0 0 0 ${x0} ${y0 + rad} ` +
    `V ${y1 - rad} A ${rad} ${rad} 0 0 0 ${x0 + rad} ${y1} Z`;
  $("trackBase").setAttribute("d", d);
  $("trackFill").setAttribute("d", d);
}
function drawTrack(miles) {
  layoutTrack();
  const meters = (miles || 0) * M_PER_MI;
  const lap = Math.floor(meters / LAP_M), into = meters - lap * LAP_M, frac = into / LAP_M;
  const fill = $("trackFill"), len = fill.getTotalLength ? fill.getTotalLength() : 0;
  if (!len) return;
  fill.style.strokeDasharray = `${len}`;
  fill.style.strokeDashoffset = `${len * (1 - frac)}`;
  const p = fill.getPointAtLength(len * frac);
  $("trackDot").setAttribute("cx", p.x);
  $("trackDot").setAttribute("cy", p.y);
  $("lap").textContent = `Lap ${lap + 1} · ${Math.round(into)} of 400 m` + (lap ? ` · ${lap} done` : "");
}
new ResizeObserver(() => { trackSize = ""; if (S) drawTrack(S.workout.distance_miles); }).observe($("hrCard"));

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
let historyPerson = null;   // null = everyone
async function loadHistory() {
  const q = historyPerson ? `?profile_id=${historyPerson}` : "";
  const data = await fetch("/api/workouts" + q).then((r) => r.json());
  const people = S ? S.profiles : [];
  const names = Object.fromEntries(people.map((p) => [p.id, p.name]));
  const f = $("historyFilter");
  f.innerHTML = "";
  if (people.length > 1) {
    [{ id: null, name: "Everyone" }, ...people].forEach((p) => {
      const c = document.createElement("button");
      c.textContent = p.name; c.className = "chip" + (historyPerson === p.id ? " on" : "");
      c.onclick = () => { historyPerson = p.id; selectedId = null; loadHistory(); };
      f.appendChild(c);
    });
  }
  const list = $("historyList");
  if (!data.workouts.some((w) => w.id === selectedId)) selectedId = null;
  const wk = data.week;
  list.innerHTML = `<div class="card week"><b>Last 7 days</b><div class="muted">${wk.count} workouts · ` +
    `${fmtDist(wk.distance_miles)} ${metric ? "km" : "mi"} · ${fmtDuration(wk.duration)} · ` +
    `${Math.round(wk.hard_seconds / 60)} min in zones 4–5 · ${wk.calories || 0} kcal</div></div>`;
  if (!data.workouts.length) list.innerHTML += `<p class="muted">No workouts yet. Finished runs show up here.</p>`;
  data.workouts.forEach((w) => {
    const b = document.createElement("button");
    b.className = "item" + (w.id === selectedId ? " sel" : "");
    const d = new Date(w.start);
    b.innerHTML = `<div class="when">${d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })} ` +
      `${d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</div>` +
      `${people.length > 1 && !historyPerson && names[w.profile_id] ? `<div class="who-tag">${esc(names[w.profile_id])}</div>` : ""}` +
      `<div class="meta">${fmtDuration(w.duration)} · ${fmtDist(w.distance_miles)} ${metric ? "km" : "mi"}` +
      `${w.avg_bpm ? " · " + w.avg_bpm + " bpm avg" : ""}</div>`;
    b.onclick = () => { selectedId = w.id; loadHistory(); showWorkout(w.id); };
    list.appendChild(b);
  });
  if (!selectedId && data.workouts.length) { selectedId = data.workouts[0].id; showWorkout(selectedId); loadHistoryMarks(); }
}
function loadHistoryMarks() {
  document.querySelectorAll("#historyList .item").forEach((el, i) => el.classList.toggle("sel", i === 0));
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
      ${tile("Calories", w.calories != null ? Math.round(w.calories) : "--", "kcal")}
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
  const p = S.profile || { age: 40, max_hr_override: 0, max_hr: S.max_hr, name: "" };
  $("age").textContent = p.age;
  $("maxOverride").textContent = p.max_hr_override > 0 ? p.max_hr_override : "off";
  $("maxHrUsed").textContent = p.max_hr;
  $("maxFor").textContent = p.name || "this person";
  $("weight").textContent = fmtWeight(p.weight_kg);
  document.querySelectorAll("#sexRow [data-sex]").forEach((b) => b.classList.toggle("on", b.dataset.sex === (p.sex || "")));
  $("zoneTable").innerHTML = S.zones.map((z) =>
    `<i style="background:${z.color}"></i><span>Zone ${z.number}, ${z.name}</span><b>${z.low}${z.high ? "–" + z.high : "+"}</b>`).join("");
  const tm = S.treadmill || {};
  $("treadmillStatus").textContent = tm.speed_mph != null
    ? `Connected · ${fmtSpeed(tm.speed_mph)} ${metric ? "km/h" : "mph"} · ${tm.incline_pct.toFixed(1)}% · ${tm.mode}`
    : { simulated: "Simulator (no treadmill)", locked: "Found, unlocking…",
        "no answer": "Found, but it isn't answering", "no permission": "Found, but no permission. Run deploy/update.sh and reboot" }[tm.status]
      || "Not connected. Speed and distance stay at 0 until it is.";
  const b = S.band;
  $("bandStatus").textContent = b.status === "connected" ? `Connected to ${b.name || "band"}${b.battery != null ? ` · battery ${b.battery}%` : ""}`
    : b.status === "connecting" ? `Connecting to ${b.name || "band"}…` : b.status === "scanning" ? "Looking for bands…"
    : b.status === "unavailable" ? "Bluetooth is off or unavailable" : "Not connected";
}
document.querySelectorAll("[data-age]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { age: S.profile.age + parseInt(b.dataset.age, 10) })));
document.querySelectorAll("[data-maxhr]").forEach((b) => b.addEventListener("click", () => {
  const cur = S.profile.max_hr_override > 0 ? S.profile.max_hr_override : S.profile.estimated_max_hr;
  post("/api/settings", { max_hr_override: cur + parseInt(b.dataset.maxhr, 10) });
}));
document.querySelectorAll("[data-weight]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { weight_kg: stepWeight(S.profile.weight_kg, parseInt(b.dataset.weight, 10)) })));
document.querySelectorAll("[data-sex]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { sex: b.dataset.sex })));
$("clearMax").onclick = () => post("/api/settings", { max_hr_override: 0 });
document.querySelectorAll("[data-metric]").forEach((b) => b.addEventListener("click", () =>
  post("/api/settings", { metric: b.dataset.metric === "true" })));

$("scanBand").onclick = async () => {
  $("bandList").innerHTML = '<p class="muted">Looking for bands…</p>';
  const { devices } = await post("/api/band/scan");
  $("bandList").innerHTML = devices.length ? "" : '<p class="muted">No bands found. Wear it and try again.</p>';
  devices.forEach((d) => {
    const btn = document.createElement("button");
    const owner = S.profiles.find((p) => p.band_address === d.address);
    btn.textContent = `${d.name}${owner ? ` (${owner.name}'s)` : ""}`;
    btn.onclick = () => {
      $("bandList").innerHTML = "";
      // While idle, a tapped band becomes the selected person's band.
      if (S.workout.state === "idle" && S.profile) post("/api/bands/register", { address: d.address, name: d.name, profile_id: S.profile.id });
      else post("/api/band/connect", { address: d.address, name: d.name });
    };
    $("bandList").appendChild(btn);
  });
};
$("disconnectBand").onclick = () => post("/api/band/disconnect");
$("forgetBand").onclick = () => post("/api/band/disconnect", { forget: true });

// ---------- people ----------
// Who's running, new-band registration, and the person editor.
let peopleKey = "";
let registerDismissed = new Set();   // bands this screen was told "not now" for
let registering = null;              // the band being registered
let personMode = null;               // {kind: "new" | "rename" | "newForBand", band?}

const openSheets = () => [...document.querySelectorAll(".sheet")].some((s) => !s.hidden);

function personButtons(grid, onPick, withNew, label, swapping) {
  grid.innerHTML = "";
  S.profiles.forEach((p) => {
    const b = document.createElement("button");
    b.className = "person" + (S.profile && p.id === S.profile.id ? " on" : "");
    b.innerHTML = `<b>${esc(p.name)}</b><small>${p.band_name ? (swapping ? "Replaces " : "") + esc(p.band_name) : "No band yet"}</small>`;
    b.onclick = () => onPick(p);
    grid.appendChild(b);
  });
  if (withNew) {
    const b = document.createElement("button");
    b.className = "person add";
    b.innerHTML = `<b>+ ${label || "New person"}</b><small>Add someone</small>`;
    b.onclick = withNew;
    grid.appendChild(b);
  }
}

function renderPeople() {
  const key = JSON.stringify([S.profiles, S.profile && S.profile.id]);
  if (key !== peopleKey) {
    peopleKey = key;
    const chips = $("peopleChips");
    chips.innerHTML = "";
    S.profiles.forEach((p) => {
      const c = document.createElement("button");
      c.className = "chip" + (S.profile && p.id === S.profile.id ? " on" : "");
      c.textContent = p.name;
      c.onclick = () => activate(p.id);
      chips.appendChild(c);
    });
    const p = S.profile;
    $("personBand").innerHTML = p && p.band_name ? `Band: <b>${esc(p.band_name)}</b>` : `<span class="muted">No band yet. Use Find my band below.</span>`;
    $("deletePerson").disabled = S.profiles.length < 2;
    $("deletePerson").textContent = "Delete";
  }
  // Pop the registration sheet when a band nobody owns shows up (only between workouts).
  const fresh = (S.new_bands || []).filter((b) => !registerDismissed.has(b.address));
  if (S.workout.state === "idle" && fresh.length && !openSheets()) showRegister(fresh[0]);
  if (registering && !$("registerSheet").hidden && S.workout.state !== "idle") $("registerSheet").hidden = true;
}

async function activate(id) {
  if (S.workout.state !== "idle") return;
  await post(`/api/profiles/${id}/activate`);
}

$("who").onclick = () => {
  if (S.workout.state !== "idle") return;
  personButtons($("whoGrid"), (p) => { $("whoSheet").hidden = true; activate(p.id); },
    () => { $("whoSheet").hidden = true; openPerson({ kind: "new" }); });
  $("whoSheet").hidden = false;
};

function showRegister(band) {
  registering = band;
  $("registerBand").textContent = band.name + (band.rssi != null ? ` · signal ${band.rssi} dBm` : "");
  personButtons($("registerGrid"), async (p) => {
    $("registerSheet").hidden = true;
    await post("/api/bands/register", { address: band.address, name: band.name, profile_id: p.id });
  }, () => { $("registerSheet").hidden = true; openPerson({ kind: "newForBand", band }); }, "New person", true);
  $("registerSheet").hidden = false;
}
$("registerLater").onclick = () => {
  $("registerSheet").hidden = true;
  if (registering) { registerDismissed.add(registering.address); post("/api/bands/ignore", { address: registering.address }); }
};

// person editor with an on-screen keyboard (the kiosk has no keyboard)
let personAge = 40, personKg = 75, personSex = "";
function showPersonBody() {
  $("personAge").textContent = personAge;
  $("personWeight").textContent = fmtWeight(personKg);
  document.querySelectorAll("[data-psex]").forEach((b) => b.classList.toggle("on", b.dataset.psex === personSex));
}
document.querySelectorAll("[data-pweight]").forEach((b) => b.addEventListener("click", () => {
  personKg = Math.max(30, Math.min(250, stepWeight(personKg, parseInt(b.dataset.pweight, 10))));
  showPersonBody();
}));
document.querySelectorAll("[data-psex]").forEach((b) => b.addEventListener("click", () => {
  personSex = b.dataset.psex; showPersonBody();
}));
function openPerson(mode) {
  personMode = mode;
  const renaming = mode.kind === "rename";
  $("personTitle").textContent = renaming ? "Rename" : mode.kind === "newForBand" ? `Who wears ${mode.band.name}?` : "New person";
  $("personName").value = renaming ? S.profile.name : "";
  personAge = renaming ? S.profile.age : 40;
  personKg = 75; personSex = "";
  showPersonBody();
  $("personBody").hidden = renaming;
  $("personSheet").hidden = false;
  if (!kiosk) $("personName").focus();
}
document.querySelectorAll("[data-page]").forEach((b) => b.addEventListener("click", () => {
  personAge = Math.max(10, Math.min(100, personAge + parseInt(b.dataset.page, 10)));
  showPersonBody();
}));
$("personSave").onclick = async () => {
  const name = $("personName").value.trim();
  if (!name) { $("personName").classList.add("need"); return; }
  $("personName").classList.remove("need");
  $("personSheet").hidden = true;
  const m = personMode;
  if (m.kind === "rename") await send("PATCH", `/api/profiles/${S.profile.id}`, { name });
  else if (m.kind === "newForBand") await post("/api/bands/register", { address: m.band.address, name: m.band.name, new_person: { name, age: personAge, weight_kg: personKg, sex: personSex } });
  else await post("/api/profiles", { name, age: personAge, weight_kg: personKg, sex: personSex });
};
$("addPerson").onclick = () => openPerson({ kind: "new" });
$("renamePerson").onclick = () => S.profile && openPerson({ kind: "rename" });
let personDeleteArmed = 0;
$("deletePerson").onclick = async () => {
  if (!S.profile || S.profiles.length < 2) return;
  if (Date.now() - personDeleteArmed > 3000) {
    personDeleteArmed = Date.now();
    $("deletePerson").textContent = `Tap again to delete ${S.profile.name}`;
    setTimeout(() => { $("deletePerson").textContent = "Delete"; }, 3000);
    return;
  }
  personDeleteArmed = 0;
  await send("DELETE", `/api/profiles/${S.profile.id}`);
};

// On the Pi's own screen there is no keyboard, so draw one. Phones use their own.
const kiosk = ["localhost", "127.0.0.1"].includes(location.hostname) || new URLSearchParams(location.search).has("kiosk");
function buildKeyboard() {
  const osk = $("osk");
  if (!kiosk) { osk.hidden = true; return; }
  $("personName").setAttribute("inputmode", "none");
  let shift = true;
  const rows = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"];
  const input = $("personName");
  const type = (t) => { input.value = (input.value + t).slice(0, 40); if (shift && t.trim()) { shift = false; draw(); } };
  function draw() {
    osk.innerHTML = "";
    rows.forEach((r, i) => {
      const row = document.createElement("div");
      row.className = "osk-row";
      if (i === 3) row.appendChild(key(shift ? "⇧" : "⇪", () => { shift = !shift; draw(); }, "wide-key"));
      [...r].forEach((ch) => { const c = shift ? ch.toUpperCase() : ch; row.appendChild(key(c, () => type(c))); });
      if (i === 3) row.appendChild(key("⌫", () => { input.value = input.value.slice(0, -1); }, "wide-key"));
      osk.appendChild(row);
    });
    const last = document.createElement("div");
    last.className = "osk-row";
    last.appendChild(key("-", () => type("-")));
    last.appendChild(key("space", () => type(" "), "space"));
    last.appendChild(key("'", () => type("'")));
    osk.appendChild(last);
  }
  const key = (label, fn, cls) => {
    const b = document.createElement("button");
    b.textContent = label; b.className = "key " + (cls || "");
    b.onclick = fn;
    return b;
  };
  draw();
}

async function loadInfo() {
  try {
    const info = await fetch("/api/info").then((r) => r.json());
    $("phoneUrl").textContent = info.urls.join("  or  ");
  } catch (e) { /* keep default text */ }
}

// Exit to the Pi desktop (Pi screen only). Two taps, like delete.
let exitArmed = 0;
$("exitCard").hidden = !kiosk;
$("exitKiosk").onclick = async () => {
  const b = $("exitKiosk");
  if (Date.now() - exitArmed > 3000) {
    exitArmed = Date.now();
    b.textContent = S && S.workout.state !== "idle" ? "Workout running. Tap again to exit" : "Tap again to exit";
    setTimeout(() => { b.textContent = "Exit to desktop"; }, 3000);
    return;
  }
  b.textContent = "Closing…";
  await post("/api/kiosk/exit").catch(() => {});
  window.close();   // works when the server can't close the browser itself
};

setUnits();
buildKeyboard();
connect();
