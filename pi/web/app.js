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
function showView(name) {
  $("floatOsk").hidden = true;             // don't carry the on-screen keyboard to another tab
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("active", x.dataset.view === name));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + name));
  if (name === "history") loadHistory();
  if (name === "settings") loadInfo();
  if (name === "workouts") loadPlans();
}
document.querySelectorAll(".tabs button").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));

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
// Speed bar fills toward 12 mph. The incline slope is drawn steeper than real (15% fills the
// tile) so small changes are easy to see; a decline tilts the other way.
const MAX_MPH = 12, MAX_INCLINE = 15;
function drawGauges(mph, incline) {
  $("speedFill").style.width = `${Math.min(Math.max(mph / MAX_MPH, 0), 1) * 100}%`;
  const h = Math.min(Math.abs(incline) / MAX_INCLINE, 1) * 48;
  const [l, r] = incline >= 0 ? [50, 50 - h] : [50 - h, 50];
  $("inclineWedge").setAttribute("points", `0,50 0,${l} 100,${r} 100,50`);
  $("inclineEdge").setAttribute("points", `0,${l} 100,${r}`);
}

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
  renderNextPart(w);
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
  drawGauges(w.speed_mph || 0, w.incline_pct || 0);
  $("calories").textContent = Math.round(w.calories || 0);
  $("elevation").textContent = fmtElev(w.elevation_feet);

  renderZoneBar($("zoneBar"), $("zoneLegend"), w.zone_seconds, S.zones, S.zone);
  $("zoneTotal").textContent = Math.round(w.zone_seconds.reduce((a, b) => a + b, 0) / 60) + " min";
  drawLive();
  renderActions(w.state);
  renderSettings();
  renderPeople();
  renderPlan();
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
// A vertical gradient so a heart rate line takes each zone's color at that zone's height,
// blending between zones. `lows` are the bpm where each zone starts.
function zoneStroke(ctx, lows, colors, Y, lo, hi) {
  const top = Y(hi), bottom = Y(lo);
  const g = ctx.createLinearGradient(0, top, 0, bottom);
  const at = (bpm) => Math.min(Math.max((Y(bpm) - top) / (bottom - top), 0), 1);
  lows.forEach((low, i) => {
    const high = i + 1 < lows.length ? lows[i + 1] : Math.max(hi, low + 10);
    g.addColorStop(at(Math.min(high, Math.max(low, lo) + (high - Math.max(low, lo)) * 0.5)), colors[i]);
  });
  return g;
}
// faint lines where each zone starts
function zoneGuides(ctx, lows, Y, x0, width) {
  ctx.strokeStyle = "rgba(255,255,255,0.08)"; ctx.lineWidth = 1; ctx.setLineDash([4, 6]);
  lows.slice(1).forEach((b) => { ctx.beginPath(); ctx.moveTo(x0, Y(b)); ctx.lineTo(x0 + width, Y(b)); ctx.stroke(); });
  ctx.setLineDash([]);
}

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
  const lows = S.zones.map((z) => z.low), colors = S.zones.map((z) => z.color);
  zoneGuides(ctx, lows, Y, pad.l, pw);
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
  // speed: a thinner red line underneath
  line(sp, X, YS, "rgba(255,45,45,0.85)", 2.5);
  // heart rate on top, colored by zone
  line(hr, X, Y, "rgba(15,17,21,0.7)", 8);
  line(hr, X, Y, zoneStroke(ctx, lows, colors, Y, lo, hi), 4.5);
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
  det.innerHTML = `${w.plan_name ? `<div class="who-tag">${esc(w.plan_name)}</div>` : ""}<h2>${d.toLocaleString(undefined, { weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</h2>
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
    <p class="muted small">Heart rate (colored by zone) and speed (red) over the workout</p>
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
  const lows = zones.map((z) => Math.round(z.lower_fraction * w.max_hr)), colors = zones.map((z) => z.color);
  zoneGuides(ctx, lows, Y, pad.l, pw);
  const path = (get, y, color, width) => {
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.beginPath();
    let started = false;
    s.forEach((p) => { const v = get(p); if (v == null) { started = false; return; }
      if (!started) { ctx.moveTo(X(p.t), y(v)); started = true; } else ctx.lineTo(X(p.t), y(v)); });
    ctx.stroke();
  };
  path((p) => p.speed_mph, YS, "rgba(255,45,45,0.85)", 2);
  path((p) => p.bpm, Y, zoneStroke(ctx, lows, colors, Y, lo, hi), 3);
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
// A simple on-screen keyboard that types into getInput() and fires "input" events.
function makeKeyboard(osk, getInput, onDone) {
  let shift = true;
  const rows = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"];
  const key = (label, fn, cls) => {
    const b = document.createElement("button");
    b.textContent = label; b.className = "key " + (cls || "");
    b.addEventListener("pointerdown", (e) => e.preventDefault());   // keep focus in the input
    b.onclick = fn;
    return b;
  };
  const change = (input, v) => {
    input.value = v.slice(0, input.maxLength > 0 ? input.maxLength : 80);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  };
  const type = (t) => {
    const input = getInput(); if (!input) return;
    change(input, input.value + t);
    if (shift && t.trim()) { shift = false; draw(); }
  };
  function draw() {
    osk.innerHTML = "";
    rows.forEach((r, i) => {
      const row = document.createElement("div");
      row.className = "osk-row";
      if (i === 3) row.appendChild(key(shift ? "⇧" : "⇪", () => { shift = !shift; draw(); }, "wide-key"));
      [...r].forEach((ch) => { const c = shift ? ch.toUpperCase() : ch; row.appendChild(key(c, () => type(c))); });
      if (i === 3) row.appendChild(key("⌫", () => { const inp = getInput(); if (inp) change(inp, inp.value.slice(0, -1)); }, "wide-key"));
      osk.appendChild(row);
    });
    const last = document.createElement("div");
    last.className = "osk-row";
    ["-", "'", "%", "+", "."].forEach((c) => last.appendChild(key(c, () => type(c))));
    last.appendChild(key("space", () => type(" "), "space"));
    if (onDone) last.appendChild(key("Done", onDone, "wide-key done-key"));
    osk.appendChild(last);
  }
  draw();
  return { reset: () => { shift = true; draw(); } };
}

function buildKeyboard() {
  if (!kiosk) { $("osk").hidden = true; return; }
  $("personName").setAttribute("inputmode", "none");
  makeKeyboard($("osk"), () => $("personName"));
  // A floating keyboard for every other text box marked data-osk (the workout editor).
  let target = null;
  const float = $("floatOsk");
  const kb = makeKeyboard(float, () => target, () => { float.hidden = true; target && target.blur(); target = null; });
  document.addEventListener("focusin", (e) => {
    if (e.target.matches && e.target.matches("input[data-osk]")) {
      target = e.target; target.setAttribute("inputmode", "none");
      if (float.hidden) kb.reset();
      float.hidden = false;
    }
  });
  // Tapping anywhere else (a workout's Use button, another tab) puts the keyboard away.
  document.addEventListener("pointerdown", (e) => {
    if (float.hidden || float.contains(e.target) || (e.target.matches && e.target.matches("input[data-osk]"))) return;
    float.hidden = true; target && target.blur(); target = null;
  }, true);
}

async function loadInfo() {
  try {
    const info = await fetch("/api/info").then((r) => r.json());
    $("phoneUrl").textContent = info.urls.join("  or  ");
  } catch (e) { /* keep default text */ }
}

// ---------- planned workouts ----------
const EFFORTS = {
  base: ["Base", "#3b82f6"], base_push: ["Base to push", "#06b6d4"], push: ["Push", "#f59e0b"],
  push_all_out: ["Push to all out", "#f97316"], all_out: ["All out", "#ef4444"],
  walk: ["Walk recovery", "#64748b"], distance: ["Tread for distance", "#a855f7"], custom: ["Custom", "#94a3b8"],
};
const MI_M = 1609.344;
const fmtStepDist = (m) => metric ? `${(m / 1000).toFixed(2)} km` : `${(m / MI_M).toFixed(2)} mi`;
const fmtTarget = (s) => s.measure === "time" ? fmtDuration(s.value)
  : s.measure === "distance" ? fmtStepDist(s.value) : "Until ready";
const fmtLength = (sec) => sec == null ? "length varies" : `${Math.round(sec / 60)} min`;

// Beep when a step changes (the kiosk can play sound once someone has tapped the screen).
let audio = null, lastChanges = null, lastPlanName = null;
document.addEventListener("pointerdown", () => {
  if (!audio) { try { audio = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) { /* no sound */ } }
}, { once: false });
function beep(times = 1) {
  if (!audio) return;
  for (let i = 0; i < times; i++) {
    const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + i * 0.22;
    o.frequency.value = 880; o.connect(g); g.connect(audio.destination);
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.4, t + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.18);
    o.start(t); o.stop(t + 0.2);
  }
}

function stepCard(c, extra) {
  const [name, color] = EFFORTS[c.effort] || EFFORTS.custom;
  const now = c.state === "now";
  return `<div class="step-card ${c.state}" style="--c:${color}">
    <div class="step-fill" style="width:${Math.round((c.progress || 0) * 100)}%"></div>
    <div class="step-text">
      <span class="effort">${esc(c.label || name)}</span>
      ${c.note ? `<span class="note">${esc(c.note)}</span>` : ""}
      <span class="target">${now && extra ? extra : fmtTarget(c)}</span>
    </div></div>`;
}

// Countdown to the next part of the workout, under the clock. Time steps count down in
// minutes and seconds, distance steps in miles (or km), "until ready" steps wait for Next.
function renderNextPart(w) {
  const box = $("nextPart");
  const n = w.plan && !w.plan.done ? w.plan.next_part : null;
  if (!n || w.state === "idle") { box.hidden = true; return; }
  box.hidden = false;
  const [, color] = n.effort ? (EFFORTS[n.effort] || EFFORTS.custom) : ["", "#fff"];
  $("npDot").style.background = color;
  let left, sub = "", soon = false;
  if (n.measure === "time") {
    left = fmtDuration(Math.ceil(n.in_s));
    soon = n.in_s <= 5;
  } else if (n.measure === "distance") {
    left = fmtStepDist(n.in_m);
    const mps = (w.speed_mph || 0) * MI_M / 3600;
    if (mps > 0.2) {
      const eta = n.in_m / mps;
      sub = `about ${fmtDuration(Math.ceil(eta))} at this speed`;
      soon = eta <= 5;
    }
  } else {
    left = "When ready";
    sub = "Tap Next step";
  }
  if (n.cap_left_s != null && n.measure !== "time") sub += `${sub ? " · " : ""}block ends in ${fmtDuration(Math.ceil(n.cap_left_s))}`;
  $("npLabel").textContent = `Next: ${n.label}`;
  $("npLeft").textContent = left;
  $("npSub").textContent = sub;
  box.classList.toggle("soon", soon);
}

// Length of a block for its header: the time cap, or the planned time if every step is timed.
function blockTime(b) {
  if (b.cap_s) return fmtDuration(b.cap_s);
  const all = [...b.steps, ...b.after];
  if (all.some((s) => s.measure !== "time")) return "";
  return fmtDuration(b.steps.reduce((t, s) => t + s.value, 0) * b.repeat + b.after.reduce((t, s) => t + s.value, 0));
}

// The whole workout drawn like a printed card: every block side by side, the current one
// highlighted, with fill bars behind the steps as they go.
function planSheet(layout, p) {
  return `<div class="sheet-row">${layout.map((b, i) => {
    const state = !p ? "next" : p.done || i < p.block ? "done" : i === p.block ? "now" : "next";
    const cards = state === "now" ? p.cards
      : [...b.steps.map((c) => ({ ...c, phase: "steps" })), ...b.after.map((c) => ({ ...c, phase: "after" }))]
        .map((c) => ({ ...c, state: state === "done" ? "done" : "next", progress: state === "done" ? 1 : 0 }));
    const extra = state !== "now" ? null : p.step_left_s != null ? fmtDuration(Math.ceil(p.step_left_s)) + " left"
      : p.step_left_m != null ? fmtStepDist(p.step_left_m) + " left" : null;
    let rounds = b.repeat === 0 ? "Repeat until time is called" : b.repeat > 1 ? `${b.repeat} rounds` : "";
    if (state === "now" && p.phase === "steps" && b.repeat !== 1) rounds = `Round ${p.round}${b.repeat ? ` of ${b.repeat}` : ""}`;
    const steps = cards.filter((c) => c.phase === "steps"), after = cards.filter((c) => c.phase === "after");
    const dist = state === "done" && p && p.block_distances[i] != null ? `${fmtStepDist(p.block_distances[i])}` : "";
    let clock = blockTime(b);
    if (state === "now") clock = p.cap_left_s != null ? fmtDuration(Math.ceil(p.cap_left_s)) + " left" : fmtDuration(p.block_elapsed);
    return `<div class="bcol ${state}">
      <div class="bcol-head"><b>${esc(b.name)}</b><span>${state === "done" ? "&#10003;" : clock}</span></div>
      ${b.goal ? `<div class="bcol-goal">${esc(b.goal)}</div>` : ""}
      ${rounds ? `<div class="bcol-rounds">${rounds}</div>` : ""}
      <div class="bcol-steps">${steps.map((c) => stepCard(c, extra)).join("")}</div>
      ${after.length ? `<div class="bcol-then">then</div><div class="bcol-steps">${after.map((c) => stepCard(c, extra)).join("")}</div>` : ""}
      ${state === "now" ? `<div class="bcol-foot">This block ${fmtStepDist(p.block_m)}</div>`
        : dist ? `<div class="bcol-foot">${dist}</div>` : ""}
    </div>`;
  }).join("")}</div>`;
}

function renderPlan() {
  const panel = $("planPanel");
  const w = S.workout, p = w.plan;
  $("view-run").classList.toggle("has-plan", !!(p || (w.state === "idle" && S.selected_plan)));
  if (!p) {
    lastChanges = null;
    const sel = S.selected_plan;
    if (w.state === "idle" && sel) {
      const key = "sel" + sel.id + sel.name + metric + JSON.stringify(sel.layout).length;
      if (panel.dataset.key === key) return;
      panel.dataset.key = key;
      panel.innerHTML = `<div class="plan-head"><div><b>${esc(sel.name)}</b>
        <span class="muted"> · ${sel.blocks} block${sel.blocks > 1 ? "s" : ""} · ${fmtLength(sel.seconds)} · starts with Start or the belt</span></div>
        <div class="plan-buttons"><button id="planChange">Change</button><button id="planClear">Free run</button></div></div>
        ${planSheet(sel.layout || [], null)}`;
    } else {
      const key = "free" + w.state;
      if (panel.dataset.key === key) return;
      panel.dataset.key = key;
      panel.innerHTML = w.state === "idle"
        ? `<div class="plan-head"><div><b>Free run</b></div><div class="plan-buttons"><button id="planPick" class="primary">Pick a workout</button></div></div>`
        : `<div class="plan-head"><div><b>Free run</b></div></div>`;
    }
    return;
  }
  panel.dataset.key = "";
  if (lastChanges !== null && p.changes !== lastChanges) beep(p.done ? 3 : 1);
  lastChanges = p.changes;
  const cur = p.cards.find((c) => c.state === "now");
  panel.innerHTML = `<div class="plan-head"><div><b>${esc(p.name)}</b>
       <span class="muted">${p.done ? " · complete. Press End to save it." : ` · ${esc(p.block_name)}`}</span></div></div>
     ${planSheet(p.layout, p)}
     ${p.done ? "" : `<div class="plan-buttons wide-row"><button id="planBack">Back</button>
       <button id="planNext" class="${cur && cur.measure === "ready" ? "primary" : ""}">${cur && cur.measure === "ready" ? "Ready, next" : "Next step"}</button></div>`}`;
  // On narrow screens the columns scroll sideways: keep the current block in view.
  const row = panel.querySelector(".sheet-row"), now = panel.querySelector(".bcol.now");
  if (row && now && row.scrollWidth > row.clientWidth) row.scrollLeft = Math.max(0, now.offsetLeft - row.offsetLeft - 40);
}
// One click handler for the panel, since it redraws every second.
$("planPanel").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  ({ planChange: () => showView("workouts"), planPick: () => showView("workouts"),
     planClear: () => post("/api/plan/clear"), planBack: () => post("/api/plan/back"),
     planNext: () => post("/api/plan/next") }[b.id] || (() => {}))();
});

// ---- workouts tab ----
let plansCache = [];
async function loadPlans() {
  const { plans } = await fetch("/api/plans").then((r) => r.json());
  plansCache = plans;
  drawPlanList();
}

let planKind = "all";
const isCard = (p) => /^Card \d+$/.test(p.name);
function visiblePlans() {
  const q = $("planSearch").value.trim().toLowerCase();
  return plansCache.filter((p) => {
    if (planKind === "cards" && !isCard(p)) return false;
    if (planKind === "mine" && isCard(p)) return false;
    if (!q) return true;
    if (/^#?\d+$/.test(q)) return p.name.toLowerCase() === "card " + q.replace("#", "").replace(/^0+/, "");
    return (p.name + " " + p.blocks.map((b) => b.goal).join(" ")).toLowerCase().includes(q);
  });
}
$("planSearch").addEventListener("input", () => drawPlanList());
document.querySelectorAll("[data-kind]").forEach((b) => b.addEventListener("click", () => {
  planKind = b.dataset.kind;
  document.querySelectorAll("[data-kind]").forEach((x) => x.classList.toggle("on", x === b));
  drawPlanList();
}));
$("planRandom").onclick = async () => {
  const pool = visiblePlans();
  if (!pool.length) return;
  const p = pool[Math.floor(Math.random() * pool.length)];
  const r = await fetch(`/api/plans/${p.id}/select`, { method: "POST" });
  if (r.ok) showView("run");
};

function drawPlanList() {
  const list = $("planList");
  list.innerHTML = "";
  const plans = visiblePlans();
  $("planEmpty").hidden = plans.length > 0;
  plans.forEach((p) => {
    const card = document.createElement("div");
    card.className = "card plan-item" + (S && S.selected_plan && S.selected_plan.id === p.id ? " sel" : "");
    const mini = p.blocks.map((b) => `<div class="mini-block"><b>${esc(b.name)}</b>` +
      `<div class="mini-steps">${[...b.steps, ...b.after].map((s) => {
        const [n, c] = EFFORTS[s.effort] || EFFORTS.custom;
        return `<i style="background:${c};flex-grow:${s.measure === "time" ? s.value : s.measure === "distance" ? s.value / 2.7 : 60}" title="${esc(s.label || n)}"></i>`;
      }).join("")}</div><small class="muted">${b.repeat === 0 ? "repeat until " + fmtDuration(b.cap_s) : b.repeat > 1 ? b.repeat + " rounds" : ""}</small></div>`).join("");
    card.innerHTML = `<div class="plan-item-head"><div><b>${esc(p.name)}</b><span class="muted"> · ${p.blocks.length} block${p.blocks.length > 1 ? "s" : ""} · ${fmtLength(p.seconds)}</span></div>
      <div class="plan-buttons"><button class="primary" data-use>Use</button><button data-edit>Edit</button><button data-copy>Copy</button><button class="danger" data-del>Delete</button></div></div>
      <div class="mini">${mini}</div>`;
    card.querySelector("[data-use]").onclick = async () => {
      const r = await fetch(`/api/plans/${p.id}/select`, { method: "POST" });
      if (r.ok) showView("run");
    };
    card.querySelector("[data-edit]").onclick = () => openEditor(p);
    card.querySelector("[data-copy]").onclick = async () => { await post("/api/plans", { ...p, name: p.name + " copy" }); loadPlans(); };
    let armed = 0;
    card.querySelector("[data-del]").onclick = async (e) => {
      if (Date.now() - armed > 3000) { armed = Date.now(); e.target.textContent = "Tap again"; setTimeout(() => (e.target.textContent = "Delete"), 3000); return; }
      await fetch(`/api/plans/${p.id}`, { method: "DELETE" }); loadPlans();
    };
    list.appendChild(card);
  });
}
$("newPlan").onclick = () => openEditor({ name: "", blocks: [newBlock(1)] });

// ---- editor ----
let draft = null;
const newStep = (effort = "base") => ({ effort, measure: "time", value: 60, note: "" });
const newBlock = (n) => ({ name: `Block ${n}`, cap_s: 0, repeat: 1, goal: "", steps: [newStep("base"), newStep("push")], after: [] });

function openEditor(p) {
  draft = JSON.parse(JSON.stringify({ id: p.id, name: p.name, blocks: p.blocks }));
  $("planName").value = draft.name;
  drawEditor();
  $("editor").hidden = false;
}
function closeEditor() { $("editor").hidden = true; $("floatOsk").hidden = true; draft = null; }
$("editorCancel").onclick = closeEditor;
$("planName").addEventListener("input", (e) => { if (draft) draft.name = e.target.value; });
$("editorSave").onclick = async () => {
  const body = { name: draft.name || "Workout", blocks: draft.blocks };
  const r = await fetch(draft.id ? `/api/plans/${draft.id}` : "/api/plans", {
    method: draft.id ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) { $("editorSave").textContent = "Add a step first"; setTimeout(() => ($("editorSave").textContent = "Save"), 2500); return; }
  closeEditor(); loadPlans();
};

const stepValue = (s, dir) => {
  if (s.measure === "time") return Math.max(15, s.value + dir * (s.value >= 300 ? 30 : 15));
  const unit = metric ? 50 : MI_M * 0.05;
  return Math.max(unit, Math.round(s.value / unit + dir) * unit);
};

function stepRow(s, bi, list, si) {
  const opts = (o, cur) => Object.entries(o).map(([k, v]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${v}</option>`).join("");
  const [, color] = EFFORTS[s.effort] || EFFORTS.custom;
  return `<div class="step-row" data-b="${bi}" data-l="${list}" data-s="${si}" style="--c:${color}">
    <select data-f="effort">${opts(Object.fromEntries(Object.entries(EFFORTS).map(([k, v]) => [k, v[0]])), s.effort)}</select>
    <select data-f="measure">${opts({ time: "Time", distance: "Distance", ready: "Until ready" }, s.measure)}</select>
    ${s.measure === "ready" ? `<span class="val muted">Next button</span>`
      : `<button data-v="-1">&minus;</button><b class="val">${fmtTarget(s)}</b><button data-v="1">+</button>`}
    <input data-osk data-f="note" maxlength="100" placeholder="Note (e.g. power walk 5%+)" value="${esc(s.note)}">
    <button data-m="-1" title="Move up">&uarr;</button><button data-m="1" title="Move down">&darr;</button><button data-x class="danger" title="Remove">&times;</button>
  </div>`;
}

