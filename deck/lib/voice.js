// Talk to Zoro as a conversation: one wake ("Hey Zoro" or a tap) opens it, follow-ups need no wake word,
// and a tap anywhere stops Zoro (voice barge-in: see BARGE). /api/voice streams the answer as NDJSON and
// each sentence is spoken as soon as it arrives.

/** Voice-activity rules, kept pure so they can be tested. All times in ms, levels as RMS (0..1). */
// ponytail: minLevel and startRatio are first guesses for the unprocessed mic (MIC); set them from the logged levels.
export const VAD = { strictFrames: 3, minLevel: 0.004, startRatio: 2.5, endSilence: 600, noSpeechTimeout: 6000,
  maxLength: 15000, floorWindowMs: 2000 };
/** Follow-up window after Zoro answers: how long to wait for you to start talking again. */
export const FOLLOW_UP_MS = 7000;
export const CONTINUE_MS = 4000; // you paused mid-sentence: how long Zoro waits for the rest
export const SONG_MS = 10000;   // "what's this song?": AudD needs ~10 s of the room
export const LOOK_COUNT = 3;    // "what's this?": seconds of countdown before the photo
/** Photo size for "what's this?": at most `max` px wide, never upscaled. */
export const photoSize = (w, h, max = 1024) => { const k = Math.min(1, max / w); return [Math.round(w * k), Math.round(h * k)]; };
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

/** Questions are recorded without phone-call processing: on the Moto, echo cancellation and noise suppression treat
 *  speech from across the desk as noise. The mic is closed whenever Zoro talks, so there's no echo to cancel — turning
 *  voice barge-in back on (BARGE.voice) turns them back on. */
export const MIC = { echoCancellation: BARGE.voice, noiseSuppression: BARGE.voice, autoGainControl: true };

/** Calibration overrides on top of `base`: only known keys, and only values of the same type. */
export function tuned(base, over) {
  const out = { ...base };
  for (const [k, v] of Object.entries(over && typeof over === "object" ? over : {})) {
    if (k in base && typeof v === typeof base[k]) out[k] = v;
  }
  return out;
}
/** Set over Chrome remote debugging during calibration, e.g. localStorage["moggr.voiceTune"] =
 *  '{"vad":{"endSilence":550},"mic":{"autoGainControl":false},"gate":{"min":10,"margin":3}}'; reload to apply. */
export const TUNE = (() => {
  try { return JSON.parse(globalThis.localStorage?.getItem("moggr.voiceTune") || "{}") || {}; } catch { return {}; }
})();
Object.assign(VAD, tuned(VAD, TUNE.vad));
Object.assign(MIC, tuned(MIC, TUNE.mic));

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

/** Classifies each 50 ms mic level. A turn you started counts speech from the very first frame: its floor is the
 *  quietest level of the last VAD.floorWindowMs (the gaps between words keep that at room level), seeded with the
 *  previous turn's floor. Follow-ups open on their own, so they first learn the room for 300 ms (music must not open
 *  a turn) and then need several loud frames in a row — a click or a breath doesn't count. */
export function levelTracker({ strict = false, seed = null } = {}) {
  const recent = [], quiet = [];
  let floor = seed ?? 1, run = 0, liveAt = null;
  return {
    get floor() { return floor; },
    step(rms, elapsed) {
      // Android's mic delivers exact zeros for its first ~0.4 s; learning the room from those set a floor of 0, so a
      // follow-up took room noise for speech and recorded the full 15 s (measured on the Moto, every follow-up).
      if (rms <= 0) return { loud: false, speech: false };
      liveAt ??= elapsed;
      elapsed -= liveAt;
      if (strict && elapsed < 300) {
        quiet.push(rms);
        floor = quiet.reduce((a, b) => a + b) / quiet.length;
        return { loud: false, speech: false };
      }
      if (!strict) {
        recent.push([elapsed, rms]);
        while (recent[0][0] < elapsed - VAD.floorWindowMs) recent.shift();
        floor = Math.min(...recent.map((r) => r[1]), seed != null && elapsed < VAD.floorWindowMs ? seed : Infinity);
      }
      const loud = isLoud(rms, floor);
      run = loud ? run + 1 : 0;
      return { loud, speech: run >= (strict ? VAD.strictFrames : 1) };
    },
  };
}

