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
import { faceFromHex, faceFromPixels, mix, resolveFace, tokens } from "./lib/faces.js";
import { hhmm } from "./lib/time.js";
import { artMode, dismissNotice, isSpotify, native, setAsleep, start, state, subscribe, voice } from "./store.js";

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
  paintFace();
}

// ---------- face: one flat colour for the whole deck (see lib/faces.js) ----------
// Home and Music take the album cover's colour while music plays; the colour is read once per cover from a 24×24 canvas
// (Spotify's image CDN allows it). Anything that fails just keeps the scheduled face.
const covers = new Map(); // art URL → face, or null when it couldn't be read
function readCover(url) {
  if (covers.has(url)) return;
  covers.set(url, null);
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = () => {
    try {
      const c = document.createElement("canvas");
      c.width = c.height = 24;
      const x = c.getContext("2d", { willReadFrequently: true });
      x.drawImage(img, 0, 0, 24, 24);
      covers.set(url, faceFromPixels(x.getImageData(0, 0, 24, 24).data));
    } catch { /* tainted canvas: keep null */ }
    if (covers.size > 12) covers.delete(covers.keys().next().value);
    paintFace();
  };
  img.src = url;
}
let faceKey = "";
const backdrop = h("div", { className: "backdrop", ariaHidden: "true", hidden: true });
const themeMeta = document.querySelector('meta[name="theme-color"]');
function paintFace() {
  const np = state.spotify?.now, mode = artMode(np);
  if (mode === "art") readCover(np.art);
  let coverFace = mode === "brand" ? faceFromHex(np.brand.hex) : mode === "art" ? covers.get(np.art) : null; // Netflix: its red
  // Music playing Spotify: its cover, blurred, behind the whole screen (the dock too) under a black veil; the face goes
  // dark in the cover's colour so its inks are light (also before the cover's colour is read)
  const blur = route === "music" && mode === "art" && isSpotify(np) ? `url("${np.art}")` : "";
  backdrop.hidden = !blur;
  if (backdrop.style.backgroundImage !== blur) backdrop.style.backgroundImage = blur;
  document.body.classList.toggle("blurred", !!blur);
  if (blur) coverFace = { face: mix(coverFace?.face || "#2a2a2e", "#000000", 0.7), ink: "#ffffff" };
  // Home follows the media only while it plays; Music is the media's own screen, so its colour holds while paused too
  // (the art and the face must never clash).
  const showing = !!np?.is_playing || (route === "music" && !!np?.title);
  const { key, face } = resolveFace({ route, playing: showing, coverFace });
  if (key === faceKey) return; // writing the same properties again would still restyle the whole page
  faceKey = key;
  for (const [k, v] of Object.entries(tokens(face))) document.body.style.setProperty(k, v);
  themeMeta?.setAttribute("content", face.face);
  if (!document.body.classList.contains("faded")) setTimeout(() => document.body.classList.add("faded"), 100); // later changes fade
}

