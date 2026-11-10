// Talk to Zoro: record until you stop speaking, send to /api/voice, play the reply sentence by sentence.
// The wake word (Porcupine, native) will call talk() too; until then a tap on the orb does.

/** Voice-activity rules, kept pure so they can be tested. All times in ms, levels as RMS (0..1). */
export const VAD = { minLevel: 0.02, startRatio: 2.5, endSilence: 1100, noSpeechTimeout: 6000, maxLength: 15000 };

/** Decide what the recorder should do next given the elapsed time and what the mic has heard. */
export function vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel = 0 }) {
  if (elapsed >= VAD.maxLength) return "stop";
  // Nothing stood out from the room: send it anyway if there was sound (the server's Whisper filter decides).
  if (heardSpeechAt == null) return elapsed < VAD.noSpeechTimeout ? "wait" : maxLevel > VAD.minLevel ? "stop" : "cancel";
  return elapsed - lastLoudAt >= VAD.endSilence ? "stop" : "wait";
}

export const isLoud = (rms, floor) => rms > Math.max(VAD.minLevel, floor * VAD.startRatio);

export function createVoice({ post, onState }) {
  let state = "idle";
  let cancelRec = null; // stops recording early (tap while listening)
  let player = null;
  const set = (s, extra = {}) => { state = s; onState({ state: s, ...extra }); };

  /** Short two-tone chime; resolves once it has finished so it never ends up in the recording. */
  function beep(up = true) {
    try {
      const ctx = new AudioContext();
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.setValueAtTime(up ? 660 : 880, ctx.currentTime);
      o.frequency.linearRampToValueAtTime(up ? 880 : 660, ctx.currentTime + 0.12);
      g.gain.setValueAtTime(0.0001, ctx.currentTime);
      g.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.18);
      o.connect(g).connect(ctx.destination);
      o.start();
      o.stop(ctx.currentTime + 0.2);
      setTimeout(() => ctx.close(), 400);
    } catch {}
    return new Promise((r) => setTimeout(r, 260));
  }

  async function record() {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const rec = new MediaRecorder(stream, { mimeType: "audio/webm;codecs=opus" });
    const parts = [];
    rec.ondataavailable = (e) => e.data.size && parts.push(e.data);
    rec.start(250);

    const buf = new Float32Array(analyser.fftSize);
    const t0 = performance.now();
    let floor = 1, heardSpeechAt = null, lastLoudAt = 0, maxLevel = 0;
    const outcome = await new Promise((resolve) => {
      cancelRec = () => resolve(heardSpeechAt == null ? "cancel" : "stop");
      const tick = setInterval(() => {
        analyser.getFloatTimeDomainData(buf);
        const rms = Math.sqrt(buf.reduce((a, v) => a + v * v, 0) / buf.length);
        const elapsed = performance.now() - t0;
        maxLevel = Math.max(maxLevel, rms);
        if (elapsed < 300) floor = Math.min(floor, rms || floor);          // learn the room's noise level
        else if (isLoud(rms, floor)) { heardSpeechAt ??= elapsed; lastLoudAt = elapsed; }
        const step = vadStep({ elapsed, heardSpeechAt, lastLoudAt, maxLevel });
        if (step !== "wait") { clearInterval(tick); resolve(step); }
      }, 50);
    });
    cancelRec = null;
    const done = new Promise((r) => (rec.onstop = r));
    rec.stop();
    await done;
    stream.getTracks().forEach((t) => t.stop()); // release the mic for the wake word
    ctx.close();
    return outcome === "stop" ? new Blob(parts, { type: "audio/webm" }) : null;
  }

  async function speak(pieces) {
    // Fetch the next piece while the current one plays, so speech starts after the first sentence.
    const fetchPiece = (text) => post("/api/speak", { text }).then((r) => (r.ok ? r.blob() : null)).catch(() => null);
    let next = pieces.length ? fetchPiece(pieces[0]) : null;
    for (let i = 0; i < pieces.length && state === "speaking"; i++) {
      const blob = await next;
      next = i + 1 < pieces.length ? fetchPiece(pieces[i + 1]) : null;
      if (!blob || state !== "speaking") continue;
      const url = URL.createObjectURL(blob);
      player = new Audio(url);
      await new Promise((r) => { player.onended = player.onerror = r; player.play().catch(r); });
      URL.revokeObjectURL(url);
    }
    player = null;
  }

  /** Start a turn; tapping again while listening sends early, while speaking stops the reply. */
  async function talk() {
    if (state === "listening") return cancelRec?.();
    if (state === "speaking") {
      set("idle");
      player?.pause();
      player?.onended?.(); // pause() doesn't fire "ended"; without this the turn never finishes or restores the music
      return;
    }
    if (state !== "idle") return;
    try {
      set("listening");
      // Turn the music down first (smart-speaker style) so it doesn't drown out your voice.
      await Promise.race([post("/api/duck").catch(() => {}), new Promise((r) => setTimeout(r, 900))]);
      await beep(true);
      const audio = await record();
      if (!audio) return set("idle", { caption: "Didn't hear anything" });
      beep(false);
      set("thinking");
      const r = await fetch("/api/voice", { method: "POST", body: audio, headers: { "Content-Type": "audio/webm" } });
      const res = await r.json().catch(() => ({}));
      if (r.status === 409) return set("idle", { caption: "Zoro is still answering" });
      if (res.no_speech) return set("idle", { caption: "Didn't catch that" });
      if (!r.ok) return set("idle", { caption: res.error || "Zoro didn't answer" });
      set("speaking", { heard: res.text, caption: res.reply });
      await speak(res.speak || []);
      if (state === "speaking") set("idle", { caption: res.reply });
    } catch (e) {
      set("idle", { caption: e?.name === "NotAllowedError" ? "Microphone is blocked" : "Voice failed — try again" });
    } finally {
      if (state === "idle") post("/api/unduck").catch(() => {});
    }
  }

  return { talk, get state() { return state; } };
}