const pct = (xs, p) => (xs.length ? [...xs].sort((a, b) => a - b)[Math.min(xs.length - 1, Math.floor(p * xs.length))] : 0);

/** One log line per turn: how long each stage took (ms), "-" where the turn never got there. */
export function turnSummary(m) {
  const d = (a, b) => (m[a] != null && m[b] != null ? m[b] - m[a] : "-");
  return `mic=${d("start", "mic")} speech=${d("mic", "speech")} eos=${d("speech", "eos")} stt=${d("sent", "heard")}` +
    ` say=${d("heard", "say1")} tts=${d("say1", "tts1")} play=${d("tts1", "play1")} answer=${d("eos", "play1")}` +
    ` total=${d("start", "end")}`;
}

/** True once your voice has stayed above Zoro's own echo long enough to count as an interruption. */
export function bargeStep({ rms, echoFloor, loudSince, now }) {
  const loud = rms > Math.max(BARGE.minLevel, echoFloor * BARGE.ratio);
  if (!loud) return { loudSince: null, barge: false };
  const since = loudSince ?? now;
  return { loudSince: since, barge: now - since >= BARGE.holdMs };
}

/** A sentence as one-line caption parts of at most about `max` characters, split evenly at word boundaries, so it
 *  reads a few words at a time in step with the voice instead of ending in "…". */
export function captionParts(text, max = 42) {
  const n = Math.ceil(text.length / max), target = text.length / n, parts = [];
  let cur = "";
  for (const w of text.trim().split(/\s+/)) {
    if (cur && parts.length < n - 1 && cur.length + 1 + w.length / 2 >= target) { parts.push(cur); cur = w; }
    else cur = cur ? `${cur} ${w}` : w;
  }
  return cur ? [...parts, cur] : parts;
}

/** Which part is being spoken `t` seconds into `dur`, taking the speaking rate as even across the sentence. */
export function partAt(parts, t, dur) {
  if (!(dur > 0) || !Number.isFinite(dur)) return 0;
  const total = parts.reduce((a, p) => a + p.length, 0);
  let acc = 0;
  for (let i = 0; i < parts.length; i++) if (t / dur < (acc += parts[i].length) / total) return i;
  return parts.length - 1;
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
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { ...MIC } });
  let ctx, analyser;
  try {
    ctx = new AudioContext();
    analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
  } catch (e) {
    stream.getTracks().forEach((t) => t.stop()); // never leave the mic open (and the wake word locked out)
    ctx?.close();
    throw e;
  }
  const buf = new Float32Array(analyser.fftSize);
  const s = stream.getAudioTracks()[0]?.getSettings?.() || {};
  return {
    stream,
    settings: `ec=${s.echoCancellation} ns=${s.noiseSuppression} agc=${s.autoGainControl} rate=${s.sampleRate}`,
    level: () => { analyser.getFloatTimeDomainData(buf); return rmsOf(buf); },
    close: () => { stream.getTracks().forEach((t) => t.stop()); ctx.close(); }, // frees the mic for the wake word
  };
}

let lastFloor = null; // the room's level at the end of the last turn: the next one starts from it

