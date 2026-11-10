import { h } from "../lib/icons.js";
import { hhmm, longDate, worldClocks } from "../lib/time.js";
import { state, subscribe } from "../store.js";
import { connectPrompt, transport } from "./music.js";

// The original all-in-one screen: time + world clocks, now playing, weather, last Hermes reply.
export function mount(el) {
  const now = h("div", { className: "d-now" });
  const date = h("div", { className: "d-date" });
  const world = worldClocks("sm");
  const art = h("img", { className: "art-md", alt: "" });
  const title = h("div", { className: "m-title" });
  const artist = h("div", { className: "m-artist" });
  const tr = transport();
  const player = h("div", { className: "d-player" }, art, h("div", { className: "m-meta" }, title, artist, tr.el));
  const wx = h("div", { className: "d-wx" });
  const reply = h("a", { className: "d-reply", href: "#/hermes" });
  el.append(h("div", { className: "dash" },
    h("div", { className: "d-time" }, now, date, world.el),
    h("div", { className: "d-right" }, player, wx, reply)));

  const off = subscribe((s) => {
    if (s.spotify && !s.spotify.connected) player.replaceChildren(connectPrompt());
    const np = s.spotify?.now;
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || "Open Spotify on your Mac";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    wx.classList.toggle("stale", !!s.weather?.stale);
    wx.replaceChildren(...(s.weather?.cities || []).map((c) =>
      h("div", { className: "wx" }, h("span", { textContent: c.city }), h("b", { textContent: `${c.temp}°` }),
        h("span", { textContent: c.label }))));
    const last = s.transcript.findLast((m) => m.role === "assistant");
    reply.textContent = last ? last.text : "Ask Hermes…";
  });
  const tick = () => { const d = new Date(); now.textContent = hhmm(d); date.textContent = longDate(d); world.update(d); };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
