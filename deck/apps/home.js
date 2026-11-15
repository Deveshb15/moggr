import { h, html, icons } from "../lib/icons.js";
import { SKINS, put } from "../lib/skins.js";
import { LOCAL_TZ, WORLD, offsetMinutes, zoneParts } from "../lib/time.js";
import { artMode, batteryLabel, meetingLabel, playerLine, progressMs, spotifyView, state, subscribe } from "../store.js";
import { focusStatus } from "./focus.js";
import { transport } from "./music.js";
import { wxIcon } from "./weather.js";

// Home, as a HomeView face: the time in giant compressed numerals on the left, a small complication in each left
// corner (date, battery and weather above; a big live match and the next meeting below); on the right the everyday apps as glass tiles, each with a live
// second line. A song gets a card above the tiles; while it plays, the card grows, the tiles step aside and the shell
// tints the whole face to the cover.
export const HOME_TILES = [
  ["music", "Music"], ["clock", "Clock"], ["weather", "Weather"],
  ["world", "World"], ["focus", "Focus"], ["launcher", "Apps"],
];
const TILE_ICON = { launcher: "apps" };
const p2 = (n) => String(n).padStart(2, "0");
// the first city in another time zone, for the World tile; by offset, since a phone may say Asia/Calcutta for Asia/Kolkata
const AWAY = WORLD.find(([, tz]) => offsetMinutes(tz) !== offsetMinutes(LOCAL_TZ)) || WORLD[0];
const skinName = () => {
  try { return SKINS.find((s) => s.id === localStorage.getItem("moggr.clockSkin"))?.name || SKINS[0].name; } catch { return SKINS[0].name; }
};

// The match line under its eyebrow: "🇮🇳 IND 174/8  🇳🇿 NZ" (the batting side in full ink), "⚽ ARS 2 – 1 CHE ⚽", or
// "F1 🇬🇧 Norris leads 🇳🇱 Verstappen". Flags are cropped round; crests (clubs, IPL sides, the F1 mark) are shown whole.
export function matchLine(m) {
  const logo = (src, flag) => src && h("span", { className: `match-logo${flag ? " flag" : ""}` }, h("img", { src, alt: "" }));
  const batting = m.teams.some((t) => t.on); // at a toss, innings break or rain delay nobody bats: fade neither side
  const side = (t) => h("span", { className: `match-side${batting && !t.on ? " off" : ""}` }, logo(t.logo, t.flag),
    h("span", {}, t.abbr, t.score && h("b", {}, ` ${t.score}`)));
  const [a, b] = m.teams;
  const kids = !a ? [logo(m.logo), m.headline]
    : m.sport === "football" ? [logo(a.logo, a.flag), a.abbr, h("b", {}, `${a.score} – ${b.score}`), b.abbr, logo(b.logo, b.flag)]
    : m.sport === "f1" ? [logo(m.logo), side(a), h("span", { className: "match-word" }, "leads"), side(b)]
    : m.teams.map(side);
  return h("div", { className: `match-line ${m.sport}` }, ...kids);
}

