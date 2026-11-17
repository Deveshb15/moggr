// One place that polls the server and holds shared state, so the dock and apps never double-poll.
import { control as focusControl } from "./apps/focus.js";
import { startPresence } from "./lib/presence.js";
import { APP_NAMES } from "./lib/route.js";
import { asleep } from "./lib/time.js";
import { TUNE, createVoice } from "./lib/voice.js";

export const state = {
  spotify: null,        // { connected, now, error, kind, retry_after }
  spotifyAt: 0,         // when progress was last known (a poll, or a tap shown on screen at once)
  spotifyOkAt: 0,       // when the server last actually answered: what "offline" is measured from
  spotifyFails: 0,      // polls in a row that got no answer at all
  playlists: [],
  recent: [],           // Spotify songs that played on the Mac (the helper), for the shelf when playlists can't load
  weather: null,        // { cities, stale }
  transcript: [],       // [{ role, text }]
  busy: false,
  voice: { state: "idle", caption: "", heard: "" },
  notice: null,         // the latest desk notification on screen: { id, at, title, body, speak, say }
  asleep: false,        // Sleep: black screen, no wake word, no polling, until a tap wakes it
  battery: null,        // { level: 0..1, charging } from the WebView's battery API
  match: null,          // the one big live match from the server's scores watcher: { sport, eyebrow, teams, headline? }
  meeting: null,        // the next calendar event { title, start } (server's calendar watcher, once Google is connected)
};
const subs = new Set();
const emit = () => subs.forEach((fn) => fn(state));

/** Subscribe to state changes; returns an unsubscribe function. Calls fn immediately. */
export function subscribe(fn) {
  subs.add(fn);
  fn(state);
  return () => subs.delete(fn);
}

export const native = typeof window !== "undefined" ? window.MoggrAndroid : undefined;

let toastTimer;
export function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 3000);
}

export async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (r.status === 401) location.reload();
  return r;
}
export const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) });

/** Every 2 s, so changes made elsewhere show at once; with no Spotify account linked there's nothing to watch.
 *  While the event stream is up the server pushes every change itself, so this is only a 30 s safety net
 *  (each poll wakes the phone's Wi-Fi). Spotify saying "slow down" waits as long as it asks (up to 5 min);
 *  no answer at all backs off 2→4→8…30 s. */
export function spotifyDelay(s, fails = 0, pushed = false) {
  if (fails > 0) return Math.min(30_000, 2_000 * 2 ** (fails - 1));
  if (s && !s.connected) return 60_000;
  if (s?.kind === "rate_limited") return Math.min(300, Math.max(1, s.retry_after || 30)) * 1000;
  return pushed ? 30_000 : 2_000;
}