// Called by the Android launcher for the hardware/gesture back.
// Called by the Android launcher: hardware back, and the "Zoro" wake word.
window.moggr = {
  back: () => { const t = backAction(route, APPS[route].back?.()); if (t) go(t); },
  // nativeCapture: the phone is already recording the question (an older launcher leaves it out: web mic)
  wake: (wakeAt, nativeCapture) => { setAsleep(false); voice.talk({ wakeAt, nativeCapture: !!nativeCapture }); },
  turnAudio: (at, outcome) => voice.turnAudio(at, outcome),
  stop: () => voice.stop(), // "stop Zoro" said while Zoro talks or thinks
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
// The dock eyes are the talk button (like a car's voice button); the Zoro app lives in the launcher.
const dockEyes = zoro.eyes("xs");
const zoroBtn = h("button", { className: "dock-btn dock-zoro", ariaLabel: "Talk to Zoro", onclick: () => voice.talk() }, dockEyes);
const pillEyes = zoro.eyes("xs");
const pillText = h("span", { className: "pill-text" });
const pill = h("a", { className: "voice-pill", href: "#/zoro", hidden: true }, pillEyes, pillText);
let pillTimer, pillKey = "", pillDismissed = false;
const sleepBtn = h("button", { className: "dock-btn", ariaLabel: "Sleep", onclick: () => setAsleep(true) }, html(icons.moon));
const dock = h("nav", { className: "dock" },
  dockTime, nowBtn, zoroBtn, dockBtn("launcher", "All apps", html(icons.apps)), pins,
  h("div", { className: "dock-spacer" }), sleepBtn, dockBtn("home", "Home", html(icons.house)));
// Black, so nothing lit is left while the phone counts down to screen-off. A tap wakes it and does nothing else.
const sleepCover = h("button", { className: "sleep-cover", ariaLabel: "Wake", hidden: true, onclick: () => setAsleep(false) });
let wasAsleep = false;
subscribe((s) => {
  sleepCover.hidden = !s.asleep;
  if (wasAsleep && !s.asleep) document.querySelectorAll(".eyes").forEach((e) => zoro.react(e, "wake")); // a hello on waking
  wasAsleep = s.asleep;
});

function renderPins() {
  pins.replaceChildren(...(native ? apps.getPins() : []).map((p) =>
    h("button", { className: "dock-btn dock-pin", ariaLabel: p.label, onclick: () => apps.launch(p.pkg) },
      h("img", { src: p.icon, alt: "" }))));
}

subscribe((s) => {
  const art = artMode(s.spotify?.now) === "art" ? s.spotify.now.art : null; // a browser's own icon isn't the song's art
  if (art) { if (dockArt.src !== art) dockArt.src = art; } else dockArt.removeAttribute("src");
  nowBtn.classList.toggle("playing", !!s.spotify?.now?.is_playing);
  const v = s.voice.state;
  paintFace();
  for (const e of [dockEyes, pillEyes]) zoro.setEyes(e, zoro.eyesState(v, s.busy));
  // Floating caption so a voice turn works from any screen. It goes away shortly after Zoro finishes, or when
  // swiped. Only react to voice changes: other state (Spotify polls every few seconds) must not re-arm the timer.
  const key = `${v}|${s.voice.heard}|${s.voice.caption}`;
  if (key === pillKey) return;
  if (v === "listening" && !pillKey.startsWith("listening")) pillDismissed = false; // a new turn shows it again
  if (v === "idle" && pillKey && !pillKey.startsWith("idle")) document.querySelectorAll(".eyes").forEach((e) => zoro.react(e, "happy")); // answered
  pillKey = key;
  pillText.textContent = v === "listening" ? "Listening…" : v === "thinking" ? s.voice.heard || "Thinking…" : s.voice.caption || "";
  clearTimeout(pillTimer);
  pill.hidden = pillDismissed || (v === "idle" && !s.voice.caption);
  if (v === "idle") pillTimer = setTimeout(() => (pill.hidden = true), 2500);
});

// Desk notifications: a banner over any app until you tap or swipe it away.
const noticeTitle = h("div", { className: "notice-title" });
const noticeBody = h("div", { className: "notice-body" });
const noticeTime = h("span", { className: "mono dim" });
const notice = h("button", { className: "notice", hidden: true, ariaLabel: "Dismiss notification", onclick: dismissNotice },
  zoro.eyes("xs"), h("span", { className: "notice-text" }, noticeTitle, noticeBody), noticeTime);
subscribe((s) => {
  const n = s.notice;
  notice.hidden = !n;
  if (!n) return;
  noticeTitle.textContent = n.title;
  noticeBody.textContent = n.body;
  noticeBody.hidden = !n.body;
  noticeTime.textContent = new Date(n.at * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
});

// While Zoro listens, the eyes open wider the louder you speak (web mic only; a phone-recorded turn has no levels,
// so the eyes just breathe). The level arrives every 50 ms, and only during a turn.
window.addEventListener("moggr:level", (e) => {
  const o = zoro.openness(e.detail.rms, e.detail.floor).toFixed(2);
  document.querySelectorAll(".eyes.listening").forEach((el) => el.style.setProperty("--lvl", o));
});

// Swipe a floating banner sideways or off its edge (dir 1: down, for the pill; -1: up, for the notice) to dismiss it.
// A plain tap still does the banner's own thing.
function swipeAway(el, dir, away) {
  let drag = null;
  el.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, moved: false }; el.setPointerCapture(e.pointerId); });
  el.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = Math.max(0, (e.clientY - drag.y) * dir); // only toward the edge
    if (Math.abs(dx) > 8 || dy > 8) drag.moved = true;
    el.style.setProperty("--dx", `${dx}px`);
    el.style.setProperty("--dy", `${dy * dir}px`);
    el.style.opacity = String(1 - Math.min(0.8, Math.max(Math.abs(dx), dy * 2) / 200));
  });
  const release = (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = (e.clientY - drag.y) * dir;
    if (e.type === "pointerup" && (Math.abs(dx) > 70 || dy > 36)) away();
    el.style.removeProperty("--dx"); el.style.removeProperty("--dy"); el.style.opacity = "";
  };
  el.addEventListener("pointerup", release);
  el.addEventListener("pointercancel", release); // e.g. a system gesture took over: snap back
  // capture, so a drag that ends on the banner isn't also a tap on it
  el.addEventListener("click", (e) => { if (drag?.moved) { e.preventDefault(); e.stopImmediatePropagation(); } drag = null; }, true);
}
swipeAway(pill, 1, () => { pillDismissed = true; pill.hidden = true; });
swipeAway(notice, -1, dismissNotice);

