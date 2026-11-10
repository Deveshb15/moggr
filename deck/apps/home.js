import { h, html, icons } from "../lib/icons.js";
import { LOCAL_TZ, zoneParts } from "../lib/time.js";
import { subscribe } from "../store.js";
import { orb } from "./zoro.js";

export const TILES = [
  ["music", "Music"], ["clock", "Clock"], ["zoro", "Zoro"], ["dash", "Dashboard"],
  ["weather", "Weather"], ["world", "World"], ["focus", "Focus"], ["apps", "Apps"],
];
const p2 = (n) => String(n).padStart(2, "0");

// H3 · Clock home: time, date and now playing on the left; compact app grid on the right.
export function mount(el) {
  const day = h("div", { className: "mono dim" });
  const time = h("div", { className: "home-time" });
  const date = h("div", { className: "home-date" });
  const art = h("img", { alt: "" });
  const title = h("div", { className: "mini-title" });
  const artist = h("div", { className: "mini-sub" });
  const mini = h("a", { className: "mini", href: "#/music" }, art, h("div", { className: "mini-meta" }, title, artist));
  el.append(h("div", { className: "home" },
    h("div", { className: "home-left" }, day, time, date, mini),
    h("div", { className: "home-grid" }, ...TILES.map(([name, label]) =>
      h("a", { className: "tile", href: `#/${name}` },
        h("span", { className: "tile-icon" }, name === "zoro" ? orb("sm") : html(icons[name])),
        h("span", { className: "tile-label", textContent: label }))))));

  const off = subscribe((s) => {
    const np = s.spotify?.now;
    mini.hidden = !np?.title;
    title.textContent = np?.title || "";
    artist.textContent = np?.artist || "";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
  });
  const tick = () => {
    const d = new Date();
    const p = zoneParts(LOCAL_TZ, d);
    day.textContent = d.toLocaleDateString("en-GB", { weekday: "long" });
    time.textContent = `${p2(p.hour)}:${p2(p.minute)}`;
    date.textContent = d.toLocaleDateString("en-GB", { day: "numeric", month: "long" });
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
