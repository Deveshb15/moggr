import { artBackdrop, h } from "../lib/icons.js";
import { WORLD, LOCAL_TZ, offsetMinutes, relLabel, zoneParts } from "../lib/time.js";
import { progressMs, state, subscribe } from "../store.js";
import { connectPrompt, playlistCards, transport } from "./music.js";
import { orb } from "./zoro.js";

const p2 = (n) => String(n).padStart(2, "0");
export const greeting = (hour) => (hour < 5 ? "Good night" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening");

// D2 · Bento: the time and world clocks on the left; on the right a now-playing card over the blurred
// album art, with Weather and Zoro tiles under it (after the Copilot / Polestar widget grids on Mobbin).
export function mount(el) {
  const hello = h("div", { className: "mono dim" });
  const now = h("div", { className: "d-time" });
  const date = h("div", { className: "d-date" });
  const clocks = WORLD.slice(1).map(([city, tz]) => {
    const t = h("div", { className: "wc-time" });
    const sub = h("div", { className: "wc-sub mono" });
    return { tz, t, sub, el: h("div", { className: "wc" }, h("div", { className: "wc-city", textContent: city }), t, sub) };
  });

  // Now playing
  const bg = artBackdrop();
  const art = h("img", { className: "np-art", alt: "" });
  const title = h("div", { className: "np-title" });
  const artist = h("div", { className: "np-sub" });
  const fill = h("span");
  const tr = transport({ extras: false });
  const playing = h("div", { className: "np-body" },
    h("a", { href: "#/music", className: "np-art-link", ariaLabel: "Open Music" }, art),
    h("div", { className: "np-meta" }, h("a", { href: "#/music" }, title, artist), h("div", { className: "bar" }, fill), tr.el));
  const covers = h("div", { className: "np-covers" });
  const idle = h("div", { className: "np-idle", hidden: true },
    h("a", { href: "#/music" }, h("div", { className: "np-title", textContent: "Nothing playing" }),
      h("div", { className: "np-sub", textContent: "Tap a playlist to start it on your Mac" })),
    covers);
  const card = h("section", { className: "d-card d-np" }, bg.el, playing, idle);

  // Weather + Zoro
  const wxCity = h("div", { className: "mono dim", textContent: "Bangalore" });
  const wxTemp = h("div", { className: "wx-temp" });
  const wxLabel = h("div", { className: "wx-label" });
  const wxRange = h("div", { className: "wx-range" });
  const wxOther = h("div", { className: "wx-other" });
  const weather = h("a", { className: "d-card d-tile", href: "#/weather" },
    wxCity, h("div", { className: "wx-main" }, wxTemp, h("div", {}, wxLabel, wxRange)), wxOther);
  const reply = h("div", { className: "z-reply" });
  const zoro = h("a", { className: "d-card d-tile", href: "#/zoro" },
    h("div", { className: "z-head" }, orb("xs"), h("span", { className: "mono dim", textContent: "Zoro" })), reply);

  el.append(h("div", { className: "dash" },
    h("div", { className: "d-left" },
      hello, now, date,
      h("div", { className: "d-world" }, ...clocks.map((c) => c.el))),
    h("div", { className: "d-right" }, card, h("div", { className: "d-row" }, weather, zoro))));

  let coverKey = "";
  const off = subscribe((s) => {
    if (s.spotify && !s.spotify.connected) { bg.set(null); return card.replaceChildren(connectPrompt()); }
    const np = s.spotify?.now;
    const on = !!np?.title;
    playing.hidden = !on;
    idle.hidden = on;
    bg.set(on ? np.art : null);
    if (on) {
      title.textContent = np.title;
      artist.textContent = np.artist;
      if (np.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
      tr.update(np);
    } else {
      const key = s.playlists.slice(0, 4).map((p) => p.uri).join();
      if (key !== coverKey) { coverKey = key; covers.replaceChildren(...playlistCards(s.playlists.slice(0, 4), "np-cover")); }
    }

    const [home, other] = s.weather?.cities || [];
    weather.classList.toggle("stale", !!s.weather?.stale);
    wxTemp.textContent = home ? `${home.temp}°` : "—";
    wxLabel.textContent = home?.label || "";
    wxRange.textContent = home ? `H ${home.hi}°  L ${home.lo}°` : "";
    wxOther.textContent = other ? `${other.city} ${other.temp}° · ${other.label}` : "";

    const last = s.transcript.findLast((m) => m.role === "assistant");
    reply.textContent = s.busy ? "Thinking…" : last ? last.text.trim() : "Say “Hey Zoro”, or tap the orb.";
  });

  const tick = () => {
    const d = new Date();
    const p = zoneParts(LOCAL_TZ, d);
    hello.textContent = greeting(p.hour);
    now.textContent = `${p2(p.hour)}:${p2(p.minute)}`;
    date.textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const local = offsetMinutes(LOCAL_TZ, d);
    for (const c of clocks) {
      c.t.textContent = d.toLocaleTimeString("en-GB", { timeZone: c.tz, hour: "2-digit", minute: "2-digit" });
      c.sub.textContent = `${d.toLocaleDateString("en-GB", { timeZone: c.tz, weekday: "short" })} ${relLabel(offsetMinutes(c.tz, d) - local)}`;
    }
    const np = state.spotify?.now;
    fill.style.width = np?.duration_ms ? `${(progressMs() / np.duration_ms) * 100}%` : "0";
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
