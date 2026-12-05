"""Write boca_grande_flow_map.html (in OUT): depth map with separate, switchable layers for tidal flow.

Needs tides.json, flow_field.json, depth_overlay.png and depth_overlay.json in OUT, written by tide_data.py and flow_field.py.
Layers: Depth (ft), Water flow (animated particles), Current speed (kt), NOAA station. A time slider drives the tide.
"""
import base64
import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = r"C:\QGIS\Projects\BocaGrandDepth"          # the project folder used by the other scripts
HERE = Path(OUT)
tides = json.load(open(HERE / "tides.json"))
field = json.load(open(HERE / "flow_field.json"))
dov = json.load(open(HERE / "depth_overlay.json"))
png = base64.b64encode((HERE / "depth_overlay.png").read_bytes()).decode()
now = dt.datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M")

DATA = {
    "station": {k: tides[k] for k in ("name", "lat", "lon", "flood_dir", "ebb_dir", "flood_kt_strong", "ebb_kt_strong")},
    "events": tides["events"],
    "now": now,
    "field": field,
    "depth": dov,
}

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Boca Grande Pass: depth and tidal flow</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500;600&display=swap">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
<style>
  html, body { height: 100%; margin: 0; font-family: 'Inter Tight', 'Helvetica Neue', Arial, sans-serif; letter-spacing: -0.01em; background: #0b1a2a; }
  #map { height: 100%; }
  .panel { background: rgba(247,247,247,0.96); border: 1px solid #d5d5d5; border-radius: 6px; padding: 12px 14px;
           box-shadow: 0 6px 20px rgba(0,0,0,0.25); color: #2b2b2b; }
  #time { position: absolute; left: 12px; bottom: 28px; z-index: 1000; width: 330px; }
  #time h3 { margin: 0 0 6px; font-size: 14px; font-weight: 500; }
  #clock { font-size: 20px; font-weight: 400; margin: 2px 0 8px; }
  #readout { font-size: 14px; margin-bottom: 8px; }
  #phase { display: inline-block; padding: 2px 9px; border-radius: 999px; color: #fff; font-size: 13px; margin-left: 6px; }
  #slider { width: 100%; }
  .row { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
  button { font: inherit; font-size: 13px; padding: 5px 14px; border: 1px solid #d5d5d5; background: #fff; border-radius: 999px; cursor: pointer; color: #2b2b2b; }
  button:hover { border-color: #2b2b2b; }
  #legend { position: absolute; right: 12px; bottom: 28px; z-index: 1000; font-size: 13px; width: 230px; }
  #legend .bar { height: 12px; border-radius: 6px; margin: 6px 0 2px; background: linear-gradient(90deg,#9be7ff,#ffe66d,#ff9f43,#ff4d4d); }
  #legend .ticks { display: flex; justify-content: space-between; font-size: 12px; color: #666; }
  #note { font-size: 11.5px; color: #666; margin-top: 8px; line-height: 1.35; }
  .leaflet-control-layers, .leaflet-container { font-family: 'Inter Tight', 'Helvetica Neue', Arial, sans-serif; }
  @media (max-width: 700px) { #legend { display: none; } #time { width: calc(100% - 24px); box-sizing: border-box; } }
  #flow-canvas { position: absolute; left: 0; top: 0; z-index: 450; pointer-events: none; }
</style>
</head>
<body>
<div id="map"></div>
<div id="time" class="panel">
  <h3>TIDAL CURRENT, BOCA GRANDE PASS</h3>
  <div id="clock"></div>
  <div id="readout"></div>
  <input id="slider" type="range" min="0" max="1000" value="0">
  <div class="row">
    <button id="play">Pause</button>
    <button id="now">Now</button>
    <button id="pf">Peak flood</button>
    <button id="pe">Peak ebb</button>
  </div>
</div>
<div id="legend" class="panel">
  <b>Current speed</b>
  <div class="bar"></div>
  <div class="ticks"><span>0</span><span>1</span><span>2</span><span>3+ kt</span></div>
  <div id="note">Flow pattern is modeled from the depth grid and scaled to NOAA predictions at station ACT8316. It is a planning estimate, not for navigation.</div>
</div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<script>
const D = __DATA__;
const DEPTH_PNG = "data:image/png;base64,__PNG__";

// ------------------------------------------------------------ map and basemaps
const map = L.map('map', {zoomControl: true, preferCanvas: true}).setView([D.station.lat + 0.01, D.station.lon + 0.02], 12);
const dark = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}', {attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors', maxZoom: 16, maxNativeZoom: 16});
const light = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}', {attribution: 'Esri, HERE, Garmin, OpenStreetMap contributors', maxZoom: 16, maxNativeZoom: 16});
const sat = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {attribution: 'Esri, Maxar, Earthstar Geographics', maxZoom: 18});
dark.addTo(map);

const F = D.field;
const fnx = F.nx, fny = F.ny, fstep = F.step;
const fwest = F.west, fnorth = F.north;
const feast = fwest + fnx * fstep, fsouth = fnorth - fny * fstep;
const U = Float32Array.from(F.u), V = Float32Array.from(F.v);

const depthLayer = L.imageOverlay(DEPTH_PNG, [[D.depth.south, D.depth.west], [D.depth.north, D.depth.east]], {opacity: 0.78});

// ------------------------------------------------------------ tide clock from NOAA max and slack events
const ev = D.events.map(e => ({t: Date.parse(e[0].replace(' ', 'T') + ':00Z'), type: e[1], v: e[2]}));
const t0 = ev[0].t, t1 = ev[ev.length - 1].t;
function stationV(t) {
  if (t <= ev[0].t) return ev[0].v;
  for (let i = 0; i < ev.length - 1; i++) {
    if (t <= ev[i + 1].t) {
      const f = (t - ev[i].t) / (ev[i + 1].t - ev[i].t);
      return ev[i].v + (ev[i + 1].v - ev[i].v) * (1 - Math.cos(Math.PI * f)) / 2;
    }
  }
  return ev[ev.length - 1].v;
}
const REF = D.station.flood_kt_strong;
let curT = Date.parse(D.now.replace(' ', 'T') + ':00Z');
if (curT < t0 || curT > t1) curT = t0;
const FLOOR = 0.5;
let scale = 0, dscale = 0;

const $ = id => document.getElementById(id);
function fmt(t) {
  const d = new Date(t);
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  let h = d.getUTCHours(), m = d.getUTCMinutes(), ap = h >= 12 ? 'PM' : 'AM';
  h = h % 12 || 12;
  return days[d.getUTCDay()] + ' ' + (d.getUTCMonth() + 1) + '/' + d.getUTCDate() + '  ' + h + ':' + String(m).padStart(2, '0') + ' ' + ap;
}
function updateClock() {
  const v = stationV(curT);
  scale = v / REF;
  let sign = Math.abs(v) >= 0.02 ? Math.sign(v) : 0;
  if (!sign) { sign = 1; for (const e of ev) if (e.t > curT && e.type !== 'slack') { sign = e.type === 'ebb' ? -1 : 1; break; } }
  dscale = sign * Math.max(Math.abs(scale), FLOOR);
  $('clock').textContent = fmt(curT);
  const a = Math.abs(v);
  let phase = a < 0.15 ? 'Slack' : (v > 0 ? 'Flood' : 'Ebb');
  const col = phase === 'Flood' ? '#1f7a4d' : phase === 'Ebb' ? '#b5481f' : '#6b6b6b';
  const dir = v >= 0 ? D.station.flood_dir : D.station.ebb_dir;
  $('readout').innerHTML = 'Pass current <b>' + a.toFixed(1) + ' kt</b>' + (a >= 0.15 ? ' toward ' + dir + '&deg;' : '') + '<span id="phase" style="background:' + col + '">' + phase + '</span>' + (Math.abs(scale) < FLOOR ? '<br><small>Streaks run at a minimum speed so the pattern stays visible.</small>' : '');
  $('slider').value = Math.round((curT - t0) / (t1 - t0) * 1000);
  if (speedLayer._map) drawSpeed();
}
$('slider').addEventListener('input', e => { curT = t0 + (t1 - t0) * e.target.value / 1000; updateClock(); clearFlow(); });
let playing = true;
$('play').onclick = () => { playing = !playing; $('play').textContent = playing ? 'Pause' : 'Play'; };
$('now').onclick = () => { curT = Date.parse(D.now.replace(' ', 'T') + ':00Z'); if (curT < t0 || curT > t1) curT = t0; updateClock(); clearFlow(); };
function jump(sign) {
  let best = null;
  for (const e of ev) if (Math.sign(e.v) === sign && (best === null || Math.abs(e.v) > Math.abs(best.v)) && e.t >= curT - 3 * 3600e3) { best = e; break; }
  if (!best) best = ev.filter(e => Math.sign(e.v) === sign).sort((a, b) => Math.abs(b.v) - Math.abs(a.v))[0];
  curT = best.t; updateClock(); clearFlow();
}
$('pf').onclick = () => jump(1);
$('pe').onclick = () => jump(-1);

// ------------------------------------------------------------ speed colors
const RAMP = [[0, [155, 231, 255]], [1, [255, 230, 109]], [2, [255, 159, 67]], [3, [255, 77, 77]]];
function rampColor(s) {
  s = Math.min(Math.max(s, 0), 3);
  for (let i = 0; i < RAMP.length - 1; i++) {
    if (s <= RAMP[i + 1][0]) {
      const f = (s - RAMP[i][0]) / (RAMP[i + 1][0] - RAMP[i][0]);
      return RAMP[i][1].map((c, k) => Math.round(c + (RAMP[i + 1][1][k] - c) * f));
    }
  }
  return RAMP[RAMP.length - 1][1];
}

// ------------------------------------------------------------ grid sampling (row 0 is north)
function sample(lon, lat, out) {
  const fx = (lon - fwest) / fstep - 0.5, fy = (fnorth - lat) / fstep - 0.5;
  if (fx < 0 || fy < 0 || fx >= fnx - 1 || fy >= fny - 1) { out[0] = 0; out[1] = 0; return false; }
  const x0 = Math.floor(fx), y0 = Math.floor(fy), ax = fx - x0, ay = fy - y0;
  const i00 = y0 * fnx + x0, i10 = i00 + 1, i01 = i00 + fnx, i11 = i01 + 1;
  out[0] = (U[i00] * (1 - ax) + U[i10] * ax) * (1 - ay) + (U[i01] * (1 - ax) + U[i11] * ax) * ay;
  out[1] = (V[i00] * (1 - ax) + V[i10] * ax) * (1 - ay) + (V[i01] * (1 - ax) + V[i11] * ax) * ay;
  return true;
}
const water = [];
for (let j = 0; j < fny; j++) for (let i = 0; i < fnx; i++) if (Math.hypot(U[j * fnx + i], V[j * fnx + i]) > 0.04) water.push([i, j]);

// ------------------------------------------------------------ speed overlay (separate layer)
const sc = document.createElement('canvas'); sc.width = fnx; sc.height = fny;
const speedLayer = L.imageOverlay('', [[fsouth, fwest], [fnorth, feast]], {opacity: 0.85});
function drawSpeed() {
  const ctx = sc.getContext('2d'), im = ctx.createImageData(fnx, fny);
  for (let k = 0; k < fnx * fny; k++) {
    const s = Math.hypot(U[k], V[k]) * Math.abs(scale);
    if (Math.hypot(U[k], V[k]) < 0.02) { im.data[k * 4 + 3] = 0; continue; }
    const c = rampColor(s);
    im.data[k * 4] = c[0]; im.data[k * 4 + 1] = c[1]; im.data[k * 4 + 2] = c[2];
    im.data[k * 4 + 3] = Math.min(255, 70 + s * 110);
  }
  ctx.putImageData(im, 0, 0);
  speedLayer.setUrl(sc.toDataURL());
}
speedLayer.on('add', drawSpeed);

// ------------------------------------------------------------ animated particles (separate layer)
const cv = document.createElement('canvas'); cv.id = 'flow-canvas';
const ctx = cv.getContext('2d');
let running = false, parts = [];
const NP = 6500, tmp = [0, 0];
function resize() { const s = map.getSize(); cv.width = s.x; cv.height = s.y; clearFlow(); }
function clearFlow() { ctx.clearRect(0, 0, cv.width, cv.height); }
function spawn(p) {
  const w = water[Math.floor(Math.random() * water.length)];
  p.lon = fwest + (w[0] + Math.random()) * fstep; p.lat = fnorth - (w[1] + Math.random()) * fstep;
  p.age = Math.floor(Math.random() * 90);
  p.life = 70 + Math.floor(Math.random() * 90);
}
for (let i = 0; i < NP; i++) { const p = {}; spawn(p); parts.push(p); }
let lastT = 0;
function frame(ts) {
  if (!running) return;
  requestAnimationFrame(frame);
  if (playing) { curT += (ts - lastT) * 60; if (curT > t1) curT = t0; if (Math.floor(ts / 400) !== Math.floor(lastT / 400)) updateClock(); }
  lastT = ts;
  const b = map.getBounds();
  ctx.globalCompositeOperation = 'destination-out';
  ctx.fillStyle = 'rgba(0,0,0,0.07)';
  ctx.fillRect(0, 0, cv.width, cv.height);
  ctx.globalCompositeOperation = 'source-over';
  ctx.lineWidth = 1.6; ctx.lineCap = 'round';
  const mpp = 156543.03 * Math.cos(D.station.lat * Math.PI / 180) / Math.pow(2, map.getZoom());
  const pxPerKt = 1.15;
  for (const p of parts) {
    const ok = sample(p.lon, p.lat, tmp);
    const u = tmp[0] * dscale, v = tmp[1] * dscale, sp = Math.hypot(u, v);
    if (!ok || sp < 0.03 || ++p.age > p.life) { spawn(p); continue; }
    const a = map.latLngToContainerPoint([p.lat, p.lon]);
    // step in pixels: constant visual speed per knot at any zoom
    const dxp = u * pxPerKt, dyp = -v * pxPerKt;
    const m2 = mpp * 1;
    p.lon += dxp * mpp / (111320 * Math.cos(p.lat * Math.PI / 180));
    p.lat += -dyp * mpp / 110574;
    const bp = map.latLngToContainerPoint([p.lat, p.lon]);
    if (!b.contains([p.lat, p.lon])) { spawn(p); continue; }
    const c = rampColor(sp);
    ctx.strokeStyle = 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',0.9)';
    ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(bp.x, bp.y); ctx.stroke();
  }
}
const flowLayer = new (L.Layer.extend({
  onAdd: function (m) { m.getContainer().appendChild(cv); resize(); running = true; lastT = performance.now(); requestAnimationFrame(frame); m.on('resize', resize); m.on('movestart zoomstart', clearFlow); m.on('moveend zoomend', clearFlow); },
  onRemove: function (m) { running = false; cv.remove(); m.off('resize', resize); m.off('movestart zoomstart', clearFlow); m.off('moveend zoomend', clearFlow); }
}))();

// ------------------------------------------------------------ NOAA station
const icon = L.divIcon({className: '', html: '<div style="width:16px;height:16px;border-radius:50%;background:#fff;border:3px solid #d1451f;box-shadow:0 0 0 3px rgba(209,69,31,0.3)"></div>', iconSize: [16, 16], iconAnchor: [8, 8]});
const stationLayer = L.marker([D.station.lat, D.station.lon], {icon}).bindPopup(
  '<b>NOAA ACT8316</b><br>' + D.station.name + '<br>Typical strong flood ' + D.station.flood_kt_strong + ' kt toward ' + D.station.flood_dir +
  '&deg;<br>Typical strong ebb ' + D.station.ebb_kt_strong + ' kt toward ' + D.station.ebb_dir + '&deg;');

L.control.layers({'Dark': dark, 'Light': light, 'Satellite': sat},
  {'Depth (ft)': depthLayer, 'Water flow (animated)': flowLayer, 'Current speed (kt)': speedLayer, 'NOAA current station': stationLayer},
  {collapsed: false}).addTo(map);
depthLayer.addTo(map); flowLayer.addTo(map); stationLayer.addTo(map);
L.control.scale({imperial: true}).addTo(map);
updateClock();
</script>
</body>
</html>
"""
html = HTML.replace("__DATA__", json.dumps(DATA, separators=(",", ":"))).replace("__PNG__", png)
(HERE / "boca_grande_flow_map.html").write_text(html, encoding="utf-8")
print("wrote", len(html) // 1024, "KB")
