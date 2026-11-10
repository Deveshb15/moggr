import { artBackdrop, h, html, icons } from "../lib/icons.js";
import { tiles } from "../lib/skins.js";
import { progressMs, state, subscribe } from "../store.js";
import { transport } from "./music.js";
import { orb } from "./zoro.js";

// Home: flip-tile clock, date and a now-playing card on the left; the everyday apps on the right.
// The dock's grid button has everything else.
export const HOME_TILES = [
  ["music", "Music"], ["zoro", "Zoro"], ["clock", "Clock"],
  ["weather", "Weather"], ["world", "World"], ["focus", "Focus"],
];

export function mount(el) {
  const clock = tiles();
  clock.el.querySelector(".tiles-date").remove(); // the line below replaces the tile clock's own date
  const date = h("div", { className: "mono dim home-date" });
  // Now playing: blurred album art behind the song and its controls; when idle, play resumes Spotify.
  const bg = artBackdrop();
  const art = h("img", { alt: "" });
  const title = h("div", { className: "mini-title" });
  const artist = h("div", { className: "mini-sub" });
  const fill = h("span");
  const tr = transport({ extras: false });
  const mini = h("div", { className: "card mini" }, bg.el,
    h("a", { className: "mini-link", href: "#/music" }, art,
      h("div", { className: "mini-meta" }, title, artist, h("div", { className: "bar" }, fill))),
    tr.el);

  el.append(h("div", { className: "home" },
    h("div", { className: "home-left" }, h("a", { href: "#/clock", ariaLabel: "Open Clock" }, clock.el), date, mini),
    h("div", { className: "home-grid" }, ...HOME_TILES.map(([name, label]) =>
      h("a", { className: "tile", href: `#/${name}` },
        h("span", { className: "tile-icon" }, name === "zoro" ? orb("sm") : html(icons[name])),
        h("span", { className: "tile-label", textContent: label }))))));

  let wx = "";
  const off = subscribe((s) => {
    const c = s.weather?.cities?.[0];
    wx = c ? ` · ${c.city} ${c.temp}°` : "";
    const np = s.spotify?.now;
    mini.hidden = !!s.spotify && !s.spotify.connected; // the Music app has the Connect button
    mini.classList.toggle("idle", !np?.title);
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || "Press play to pick up where you left off";
    bg.set(np?.art);
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
  });
  const tick = () => {
    const d = new Date();
    clock.set(d);
    const np = state.spotify?.now;
    fill.style.width = np?.duration_ms ? `${(progressMs() / np.duration_ms) * 100}%` : "0";
    date.textContent = d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + wx;
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