function drawEditor() {
  const body = $("editorBody");
  body.innerHTML = draft.blocks.map((b, bi) => `<div class="card block-edit" data-b="${bi}">
    <div class="row">
      <input data-osk data-bf="name" maxlength="30" value="${esc(b.name)}" class="block-name">
      <input data-osk data-bf="goal" maxlength="120" placeholder="Goal (optional)" value="${esc(b.goal)}" class="block-goal">
      <button data-bm="-1">&uarr;</button><button data-bm="1">&darr;</button><button data-bx class="danger">Remove block</button>
    </div>
    <div class="row stepper">
      <span>Rounds</span><button data-r="-1">&minus;</button><b>${b.repeat === 0 ? "until time" : b.repeat}</b><button data-r="1">+</button>
      <span>Time cap</span><button data-cap="-1">&minus;</button><b>${b.cap_s ? fmtDuration(b.cap_s) : "none"}</b><button data-cap="1">+</button>
    </div>
    <div class="list-label">Each round</div>
    ${b.steps.map((s, si) => stepRow(s, bi, "steps", si)).join("")}
    <button class="add" data-add="steps">+ Add step</button>
    <div class="list-label">Then${b.cap_s ? " (after time is called)" : ""}</div>
    ${b.after.map((s, si) => stepRow(s, bi, "after", si)).join("")}
    <button class="add" data-add="after">+ Add step</button>
  </div>`).join("") + `<button class="add wide" id="addBlock">+ Add block</button>`;
  $("addBlock").onclick = () => { draft.blocks.push(newBlock(draft.blocks.length + 1)); drawEditor(); };
}

