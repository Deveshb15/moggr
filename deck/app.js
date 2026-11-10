const $ = (id) => document.getElementById(id);
const CLOCKS = [
  ["Mumbai", "Asia/Kolkata"], ["New York", "America/New_York"],
  ["London", "Europe/London"], ["Dubai", "Asia/Dubai"],
];
const PLAY = "M7 4l13 8-13 8z";
const PAUSE = "M6 4h4v16H6zM14 4h4v16h-4z";

// ---------- clocks ----------
function zoneParts(tz, d) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
    hour: "numeric", minute: "numeric", second: "numeric",
  }).formatToParts(d).map((x) => [x.type, +x.value]));
  return p;
}
export function offsetMinutes(tz, d = new Date()) {
  const p = zoneParts(tz, d);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return Math.round((asUtc - (d.getTime() - d.getMilliseconds())) / 60000);
}
export function relLabel(mins) {
  if (mins === 0) return "+0HRS";
  const s = mins < 0 ? "−" : "+";
  const a = Math.abs(mins);
  return `${s}${Math.floor(a / 60)}:${String(a % 60).padStart(2, "0")}`;
}
const svgNS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent) {
  const e = document.createElementNS(svgNS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
}
function buildClock([city, tz]) {
  const wrap = document.createElement("div");
  wrap.className = "clock";
  const svg = el("svg", { viewBox: "-50 -50 100 100" });
  el("circle", { r: 48, class: "face" }, svg);
  for (let i = 0; i < 12; i++) el("rect", { x: -1.5, y: -44, width: 3, height: i % 3 ? 5 : 8, class: "tick", transform: `rotate(${i * 30})` }, svg);
  const h = el("line", { x1: 0, y1: 6, x2: 0, y2: -24, "stroke-width": 5, class: "hand" }, svg);
  const m = el("line", { x1: 0, y1: 8, x2: 0, y2: -36, "stroke-width": 3.5, class: "hand" }, svg);
  const s = el("line", { x1: 0, y1: 10, x2: 0, y2: -40, "stroke-width": 1.5, class: "sec" }, svg);
  el("circle", { r: 3, fill: "#ff9f0a" }, svg);
  const name = Object.assign(document.createElement("div"), { className: "city", textContent: city });
  const off = Object.assign(document.createElement("div"), { className: "off" });
  wrap.append(svg, name, off);
  $("clocks").append(wrap);
  return { tz, wrap, h, m, s, off };
}
let clocks = [];
const localTz = Intl.DateTimeFormat().resolvedOptions().timeZone;

function tick() {
  const d = new Date();
  $("now").textContent = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  $("date").textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  const localOff = offsetMinutes(localTz, d);
  for (const c of clocks) {
    const p = zoneParts(c.tz, d);
    c.h.setAttribute("transform", `rotate(${(p.hour % 12) * 30 + p.minute / 2})`);
    c.m.setAttribute("transform", `rotate(${p.minute * 6 + p.second / 10})`);
    c.s.setAttribute("transform", `rotate(${p.second * 6})`);
    c.wrap.classList.toggle("night", p.hour < 6 || p.hour >= 18);
    c.off.textContent = relLabel(offsetMinutes(c.tz, d) - localOff);
  }
}

// ---------- api helpers ----------
let toastTimer;
function toast(msg) {
  $("toast").textContent = msg;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 3000);
}
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (r.status === 401) location.reload();
  return r;
}
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

// ---------- weather ----------
async function loadWeather() {
  try {
    const w = await (await api("/api/weather")).json();
    $("weather").classList.toggle("stale", w.stale);
    $("weather").replaceChildren(...w.cities.map((c) => {
      const d = document.createElement("div");
      d.className = "wx";
      d.append(Object.assign(document.createElement("span"), { textContent: c.city }),
        Object.assign(document.createElement("b"), { textContent: `${c.temp}°` }),
        Object.assign(document.createElement("span"), { textContent: `${c.label} · ${c.hi}°/${c.lo}°` }));
      return d;
    }));
  } catch { $("weather").classList.add("stale"); }
}

