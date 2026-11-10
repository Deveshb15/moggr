import * as apps from "./apps/apps.js";
import * as clock from "./apps/clock.js";
import * as dash from "./apps/dash.js";
import * as focus from "./apps/focus.js";
import * as home from "./apps/home.js";
import * as launcher from "./apps/launcher.js";
import * as music from "./apps/music.js";
import * as weather from "./apps/weather.js";
import * as world from "./apps/world.js";
import * as zoro from "./apps/zoro.js";
import { h, html, icons } from "./lib/icons.js";
import { backTarget, routeFromHash } from "./lib/route.js";
import { hhmm } from "./lib/time.js";
import { native, start, subscribe, voice } from "./store.js";

const APPS = { home, music, clock, zoro, dash, weather, world, focus, apps, launcher };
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
// Called by the Android launcher: hardware back, and the "Zoro" wake word.
window.moggr = { back: () => { const t = backTarget(route); if (t) go(t); }, wake: () => voice.talk() };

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
// The dock orb is the talk button (like a car's voice button); the Zoro app lives in the launcher.
const zoroBtn = h("button", { className: "dock-btn dock-zoro", ariaLabel: "Talk to Zoro", onclick: () => voice.talk() }, zoro.orb("xs"));
const pillOrb = zoro.orb("xs");
const pillText = h("span", { className: "pill-text" });
const pill = h("a", { className: "voice-pill", href: "#/zoro", hidden: true }, pillOrb, pillText);
let pillTimer;
const dock = h("nav", { className: "dock" },
  dockTime, nowBtn, zoroBtn, dockBtn("launcher", "All apps", html(icons.apps)), pins,
  h("div", { className: "dock-spacer" }), dockBtn("home", "Home", html(icons.house)));

function renderPins() {
  pins.replaceChildren(...(native ? apps.getPins() : []).map((p) =>
    h("button", { className: "dock-btn dock-pin", ariaLabel: p.label, onclick: () => apps.launch(p.pkg) },
      h("img", { src: p.icon, alt: "" }))));
}

subscribe((s) => {
  const art = s.spotify?.now?.art;
  if (art) { if (dockArt.src !== art) dockArt.src = art; } else dockArt.removeAttribute("src");
  nowBtn.classList.toggle("playing", !!s.spotify?.now?.is_playing);
  const v = s.voice.state;
  for (const o of [zoroBtn.querySelector(".orb"), pillOrb]) {
    o.classList.toggle("busy", s.busy || v === "thinking");
    o.classList.toggle("listening", v === "listening");
    o.classList.toggle("speaking", v === "speaking");
  }
  // Floating caption so a voice turn works from any screen; it fades a few seconds after Zoro finishes.
  pillText.textContent = v === "listening" ? "Listening…" : v === "thinking" ? s.voice.heard || "Thinking…" : s.voice.caption || "";
  clearTimeout(pillTimer);
  if (v !== "idle") pill.hidden = false;
  else if (s.voice.caption) { pill.hidden = false; pillTimer = setTimeout(() => (pill.hidden = true), 5000); }
  else pill.hidden = true;
});

// While Zoro is thinking or talking, a tap anywhere stops it instantly, and that tap does nothing else.
// (Voice barge-in is unreliable on the Moto: its call-mode echo canceller mutes your voice during playback.)
let stoppedAt = 0;
document.addEventListener("pointerdown", (e) => {
  if (voice.state !== "thinking" && voice.state !== "speaking") return;
  e.preventDefault(); e.stopPropagation();
  stoppedAt = performance.now();
  voice.talk();
}, true);
document.addEventListener("click", (e) => {
  if (performance.now() - stoppedAt < 700) { e.preventDefault(); e.stopPropagation(); }
}, true);

// Swipe right from the left edge of the view goes Home, like CarPlay.
let swipe = null;
view.addEventListener("touchstart", (e) => { const t = e.touches[0]; swipe = t.clientX - view.getBoundingClientRect().left < 28 ? t.clientX : null; }, { passive: true });
view.addEventListener("touchend", (e) => { if (swipe != null && e.changedTouches[0].clientX - swipe > 80) go("home"); swipe = null; });

async function wakeLock() { try { if (!document.hidden) await navigator.wakeLock?.request("screen"); } catch {} }
document.addEventListener("visibilitychange", wakeLock);

document.body.prepend(dock);
document.body.append(pill);
window.addEventListener("hashchange", render);
window.addEventListener("moggr:pins", renderPins);
const tick = () => (dockTime.textContent = hhmm());
tick(); setInterval(tick, 1000);
renderPins();
start();
render();
wakeLock();
navigator.serviceWorker?.register("/sw.js");
