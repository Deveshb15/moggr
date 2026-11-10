// Talk to Zoro as a conversation: one wake ("Hey Zoro" or a tap) opens it, follow-ups need no wake word,
// and a tap anywhere stops Zoro (voice barge-in: see BARGE). /api/voice streams the answer as NDJSON and
// each sentence is spoken as soon as it arrives.

/** Voice-activity rules, kept pure so they can be tested. All times in ms, levels as RMS (0..1). */
export const VAD = { strictFrames: 3, minLevel: 0.012, startRatio: 2.5, endSilence: 800, noSpeechTimeout: 6000, maxLength: 15000 };
/** Follow-up window after Zoro answers: how long to wait for you to start talking again. */
export const FOLLOW_UP_MS = 7000;
/** Barge-in, tuned on the Moto's echo canceller (see the measured traces in app.test.mjs):
 *  - the canceller leaks Zoro's voice for ~300 ms after playback starts, so the first `calibrateMs` are ignored
 *    and the echo floor is learned over the next `floorMs`;
 *  - while Zoro talks it also crushes *your* voice to brief bursts, so the bar is low (`minLevel`) and short
 *    (`holdMs`); single echo spikes (max 0.012 measured) don't last long enough to count.
 *  `decay` smooths the level so the quiet gaps between syllables don't reset the timer. */
// ponytail: voice barge-in is OFF. On the Moto, once Zoro's audio plays with the mic open, Android's call-mode
// echo canceller mutes your voice to ~0.004 RMS while letting echo spikes of ~0.025 through, so the detector both
// misses you and interrupts itself (measured 2026-11-10). Tap-anywhere stops Zoro instead. Re-enable once the
// launcher has its own echo canceller (native capture + playback reference).
export const BARGE = { voice: false, minLevel: 0.012, ratio: 3, holdMs: 100, calibrateMs: 400, floorMs: 400, decay: 0.85,
  thinkFrames: 8, thinkWindowMs: 800 }; // before Zoro speaks: ~0.4 s of actual voice, so a click or bump can't cancel your question

/** Peak-hold smoothing: rises instantly with your voice, falls gradually between syllables. */
export const smooth = (prev, rms) => Math.max(rms, prev * BARGE.decay);

/** Decide what the recorder should do next given the elapsed time and what the mic has heard. */
export function vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel = 0, noSpeechTimeout = VAD.noSpeechTimeout, strict = false }) {
  if (heardSpeechAt == null) {
    if (elapsed < noSpeechTimeout) return "wait";
    // You started this turn yourself, so send faint sound anyway (the server's Whisper filter decides).
    // Follow-ups open on their own: without clear speech, end — otherwise Whisper "hears" phrases in room noise.
    return !strict && maxLevel > VAD.minLevel ? "stop" : "cancel";
  }
  if (elapsed >= VAD.maxLength) return "stop";
  return elapsed - lastLoudAt >= VAD.endSilence ? "stop" : "wait";
}

export const isLoud = (rms, floor) => rms > Math.max(VAD.minLevel, floor * VAD.startRatio);

/** True once your voice has stayed above Zoro's own echo long enough to count as an interruption. */
export function bargeStep({ rms, echoFloor, loudSince, now }) {
  const loud = rms > Math.max(BARGE.minLevel, echoFloor * BARGE.ratio);
  if (!loud) return { loudSince: null, barge: false };
  const since = loudSince ?? now;
  return { loudSince: since, barge: now - since >= BARGE.holdMs };
}

/** Parse a fetch body of newline-delimited JSON as it streams in. */
export async function* ndjson(body) {
  const reader = body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    const lines = buf.split("\n");
    buf = lines.pop();
    for (const l of lines) if (l.trim()) yield JSON.parse(l);
  }
  if (buf.trim()) yield JSON.parse(buf);
}