export function mount(el) {
  const time = h("div", { className: "num home-time" });
  const day = h("div", { className: "eyebrow home-day" });
  const wxIco = h("span", { className: "home-wx-icon" }), wxText = h("span");
  const wx = h("div", { className: "home-wx" }, wxIco, wxText);
  const batt = h("div", { className: "eyebrow home-batt" });
  const meeting = h("div", { className: "eyebrow home-meeting" });
  const score = h("div", { className: "home-match", hidden: true }); // a big live match, only while one is on
  // otherwise, when no meeting is close either: today's air and range, e.g. "AIR · MODERATE" / "AQI 94 · H 28° L 19°"
  const airEye = h("div", { className: "eyebrow" }), airLine = h("div", { className: "match-line" });
  const air = h("div", { className: "home-match home-air", hidden: true }, airEye, airLine);
  const showAir = () => (air.hidden = !!state.match || !!meeting.textContent || !airLine.textContent);
  // Now playing: a glass card while there's a song (playing or paused); a big matted cover card while it plays.
  const art = h("img", { alt: "" });
  const title = h("div", { className: "np-title" });
  const artist = h("div", { className: "np-sub" });
  const fill = h("span");
  const tr = transport({ extras: false });
  const card = h("div", { className: "glass np" },
    h("a", { className: "np-link", href: "#/music" }, h("span", { className: "matte" }, art),
      h("div", { className: "np-meta" }, title, artist, h("div", { className: "bar" }, fill))),
    tr.el);
  const subs = {};
  const tiles = h("div", { className: "home-tiles" }, ...HOME_TILES.map(([name, label]) =>
    h("a", { className: "glass home-tile", href: `#/${name}` }, html(icons[TILE_ICON[name] || name]),
      h("span", { className: "tile-text" }, h("span", { className: "tile-name", textContent: label }),
        (subs[name] = h("span", { className: "tile-sub" }))))));
  const root = h("div", { className: "home" },
    h("div", { className: "home-left" },
      h("div", { className: "home-top" }, h("div", { className: "home-dayline" }, day, batt), wx),
      h("a", { href: "#/clock", ariaLabel: "Open Clock" }, time),
      score, meeting, air),
    h("div", { className: "home-right" }, card, tiles));
  el.append(root);

  let viewState = "", wxLabel = "", matchKey = "";
  const render = (s) => {
    const c = s.weather?.cities?.[0];
    put(wxText, c ? `${c.temp}° ${c.city}` : "");
    if (c && c.label + c.is_day !== wxLabel) { wxLabel = c.label + c.is_day; wxIco.replaceChildren(html(wxIcon(c.label, c.is_day))); }
    put(subs.weather, c ? `${c.temp}° · ${c.label}` : "");
    const aqi = c?.aqi != null;
    put(airEye, aqi ? `Air · ${c.aqi_label}` : "Today");
    put(airLine, c ? [aqi && `AQI ${c.aqi}`, `H ${c.hi}° L ${c.lo}°`].filter(Boolean).join(" · ") : "");
    const np = s.spotify?.now;
    const view = spotifyView(s.spotify, s.spotifyOkAt, s.spotifyFails);
    viewState = view.state;
    // the card is for a song; with nothing to show (or Spotify not connected) the tiles take the whole column
    card.hidden = !np?.title;
    put(title, np?.title || "");
    put(artist, view.message || playerLine(np));
    const cover = artMode(np) === "art" ? np.art : null; // Netflix's card is its colour, not Brave's icon
    if (cover) { if (art.getAttribute("src") !== cover) art.src = cover; } else art.removeAttribute("src");
    tr.update(np);
    // never "nothing playing": say what you can start instead
    const n = s.playlists?.length;
    put(subs.music, view.state === "connect" ? "Connect Spotify" : np?.title ? (np.is_playing ? "Playing" : "Paused")
      : n ? `${n} playlist${n > 1 ? "s" : ""}` : "Spotify");
    put(batt, s.battery ? batteryLabel(s.battery) : "");
    score.hidden = !s.match;
    if (s.match && JSON.stringify(s.match) !== matchKey) {
      matchKey = JSON.stringify(s.match);
      score.replaceChildren(h("div", { className: "eyebrow", textContent: s.match.eyebrow }), matchLine(s.match));
    }
    showAir();
    batt.classList.toggle("low", !!s.battery && !s.battery.charging && s.battery.level <= 0.2);
  };
  const off = subscribe(render);
  const tick = () => {
    const d = new Date(), p = zoneParts(LOCAL_TZ, d), a = zoneParts(AWAY[1], d);
    put(time, `${p2(p.hour)}:${p2(p.minute)}`);
    const np = state.spotify?.now;
    fill.style.transform = `scaleX(${np?.duration_ms ? progressMs() / np.duration_ms : 0})`;
    if (spotifyView(state.spotify, state.spotifyOkAt, state.spotifyFails).state !== viewState) render(state); // e.g. went offline
    put(day, d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }));
    put(subs.world, `${AWAY[0]} ${p2(a.hour)}:${p2(a.minute)}`);
    put(subs.focus, focusStatus());
    put(subs.clock, `${skinName()} face`);
    put(subs.launcher, "Android");
    put(meeting, meetingLabel(state.meeting, d.getTime(), LOCAL_TZ)); // counts down, so it's redrawn every second
    showAir();
  };
  tick();
  const t = setInterval(() => document.hidden || tick(), 1000); // nothing to draw while hidden (another app, screen off)
  return () => { off(); clearInterval(t); };
}
