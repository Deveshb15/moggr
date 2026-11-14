import { h, html, icons } from "../lib/icons.js";
import { native, toast } from "../store.js";

export const PRESETS = [{ label: "Focus", min: 25 }, { label: "Deep", min: 50 }, { label: "Break", min: 5 }];

// Timer state lives at module level so it keeps running while you visit other apps.
const timer = { preset: 0, total: 25 * 60_000, endsAt: null, left: 25 * 60_000 };

/** What Home's Focus tile shows: the time left while running, else the preset's length. */
export const focusStatus = (now = Date.now()) =>
  timer.endsAt != null ? `${Math.ceil(remaining(timer, now) / 60_000)} min left` : `${PRESETS[timer.preset].label} · ${PRESETS[timer.preset].min} min`;

/** Milliseconds left: counts down while running, frozen while paused. */
export function remaining(t = timer, now = Date.now()) {
  return t.endsAt == null ? t.left : Math.max(0, t.endsAt - now);
}

function chime() {
  try {
    const ctx = new AudioContext();
    [0, 0.25, 0.5].forEach((at, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = [660, 880, 990][i];
      g.gain.setValueAtTime(0.001, ctx.currentTime + at);
      g.gain.exponentialRampToValueAtTime(0.3, ctx.currentTime + at + 0.02);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + at + 0.6);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + at);
      o.stop(ctx.currentTime + at + 0.65);
    });
    setTimeout(() => ctx.close(), 1500); // WebView caps live audio contexts
  } catch {}
}

let doneTimer = null;
function armDone() {
  clearTimeout(doneTimer);
  if (timer.endsAt == null) return;
  doneTimer = setTimeout(() => {
    timer.left = 0;
    timer.endsAt = null;
    chime();
    native?.haptic();
    toast(`${PRESETS[timer.preset].label} done`);
    window.dispatchEvent(new Event("moggr:focus"));
  }, timer.endsAt - Date.now());
}

function setLength(i, min = PRESETS[i].min) {
  timer.preset = i;
  timer.total = timer.left = min * 60_000;
  timer.endsAt = null;
}

/** start (optional minutes) / pause / stop — from the buttons, voice commands and Zoro. */
export function control(op, minutes) {
  if (op === "start") {
    if (minutes) setLength(Math.max(0, PRESETS.findIndex((p) => p.min === minutes)), minutes);
    if (timer.endsAt == null) {
      if (!timer.left) timer.left = timer.total;
      timer.endsAt = Date.now() + timer.left;
    }
  } else if (op === "pause" && timer.endsAt != null) {
    timer.left = remaining(timer);
    timer.endsAt = null;
  } else if (op === "stop") {
    setLength(timer.preset, timer.total / 60_000);
  }
  armDone();
  globalThis.window?.dispatchEvent(new Event("moggr:focus"));
}

export function mount(el) {
  const R = 88, C = 2 * Math.PI * R;
  const ring = html(`<svg viewBox="-100 -100 200 200" class="focus-ring"><circle r="${R}" class="track"/><circle r="${R}" class="prog" stroke-dasharray="${C}" transform="rotate(-90)"/></svg>`);
  const prog = ring.querySelector(".prog");
  const time = h("div", { className: "f-time" });
  const label = h("div", { className: "f-label" });
  const toggle = h("button", { className: "f-main", ariaLabel: "Start or pause" });
  const reset = h("button", { className: "f-ghost", ariaLabel: "Reset" }, html(icons.reset));
  const chips = h("div", { className: "chips" }, ...PRESETS.map((p, i) =>
    h("button", { className: "chip", textContent: `${p.label} · ${p.min}m`, onclick: () => pick(i) })));

  el.append(h("div", { className: "focusapp" },
    h("div", { className: "f-dial" }, ring, h("div", { className: "f-center" }, time, label)),
    h("div", { className: "f-side" }, chips, h("div", { className: "f-ctrl" }, toggle, reset))));

  function pick(i) {
    setLength(i);
    armDone();
    render();
  }
  toggle.onclick = () => {
    native?.haptic();
    control(timer.endsAt == null ? "start" : "pause");
  };
  reset.onclick = () => pick(timer.preset);

  let shown; // the play/pause icon on screen, swapped only when it changes
  function render() {
    const ms = remaining(timer);
    const s = Math.ceil(ms / 1000);
    time.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    label.textContent = timer.endsAt ? PRESETS[timer.preset].label : !ms ? "Done" : ms === timer.total ? "Ready" : "Paused";
    prog.setAttribute("stroke-dashoffset", String(C * (1 - ms / timer.total)));
    if (shown !== !!timer.endsAt) { shown = !!timer.endsAt; toggle.replaceChildren(html(shown ? icons.pause : icons.play)); }
    [...chips.children].forEach((c, i) => c.classList.toggle("on", i === timer.preset));
  }
  // Tick only while running; paused or ready, nothing moves. Hidden, it stops too (the chime has its own timer)
  // and catches up when you come back.
  let t;
  const loop = () => {
    clearTimeout(t);
    if (document.hidden) return;
    render();
    if (timer.endsAt != null) t = setTimeout(loop, 250);
  };
  loop();
  window.addEventListener("moggr:focus", loop);
  document.addEventListener("visibilitychange", loop);
  return () => {
    clearTimeout(t);
    window.removeEventListener("moggr:focus", loop);
    document.removeEventListener("visibilitychange", loop);
  };
}
