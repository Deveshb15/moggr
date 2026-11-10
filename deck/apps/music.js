import { h, html, icons } from "../lib/icons.js";
import { progressMs, refreshPlaylists, spotifyDo, state, subscribe } from "../store.js";

const mmss = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

/** Transport row shared with the Dashboard. Returns { el, update(now) }. */
export function transport(big = false) {
  const btn = (act, label, icon, cls = "") =>
    h("button", { className: `tbtn ${cls}`, ariaLabel: label, onclick: () => spotifyDo(act) }, html(icon));
  const toggle = btn("toggle", "Play or pause", icons.play, "main");
  const vol = h("input", { type: "range", min: 0, max: 100, className: "vol", ariaLabel: "Volume" });
  vol.onchange = () => spotifyDo("volume", { value: +vol.value });
  const el = h("div", { className: `transport${big ? " big" : ""}` },
    btn("previous", "Previous", icons.prev), toggle, btn("next", "Next", icons.next), vol);
  return {
    el,
    update(now) {
      toggle.replaceChildren(html(now?.is_playing ? icons.pause : icons.play));
      if (now?.device?.volume != null && document.activeElement !== vol) vol.value = now.device.volume;
    },
  };
}

export function connectPrompt() {
  return h("div", { className: "connect" },
    h("p", { textContent: "Spotify isn't connected" }),
    h("a", { className: "pill", href: "/spotify/login", textContent: "Connect Spotify" }));
}

export function mount(el) {
  const art = h("img", { className: "art-lg", alt: "" });
  const title = h("div", { className: "m-title" });
  const artist = h("div", { className: "m-artist" });
  const fill = h("span");
  const pos = h("span"), dur = h("span");
  const tr = transport(true);
  const shelf = h("div", { className: "shelf" });
  const player = h("div", { className: "music" },
    art,
    h("div", { className: "m-meta" }, title, artist,
      h("div", { className: "bar" }, fill), h("div", { className: "times" }, pos, dur), tr.el, shelf));
  el.append(player);

  const render = (s) => {
    if (s.spotify && !s.spotify.connected) return player.replaceChildren(connectPrompt());
    const np = s.spotify?.now;
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || s.spotify?.error || "Open Spotify on your Mac";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    shelf.replaceChildren(...s.playlists.map((p) =>
      h("button", { className: "pill", textContent: p.name, onclick: () => spotifyDo("play", { uri: p.uri }) })));
  };
  const tick = () => {
    const np = state.spotify?.now;
    const ms = progressMs();
    fill.style.width = np?.duration_ms ? `${(ms / np.duration_ms) * 100}%` : "0";
    pos.textContent = np ? mmss(ms) : "";
    dur.textContent = np ? mmss(np.duration_ms) : "";
  };
  const off = subscribe(render);
  if (!state.playlists.length) refreshPlaylists();
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