/** Minimal async queue: push() items, close() when done; next() resolves undefined once drained. */
export function queue() {
  const items = [];
  let wake = null, closed = false;
  return {
    push(x) { items.push(x); wake?.(); },
    close() { closed = true; wake?.(); },
    async next() {
      while (!items.length && !closed) await new Promise((r) => (wake = r));
      return items.shift();
    },
  };
}

/** Watches raw mic levels (every 50 ms) while Zoro thinks and speaks; step() returns true when you cut in.
 *  Before Zoro speaks there's no echo but a false stop would throw away your question, so it counts raw voiced
 *  frames (smoothing would stretch a click into "speech"). Call playing() when Zoro's audio starts. */
export function bargeWatch(roomFloor = 0) {
  let level = 0, loudSince = null, playingSince = null, floor = roomFloor, sum = 0, n = 0;
  const voiced = []; // times of loud raw frames while thinking
  return {
    playing(now) { playingSince ??= now; },
    step(rms, now) {
      level = smooth(level, rms);
      if (playingSince == null) {
        if (rms > Math.max(BARGE.minLevel, roomFloor * BARGE.ratio)) voiced.push(now);
        while (voiced.length && now - voiced[0] > BARGE.thinkWindowMs) voiced.shift();
        return voiced.length >= BARGE.thinkFrames;
      }
      const t = now - playingSince;
      if (t < BARGE.calibrateMs) { loudSince = null; return false; } // echo canceller still converging
      if (t < BARGE.calibrateMs + BARGE.floorMs) floor = Math.max(roomFloor, (sum += rms) / ++n);
      const s = bargeStep({ rms: level, echoFloor: floor, loudSince, now });
      loudSince = s.loudSince;
      globalThis.__moggrTrace?.push([Math.round(now), +rms.toFixed(4), +level.toFixed(4), +floor.toFixed(4)]); // tuning aid
      return s.barge;
    },
  };
}

const rmsOf = (buf) => Math.sqrt(buf.reduce((a, v) => a + v * v, 0) / buf.length);

async function openMic() {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  });
  const ctx = new AudioContext();
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  ctx.createMediaStreamSource(stream).connect(analyser);
  const buf = new Float32Array(analyser.fftSize);
  return {
    stream,
    level: () => { analyser.getFloatTimeDomainData(buf); return rmsOf(buf); },
    close: () => { stream.getTracks().forEach((t) => t.stop()); ctx.close(); }, // frees the mic for the wake word
  };
}