export function createVoice({ post, onState, log = () => {}, native = null }) {
  let state = "idle";
  let cancelRec = null; // stops recording early (tap while listening)
  let turnWaiter = null, earlyAudio = null; // a wake turn the phone records itself (see nativeRecord)
  let stopSpeech = null; // stops Zoro mid-reply: (why) "tap" listens again, "stop" and "wake" end the conversation
  let pendingWake = null; // a "Hey Zoro" said while Zoro was talking: starts once the current conversation unwinds
  let playing = ["", ""]; // the piece Zoro is saying and the one before (a wake word in them is Zoro, not you)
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

  /** A soft, short tick: Zoro heard the end of your question (quieter and shorter than the chime). */
  function tick() {
    try {
      const ctx = new AudioContext(), o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = 740;
      g.gain.setValueAtTime(0.0001, ctx.currentTime);
      g.gain.exponentialRampToValueAtTime(0.08, ctx.currentTime + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.09);
      o.connect(g).connect(ctx.destination);
      o.start();
      o.stop(ctx.currentTime + 0.1);
      setTimeout(() => ctx.close(), 300);
    } catch {}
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
  async function record({ noSpeechTimeout, carry = null, strict = false, opened = null, mark = () => {} }) {
    const interrupting = !!carry;
    let started = carry;
    if (!started) {
      const m = await (opened || openMic());
      try { started = startRecorder(m); } catch (e) { m.close(); throw e; }
    }
    const { mic, rec, parts } = started;
    const t0 = performance.now();
    const lv = levelTracker({ strict: strict && !interrupting, seed: interrupting ? 0.01 : lastFloor });
    let heardSpeechAt = interrupting ? 0 : null, lastLoudAt = 0, maxLevel = 0;
    const levels = [];
    let tick;
    const outcome = await new Promise((resolve) => {
      cancelRec = () => resolve(heardSpeechAt == null ? "cancel" : "stop");
      tick = setInterval(() => {
        const rms = mic.level();
        const elapsed = performance.now() - t0;
        maxLevel = Math.max(maxLevel, rms);
        levels.push(rms);
        const { loud, speech } = lv.step(rms, elapsed);
        if (speech && heardSpeechAt == null) { heardSpeechAt = elapsed; mark("speech"); }
        if (loud) lastLoudAt = elapsed;
        const step = vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel, noSpeechTimeout, strict });
        globalThis.__moggrTrace?.push(["rec", Math.round(elapsed), +rms.toFixed(4), +lv.floor.toFixed(4)]); // tuning aid
        globalThis.dispatchEvent?.(new CustomEvent("moggr:level", { detail: { rms, floor: lv.floor } })); // Zoro's eyes follow your voice
        if (step !== "wait") resolve(step);
      }, 50);
    });
    clearInterval(tick); // also after a tap cancelled it, so level reads stop right away
    cancelRec = null;
    const done = new Promise((r) => (rec.onstop = r));
    rec.stop();
    await done;
    const blob = new Blob(parts, { type: "audio/webm" });
    globalThis.__moggrBlobs?.push(blob); // tuning aid: inspect what was sent
    mark("eos");
    if (!strict) lastFloor = lv.floor;
    const f = (x) => x.toFixed(4);
    const stats = `reason=${outcome} speechAt=${heardSpeechAt == null ? "-" : Math.round(heardSpeechAt)}` +
      ` lastLoud=${Math.round(lastLoudAt)} floor=${f(lv.floor)} p50=${f(pct(levels, 0.5))} p90=${f(pct(levels, 0.9))}` +
      ` max=${f(maxLevel)} bytes=${blob.size}`;
    // the server treats under 1000 bytes as silence too; a quick "stop" is about that size
    return { blob: outcome === "stop" && blob.size > 1000 ? blob : null, mic, floor: Math.min(lv.floor, 0.02), stats };
  }

  /** "What's this song?": ~10 s of the room with no silence cut-off (a tap sends what it has so far). */
  async function recordSong() {
    const mic = await openMic();
    let started;
    try { started = startRecorder(mic); } catch (e) { mic.close(); throw e; }
    await new Promise((r) => { const t = setTimeout(r, SONG_MS); cancelRec = () => { clearTimeout(t); r(); }; });
    cancelRec = null;
    const done = new Promise((r) => (started.rec.onstop = r));
    started.rec.stop();
    await done;
    mic.close();
    const blob = new Blob(started.parts, { type: "audio/webm" });
    return { blob, stats: `song bytes=${blob.size}` };
  }

  /** "Zoro, what's this?": the front camera fills the screen, counts down, takes one JPEG and turns off.
   *  Nothing is kept on the phone; a tap during the countdown cancels. */
  async function snapshot() {
    const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "user", width: { ideal: 1280 } } });
    const view = Object.assign(document.createElement("div"), { className: "cam" });
    const video = Object.assign(document.createElement("video"), { srcObject: stream, muted: true, playsInline: true });
    const count = Object.assign(document.createElement("div"), { className: "cam-count" });
    view.append(video, count);
    document.body.append(view);
    try {
      await video.play();
      let cancelled = false;
      cancelRec = () => { cancelled = true; };
      view.onclick = () => cancelRec?.();
      for (let n = LOOK_COUNT; n > 0 && !cancelled; n--) { count.textContent = n; await new Promise((r) => setTimeout(r, 1000)); }
      cancelRec = null;
      if (cancelled) return { blob: null, stats: "photo cancelled" };
      const [w, h] = photoSize(video.videoWidth, video.videoHeight);
      const c = Object.assign(document.createElement("canvas"), { width: w, height: h });
      c.getContext("2d").drawImage(video, 0, 0, w, h);
      const blob = await new Promise((r) => c.toBlob(r, "image/jpeg", 0.85));
      return { blob, stats: `photo ${w}x${h} bytes=${blob?.size}` };
    } finally {
      cancelRec = null;
      stream.getTracks().forEach((t) => t.stop());
      view.remove();
    }
  }

  /** A wake turn the phone records itself, from just before "Hey Zoro" to the end of the question, so no words
   *  are lost while a web mic would open. Resolves { blob } (null: no speech or cancelled) or { fallback } when the
   *  recording can't be read, so the caller records on the web mic instead. */
  function nativeRecord(at, mark) {
    return new Promise((resolve) => {
      const finish = (outcome) => { clearTimeout(timer); turnWaiter = cancelRec = null; resolve(outcome); };
      const timer = setTimeout(() => { native?.cancelTurn?.(); finish("timeout"); }, VAD.maxLength + VAD.noSpeechTimeout + 4000);
      cancelRec = () => { native?.cancelTurn?.(); finish("cancel"); };
      turnWaiter = { at, finish };
      if (earlyAudio?.at === at) finish(earlyAudio.outcome);
      earlyAudio = null;
    }).then((outcome) => {
      mark("eos");
      if (outcome !== "done") return { blob: null, stats: `native outcome=${outcome}` };
      const b64 = native?.readTurn?.(String(at)) || "";
      if (!b64) return { fallback: true };
      const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
      return { blob: new Blob([bytes], { type: "audio/wav" }), stats: `native outcome=done bytes=${bytes.length}` };
    });
  }

  /** From the launcher: the phone finished recording wake turn `at` ("done", "none" or "cancel"). */
  function turnAudio(at, outcome) {
    if (turnWaiter?.at === at) return turnWaiter.finish(outcome);
    if (state === "listening" || pendingWake?.wakeAt === at) earlyAudio = { at, outcome }; // before its turn started
    else if (outcome === "done") native?.readTurn?.(String(at)); // nobody wants it: reading deletes it
  }

  const speakPiece = (text, signal, turnId) =>
    fetch("/api/speak", { method: "POST", body: JSON.stringify({ text }), signal,
      headers: { "Content-Type": "application/json", ...(turnId && { "X-Moggr-Turn": turnId }) } })
      .then((r) => (r.ok ? r.blob() : null)).catch(() => null);

  /** One turn: listen, stream Zoro's answer and speak it sentence by sentence as it arrives.
   *  Returns { reply } to keep the conversation going, { end: caption } to finish it, or (voice barge-in
   *  only) { carry } with you already being recorded. */
  async function turn({ followUp, carry, id, t0 = performance.now(), nativeAt = null, capture = null, prefix = null }) {
    const marks = { start: 0 };
    const mark = (k) => (marks[k] ??= Math.round(performance.now() - t0));
    const done = (reason, out) => { mark("end"); log(`turn end turn=${id} reason=${reason} ${turnSummary(marks)}`); return out; };
    set("listening", prefix ? { caption: `${prefix}…` } : followUp ? { caption: "" } : {});
    const webRecord = async () => {
      const opened = carry ? null : openMic(); // opening takes ~0.4 s: do it during the chime so your first word isn't cut
      opened?.then((m) => { mark("mic"); log(`mic open turn=${id} dt=${marks.mic} ${m.settings}`); }, () => {}); // a refusal surfaces from record()
      if (!carry && !prefix) await beep(!followUp); // mid-sentence: no chime, just keep listening
      return record({ noSpeechTimeout: prefix ? CONTINUE_MS : followUp ? FOLLOW_UP_MS : VAD.noSpeechTimeout, carry,
        strict: followUp && !prefix, opened, mark });
    };
    let rec;
    if (capture) { // the last answer asked for a photo ("look") or the song in the room ("song")
      try {
        rec = { ...(capture === "look" ? await snapshot() : await recordSong()), mic: { close() {}, level: () => 0 }, floor: lastFloor ?? VAD.minLevel };
      } catch (e) {
        log(`capture ${capture} failed turn=${id} ${e?.name}`);
        return done("capture", { end: capture === "look" ? "Camera is blocked" : "Microphone is blocked" });
      }
    } else if (nativeAt) { // the phone chimed the instant it heard "Hey Zoro" (played here it came late and cut the question)
      const n = await nativeRecord(nativeAt, mark);
      if (n.fallback) log(`native turn=${id} unreadable: web mic`);
      rec = n.fallback ? await webRecord() : { ...n, mic: { close() {}, level: () => 0 }, floor: lastFloor ?? VAD.minLevel };
    } else rec = await webRecord();
    let { blob, mic, floor, stats } = rec;
    log(`vad end turn=${id} dt=${marks.eos} ${stats}`);
    if (!blob && prefix) blob = new Blob([], { type: "audio/webm" }); // nothing more came: answer what was said
    if (!blob) { mic.close(); return done("no-speech", { end: followUp ? "" : "Didn't hear anything" }); }
    if (!capture) tick(); // "got it": the instant your question ends, long before the answer
    set("thinking", { heard: "" });

    const ctrl = new AbortController();
    const pieces = queue();
    let heard = "", spoken = "", result = {}, player = null, by = null;
    const interrupt = (who) => { if (by) return; by = who; ctrl.abort(); player?.pause(); player?.onended?.(); pieces.close(); };
    stopSpeech = (why = "tap") => interrupt(why);
    const barge = BARGE.voice ? bargeWatch(floor) : null;
    if (!barge) mic.close(); // a closed mic also keeps Android out of call mode, so Zoro plays at full quality
    const watch = barge && setInterval(() => { if (barge.step(mic.level(), performance.now())) interrupt("voice"); }, 50);

    let synth = Promise.resolve(); // one sentence at a time, in order (the server synthesizes one at a time anyway)
    const reading = (async () => {
      mark("sent");
      const r = await fetch(`/api/voice?follow_up=${followUp}`, { method: "POST", body: blob, signal: ctrl.signal,
        headers: { "Content-Type": blob.type || "audio/webm", "X-Moggr-Turn": id, ...(capture === "song" ? { "X-Moggr-Mode": "song" } : {}),
          ...(prefix ? { "X-Moggr-Prefix": encodeURIComponent(prefix) } : {}) } });
      if (!r.ok) return (result = { type: "error", error: r.status === 409 ? "Zoro is still answering" : "Zoro didn't answer" });
      for await (const ev of ndjson(r.body)) {
        if (ev.type === "heard") { mark("heard"); set("thinking", { heard: (heard = ev.text) }); }
        else if (ev.type === "say") {
          mark("say1");
          const text = ev.text;
          synth = synth.then(() => speakPiece(text, ctrl.signal, id)); // queued behind the previous one
          pieces.push(synth.then((audio) => ({ audio, text })));
          spoken += (spoken ? " " : "") + ev.text;
        }
        else result = ev;
      }
    })().catch(() => {}).finally(() => pieces.close());

    let said = ""; // the caption on screen: the part of the sentence being spoken now
    for (let next; (next = await pieces.next()) && !by;) {
      const { audio, text } = await next;
      if (!audio || by) continue;
      mark("tts1");
      playing = [playing[1], text];
      const parts = captionParts(text);
      set("speaking", { heard, caption: (said = parts[0]) });
      const url = URL.createObjectURL(audio);
      player = new Audio(url);
      player.onplaying = () => { mark("play1"); barge?.playing(performance.now()); };
      const p = player;
      p.ontimeupdate = () => { // ~4 times a second: move on to the next part as the audio reaches it
        const now = parts[partAt(parts, p.currentTime, p.duration)];
        if (now !== said) set("speaking", { heard, caption: (said = now) });
      };
      await new Promise((r) => { player.onended = player.onerror = r; player.play().catch(r); });
      URL.revokeObjectURL(url);
    }
    await reading;
    clearInterval(watch);
    stopSpeech = null;
    if (by === "voice") { // Zoro is silent now: record you on the open mic
      try { return { carry: startRecorder(mic) }; } catch (e) { mic.close(); throw e; }
    }
    if (barge) mic.close();
    if (by === "tap") return done("tap", { reply: said || spoken }); // you cut in: Zoro stops and listens
    if (by === "stop" || by === "wake") return done(by, { end: said || spoken });
    if (result.type === "more") return done("more", { more: result.text }); // you paused mid-sentence
    if (result.type === "end") return done("not-heard", { end: followUp ? "" : "Didn't catch that" });
    if (result.type !== "done") return done("error", { end: result.error || "Zoro didn't answer" });
    if (result.earcon) await beep(false);
    const caption = said || result.reply?.trim() || spoken || "Done"; // stays on the pill: the last words you heard
    return done("answered", result.end ? { end: caption } : { reply: caption, action: result.action });
  }

  /** Read a notification aloud after a chime, with the music down. Only when Zoro is idle; a tap stops it. */
  async function announce(pieces) {
    if (state !== "idle" || !pieces?.length) return;
    let stopped = false, player = null;
    stopSpeech = () => { stopped = true; player?.pause(); player?.onended?.(); };
    playing = ["", pieces.join(" ")];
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
      playing = ["", ""];
      set("idle", { caption: "" });
      ducking.then(() => post("/api/unduck").catch(() => {}));
      startPendingWake();
    }
  }

  function startPendingWake() {
    if (!pendingWake) return;
    const w = pendingWake;
    pendingWake = null;
    queueMicrotask(() => talk(w));
  }

  /** "Hey Zoro" or "stop Zoro" heard while Zoro is talking: ignored if it's Zoro's own sentence that has its name. */
  const selfHeard = () => /\bzoro\b/i.test(playing.join(" "));

  /** From the launcher: "stop Zoro" while Zoro talks or thinks. Stops it and ends the conversation, silently. */
  function stop() {
    if (state !== "speaking" && state !== "thinking") return;
    if (selfHeard()) return log("stop ignored: Zoro said its own name");
    log(`stop by voice state=${state}`);
    stopSpeech?.("stop");
  }

  /** Start a conversation; tap while listening sends early, tap while Zoro thinks or speaks ends it. */
  /** `wakeAt`: the wake word's time on the phone, so the phone's and the server's log lines of this turn match. */
  async function talk({ wakeAt, nativeCapture = false } = {}) {
    if (wakeAt && (state === "speaking" || state === "thinking")) { // "Hey Zoro, ..." cut in: stop, then the new turn
      if (selfHeard()) return log(`wake ignored turn=w${wakeAt}: Zoro said its own name`);
      pendingWake = { wakeAt, nativeCapture };
      return stopSpeech?.("wake");
    }
    if (state === "listening") return cancelRec?.();
    if (state !== "idle") return stopSpeech?.(); // a tap while thinking or speaking: stop Zoro and listen
    let caption = "", ducking = null;
    const base = wakeAt ? `w${wakeAt}` : `t${Date.now()}`;
    let t0 = performance.now();
    try {
      set("listening");
      ducking = post("/api/duck").catch(() => {}); // music down for the whole conversation, without delaying the chime
      log(`turn start turn=${base}.0 src=${wakeAt ? "wake" : "tap"}` + (Object.keys(TUNE).length ? ` tune=${JSON.stringify(TUNE)}` : ""));
      let followUp = false, carry = null, capture = null, prefix = null;
      for (let n = 0; ; n++) {
        const t = await turn({ followUp, carry, capture, prefix, id: `${base}.${n}`, t0, nativeAt: nativeCapture && n === 0 ? wakeAt : null });
        prefix = t.more ?? null; // cut off mid-sentence: the next turn records the rest and sends both
        t0 = performance.now(); // a follow-up is timed from when it starts listening
        if (prefix) { followUp = true; continue; }
        if (t.end !== undefined) { caption = t.end || caption; break; } // silent follow-up keeps the last answer
        caption = t.reply ?? caption;
        carry = t.carry || null; // you talked over Zoro: keep that recording going, no chime
        capture = t.action || null; // "Show me." / "Listening.": the next turn is a photo or the song, not speech
        followUp = true;         // otherwise keep listening for a follow-up
      }
    } catch (e) {
      caption = e?.name === "NotAllowedError" ? "Microphone is blocked" : "Voice failed. Try again.";
    } finally {
      playing = ["", ""];
      set("idle", { caption });
      ducking?.then(() => post("/api/unduck").catch(() => {})); // after the duck lands, or a quick cancel leaves music down
      startPendingWake();
    }
  }

  return { talk, announce, turnAudio, stop, get state() { return state; } };
}
