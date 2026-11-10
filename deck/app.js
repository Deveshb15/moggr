import * as apps from "./apps/apps.js";
import * as calendar from "./apps/calendar.js";
import * as clock from "./apps/clock.js";
import * as dash from "./apps/dash.js";
import * as hermes from "./apps/hermes.js";
import * as home from "./apps/home.js";
import * as mac from "./apps/mac.js";
import * as music from "./apps/music.js";
import * as weather from "./apps/weather.js";
import { h, html, icons } from "./lib/icons.js";
import { backTarget, routeFromHash } from "./lib/route.js";
import { hhmm } from "./lib/time.js";
import { native, start, subscribe } from "./store.js";

const APPS = { home, music, clock, hermes, dash, weather, calendar, mac, apps };
const view = document.getElementById("view");
let route = null;
let cleanup = null;

const go = (name) => (location.hash = `#/${name}`);

function render() {
  const next = routeFromHash(location.hash);
  if (next === route) return;
  cleanup?.();
  route = next;
  view.replaceChildren();
  view.className = `view v-${route}`;
  cleanup = APPS[route].mount(view) || null;
  document.querySelectorAll(".dock [data-go]").forEach((b) => b.classList.toggle("on", b.dataset.go === route));
}

// Called by the Android launcher for the hardware/gesture back.
window.moggr = { back: () => { const t = backTarget(route); if (t) go(t); } };

// ---------- dock ----------
const dockTime = h("div", { className: "dock-time" });
const dockArt = h("img", { alt: "" });
const pins = h("div", { className: "dock-pins" });
function dockBtn(name, label, child, extra = "") {
  const a = h("a", { className: `dock-btn ${extra}`, href: `#/${name}`, ariaLabel: label }, child);
  a.dataset.go = name;
  return a;
}
const nowBtn = dockBtn("music", "Now playing", h("span", { className: "dock-np" }, dockArt, html(icons.music)));
const hermesBtn = dockBtn("hermes", "Hermes", html(icons.hermes), "dock-hermes");
const dock = h("nav", { className: "dock" },
  dockTime, nowBtn, hermesBtn, pins, h("div", { className: "dock-spacer" }), dockBtn("home", "Home", html(icons.home)));

function renderPins() {
  pins.replaceChildren(...(native ? apps.getPins() : []).map((p) =>
    h("button", { className: "dock-btn dock-pin", ariaLabel: p.label, onclick: () => apps.launch(p.pkg) },
      h("img", { src: p.icon, alt: "" }))));
}

subscribe((s) => {
  const art = s.spotify?.now?.art;
  if (art) { if (dockArt.src !== art) dockArt.src = art; } else dockArt.removeAttribute("src");
  nowBtn.classList.toggle("playing", !!s.spotify?.now?.is_playing);
  hermesBtn.classList.toggle("busy", s.busy);
});

// Swipe right from the left edge of the view goes Home, like CarPlay.
let swipe = null;
view.addEventListener("touchstart", (e) => { const t = e.touches[0]; swipe = t.clientX - view.getBoundingClientRect().left < 28 ? t.clientX : null; }, { passive: true });
view.addEventListener("touchend", (e) => { if (swipe != null && e.changedTouches[0].clientX - swipe > 80) go("home"); swipe = null; });

async function wakeLock() { try { if (!document.hidden) await navigator.wakeLock?.request("screen"); } catch {} }
document.addEventListener("visibilitychange", wakeLock);

document.body.prepend(dock);
window.addEventListener("hashchange", render);
window.addEventListener("moggr:pins", renderPins);
const tick = () => (dockTime.textContent = hhmm());
tick(); setInterval(tick, 1000);
renderPins();
start();
render();
wakeLock();
navigator.serviceWorker?.register("/sw.js");
