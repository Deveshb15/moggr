import { artBackdrop, h, html, icons } from "../lib/icons.js";
import { WORLD, LOCAL_TZ, analogClock, offsetMinutes, relLabel, zoneParts } from "../lib/time.js";
import { progressMs, state, subscribe } from "../store.js";
import { connectPrompt, transport } from "./music.js";
import { wxIcon } from "./weather.js";
import { orb } from "./zoro.js";

const greeting = (hour) => (hour < 5 ? "Good night" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening");

// Bento layout: time + world on the left; music, weather and Zoro on the right.
export function mount(el) {
  // time card
  const hello = h("div", { className: "b-eyebrow" });
  const now = h("div", { className: "b-time" });
  const date = h("div", { className: "b-date" });
  const zones = WORLD.slice(1).map(([city, tz]) => {
    const c = analogClock();
    const off = h("span", { className: "z-off" });
    return { tz, c, off, el: h("div", { className: "b-zone" }, c.el, h("div", {}, h("div", { className: "z-city", textContent: city }), off)) };
  });
  const timeCard = h("section", { className: "b-card b-timecard" },
    hello, now, date, h("div", { className: "b-zones" }, ...zones.map((z) => z.el)));

  // music card
  const bg = artBackdrop();
  const art = h("img", { className: "b-art", alt: "" });
  const title = h("div", { className: "b-title" });
  const artist = h("div", { className: "b-sub" });
  const fill = h("span");
  const tr = transport({ extras: false });
  const musicBody = h("div", { className: "b-music-body" },
    art, h("div", { className: "b-music-meta" }, title, artist, h("div", { className: "bar" }, fill), tr.el));
  const musicCard = h("section", { className: "b-card b-music" }, bg.el, h("a", { className: "b-open", href: "#/music", ariaLabel: "Open Music" }), musicBody);

  // weather card
  const wx = h("div", { className: "b-wx" });
  const wxCard = h("a", { className: "b-card b-weather", href: "#/weather" }, wx);

  // zoro card
  const reply = h("div", { className: "b-reply" });
  const mark = orb("sm");
  const zoroCard = h("a", { className: "b-card b-zoro", href: "#/zoro" },
    h("div", { className: "b-zoro-head" }, mark, h("span", { textContent: "Zoro" })), reply);

  el.append(h("div", { className: "bento" }, timeCard, musicCard, wxCard, zoroCard));

  let connected = true;
  const off = subscribe((s) => {
    if (s.spotify && !s.spotify.connected) {
      if (connected) { connected = false; musicCard.replaceChildren(connectPrompt()); }
    }
    const np = s.spotify?.now;
    bg.set(np?.art);
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || "Open Spotify on your Mac";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);

    wxCard.classList.toggle("stale", !!s.weather?.stale);
    wx.replaceChildren(...(s.weather?.cities || []).map((c) =>
      h("div", { className: "b-wx-row" },
        html(wxIcon(c.label, c.is_day)),
        h("div", { className: "b-wx-city" }, h("div", { textContent: c.city }), h("span", { textContent: c.label })),
        h("div", { className: "b-wx-temp", textContent: `${c.temp}°` }))));

    mark.classList.toggle("busy", s.busy);
    const last = s.transcript.findLast((m) => m.role === "assistant");
    reply.textContent = s.busy ? "Thinking…" : last ? last.text : "Ask me to play music, check the weather, or anything else.";
  });

  const tick = () => {
    const d = new Date();
    const p = zoneParts(LOCAL_TZ, d);
    hello.textContent = greeting(p.hour);
    now.textContent = `${String(p.hour).padStart(2, "0")}:${String(p.minute).padStart(2, "0")}`;
    date.textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    const local = offsetMinutes(LOCAL_TZ, d);
    for (const z of zones) { z.c.set(z.tz, d); z.off.textContent = relLabel(offsetMinutes(z.tz, d) - local); }
    const np = state.spotify?.now;
    fill.style.width = np?.duration_ms ? `${(progressMs() / np.duration_ms) * 100}%` : "0";
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
