import * as apps from "./apps/apps.js";
import * as clock from "./apps/clock.js";
import * as focus from "./apps/focus.js";
import * as home from "./apps/home.js";
import * as launcher from "./apps/launcher.js";
import * as music from "./apps/music.js";
import * as weather from "./apps/weather.js";
import * as world from "./apps/world.js";
import * as zoro from "./apps/zoro.js";
import { h, html, icons } from "./lib/icons.js";
import { backAction, routeFromHash } from "./lib/route.js";
import { hhmm, partOfDay } from "./lib/time.js";
import { dismissNotice, native, setAsleep, start, subscribe, voice } from "./store.js";

const APPS = { home, music, clock, zoro, weather, world, focus, apps, launcher };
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
window.moggr = {
  back: () => { const t = backAction(route, APPS[route].back?.()); if (t) go(t); },
  // nativeCapture: the phone is already recording the question (an older launcher leaves it out: web mic)
  wake: (wakeAt, nativeCapture) => { setAsleep(false); voice.talk({ wakeAt, nativeCapture: !!nativeCapture }); },
  turnAudio: (at, outcome) => voice.turnAudio(at, outcome),
};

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
let pillTimer, pillKey = "", pillDismissed = false;
const sleepBtn = h("button", { className: "dock-btn", ariaLabel: "Sleep", onclick: () => setAsleep(true) }, html(icons.moon));
const dock = h("nav", { className: "dock" },
  dockTime, nowBtn, zoroBtn, dockBtn("launcher", "All apps", html(icons.apps)), pins,
  h("div", { className: "dock-spacer" }), sleepBtn, dockBtn("home", "Home", html(icons.house)));
// Black, so nothing lit is left while the phone counts down to screen-off. A tap wakes it and does nothing else.
const sleepCover = h("button", { className: "sleep-cover", ariaLabel: "Wake", hidden: true, onclick: () => setAsleep(false) });
subscribe((s) => (sleepCover.hidden = !s.asleep));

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
  // Floating caption so a voice turn works from any screen. It goes away shortly after Zoro finishes, or when
  // swiped. Only react to voice changes: other state (Spotify polls every few seconds) must not re-arm the timer.
  const key = `${v}|${s.voice.heard}|${s.voice.caption}`;
  if (key === pillKey) return;
  if (v === "listening" && !pillKey.startsWith("listening")) pillDismissed = false; // a new turn shows it again
  pillKey = key;
  pillText.textContent = v === "listening" ? "Listening…" : v === "thinking" ? s.voice.heard || "Thinking…" : s.voice.caption || "";
  clearTimeout(pillTimer);
  pill.hidden = pillDismissed || (v === "idle" && !s.voice.caption);
  if (v === "idle") pillTimer = setTimeout(() => (pill.hidden = true), 2500);
});

// Desk notifications: a banner over any app until you tap it away.
const noticeTitle = h("div", { className: "notice-title" });
const noticeBody = h("div", { className: "notice-body" });
const noticeTime = h("span", { className: "mono dim" });
const notice = h("button", { className: "notice", hidden: true, ariaLabel: "Dismiss notification", onclick: dismissNotice },
  zoro.orb("xs"), h("span", { className: "notice-text" }, noticeTitle, noticeBody), noticeTime);
subscribe((s) => {
  const n = s.notice;
  notice.hidden = !n;
  if (!n) return;
  noticeTitle.textContent = n.title;
  noticeBody.textContent = n.body;
  noticeBody.hidden = !n.body;
  noticeTime.textContent = new Date(n.at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
});

// Swipe the pill sideways or down to dismiss it; a plain tap still opens Zoro.
let pillDrag = null;
pill.addEventListener("pointerdown", (e) => { pillDrag = { x: e.clientX, y: e.clientY, moved: false }; pill.setPointerCapture(e.pointerId); });
pill.addEventListener("pointermove", (e) => {
  if (!pillDrag) return;
  const dx = e.clientX - pillDrag.x, dy = Math.max(0, e.clientY - pillDrag.y);
  if (Math.abs(dx) > 8 || dy > 8) pillDrag.moved = true;
  pill.style.setProperty("--dx", `${dx}px`);
  pill.style.setProperty("--dy", `${dy}px`);
  pill.style.opacity = String(1 - Math.min(0.8, Math.max(Math.abs(dx), dy * 2) / 200));
});
const pillRelease = (e) => {
  if (!pillDrag) return;
  const dx = e.clientX - pillDrag.x, dy = e.clientY - pillDrag.y;
  if (e.type === "pointerup" && (Math.abs(dx) > 70 || dy > 36)) { pillDismissed = true; pill.hidden = true; }
  pill.style.removeProperty("--dx"); pill.style.removeProperty("--dy"); pill.style.opacity = "";
};
pill.addEventListener("pointerup", pillRelease);
pill.addEventListener("pointercancel", pillRelease); // e.g. a system gesture took over: snap back
pill.addEventListener("click", (e) => { if (pillDrag?.moved) e.preventDefault(); pillDrag = null; });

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

document.body.prepend(dock);
document.body.append(pill, notice, sleepCover);
window.addEventListener("hashchange", render);
window.addEventListener("moggr:pins", renderPins);
// The dock shows minutes, so wake once a minute, on the minute.
const tick = () => { dockTime.textContent = hhmm(); document.body.dataset.tod = partOfDay(new Date().getHours()); setTimeout(tick, 60_000 - (Date.now() % 60_000)); };
tick();
renderPins();
start();
render();
navigator.serviceWorker?.register("/sw.js");