// ---------- spotify ----------
let np = null, npAt = 0;
async function loadSpotify() {
  if (document.hidden) return;
  try {
    const s = await (await api("/api/spotify")).json();
    $("connect").hidden = s.connected;
    $("player").hidden = !s.connected;
    $("playlists").hidden = !s.connected;
    if (!s.connected) return;
    np = s.now || null;
    npAt = Date.now();
    $("title").textContent = np?.title || "Nothing playing";
    $("artist").textContent = np?.artist || s.error || "Open Spotify on your Mac";
    if (np?.art) { if ($("art").src !== np.art) $("art").src = np.art; } else $("art").removeAttribute("src");
    $("toggle-icon").firstElementChild.setAttribute("d", np?.is_playing ? PAUSE : PLAY);
    if (np?.device?.volume != null && document.activeElement !== $("volume")) $("volume").value = np.device.volume;
    renderProgress();
  } catch {}
}
function renderProgress() {
  if (!np?.duration_ms) return ($("progress").style.width = "0");
  const ms = np.progress_ms + (np.is_playing ? Date.now() - npAt : 0);
  $("progress").style.width = `${Math.min(100, (ms / np.duration_ms) * 100)}%`;
}
async function loadPlaylists() {
  try {
    const { playlists = [] } = await (await api("/api/spotify/playlists")).json();
    $("playlists").replaceChildren(...playlists.map((p) => {
      const b = Object.assign(document.createElement("button"), { className: "pill", textContent: p.name });
      b.onclick = () => spotifyDo("play", { uri: p.uri });
      return b;
    }));
  } catch {}
}
async function spotifyDo(action, body) {
  const r = await post(`/api/spotify/${action}`, body);
  if (!r.ok) toast((await r.json()).error || "Spotify error");
  setTimeout(loadSpotify, 400);
}

// ---------- agent ----------
let current = null;
function addMsg(role, text) {
  const m = Object.assign(document.createElement("div"), { className: `msg ${role}`, textContent: text });
  $("transcript").append(m);
  while ($("transcript").children.length > 50) $("transcript").firstElementChild.remove();
  $("transcript").scrollTop = $("transcript").scrollHeight;
  return m;
}
function connectEvents() {
  const es = new EventSource("/events");
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === "transcript.user") {
      addMsg("user", ev.text);
      current = null;
      $("agent-dot").classList.add("busy");
    } else if (ev.type === "transcript.delta") {
      current ??= addMsg("assistant", "");
      current.textContent += ev.delta;
      $("agent-last").textContent = current.textContent;
      $("transcript").scrollTop = $("transcript").scrollHeight;
    } else if (ev.type === "transcript.done") {
      $("agent-dot").classList.remove("busy");
      if (!current) addMsg("assistant", ev.text);
      $("agent-last").textContent = ev.text || "…";
      current = null;
      setTimeout(loadSpotify, 300); // the agent may have changed playback
    } else if (ev.type === "transcript.error") {
      $("agent-dot").classList.remove("busy");
      addMsg("error", "Hermes didn't answer — try again.");
      current = null;
    }
  };
}
async function ask(e) {
  e.preventDefault();
  const text = $("ask-input").value.trim();
  if (!text) return;
  const r = await post("/api/chat", { text });
  if (r.status === 409) return toast("Hermes is still answering");
  if (r.ok) $("ask-input").value = "";
}

// ---------- keep the screen on ----------
async function wakeLock() {
  try { if (!document.hidden) await navigator.wakeLock?.request("screen"); } catch {}
}

// ---------- boot (skipped when imported by tests) ----------
if (typeof document !== "undefined" && $("clocks")) {
  clocks = CLOCKS.map(buildClock);
  document.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => spotifyDo(b.dataset.act)));
  $("volume").onchange = (e) => spotifyDo("volume", { value: +e.target.value });
  $("agent-open").onclick = () => { $("sheet").hidden = false; $("ask-input").focus(); };
  $("sheet-close").onclick = () => ($("sheet").hidden = true);
  $("ask").onsubmit = ask;
  document.addEventListener("visibilitychange", () => { wakeLock(); loadSpotify(); });
  tick(); setInterval(tick, 1000);
  setInterval(renderProgress, 1000);
  loadWeather(); setInterval(loadWeather, 10 * 60 * 1000);
  loadSpotify(); setInterval(loadSpotify, 3000);
  loadPlaylists(); setInterval(loadPlaylists, 10 * 60 * 1000);
  connectEvents();
  wakeLock();
  navigator.serviceWorker?.register("/sw.js");
}
