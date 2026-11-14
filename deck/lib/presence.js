/** Sitting-down detection. Runs only while the phone is charging, awake, on screen and Zoro is idle, so it never
 *  drains the battery. About once a second it takes a 32x24 grey frame from the front camera and compares it with
 *  the last one; no frame leaves the phone. 5 minutes of stillness dims the screen, and motion brings it back.
 *  90 minutes at the desk without a 5-minute break gives one "time to stretch" notice. */
export const PRESENCE = { threshold: 6, awayMs: 5 * 60_000, nudgeMs: 90 * 60_000, everyMs: 1000, w: 32, h: 24 };

/** Mean absolute difference of two grey frames (0..255); 0 for a missing or mismatched frame. */
export function motionScore(a, b) {
  if (!a || !b || a.length !== b.length) return 0;
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += Math.abs(a[i] - b[i]);
  return sum / a.length;
}

/** One tick. p = { lastMotion, since, nudged } (times in ms). Returns the next p, whether you're away,
 *  and whether to nudge now. A sitting starts at the first motion and ends after awayMs of stillness. */
export function presenceStep(p, moved, now) {
  let { lastMotion, since, nudged } = p;
  if (moved) {
    lastMotion = now;
    if (since == null) { since = now; nudged = false; }
  }
  const away = lastMotion == null || now - lastMotion >= PRESENCE.awayMs;
  if (away) { since = null; nudged = false; }
  const nudge = !away && !nudged && since != null && now - since >= PRESENCE.nudgeMs;
  if (nudge) nudged = true;
  return { p: { lastMotion, since, nudged }, away, nudge };
}

const grey = (rgba) => {
  const out = new Uint8Array(rgba.length / 4);
  for (let i = 0; i < out.length; i++) out[i] = (rgba[i * 4] * 3 + rgba[i * 4 + 1] * 6 + rgba[i * 4 + 2]) / 10;
  return out;
};

/** Starts and stops the camera as the deck's state allows. onAway(bool) dims the screen; onNudge() says stretch. */
export function startPresence({ subscribe, onAway, onNudge, log = () => {} }) {
  let stream = null, starting = false, timer = null, prev = null, p = null, last = null;
  const want = (s) => !!s.battery?.charging && !s.asleep && !document.hidden && s.voice?.state === "idle";

  function stop() {
    clearInterval(timer);
    timer = null;
    stream?.getTracks().forEach((t) => t.stop());
    stream = prev = p = null;
    onAway(false);
  }

  async function begin() {
    starting = true;
    try {
      const s = await navigator.mediaDevices.getUserMedia({ audio: false,
        video: { facingMode: "user", width: { ideal: 160 }, height: { ideal: 120 }, frameRate: { ideal: 2, max: 5 } } });
      if (!want(last)) { s.getTracks().forEach((t) => t.stop()); return; } // things changed while it opened
      stream = s;
      const video = Object.assign(document.createElement("video"), { srcObject: s, muted: true, playsInline: true });
      await video.play();
      if (stream !== s) return; // stopped while the video started
      const c = Object.assign(document.createElement("canvas"), { width: PRESENCE.w, height: PRESENCE.h });
      const ctx = c.getContext("2d", { willReadFrequently: true });
      p = { lastMotion: Date.now(), since: Date.now(), nudged: false }; // the phone just woke: assume you're here
      timer = setInterval(() => {
        ctx.drawImage(video, 0, 0, c.width, c.height);
        const frame = grey(ctx.getImageData(0, 0, c.width, c.height).data);
        const moved = motionScore(prev, frame) > PRESENCE.threshold;
        prev = frame;
        const step = presenceStep(p, moved, Date.now());
        p = step.p;
        onAway(step.away);
        if (step.nudge) onNudge();
      }, PRESENCE.everyMs);
    } catch (e) {
      log(`presence camera failed ${e?.name}`); // no camera or permission: simply stays off
    } finally {
      starting = false;
    }
  }

  const check = () => {
    if (!last) return;
    if (want(last)) { if (!stream && !starting) begin(); }
    else if (stream) stop();
  };
  const off = subscribe((s) => { last = s; check(); });
  document.addEventListener("visibilitychange", check);
  return () => { off(); document.removeEventListener("visibilitychange", check); stop(); };
}