$("editorBody").addEventListener("click", (e) => {
  const t = e.target.closest("button"); if (!t || !draft) return;
  const bEl = t.closest("[data-b]"), bi = +bEl.dataset.b, b = draft.blocks[bi];
  const row = t.closest(".step-row");
  const move = (arr, i, d) => { const j = i + d; if (j < 0 || j >= arr.length) return; [arr[i], arr[j]] = [arr[j], arr[i]]; };
  if (row) {
    const list = b[row.dataset.l], si = +row.dataset.s, s = list[si];
    if (t.dataset.v) s.value = stepValue(s, +t.dataset.v);
    else if (t.dataset.m) move(list, si, +t.dataset.m);
    else if (t.hasAttribute("data-x")) list.splice(si, 1);
  } else if (t.dataset.add) b[t.dataset.add].push(newStep(t.dataset.add === "after" ? "walk" : "base"));
  else if (t.dataset.r) {
    // 1, 2, 3 ... and below 1 "until time is called" (needs a time cap)
    b.repeat = Math.max(0, Math.min(50, b.repeat + +t.dataset.r));
    if (b.repeat === 0 && !b.cap_s) b.cap_s = 600;
  } else if (t.dataset.cap) {
    b.cap_s = Math.max(0, b.cap_s + +t.dataset.cap * 30);
    if (!b.cap_s && b.repeat === 0) b.repeat = 1;
  } else if (t.dataset.bm) move(draft.blocks, bi, +t.dataset.bm);
  else if (t.hasAttribute("data-bx")) draft.blocks.splice(bi, 1);
  else return;
  drawEditor();
});
$("editorBody").addEventListener("change", (e) => {
  const row = e.target.closest(".step-row"); if (!row || !draft) return;
  const s = draft.blocks[+row.dataset.b][row.dataset.l][+row.dataset.s];
  s[e.target.dataset.f] = e.target.value;
  if (e.target.dataset.f === "measure") s.value = s.measure === "distance" ? (metric ? 400 : MI_M * 0.25) : s.measure === "time" ? 60 : 0;
  drawEditor();
});
$("editorBody").addEventListener("input", (e) => {
  if (!draft) return;
  const t = e.target;
  if (t.dataset.f === "note") {
    const row = t.closest(".step-row");
    draft.blocks[+row.dataset.b][row.dataset.l][+row.dataset.s].note = t.value;
  } else if (t.dataset.bf) draft.blocks[+t.closest("[data-b]").dataset.b][t.dataset.bf] = t.value;
});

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