export function createVoice({ post, onState }) {
  let state = "idle";
  let cancelRec = null; // stops recording early (tap while listening)
  let stopSpeech = null; // stops Zoro mid-reply (tap or barge-in)
  const set = (s, extra = {}) => { state = s; onState({ state: s, ...extra }); };

  /** Short two-tone chime; resolves once it has finished so it never ends up in the recording. */
  function beep(up = true) {
    try {
      const ctx = new AudioContext();
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.setValueAtTime(up ? 660 : 880, ctx.currentTime);
      o.frequency.linearRampToValueAtTime(up ? 880 : 660, ctx.currentTime + 0.12);
      g.gain.setValueAtTime(0.0001, ctx.currentTime);
      g.gain.exponentialRampToValueAtTime(up ? 0.2 : 0.12, ctx.currentTime + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.18);
      o.connect(g).connect(ctx.destination);
      o.start();
      o.stop(ctx.currentTime + 0.2);
      setTimeout(() => ctx.close(), 400);
    } catch {}
    return new Promise((r) => setTimeout(r, 260));
  }

  function startRecorder(mic) {
    const rec = new MediaRecorder(mic.stream, { mimeType: "audio/webm;codecs=opus" });
    const parts = [];
    rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
    rec.start(250);
    return { mic, rec, parts };
  }

  /** Record one utterance. `carry`: a recording started on the still-open mic the moment you cut in.
   *  (Audio from while Zoro was talking is useless: the phone's echo canceller crushes your voice then.)
   *  Returns { blob, mic, floor }; the caller closes the mic (or keeps it for voice barge-in). */
  async function record({ noSpeechTimeout, carry = null, strict = false, opened = null }) {
    const interrupting = !!carry;
    const { mic, rec, parts } = carry || startRecorder(await (opened || openMic()));
    const t0 = performance.now();
    let floor = interrupting ? 0.01 : 1, heardSpeechAt = interrupting ? 0 : null, lastLoudAt = 0, maxLevel = 0, loudFrames = 0;
    const quiet = [];
    const outcome = await new Promise((resolve) => {
      cancelRec = () => resolve(heardSpeechAt == null ? "cancel" : "stop");
      const tick = setInterval(() => {
        const rms = mic.level();
        const elapsed = performance.now() - t0;
        maxLevel = Math.max(maxLevel, rms);
        if (!interrupting && elapsed < 300) {
          // Room noise (exactly 0 when noise suppression gates it). Follow-ups use the average so background
          // music doesn't open a turn; a turn you started uses the quietest moment, in case you talk right away.
          quiet.push(rms);
          floor = strict ? quiet.reduce((a, b) => a + b) / quiet.length : Math.min(floor, rms);
        }
        else if (isLoud(rms, floor)) {
          // Follow-ups open on their own, so a click or a breath must not count: ask for ~150 ms of unbroken voice.
          if (++loudFrames >= (strict ? VAD.strictFrames : 1)) heardSpeechAt ??= elapsed;
          lastLoudAt = elapsed;
        } else loudFrames = 0;
        const step = vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel, noSpeechTimeout, strict });
        globalThis.__moggrTrace?.push(["rec", Math.round(elapsed), +rms.toFixed(4), +floor.toFixed(4)]); // tuning aid
        if (step !== "wait") { clearInterval(tick); resolve(step); }
      }, 50);
    });
    cancelRec = null;
    const done = new Promise((r) => (rec.onstop = r));
    rec.stop();
    await done;
    const blob = new Blob(parts, { type: "audio/webm" });
    globalThis.__moggrBlobs?.push(blob); // tuning aid: inspect what was sent
    return { blob: outcome === "stop" && blob.size > 2000 ? blob : null, mic, floor: Math.min(floor, 0.02) };
  }

  const speakPiece = (text, signal) =>
    fetch("/api/speak", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }), signal })
      .then((r) => (r.ok ? r.blob() : null)).catch(() => null);

  /** One turn: listen, stream Zoro's answer and speak it sentence by sentence as it arrives.
   *  Returns { reply } to keep the conversation going, { end: caption } to finish it, or (voice barge-in
   *  only) { carry } with you already being recorded. */
  async function turn({ followUp, carry }) {
    set("listening", followUp ? { caption: "" } : {});
    const opened = carry ? null : openMic(); // opening takes ~0.4 s: do it during the chime so your first word isn't cut
    opened?.catch(() => {}); // a refusal surfaces from record() below
    if (!carry) await beep(!followUp);
    const { blob, mic, floor } = await record({ noSpeechTimeout: followUp ? FOLLOW_UP_MS : VAD.noSpeechTimeout, carry, strict: followUp, opened });
    if (!blob) { mic.close(); return { end: followUp ? "" : "Didn't hear anything" }; }
    set("thinking", { heard: "" });

    const ctrl = new AbortController();
    const pieces = queue();
    let heard = "", spoken = "", result = {}, player = null, by = null;
    const interrupt = (who) => { if (by) return; by = who; ctrl.abort(); player?.pause(); player?.onended?.(); pieces.close(); };
    stopSpeech = () => interrupt("tap");
    const barge = BARGE.voice ? bargeWatch(floor) : null;
    if (!barge) mic.close(); // a closed mic also keeps Android out of call mode, so Zoro plays at full quality
    const watch = barge && setInterval(() => { if (barge.step(mic.level(), performance.now())) interrupt("voice"); }, 50);

    let synth = Promise.resolve(); // one sentence at a time, in order (the server synthesizes one at a time anyway)
    const reading = (async () => {
      const r = await fetch(`/api/voice?follow_up=${followUp}`, { method: "POST", body: blob, headers: { "Content-Type": "audio/webm" }, signal: ctrl.signal });
      if (!r.ok) return (result = { type: "error", error: r.status === 409 ? "Zoro is still answering" : "Zoro didn't answer" });
      for await (const ev of ndjson(r.body)) {
        if (ev.type === "heard") set("thinking", { heard: (heard = ev.text) });
        else if (ev.type === "say") {
          pieces.push((synth = synth.then(() => speakPiece(ev.text, ctrl.signal)))); // queued behind the previous one
          spoken += (spoken ? " " : "") + ev.text;
        }
        else result = ev;
      }
    })().catch(() => {}).finally(() => pieces.close());

    for (let next; (next = await pieces.next()) && !by;) {
      const audio = await next;
      if (!audio || by) continue;
      set("speaking", { heard, caption: spoken });
      const url = URL.createObjectURL(audio);
      player = new Audio(url);
      player.onplaying = () => barge?.playing(performance.now());
      await new Promise((r) => { player.onended = player.onerror = r; player.play().catch(r); });
      URL.revokeObjectURL(url);
    }
    await reading;
    clearInterval(watch);
    stopSpeech = null;
    if (by === "voice") return { carry: startRecorder(mic) }; // Zoro is silent now: record you on the open mic
    if (barge) mic.close();
    if (by === "tap") return { end: spoken };
    if (result.type === "end") return { end: followUp ? "" : "Didn't catch that" };
    if (result.type !== "done") return { end: result.error || "Zoro didn't answer" };
    if (result.earcon) await beep(false);
    const caption = result.reply?.trim() || spoken || "Done";
    return result.end ? { end: caption } : { reply: caption };
  }

  /** Read a notification aloud after a chime, with the music down. Only when Zoro is idle; a tap stops it. */
  async function announce(pieces) {
    if (state !== "idle" || !pieces?.length) return;
    let stopped = false, player = null;
    stopSpeech = () => { stopped = true; player?.pause(); player?.onended?.(); };
    set("speaking", { heard: "", caption: "" });
    const ducking = post("/api/duck").catch(() => {});
    try {
      await beep(true);
      let synth = Promise.resolve();
      const audio = pieces.map((text) => (synth = synth.then(() => speakPiece(text)))); // in order, one at a time
      for (const next of audio) {
        const blob = await next;
        if (stopped) break;
        if (!blob) continue;
        const url = URL.createObjectURL(blob);
        player = new Audio(url);
        await new Promise((r) => { player.onended = player.onerror = r; player.play().catch(r); });
        URL.revokeObjectURL(url);
      }
    } finally {
      stopSpeech = null;
      set("idle", { caption: "" });
      ducking.then(() => post("/api/unduck").catch(() => {}));
    }
  }

  /** Start a conversation; tap while listening sends early, tap while Zoro thinks or speaks ends it. */
  async function talk() {
    if (state === "listening") return cancelRec?.();
    if (state !== "idle") return stopSpeech?.(); // thinking or speaking: stop Zoro and end the conversation
    let caption = "", ducking = null;
    try {
      set("listening");
      ducking = post("/api/duck").catch(() => {}); // music down for the whole conversation, without delaying the chime
      let followUp = false, carry = null;
      for (;;) {
        const t = await turn({ followUp, carry });
        if (t.end !== undefined) { caption = t.end || caption; break; } // silent follow-up keeps the last answer
        caption = t.reply ?? caption;
        carry = t.carry || null; // you talked over Zoro: keep that recording going, no chime
        followUp = true;         // otherwise keep listening for a follow-up
      }
    } catch (e) {
      caption = e?.name === "NotAllowedError" ? "Microphone is blocked" : "Voice failed — try again";
    } finally {
      set("idle", { caption });
      ducking?.then(() => post("/api/unduck").catch(() => {})); // after the duck lands, or a quick cancel leaves music down
    }
  }

  return { talk, announce, get state() { return state; } };
}