// While Zoro is thinking or talking, a tap anywhere stops it instantly, and that tap does nothing else.
// (Voice barge-in is unreliable on the Moto: its call-mode echo canceller mutes your voice during playback.)
let stoppedAt = 0;
document.addEventListener("pointerdown", (e) => {
  if (voice.state !== "thinking" && voice.state !== "speaking") return;
  e.preventDefault(); e.stopPropagation();
  stoppedAt = performance.now();
  voice.talk();
  if (notice.contains(e.target)) dismissNotice(); // tapping the banner being read out means "stop, and I've seen it"
}, true);
document.addEventListener("click", (e) => {
  if (performance.now() - stoppedAt < 700) { e.preventDefault(); e.stopPropagation(); }
}, true);

// Swipe right from the left edge of the view goes Home, like CarPlay.
let swipe = null;
view.addEventListener("touchstart", (e) => { const t = e.touches[0]; swipe = t.clientX - view.getBoundingClientRect().left < 28 ? t.clientX : null; }, { passive: true });
view.addEventListener("touchend", (e) => { if (swipe != null && e.changedTouches[0].clientX - swipe > 80) go("home"); swipe = null; });

document.body.prepend(dock);
document.body.append(backdrop, pill, notice, sleepCover);
window.addEventListener("hashchange", render);
window.addEventListener("moggr:pins", renderPins);
// The dock shows minutes, so wake once a minute, on the minute.
const tick = () => { dockTime.textContent = hhmm(); paintFace(); setTimeout(tick, 60_000 - (Date.now() % 60_000)); };
tick();
renderPins();
start();
render();
navigator.serviceWorker?.register("/sw.js");
// Giant numerals are sized for Roboto Flex's compressed width; until it has loaded (or if it never does), a wider
// fallback font gets smaller sizes so the time still fits.
document.fonts?.load('760 100px "Roboto Flex"', "0123456789:").then((loaded) => {
  if (loaded.length) document.documentElement.classList.add("flex");
}).catch(() => {});