export const OFFLINE_MS = 10_000;
const clock = (t) => new Date(t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

/** What Music and Home should show for Spotify right now: one place for every state and its wording.
 *  state: connect | reconnect | busy | no_device | error | offline | playing | idle (pure; tested).
 *  Offline needs a poll that actually failed: waiting out a rate limit or waking from hidden isn't offline. */
export function spotifyView(s, okAt, fails = 0, now = Date.now()) {
  if (s && !s.connected) return { state: "connect", message: "Log in once to play music on your Mac.", action: null };
  if (fails > 0 && okAt && now - okAt > OFFLINE_MS) return { state: "offline", message: `No connection since ${clock(okAt)}.`, action: null };
  const kind = s?.kind;
  if (kind === "expired" || kind === "scope") return { state: "reconnect", message: s.error || "Reconnect Spotify", action: "reconnect" };
  if (kind === "rate_limited") return { state: "busy", message: "Spotify is busy. Trying again shortly.", action: null };
  if (kind === "no_device") return { state: "no_device", message: "Open Spotify on the Mac or a speaker.", action: null };
  if (kind) return { state: "error", message: s.error || "Spotify error", action: null };
  return s?.now?.title ? { state: "playing", message: "", action: null } : { state: "idle", message: "", action: null };
}

let holdUntil = 0, endTimer, pollTimer, pollSeq = 0, rateUntil = 0, lastUri, pushed = false;
/** Poll Spotify. Right after a tap, keep the optimistic play/pause: Spotify can report the old state for ~1-2 s. */
export async function refreshSpotify() {
  clearTimeout(pollTimer);
  if (document.hidden || state.asleep) return; // visibilitychange / waking starts polling again
  if (Date.now() < rateUntil) { pollTimer = setTimeout(refreshSpotify, rateUntil - Date.now()); return; }
  const seq = ++pollSeq;
  try {
    const fresh = await (await api("/api/spotify", { signal: AbortSignal.timeout?.(8000) })).json(); // a dead network fails fast
    if (seq !== pollSeq) return; // a newer refresh started meanwhile: its answer wins, and it schedules the next poll
    applySpotify(fresh);
  } catch {
    if (seq !== pollSeq) return;
    state.spotifyFails++;
    emit(); // so the screen can say "Offline" instead of showing the last song forever
  }
  if (seq !== pollSeq || document.hidden || state.asleep) return;
  schedulePoll();
}

function schedulePoll() {
  clearTimeout(pollTimer);
  pollTimer = setTimeout(refreshSpotify, spotifyDelay(state.spotify, state.spotifyFails, pushed));
}

/** A Spotify state the server pushed over /events: same as a poll's answer, and it resets the safety-net poll. */
function spotifyPushed(fresh) {
  ++pollSeq; // an older poll still in flight mustn't overwrite this
  applySpotify(fresh);
  if (!document.hidden && !state.asleep) schedulePoll();
}

function applySpotify(fresh) {
  const mine = state.spotify?.now;
  if (Date.now() < holdUntil && mine && fresh.now) {
    fresh.now.is_playing = mine.is_playing;
    if (fresh.now.title === mine.title) fresh.now.progress_ms = progressMs();
  }
  // An error with the music still on: keep the last song on screen, frozen, under the error banner.
  if (fresh.kind && fresh.kind !== "no_device" && !fresh.now && mine) fresh.now = { ...mine, stale: true };
  if (fresh.kind === "rate_limited") rateUntil = Date.now() + spotifyDelay(fresh);
  state.spotify = fresh;
  state.spotifyAt = state.spotifyOkAt = Date.now();
  state.spotifyFails = 0;
  if (fresh.now?.uri !== lastUri && !fresh.now?.stale) { lastUri = fresh.now?.uri; refreshRecent(); }
  emit();
  // Refresh the moment the song should end, so the next one shows up without waiting for a poll.
  const np = fresh.now;
  clearTimeout(endTimer);
  if (np?.is_playing && np.duration_ms) endTimer = setTimeout(refreshSpotify, Math.max(500, np.duration_ms - np.progress_ms + 400));
}

async function refreshRecent() {
  try {
    state.recent = (await (await api("/api/mac/recent")).json()).items || [];
    emit();
  } catch {}
}

export async function refreshPlaylists() {
  if (document.hidden && state.playlists.length) return; // the next refresh can wait for the next one
  try {
    state.playlists = (await (await api("/api/spotify/playlists")).json()).playlists || [];
    emit();
  } catch {}
}

/** Distance in km between two {lat, lon}. */
export function km(a, b) {
  const r = Math.PI / 180, dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
  const x = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
}

/** Whether the phone's fix is worth telling the server: the first one, a move of 2 km or more, or a new place name. */
export function shouldSendHere(sent, fix) {
  return !!fix && (!sent || sent.name !== fix.name || km(sent, fix) >= 2);
}

let sentHere = null; // the last fix the server took
async function sendHere() {
  let fix = null;
  try { fix = JSON.parse(native?.location?.() || "null"); } catch {}
  if (!shouldSendHere(sentHere, fix)) return;
  try {
    if ((await post("/api/location", { lat: fix.lat, lon: fix.lon, name: fix.name || "" })).ok) sentHere = fix;
  } catch {} // the weather still refreshes; the next refresh tries again
}

export async function refreshWeather() {
  if (document.hidden && state.weather) return; // refreshed again when you come back
  await sendHere(); // first, so the weather that follows is for where the phone is
  try {
    state.weather = await (await api("/api/weather")).json();
  } catch {
    state.weather = { ...(state.weather || { cities: [] }), stale: true };
  }
  emit();
}

/** Apply a control on screen first (optimistic), then tell Spotify; a failure snaps back to the real state. */
export function optimistic(np, action, body = {}, now = Date.now()) {
  if (!np) return action;
  if (action === "toggle") action = np.is_playing ? "pause" : "play"; // explicit: saves the server a lookup
  if (action === "play" || action === "pause") {
    np.progress_ms = progressMs(now); // freeze or resume the bar where it is
    np.is_playing = action === "play" || !!body.uri;
  } else if (action === "next" || action === "previous") np.progress_ms = 0;
  else if (action === "volume" && np.device) np.device.volume = body.value;
  else if (action === "shuffle") np.shuffle = !!body.value;
  else if (action === "seek") np.progress_ms = Math.max(0, Math.min(body.value, np.duration_ms || body.value));
  else if (action === "repeat") np.repeat = body.value;
  else if (action === "transfer") np.device = { ...np.device, name: body.name };
  if (action === "play" && body.title) Object.assign(np, { title: body.title, artist: body.artist || "", art: body.art || np.art, progress_ms: 0 });
  return action;
}

/** Returns whether Spotify took it, so a panel can stay open on failure. */
export async function spotifyDo(action, body) {
  native?.haptic();
  if (state.spotify?.now) {
    action = optimistic(state.spotify.now, action, body);
    state.spotifyAt = Date.now();
    holdUntil = Date.now() + 2500;
    emit();
  }
  let ok = false;
  try {
    const r = await post(`/api/spotify/${action}`, body);
    ok = r.ok;
    if (!ok) { holdUntil = 0; toast((await r.json().catch(() => ({}))).error || "Spotify error"); }
  } catch { holdUntil = 0; toast("Can't reach the server"); }
  refreshSpotify();
  setTimeout(refreshSpotify, 1200); // a new track's title and art arrive a moment later
  return ok;
}

/** Current playback position, interpolated between polls. */
export function progressMs(now = Date.now()) {
  const np = state.spotify?.now;
  if (!np?.duration_ms) return 0;
  const live = np.is_playing && !np.stale && !(state.spotifyFails && now - state.spotifyOkAt > OFFLINE_MS); // frozen offline
  return Math.min(np.duration_ms, np.progress_ms + (live ? now - state.spotifyAt : 0));
}

/** Voice turns with Zoro. talk() is wired to the orb (and later the "Zoro" wake word). */
/** Voice timing lines go to the phone's log (adb logcat -s moggr), next to the wake word's own. */
const vlog = (m) => (native?.log ? native.log(m) : console.info("moggr " + m));

export const voice = createVoice({
  post: (p, b) => post(p, b),
  log: vlog,
  native,
  onState: (v) => {
    if (v.state === "listening") setAsleep(false);
    state.voice = { ...state.voice, ...v };
    // The "Zoro" listener gives up the mic while the web mic records. With barge-in (TUNE.barge, until measured on the
    // phone) it also listens while Zoro talks or thinks, for "stop Zoro" and "Hey Zoro".
    const busy = v.state === "speaking" || v.state === "thinking";
    if (TUNE.barge && native?.listenBusy) native.listenBusy(v.state === "idle" || busy, busy);
    else native?.listen?.(v.state === "idle");
    emit();
  },
});

export async function ask(text) {
  const r = await post("/api/chat", { text });
  if (r.status === 409) toast("Zoro is still answering");
  return r.ok;
}

function push(role, text) {
  state.transcript.push({ role, text });
  if (state.transcript.length > 50) state.transcript.shift();
}

// ponytail: 280 mA is the deck's measured draw (2026-11-13: Home, screen on, dim auto-brightness); re-measure after big changes.
export const DECK_MA = 280, BATTERY_MAH = 6000;
export const hoursLeft = (level) => Math.max(0, Math.round((level * BATTERY_MAH) / DECK_MA));
/** "64% · ~13 h", or "64% · charging" while plugged in. */
/** Home's next-meeting line: "In 25 min · Standup", "Now · Standup", or "3:00 PM · Standup" when it's over an hour off. */
export function meetingLabel(m, now = Date.now(), tz) {
  if (!m) return "";
  const mins = Math.ceil((Date.parse(m.start) - now) / 60000);
  const when = mins <= 0 ? "Now" : mins < 60 ? `In ${mins} min`
    : new Date(m.start).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", timeZone: tz });
  return `${when} · ${m.title}`;
}

/** Mac players other than Spotify (from the Mac helper): a short app name for the subtitle. */
const PLAYERS = { "com.brave.Browser": "Brave", "com.google.Chrome": "Chrome", "com.apple.Safari": "Safari",
  "org.mozilla.firefox": "Firefox", "company.thebrowser.Browser": "Arc", "com.apple.Music": "Music",
  "com.netflix.Netflix": "Netflix", "com.apple.TV": "TV", "com.apple.podcasts": "Podcasts" };
export const isSpotify = (np) => !np?.app || np.app === "com.spotify.client";
/** The Mac app that's playing: "Spotify", "Brave", … ("Mac" for one we don't know). */
export const playerApp = (np) => (isSpotify(np) ? "Spotify" : PLAYERS[np.app] || "Mac");
/** "Artist", or "Artist · Brave" when another app on the Mac is playing. */
export const playerLine = (np) => (isSpotify(np) ? np?.artist || ""
  : [np.artist, playerApp(np)].filter(Boolean).join(" · "));
/** How to show what's playing: its artwork; a brand card when a site plays without artwork of its own (Netflix in a
 *  browser: the browser fills in its own icon, so a browser's art with no artist isn't the show's); else a letter. */
export function artMode(np) {
  if (!np?.title) return "letter";
  if (np.brand && !isSpotify(np) && !np.artist) return "brand";
  return np.art ? "art" : np.brand ? "brand" : "letter";
}

/** What the music shelf shows: Spotify's playlists, else the Spotify songs that played on the Mac, else nothing. */
export const shelfItems = (s) => (s.playlists?.length ? { label: "Playlists", items: s.playlists }
  : s.recent?.length ? { label: "Recent", items: s.recent } : { label: "", items: [] });

export const batteryLabel = (b) => (!b ? "" : `${Math.round(b.level * 100)}% · ` + (b.charging ? "charging" : `~${hoursLeft(b.level)} h`));
/** One warning per discharge, at 20% then 10%: the threshold just crossed, else null. Plugging in re-arms both. */
export function batteryWarning(b, warned) {
  if (!b || b.charging) { warned.clear(); return null; }
  const pct = Math.round(b.level * 100);
  const t = pct <= 10 ? 10 : pct <= 20 ? 20 : null;
  if (t === null || warned.has(t)) return null;
  warned.add(t).add(20); // reaching 10% first never also warns about 20%
  return t;
}

/** Desk notifications (reminders, briefings) are read aloud except while Devesh sleeps (3 am to 9 am). */
export const isQuiet = asleep;

/** A notification replayed after a reconnect only shows if it's recent and wasn't dismissed. */
export const shouldShow = (n, dismissed, nowSec = Date.now() / 1000) =>
  !dismissed.includes(n.id) && (!n.replay || nowSec - n.at < 15 * 60);
/** A live notice is read aloud outside quiet hours; a present_only one (a code build's news) only while you're here. */
export const shouldSpeak = (n, hour, away) => !!n.speak && !n.replay && !isQuiet(hour) && !(n.present_only && away);
let away = false; // presence: nobody seen at the desk for a few minutes

const DISMISSED = "moggr.dismissed";
const dismissedIds = () => { try { return JSON.parse(localStorage.getItem(DISMISSED)) || []; } catch { return []; } };
export function dismissNotice() {
  if (!state.notice) return;
  try { localStorage.setItem(DISMISSED, JSON.stringify([state.notice.id, ...dismissedIds()].slice(0, 40))); } catch {}
  state.notice = null;
  emit();
}

/** Sleep blacks the screen (the phone then times it out) and the phone stops listening for "Hey Zoro". */
export function setAsleep(on) {
  native?.screen?.(on ? "sleep" : "awake");
  if (state.asleep === on) return;
  state.asleep = on;
  if (!on) { refreshSpotify(); expireNotice(); } // a notice that waited through Sleep gets its few seconds now
  emit();
}

const NOTICE_MS = 4000; // a notice clears itself after this long on an awake screen
let noticeTimer;
function expireNotice() {
  clearTimeout(noticeTimer);
  const n = state.notice;
  if (n) noticeTimer = setTimeout(() => { if (state.notice === n) dismissNotice(); }, NOTICE_MS);
}

function showNotice(n) {
  if (!shouldShow(n, dismissedIds())) return;
  if (state.asleep) { state.notice = n; return emit(); } // asleep: waiting on screen when you wake it, silently
  if (!n.replay && !isQuiet(new Date().getHours())) setAsleep(false);
  state.notice = n;
  emit();
  expireNotice();
  if (!(n.present_only && away)) native?.haptic();
  if (shouldSpeak(n, new Date().getHours(), away)) voice.announce(n.say?.length ? n.say : [n.title]);
}

/** Deck actions sent by the server: voice commands and Zoro's deck tools both arrive here. */
export function runCommand(cmd, nav = (app) => (location.hash = `#/${app}`)) {
  if (cmd.action === "open" && APP_NAMES.includes(cmd.app)) nav(cmd.app);
  else if (cmd.action === "focus") {
    focusControl(cmd.op, cmd.minutes);
    if (cmd.op === "start") nav("focus");
  }
}

const warned = new Set();
let sentBattery = "";
const sendBattery = () => {
  const b = state.battery;
  if (b) post("/api/battery", { level: b.level, charging: b.charging, hours: hoursLeft(b.level) }).catch(() => {});
};

/** The battery, from the WebView's own API: no polling, it fires only when the level or charging changes.
 *  Events that happen while the page isn't running are lost, so it's re-read when the deck comes back. */
async function startBattery() {
  const b = await navigator.getBattery?.().catch(() => null);
  if (!b) return;
  const update = () => {
    state.battery = { level: b.level, charging: b.charging };
    const key = `${Math.round(b.level * 100)}:${b.charging}`;
    if (key !== sentBattery) { sentBattery = key; sendBattery(); } // so Zoro can answer "how's the battery?"
    const low = batteryWarning(state.battery, warned);
    if (low) showNotice({ id: `battery-${low}-${Date.now()}`, at: Math.floor(Date.now() / 1000), title: `Battery ${Math.round(b.level * 100)}%`,
                          body: "Plug the deck in.", speak: true });
    emit();
  };
  b.onlevelchange = b.onchargingchange = update;
  document.addEventListener("visibilitychange", () => document.hidden || update());
  update();
}

function connectEvents() {
  const es = new EventSource("/events");
  es.onopen = () => {
    sendBattery(); // the server forgets it on a restart
    pushed = true; // the server pushes Spotify changes now: resync, then poll only as a safety net
    refreshSpotify();
  };
  es.onerror = () => { // it reconnects by itself; poll every 2 s meanwhile
    pushed = false;
    if (!document.hidden && !state.asleep) schedulePoll();
  };
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    if (ev.type === "transcript.user") {
      push("user", ev.text);
      state.busy = true;
    } else if (ev.type === "transcript.delta") {
      const last = state.transcript.at(-1);
      if (last?.role === "assistant" && state.busy) last.text += ev.delta;
      else push("assistant", ev.delta);
    } else if (ev.type === "transcript.done") {
      state.busy = false;
      if (state.transcript.at(-1)?.role !== "assistant") push("assistant", ev.text);
      setTimeout(refreshSpotify, 1500); // the agent may have changed playback (one look; the Mac helper pushes anyway)
    } else if (ev.type === "transcript.error") {
      state.busy = false;
      push("error", "Zoro didn't answer. Try again.");
    } else if (ev.type === "deck.command") {
      return runCommand(ev);
    } else if (ev.type === "notify") {
      return showNotice(ev);
    } else if (ev.type === "score") {
      state.match = ev.match || null;
    } else if (ev.type === "calendar.next") {
      state.meeting = ev.start ? { title: ev.title, start: ev.start } : null;
    } else if (ev.type === "spotify") {
      const { type, ...fresh } = ev;
      return spotifyPushed(fresh);
    } else return;
    emit();
  };
}

/** A notice made on the phone itself (no server event), shown and spoken like the server's. */
export function localNotice(title, body = "") {
  showNotice({ id: `local-${Date.now()}`, at: Math.round(Date.now() / 1000), title, body, speak: true,
    say: [`${title}.`, ...(body ? [body] : [])] });
}

export function start() {
  if (TUNE.gate) native?.tune?.(JSON.stringify(TUNE.gate)); // calibration: the wake word's gate lives natively
  refreshSpotify();
  refreshPlaylists(); setInterval(refreshPlaylists, 10 * 60 * 1000);
  refreshWeather(); setInterval(refreshWeather, 10 * 60 * 1000);
  document.addEventListener("visibilitychange", () => {
    refreshSpotify();
    if (!document.hidden) refreshWeather(); // the server caches it for 10 min, so this is cheap
  });
  connectEvents();
  startBattery();
  startPresence({ subscribe, log: vlog,
    onAway: (on) => { away = on; document.body.classList.toggle("away", on); },
    onNudge: () => localNotice("Time to stretch", "You've been at the desk for an hour and a half.") });
}
