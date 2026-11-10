// Talk to Zoro as a conversation: one wake ("Hey Zoro" or a tap) opens it, follow-ups need no wake word,
// and speaking over Zoro stops it (barge-in). Turns go to /api/voice; replies play sentence by sentence.

/** Voice-activity rules, kept pure so they can be tested. All times in ms, levels as RMS (0..1). */
export const VAD = { minLevel: 0.02, startRatio: 2.5, endSilence: 1100, noSpeechTimeout: 6000, maxLength: 15000 };
/** Follow-up window after Zoro answers: how long to wait for you to start talking again. */
export const FOLLOW_UP_MS = 7000;
/** Barge-in: your voice must beat Zoro's echo by this ratio for this long before Zoro stops.
 *  `decay` smooths the level so the quiet gaps between syllables don't reset the timer. */
export const BARGE = { ratio: 2.2, holdMs: 250, calibrateMs: 400, decay: 0.8 };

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
  const loud = rms > Math.max(VAD.minLevel * 1.5, echoFloor * BARGE.ratio);
  if (!loud) return { loudSince: null, barge: false };
  const since = loudSince ?? now;
  return { loudSince: since, barge: now - since >= BARGE.holdMs };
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
   *  (Audio from while Zoro was talking is useless: the phone's echo canceller crushes your voice then.) */
  async function record({ noSpeechTimeout, carry = null, strict = false }) {
    const interrupting = !!carry;
    const { mic, rec, parts } = carry || startRecorder(await openMic());
    const t0 = performance.now();
    let floor = interrupting ? 0.01 : 1, heardSpeechAt = interrupting ? 0 : null, lastLoudAt = 0, maxLevel = 0;
    const outcome = await new Promise((resolve) => {
      cancelRec = () => resolve(heardSpeechAt == null ? "cancel" : "stop");
      const tick = setInterval(() => {
        const rms = mic.level();
        const elapsed = performance.now() - t0;
        maxLevel = Math.max(maxLevel, rms);
        if (!interrupting && elapsed < 300) floor = Math.min(floor, rms || floor); // learn the room's noise level
        else if (isLoud(rms, floor)) { heardSpeechAt ??= elapsed; lastLoudAt = elapsed; }
        const step = vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel, noSpeechTimeout, strict });
        if (step !== "wait") { clearInterval(tick); resolve(step); }
      }, 50);
    });
    cancelRec = null;
    const done = new Promise((r) => (rec.onstop = r));
    rec.stop();
    await done;
    mic.close();
    const blob = new Blob(parts, { type: "audio/webm" });
    return outcome === "stop" && blob.size > 2000 ? blob : null;
  }

  /** Play the reply sentence by sentence while watching the mic; resolves "done" or "interrupted". */
  async function speak(pieces) {
    let mic = null;
    try { mic = await openMic(); } catch {} // no barge-in without a mic; playback still works
    let interrupted = false, player = null, echoFloor = 0, loudSince = null, level = 0;
    const t0 = performance.now();
    const stop = () => { interrupted = true; player?.pause(); player?.onended?.(); };
    stopSpeech = stop;
    const watch = mic && setInterval(() => {
      const now = performance.now();
      level = smooth(level, mic.level());
      if (now - t0 < BARGE.calibrateMs) { echoFloor = Math.max(echoFloor, level); return; } // Zoro's own echo level
      const step = bargeStep({ rms: level, echoFloor, loudSince, now });
      loudSince = step.loudSince;
      if (step.barge) stop();
    }, 50);
    // Fetch the next piece while the current one plays, so speech starts after the first sentence.
    const fetchPiece = (text) => post("/api/speak", { text }).then((r) => (r.ok ? r.blob() : null)).catch(() => null);
    let next = pieces.length ? fetchPiece(pieces[0]) : null;
    for (let i = 0; i < pieces.length && !interrupted; i++) {
      const blob = await next;
      next = i + 1 < pieces.length ? fetchPiece(pieces[i + 1]) : null;
      if (!blob || interrupted) continue;
      const url = URL.createObjectURL(blob);
      player = new Audio(url);
      await new Promise((r) => { player.onended = player.onerror = r; player.play().catch(r); });
      URL.revokeObjectURL(url);
    }
    clearInterval(watch);
    stopSpeech = null;
    // You cut in: Zoro is now silent, so start recording on the same open mic (no re-open gap).
    if (interrupted && mic) return { result: "interrupted", carry: startRecorder(mic) };
    mic?.close();
    return { result: interrupted ? "interrupted" : "done" };
  }

  /** One turn: listen, ask Zoro, speak. Returns { result, reply } after speaking, or { end: caption }. */
  async function turn({ followUp, carry }) {
    set("listening", followUp ? { caption: "" } : {});
    if (!carry) await beep(!followUp);
    const audio = await record({ noSpeechTimeout: followUp ? FOLLOW_UP_MS : VAD.noSpeechTimeout, carry, strict: followUp });
    if (!audio) return { end: followUp ? "" : "Didn't hear anything" };
    set("thinking", { heard: "" });
    const r = await fetch("/api/voice", { method: "POST", body: audio, headers: { "Content-Type": "audio/webm" } });
    const res = await r.json().catch(() => ({}));
    if (r.status === 409) return { end: "Zoro is still answering" };
    if (res.no_speech) return { end: followUp ? "" : "Didn't catch that" };
    if (!r.ok) return { end: res.error || "Zoro didn't answer" };
    set("speaking", { heard: res.text, caption: res.reply });
    return { ...(await speak(res.speak || [])), reply: res.reply };
  }

  /** Start a conversation; tap while listening sends early, tap while speaking interrupts and listens. */
  async function talk() {
    if (state === "listening") return cancelRec?.();
    if (state === "speaking") return stopSpeech?.();
    if (state !== "idle") return;
    let caption = "";
    try {
      set("listening");
      // Turn the music down for the whole conversation (smart-speaker style).
      await Promise.race([post("/api/duck").catch(() => {}), new Promise((r) => setTimeout(r, 900))]);
      let followUp = false, carry = null;
      for (;;) {
        const t = await turn({ followUp, carry });
        if (t.end !== undefined) { caption = t.end || caption; break; } // silent follow-up keeps the last answer
        caption = t.reply;
        carry = t.carry || null; // you talked over Zoro: keep that recording going, no chime
        followUp = true;                            // otherwise keep listening for a follow-up
      }
    } catch (e) {
      caption = e?.name === "NotAllowedError" ? "Microphone is blocked" : "Voice failed — try again";
    } finally {
      set("idle", { caption });
      post("/api/unduck").catch(() => {});
    }
  }

  return { talk, get state() { return state; } };
}
