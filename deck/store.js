// One place that polls the server and holds shared state, so the dock and apps never double-poll.
import { control as focusControl } from "./apps/focus.js";
import { APP_NAMES } from "./lib/route.js";
import { createVoice } from "./lib/voice.js";

export const state = {
  spotify: null,        // { connected, now, error }
  spotifyAt: 0,
  playlists: [],
  weather: null,        // { cities, stale }
  transcript: [],       // [{ role, text }]
  busy: false,
  voice: { state: "idle", caption: "", heard: "" },
  notice: null,         // the latest desk notification on screen: { id, at, title, body, speak, say }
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

let holdUntil = 0, endTimer;
/** Poll Spotify. Right after a tap, keep the optimistic play/pause: Spotify can report the old state for ~1-2 s. */
export async function refreshSpotify() {
  if (document.hidden) return;
  try {
    const fresh = await (await api("/api/spotify")).json();
    const mine = state.spotify?.now;
    if (Date.now() < holdUntil && mine && fresh.now) {
      fresh.now.is_playing = mine.is_playing;
      if (fresh.now.title === mine.title) fresh.now.progress_ms = progressMs();
    }
    state.spotify = fresh;
    state.spotifyAt = Date.now();
    emit();
    // Refresh the moment the song should end, so the next one shows up without waiting for a poll.
    const np = fresh.now;
    clearTimeout(endTimer);
    if (np?.is_playing && np.duration_ms) endTimer = setTimeout(refreshSpotify, Math.max(500, np.duration_ms - np.progress_ms + 400));
  } catch {}
}

export async function refreshPlaylists() {
  try {
    state.playlists = (await (await api("/api/spotify/playlists")).json()).playlists || [];
    emit();
  } catch {}
}

export async function refreshWeather() {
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
  return action;
}

export async function spotifyDo(action, body) {
  native?.haptic();
  if (state.spotify?.now) {
    action = optimistic(state.spotify.now, action, body);
    state.spotifyAt = Date.now();
    holdUntil = Date.now() + 2500;
    emit();
  }
  const r = await post(`/api/spotify/${action}`, body);
  if (!r.ok) { holdUntil = 0; toast((await r.json()).error || "Spotify error"); }
  refreshSpotify();
  setTimeout(refreshSpotify, 1200); // a new track's title and art arrive a moment later
}

/** Current playback position, interpolated between polls. */
export function progressMs(now = Date.now()) {
  const np = state.spotify?.now;
  if (!np?.duration_ms) return 0;
  return Math.min(np.duration_ms, np.progress_ms + (np.is_playing ? now - state.spotifyAt : 0));
}

/** Voice turns with Zoro. talk() is wired to the orb (and later the "Zoro" wake word). */
export const voice = createVoice({
  post: (p, b) => post(p, b),
  onState: (v) => {
    state.voice = { ...state.voice, ...v };
    native?.listen?.(v.state === "idle"); // the "Zoro" listener gives up the mic during a voice turn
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

/** Desk notifications (reminders, briefings) are read aloud except at night. */
export const QUIET = { from: 23, to: 8 };
export const isQuiet = (hour) => hour >= QUIET.from || hour < QUIET.to;

/** A notification replayed after a reconnect only shows if it's recent and wasn't dismissed. */
export const shouldShow = (n, dismissed, nowSec = Date.now() / 1000) =>
  !dismissed.includes(n.id) && (!n.replay || nowSec - n.at < 15 * 60);

const DISMISSED = "moggr.dismissed";
const dismissedIds = () => { try { return JSON.parse(localStorage.getItem(DISMISSED)) || []; } catch { return []; } };
export function dismissNotice() {
  if (!state.notice) return;
  try { localStorage.setItem(DISMISSED, JSON.stringify([state.notice.id, ...dismissedIds()].slice(0, 40))); } catch {}
  state.notice = null;
  emit();
}

function showNotice(n) {
  if (!shouldShow(n, dismissedIds())) return;
  state.notice = n;
  emit();
  native?.haptic();
  if (n.speak && !n.replay && !isQuiet(new Date().getHours())) voice.announce(n.say?.length ? n.say : [n.title]);
}

/** Deck actions sent by the server: voice commands and Zoro's deck tools both arrive here. */
export function runCommand(cmd, nav = (app) => (location.hash = `#/${app}`)) {
  if (cmd.action === "open" && APP_NAMES.includes(cmd.app)) nav(cmd.app);
  else if (cmd.action === "focus") {
    focusControl(cmd.op, cmd.minutes);
    if (cmd.op === "start") nav("focus");
  }
}

function connectEvents() {
  const es = new EventSource("/events");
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
      setTimeout(refreshSpotify, 300); // the agent may have changed playback
      setTimeout(refreshSpotify, 1500);
    } else if (ev.type === "transcript.error") {
      state.busy = false;
      push("error", "Hermes didn't answer — try again.");
    } else if (ev.type === "deck.command") {
      return runCommand(ev);
    } else if (ev.type === "notify") {
      return showNotice(ev);
    } else return;
    emit();
  };
}

export function start() {
  refreshSpotify(); setInterval(refreshSpotify, 2000);
  refreshPlaylists(); setInterval(refreshPlaylists, 10 * 60 * 1000);
  refreshWeather(); setInterval(refreshWeather, 10 * 60 * 1000);
  document.addEventListener("visibilitychange", refreshSpotify);
  connectEvents();
}
