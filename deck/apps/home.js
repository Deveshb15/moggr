import { artBackdrop, h, html, icons } from "../lib/icons.js";
import { put, tiles } from "../lib/skins.js";
import { batteryLabel, progressMs, spotifyView, state, subscribe } from "../store.js";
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
  const day = h("span");
  const batt = h("span", { className: "home-batt" });
  const date = h("div", { className: "mono dim home-date" }, day, batt);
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

  let wx = "", viewState = "";
  const render = (s) => {
    const c = s.weather?.cities?.[0];
    wx = c ? ` · ${c.city} ${c.temp}°` : "";
    const np = s.spotify?.now;
    const view = spotifyView(s.spotify, s.spotifyOkAt, s.spotifyFails);
    viewState = view.state;
    mini.hidden = view.state === "connect"; // the Music app has the Connect button
    mini.classList.toggle("idle", !np?.title);
    title.textContent = np?.title || "Nothing playing";
    // Something's wrong (offline, login expired, no speaker…): say so instead of promising play will work.
    artist.textContent = view.message || np?.artist || "Press play to pick up where you left off";
    bg.set(np?.art);
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    put(batt, s.battery ? ` · ${batteryLabel(s.battery)}` : "");
    batt.classList.toggle("low", !!s.battery && !s.battery.charging && s.battery.level <= 0.2);
  };
  const off = subscribe(render);
  const tick = () => {
    const d = new Date();
    clock.set(d);
    const np = state.spotify?.now;
    fill.style.transform = `scaleX(${np?.duration_ms ? progressMs() / np.duration_ms : 0})`;
    if (spotifyView(state.spotify, state.spotifyOkAt, state.spotifyFails).state !== viewState) render(state); // e.g. went offline
    put(day, d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + wx);
  };
  tick();
  const t = setInterval(() => document.hidden || tick(), 1000); // nothing to draw while hidden (another app, screen off)
  return () => { off(); clearInterval(t); };
}
