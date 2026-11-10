import { h } from "../lib/icons.js";
import { WORLD, LOCAL_TZ, offsetMinutes, relLabel, zoneParts } from "../lib/time.js";
import { progressMs, state, subscribe } from "../store.js";
import { connectPrompt, transport } from "./music.js";

const p2 = (n) => String(n).padStart(2, "0");
export const greeting = (hour) => (hour < 5 ? "Good night" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening");

// D1 · Two columns, no boxes: time + world rows left; music right; weather and Zoro in a hairline footer.
export function mount(el) {
  const hello = h("div", { className: "mono dim" });
  const now = h("div", { className: "d-time" });
  const date = h("div", { className: "d-date" });
  const rows = WORLD.slice(1).map(([city, tz]) => {
    const t = h("span", { className: "wr-time" });
    const sub = h("span", { className: "wr-sub mono" });
    return { tz, t, sub, el: h("div", { className: "wr" }, h("span", { className: "wr-city", textContent: city }), t, sub) };
  });

  const art = h("img", { className: "d-art", alt: "" });
  const title = h("div", { className: "d-title" });
  const artist = h("div", { className: "d-sub" });
  const fill = h("span");
  const tr = transport({ extras: false });
  const player = h("div", { className: "d-player" },
    h("a", { href: "#/music", className: "d-art-link" }, art),
    h("div", { className: "d-meta" }, h("a", { href: "#/music" }, title, artist), h("div", { className: "bar" }, fill), tr.el));

  const wx = h("div", { className: "d-cell-body" });
  const reply = h("div", { className: "d-cell-body clamp" });
  const footer = h("div", { className: "d-foot" },
    h("a", { className: "d-cell", href: "#/weather" }, h("div", { className: "mono dim", textContent: "Weather" }), wx),
    h("a", { className: "d-cell", href: "#/zoro" }, h("div", { className: "mono dim", textContent: "Zoro" }), reply));

  el.append(h("div", { className: "dash" },
    h("div", { className: "d-left" }, hello, now, date, h("div", { className: "d-world" }, ...rows.map((r) => r.el))),
    h("div", { className: "d-right" }, player, footer)));

  let connected = true;
  const off = subscribe((s) => {
    if (s.spotify && !s.spotify.connected && connected) { connected = false; player.replaceChildren(connectPrompt()); }
    const np = s.spotify?.now;
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || "Open Spotify on your Mac";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    wx.replaceChildren(...(s.weather?.cities || []).map((c) =>
      h("div", {}, `${c.city} `, h("b", { textContent: `${c.temp}°` }), h("span", { className: "dim", textContent: ` ${c.label}` }))));
    const last = s.transcript.findLast((m) => m.role === "assistant");
    reply.textContent = s.busy ? "Thinking…" : last ? last.text : "Ask me to play music, check the weather, or anything else.";
  });

  const tick = () => {
    const d = new Date();
    const p = zoneParts(LOCAL_TZ, d);
    hello.textContent = greeting(p.hour);
    now.textContent = `${p2(p.hour)}:${p2(p.minute)}`;
    date.textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const local = offsetMinutes(LOCAL_TZ, d);
    for (const r of rows) {
      r.t.textContent = d.toLocaleTimeString("en-GB", { timeZone: r.tz, hour: "2-digit", minute: "2-digit" });
      r.sub.textContent = `${d.toLocaleDateString("en-GB", { timeZone: r.tz, weekday: "short" })} · ${relLabel(offsetMinutes(r.tz, d) - local)}`;
    }
    const np = state.spotify?.now;
    fill.style.width = np?.duration_ms ? `${(progressMs() / np.duration_ms) * 100}%` : "0";
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
