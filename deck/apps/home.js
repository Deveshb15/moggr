import { h } from "../lib/icons.js";
import { tiles } from "../lib/skins.js";
import { subscribe } from "../store.js";

// Home is the flip clock, with one quiet line: date · weather · now playing.
export function mount(el) {
  const clock = tiles();
  const date = h("span", { className: "mono" });
  const wx = h("a", { className: "mono", href: "#/weather" });
  const art = h("img", { alt: "" });
  const np = h("a", { className: "home-np", href: "#/music" }, art, h("span"));
  const line = h("div", { className: "home-line" }, date, wx, np);
  clock.el.querySelector(".tiles-date").remove(); // the home line replaces the tile clock's own date
  el.append(h("div", { className: "home" }, clock.el, line));

  const off = subscribe((s) => {
    const c = s.weather?.cities?.[0];
    wx.textContent = c ? `${c.city} ${c.temp}° ${c.label}` : "";
    wx.hidden = !c;
    const now = s.spotify?.now;
    np.hidden = !now?.title;
    np.lastChild.textContent = now?.title ? `${now.title} — ${now.artist}` : "";
    if (now?.art) { if (art.src !== now.art) art.src = now.art; } else art.removeAttribute("src");
  });
  const tick = () => {
    const d = new Date();
    clock.set(d);
    date.textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  };
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
