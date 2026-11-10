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

export async function refreshSpotify() {
  if (document.hidden) return;
  try {
    state.spotify = await (await api("/api/spotify")).json();
    state.spotifyAt = Date.now();
    emit();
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

export async function spotifyDo(action, body) {
  native?.haptic();
  const r = await post(`/api/spotify/${action}`, body);
  if (!r.ok) toast((await r.json()).error || "Spotify error");
  setTimeout(refreshSpotify, 400);
}

/** Current playback position, interpolated between polls. */
export function progressMs() {
  const np = state.spotify?.now;
  if (!np?.duration_ms) return 0;
  return Math.min(np.duration_ms, np.progress_ms + (np.is_playing ? Date.now() - state.spotifyAt : 0));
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
    } else if (ev.type === "transcript.error") {
      state.busy = false;
      push("error", "Hermes didn't answer — try again.");
    } else if (ev.type === "deck.command") {
      return runCommand(ev);
    } else return;
    emit();
  };
}

export function start() {
  refreshSpotify(); setInterval(refreshSpotify, 3000);
  refreshPlaylists(); setInterval(refreshPlaylists, 10 * 60 * 1000);
  refreshWeather(); setInterval(refreshWeather, 10 * 60 * 1000);
  document.addEventListener("visibilitychange", refreshSpotify);
  connectEvents();
}
