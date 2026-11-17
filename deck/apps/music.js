import { h, html, icons } from "../lib/icons.js";
import { api, artMode, isSpotify, native, playerApp, post, progressMs, refreshPlaylists, shelfItems, spotifyDo, spotifyView, state, subscribe, toast, voice } from "../store.js";

export const mmss = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

const REPEAT_NEXT = { off: "context", context: "track", track: "off" };
const REPEAT_LABEL = { off: "Off", context: "All", track: "One" };

/** Transport row shared with Home and the panels' mini player. Returns { el, update(now) }. */
export function transport({ big = false, extras = true } = {}) {
  const btn = (act, label, icon, cls = "") =>
    h("button", { className: `tbtn ${cls}`, ariaLabel: label, onclick: () => spotifyDo(act) }, html(icon));
  const toggle = btn("toggle", "Play or pause", icons.play, "main");
  const shuffle = h("button", { className: "tbtn sm t-shuffle", ariaLabel: "Shuffle" }, html(icons.shuffle));
  shuffle.onclick = () => spotifyDo("shuffle", { value: !state.spotify?.now?.shuffle });
  const repeat = h("button", { className: "tbtn sm t-repeat", ariaLabel: "Repeat: Off" }, html(icons.repeat));
  repeat.onclick = () => spotifyDo("repeat", { value: REPEAT_NEXT[state.spotify?.now?.repeat] || "context" });
  const vol = h("input", { type: "range", min: 0, max: 100, className: "vol", ariaLabel: "Volume" });
  const pct = h("span", { className: "volpct" });
  const showVol = () => { pct.textContent = `${vol.value}%`; vol.ariaValueText = `${vol.value} percent`; };
  vol.oninput = showVol;
  vol.onchange = () => spotifyDo("volume", { value: +vol.value });
  const el = h("div", { className: `transport${big ? " big" : ""}` },
    extras ? shuffle : null, btn("previous", "Previous", icons.prev), toggle, btn("next", "Next", icons.next),
    extras ? repeat : null,
    extras ? h("div", { className: "volwrap" }, html(icons.volume), vol, pct) : null);
  let playing, rep;
  return {
    el,
    update(now) {
      if (playing !== !!now?.is_playing) { playing = !!now?.is_playing; toggle.replaceChildren(html(playing ? icons.pause : icons.play)); }
      shuffle.classList.toggle("on", !!now?.shuffle);
      shuffle.ariaPressed = String(!!now?.shuffle);
      const r = now?.repeat || "off";
      if (r !== rep) {
        rep = r;
        repeat.replaceChildren(html(r === "track" ? icons.repeatOne : icons.repeat));
        repeat.classList.toggle("on", r !== "off");
        repeat.ariaPressed = String(r !== "off");
        repeat.ariaLabel = `Repeat: ${REPEAT_LABEL[r]}`;
      }
      if (now?.device?.volume != null && document.activeElement !== vol) { vol.value = now.device.volume; showVol(); }
    },
  };
}

/** Music's headline for each state when no song is up (the line under it comes from spotifyView). */
const IDLE = { idle: "Play something", connect: "Connect Spotify", reconnect: "Reconnect Spotify", busy: "Hold on",
  no_device: "No speaker", offline: "Offline", error: "Not now" };

/** Playlist covers you can tap to start; used by the empty state. */
export function playlistCards(list, cls) {
  return list.map((p) =>
    h("button", { className: cls, onclick: () => spotifyDo("play", { uri: p.uri }) },
      p.image ? h("img", { src: p.image, alt: "" }) : h("span", { className: "pl-blank" }, html(icons.music)),
      h("span", { className: "pl-name", textContent: p.name })));
}

/** Search results come in these kinds; the filter chips use the labels. */
export const GROUPS = [["track", "Songs"], ["album", "Albums"], ["artist", "Artists"], ["playlist", "Playlists"]];
const TOP = { track: 6, album: 2, artist: 2, playlist: 2 };
/** What the search grid shows: one kind, or for "all" the best few of each, songs first. */
export function shown(results, filter = "all") {
  if (filter !== "all") return results.filter((r) => r.kind === filter);
  return GROUPS.flatMap(([kind]) => results.filter((r) => r.kind === kind).slice(0, TOP[kind]));
}
/** The title without its soundtrack suffix: 'Kesariya (From "Brahmastra")' and 'X - From "Film"' show as the song. */
export const shortTitle = (t) => t.replace(/\s*(?:-\s*|\()from\s+["“][^"”]*["”]\)?\s*$/i, "").trim() || t;
const KIND = { track: "Song", album: "Album", artist: "Artist", playlist: "Playlist" };
/** A result's second line: "Song · Arijit Singh", "Album · Pritam", "Artist". */
export const kindLine = (it) => (it.sub && it.sub !== KIND[it.kind] ? `${KIND[it.kind]} · ${it.sub}` : KIND[it.kind]);

/** What a tapped search result plays: a song plays inside its album, so the album carries on after it. */
export function playBody(it) {
  if (it.kind !== "track") return { uri: it.uri };
  const show = { title: it.name, artist: it.sub, art: it.image };
  return it.context_uri ? { uri: it.context_uri, offset: it.uri, ...show } : { uri: it.uri, ...show };
}

let closeOpen = null; // closes the open panel, if any
/** Android back: close an open panel first, and only then leave Music. */
export function back() {
  if (!closeOpen) return false;
  closeOpen();
  return true;
}

const thumb = (src, round = false) => (src ? h("img", { className: `thumb${round ? " round" : ""}`, src, alt: "" })
  : h("span", { className: "thumb pl-blank" }, html(icons.music)));
const msg = (text) => h("div", { className: "panel-msg", textContent: text });
const say = (box, text) => box.replaceChildren(msg(text));
const rowText = (name, sub) => h("span", { className: "row-text" },
  h("span", { className: "row-name", textContent: name }), h("span", { className: "row-sub", textContent: sub || "" }));

export function mount(el) {
  // ---- player: the art on the left; beside it one column exactly as tall as the art. Top row (level with the art's top):
  // where it plays, and the few actions. Then the title, as big as fits. The controls end on the art's bottom edge. ----
  const art = h("img", { className: "art-lg", alt: "" });
  const brandMark = h("span", { className: "mark" });
  const artBrand = h("div", { className: "art-lg art-brand", ariaHidden: "true", hidden: true }, brandMark); // Netflix: its logo on glass
  const artBlank = h("div", { className: "art-lg art-blank", ariaHidden: "true", hidden: true }); // nothing known: a letter

  const sourceMark = h("span", { className: "mark", ariaHidden: "true" });
  const sourceName = h("span", { className: "m-source-name" });
  const sourceWhere = h("span", { className: "m-source-where" });
  const source = h("div", { className: "eyebrow m-source" }, sourceMark, h("span", { className: "m-source-text" }, sourceName, sourceWhere));
  const like = h("button", { className: "tbtn sm like", type: "button", ariaLabel: "Like" }, html(icons.heart));
  const searchBtn = h("button", { className: "tbtn sm m-search", type: "button", ariaLabel: "Search and playlists" }, html(icons.search));
  const upBtn = h("button", { className: "tbtn sm m-up", type: "button", ariaLabel: "Up next" }, html(icons.list));
  const speakerBtn = h("button", { className: "tbtn sm", type: "button", ariaLabel: "Choose speaker" }, html(icons.speaker));
  const head = h("div", { className: "m-head" }, source, h("div", { className: "m-actions" }, like, searchBtn, upBtn, speakerBtn));
  const title = h("div", { className: "m-title" });
  const artist = h("div", { className: "m-artist" });
  const by = h("div", { className: "m-by" }, artist);
  const song = h("div", { className: "m-song" }, title, by);
  const fill = h("span");
  const pos = h("span"), dur = h("span");
  const seek = h("input", { type: "range", className: "seek", min: 0, max: 1, step: 1000, value: 0, ariaLabel: "Seek" });
  const seekWrap = h("div", { className: "seekwrap" }, h("div", { className: "bar" }, fill), h("div", { className: "times" }, pos, dur), seek);
  const tr = transport({ big: true });
  const banner = h("div", { className: "m-banner", role: "status", hidden: true });
  const meta = h("div", { className: "m-meta" }, head, song, banner, h("div", { className: "m-controls" }, seekWrap, tr.el));
  const right = h("div", { className: "m-right" }, meta);
  const player = h("div", { className: "music" }, art, artBrand, artBlank, right);

  // ---- the title is the hero: the biggest size at which it fits the room between the top row and the controls, on at
  // most two lines. "NETFLIX" fills the column. A title too long to show whole at a readable size is cut at two lines. ----
  const MAX = 144, MIN = 52, CUT = 58, AIR = 10; // px; CUT: the size a cut title gets; AIR: kept clear above the controls
  function fitTitle() {
    if (player.hidden || meta.hidden || !song.clientHeight) return;
    const room = song.clientHeight - by.offsetHeight - AIR;
    title.classList.add("measuring"); // unclamped, so its height is the whole text's
    const fits = (px) => {
      title.style.fontSize = `${px}px`;
      const h = title.offsetHeight;
      return Math.round(h / (px * 0.95)) <= 2 && h <= room && title.scrollWidth <= title.clientWidth + 1;
    };
    let lo = MIN, hi = MAX;
    if (!fits(lo)) lo = [CUT, 52, 46, 40].find((px) => 2 * px * 0.95 <= room) || 40; // too long to show whole: cut at two lines
    else if (fits(hi)) lo = hi;
    else while (hi - lo > 1) { const mid = (lo + hi) >> 1; if (fits(mid)) lo = mid; else hi = mid; }
    title.style.fontSize = `${lo}px`;
    title.classList.remove("measuring");
  }
  const refit = () => fitTitle();
  window.addEventListener("resize", refit);
  document.fonts?.ready.then(refit); // the compressed face is narrower than the fallback

  // ---- no song: a poster in the corner (what's up, in one line) and the playlists to start one; no dead controls ----
  const idleShelf = h("div", { className: "idle-shelf" });
  const idleTitle = h("div", { className: "idle-title" });
  const idleSub = h("div", { className: "idle-sub", role: "status" });
  const idleLink = h("a", { className: "btn-primary", href: "/spotify/login" });
  const idleSearch = h("button", { className: "btn-ghost" }, html(icons.search), "Search");
  const idleAsk = h("button", { className: "btn-ghost", onclick: () => voice.talk() }, html(icons.mic), "Ask Zoro");
  const idleText = h("div", { className: "idle-text" },
    h("div", { className: "eyebrow", textContent: "Music" }),
    h("div", { className: "idle-poster" }, idleTitle, idleSub, h("div", { className: "idle-actions" }, idleLink, idleSearch, idleAsk)));
  const idleBody = h("div", { className: "idle-body" }, idleText, idleShelf);
  const idle = h("div", { className: "music-idle", hidden: true }, idleBody);
  const backdrop = h("div", { className: "m-backdrop", ariaHidden: "true", hidden: true }); // Spotify only: its cover, blurred
  el.append(backdrop, player, idle);

  // ---- seek: the bar follows your finger, and Spotify is told once you let go ----
  let seeking = false;
  const showPos = (ms, total) => {
    fill.style.transform = `scaleX(${total ? ms / total : 0})`;
    pos.textContent = mmss(ms);
    seek.ariaValueText = `${mmss(ms)} of ${mmss(total)}`;
  };
  seek.addEventListener("pointerdown", () => (seeking = true));
  seek.oninput = () => { seeking = true; showPos(+seek.value, +seek.max); };
  seek.onchange = () => { spotifyDo("seek", { value: +seek.value }); seeking = false; };
  seek.addEventListener("pointercancel", () => (seeking = false));

  // ---- one panel at a time. Up next and Speakers take the column beside the art (with a mini player); Search is wide:
  // it takes the whole screen, because a list needs the room. ----
  let open = null; // { box, head, body, mini, close, kind }
  function openPanel(kind, titleText, opener, { wide = false } = {}) {
    closeOpen?.();
    const inIdle = player.hidden;
    const hide = inIdle ? idleBody : wide ? null : meta;
    const heading = h("h2", { className: "panel-title", textContent: titleText, tabIndex: -1 });
    const body = h("div", { className: "panel-body" });
    const mini = inIdle || wide ? null : transport({ extras: false });
    const head = h("div", { className: "panel-head" },
      h("button", { className: "tbtn sm", type: "button", ariaLabel: "Back", onclick: () => close() }, html(icons.back)), heading);
    const box = h("section", { className: `m-panel${wide ? " wide" : ""}`, ariaLabel: titleText }, head, body,
      mini ? h("div", { className: "panel-mini" }, mini.el) : null);
    const close = () => {
      if (open?.box !== box) return;
      box.remove();
      if (hide) hide.hidden = false;
      player.classList.remove("browsing");
      open = closeOpen = null;
      fitTitle(); // the song may have changed while the column was hidden
      opener?.focus?.();
    };
    if (hide) hide.hidden = true;
    if (wide && !inIdle) player.classList.add("browsing"); // the art and the column step aside
    (inIdle ? idle : wide ? player : right).append(box);
    mini?.update(state.spotify?.now);
    heading.focus();
    open = { box, head, body, mini, close, kind };
    closeOpen = close;
    return open;
  }

  // ---- search, on the whole screen. Before you type: your playlists and what played on the Mac. After: results in two
  // columns, with chips to narrow them to one kind. ----
  let lastQuery = "", lastResults = null, filter = "all";
  function openSearch(opener) {
    const p = openPanel("search", "Search", opener, { wide: true });
    const input = h("input", { className: "search-in", type: "search", name: "q", autocomplete: "off",
      placeholder: "Songs, albums, artists, playlists", value: lastQuery, enterKeyHint: "search", ariaLabel: "Search Spotify" });
    const form = h("form", { className: "search-form", onsubmit: (e) => { e.preventDefault(); run(); } }, html(icons.search), input);
    const chips = h("div", { className: "filters", role: "group", ariaLabel: "Show", hidden: true });
    const results = h("div", { className: "results" });
    p.head.append(form);
    p.box.insertBefore(chips, p.body);
    p.body.append(results);
    const row = (it) => {
      const play = h("button", { className: "row", type: "button", onclick: async () => {
        if (await spotifyDo("play", playBody(it))) p.close(); // failed: stay here; the toast says why
      } }, thumb(it.image, it.kind === "artist"), rowText(it.name, kindLine(it)));
      if (it.kind !== "track") return play;
      const add = h("button", { className: "tbtn sm", type: "button", ariaLabel: `Add ${it.name} to queue`, onclick: async () => {
        native?.haptic();
        try {
          const r = await post("/api/spotify/queue", { uri: it.uri });
          toast(r.ok ? "Added to queue" : (await r.json()).error || "Couldn't queue that");
        } catch { toast("Can't reach the server"); }
      } }, html(icons.plus));
      return h("div", { className: "row-wrap" }, play, add);
    };
    const browse = () => {
      chips.hidden = true;
      const group = (label, list, kind) => (list?.length
        ? [h("div", { className: "group-head", textContent: label }), ...list.map((x) => row({ kind, ...x }))] : []);
      const parts = [...group("Your playlists", state.playlists, "playlist"), ...group("Recently on your Mac", state.recent, "track")];
      results.replaceChildren(...(parts.length ? parts : [msg("Search Spotify for something to play.")]));
    };
    const show = () => {
      if (!lastResults.length) { chips.hidden = true; return say(results, `No results for “${lastQuery}”`); }
      const kinds = GROUPS.filter(([kind]) => lastResults.some((r) => r.kind === kind));
      if (!kinds.some(([kind]) => kind === filter)) filter = "all";
      chips.hidden = kinds.length < 2;
      chips.replaceChildren(...[["all", "All"], ...kinds].map(([kind, label]) => h("button", { className: "filter", type: "button",
        ariaPressed: String(kind === filter), textContent: label, onclick: () => { filter = kind; show(); } })));
      results.replaceChildren(...shown(lastResults, filter).map(row));
      p.body.scrollTop = 0;
    };
    async function run() {
      const q = input.value.trim();
      if (!q) return;
      input.blur(); // closes the keyboard so the results have the screen
      lastQuery = q;
      filter = "all";
      chips.hidden = true;
      say(results, "Searching…");
      try {
        const r = await api(`/api/spotify/search?q=${encodeURIComponent(q)}`);
        const j = await r.json();
        if (open !== p) return;
        if (!r.ok) return say(results, j.error || "Search failed");
        lastResults = j.results;
        show();
      } catch { say(results, "Can't reach the server"); }
    }
    input.addEventListener("input", () => { // cleared: back to your playlists
      if (input.value.trim() || !lastResults) return;
      lastQuery = "";
      lastResults = null;
      browse();
    });
    if (lastResults) show(); else browse();
  }

  // ---- up next: Spotify's own queue first, then the album or your playlist from this song on ----
  let upUri;
  async function loadUpNext(p) {
    upUri = state.spotify?.now?.uri;
    try {
      const r = await api("/api/spotify/upnext");
      const j = await r.json();
      if (open !== p) return;
      if (!r.ok) return say(p.body, j.error || "Couldn't load Up next");
      const ctx = j.context;
      const inCtx = new Set(ctx?.rows.map((x) => x.uri));
      // Unshuffled, the queue repeats the album's own next songs: show only what you added. Shuffled, its order is the truth.
      const queue = ctx && !state.spotify?.now?.shuffle ? j.queue.filter((x) => !inCtx.has(x.uri)) : j.queue;
      const parts = [];
      if (queue.length || !ctx) {
        if (ctx) parts.push(h("div", { className: "group-head", textContent: "Queued" })); // alone, the panel's title says it
        parts.push(...(queue.length ? queue.slice(0, 30).map((x) => h("div", { className: "row static" }, thumb(x.image), rowText(x.name, x.sub)))
          : [msg("Nothing queued")]));
      }
      if (ctx) {
        parts.push(h("div", { className: "group-head", textContent: `From ${ctx.name}` }));
        parts.push(...ctx.rows.map((x, i) => {
          const b = h("button", { className: `row${i === ctx.current ? " current" : ""}`, disabled: !x.playable, onclick: () => {
            p.body.querySelector(".row.current")?.classList.remove("current");
            b.classList.add("current");
            spotifyDo("play", { uri: ctx.uri, offset: x.uri, title: x.name, artist: x.sub, art: x.image });
          } }, thumb(x.image), rowText(x.name, x.sub));
          if (i === ctx.current) b.ariaCurrent = "true";
          return b;
        }));
      }
      if (j.note) parts.push(msg(j.note));
      p.body.replaceChildren(...parts);
      p.body.querySelector(".row.current")?.scrollIntoView({ block: "nearest" });
    } catch { if (open === p) say(p.body, "Can't reach the server"); }
  }
  function openUpNext(opener) {
    const p = openPanel("upnext", "Up next", opener);
    say(p.body, "Loading…");
    loadUpNext(p);
  }

  // ---- speakers ----
  async function openSpeakers(opener) {
    const p = openPanel("speakers", "Speakers", opener);
    say(p.body, "Looking for speakers…");
    try {
      const r = await api("/api/spotify/devices");
      const j = await r.json();
      if (open !== p) return;
      if (!r.ok) return say(p.body, j.error || "Couldn't list speakers");
      if (!j.devices.length) return say(p.body, "No speakers found. Open Spotify on one.");
      p.body.replaceChildren(...j.devices.map((d) => {
        const b = h("button", { className: `row${d.is_active ? " current" : ""}`, disabled: d.restricted, onclick: async () => {
          if (await spotifyDo("transfer", { value: d.id, name: d.name })) p.close();
        } }, h("span", { className: "thumb pl-blank" }, html(icons.speaker)),
          rowText(d.name, d.restricted ? "Can't be controlled from here" : d.is_active ? "Playing here" : d.type));
        if (d.is_active) b.ariaCurrent = "true";
        return b;
      }), msg("A sleeping Mac can drop out of this list."));
    } catch { if (open === p) say(p.body, "Can't reach the server"); }
  }

  // ---- like: checked once per song; without the library permission it says how to get it ----
  let likeUri = null, liked = false, likeScope = false, note = null;
  const paintLike = () => {
    like.replaceChildren(html(liked ? icons.heartFill : icons.heart));
    like.classList.toggle("on", liked);
    like.classList.toggle("needs", likeScope);
    like.ariaPressed = String(liked);
    like.ariaLabel = likeScope ? "Like (reconnect Spotify first)" : liked ? "Remove from Liked Songs" : "Add to Liked Songs";
  };
  async function checkLike(uri) {
    likeUri = uri; liked = false; paintLike();
    if (!uri || likeScope) return;
    try {
      const r = await api(`/api/spotify/saved?uri=${encodeURIComponent(uri)}`);
      const j = await r.json();
      if (likeUri !== uri) return;
      if (r.ok) liked = j.saved;
      else if (j.kind === "scope") likeScope = true;
      paintLike();
    } catch {}
  }
  async function toggleLike() {
    if (likeScope) { note = "Reconnect Spotify once to enable likes"; return render(state); }
    if (!likeUri) return;
    const uri = likeUri, want = !liked;
    native?.haptic();
    liked = want; paintLike();
    try {
      const r = await post("/api/spotify/saved", { uri, saved: want });
      if (r.ok) return;
      const j = await r.json();
      if (likeUri === uri) { liked = !want; likeScope = j.kind === "scope"; paintLike(); }
      if (j.kind === "scope") { note = "Reconnect Spotify once to enable likes"; render(state); } else toast(j.error || "Spotify error");
    } catch { if (likeUri === uri) { liked = !want; paintLike(); } toast("Can't reach the server"); }
  }

  speakerBtn.onclick = () => openSpeakers(speakerBtn);
  like.onclick = toggleLike;
  searchBtn.onclick = () => openSearch(searchBtn);
  idleSearch.onclick = () => openSearch(idleSearch);
  upBtn.onclick = () => openUpNext(upBtn);

  // ---- banner: what's wrong (and the fix) above a song that may still be playing ----
  const paintBanner = (view) => {
    const text = note || (view.state === "playing" || view.state === "idle" ? "" : view.message);
    banner.hidden = !text;
    if (!text) return;
    const parts = [h("span", { textContent: text })];
    if (note || view.action === "reconnect") parts.push(h("a", { className: "btn-primary", href: "/spotify/login", textContent: "Reconnect Spotify" }));
    if (note) parts.push(h("button", { className: "tbtn sm", ariaLabel: "Dismiss", onclick: () => { note = null; render(state); } }, "✕"));
    banner.replaceChildren(...parts);
  };

  let idleKey = null, viewState = "", fitKey = "";
  function render(s) {
    const view = spotifyView(s.spotify, s.spotifyOkAt, s.spotifyFails);
    viewState = view.state;
    const np = s.spotify?.now;
    const connect = view.state === "connect";
    const playing = !connect && !!np?.title;
    if (open && (connect || playing !== !player.hidden)) closeOpen(); // the panel's host is about to swap
    player.hidden = !playing;
    idle.hidden = playing;
    const blurred = playing && isSpotify(np) && np.art ? `url("${np.art}")` : "";
    backdrop.hidden = !blurred;
    if (backdrop.style.backgroundImage !== blurred) backdrop.style.backgroundImage = blurred;
    open?.box.classList.toggle("blocked", view.state !== "playing" && view.state !== "idle");
    open?.mini?.update(np);
    const shelfNow = shelfItems(s);
    const key = shelfNow.label + shelfNow.items.map((p) => p.uri).join();
    if (!playing) {
      idleTitle.textContent = IDLE[view.state] || IDLE.idle;
      idleSub.textContent = view.message || "Pick a playlist. It plays on your Mac.";
      idleLink.hidden = !connect && view.action !== "reconnect";
      idleLink.textContent = connect ? "Connect" : "Reconnect";
      idleSearch.hidden = idleAsk.hidden = connect;
      const lists = connect ? [] : shelfNow.items;
      idle.classList.toggle("bare", !lists.length); // no playlists yet: the poster takes the whole screen
      if (key + connect !== idleKey) { idleKey = key + connect; idleShelf.replaceChildren(...playlistCards(lists, "pl-lg")); }
      return;
    }
    paintBanner(view);
    // Where it plays: on the Mac a quiet "[logo] Netflix · Brave on Mac" (the helper says which app and site); through
    // Spotify's own devices, the speaker chip. Other apps than Spotify get only the controls that work for them.
    // The eyebrow says where it plays: "[N] NETFLIX · BRAVE ON MAC" from the helper, or "SPOTIFY · <speaker>".
    const onMac = !!np.app, spotifyNow = isSpotify(np), brand = np.brand;
    speakerBtn.hidden = onMac;
    const app = onMac ? playerApp(np) : "Spotify", name = brand?.name || (spotifyNow ? "Spotify" : np.site || app);
    const said = name.toLowerCase() === np.title.trim().toLowerCase(); // Netflix's title is just "Netflix": the logo says it
    const where = onMac ? `${name === app ? "" : `${app} `}on Mac` : np.device?.name || "";
    sourceName.textContent = said ? "" : name;
    sourceWhere.textContent = said || !where ? where : ` · ${where}`;
    sourceMark.hidden = !brand?.logo;
    if (brand?.logo) sourceMark.style.setProperty("--logo", `url("${brand.logo}")`);
    player.classList.toggle("other", !spotifyNow);
    seek.disabled = !spotifyNow;
    title.textContent = shortTitle(np.title);
    artist.textContent = np.artist || "";
    like.hidden = !spotifyNow;
    const fk = [np.title, np.artist, song.clientHeight].join("|");
    if (fk !== fitKey) { fitKey = fk; fitTitle(); }
    const mode = artMode(np);
    art.hidden = mode !== "art";
    artBrand.hidden = mode !== "brand";
    artBlank.hidden = mode !== "letter";
    if (mode === "art") { if (art.getAttribute("src") !== np.art) art.src = np.art; } else art.removeAttribute("src");
    if (mode === "brand") brandMark.style.setProperty("--logo", `url("${brand.logo}")`); // its colour is the face
    if (mode === "letter") artBlank.textContent = [...np.title.trim()][0]?.toUpperCase() || "♪";
    tr.update(np);
    if (np.duration_ms && !seeking) seek.max = np.duration_ms;
    if (np.uri !== likeUri && !np.stale) checkLike(np.uri);
    if (open?.kind === "upnext" && np.uri !== upUri && !np.stale) loadUpNext(open);
  }
  const tick = () => {
    const np = state.spotify?.now;
    if (!seeking) {
      const ms = progressMs();
      showPos(np ? ms : 0, np?.duration_ms || 0);
      if (np) seek.value = ms;
      if (!np) pos.textContent = "";
    }
    dur.textContent = np ? mmss(np.duration_ms) : "";
    if (spotifyView(state.spotify, state.spotifyOkAt, state.spotifyFails).state !== viewState) render(state); // e.g. went offline
  };
  const off = subscribe(render);
  if (!state.playlists.length) refreshPlaylists();
  tick();
  const t = setInterval(() => document.hidden || tick(), 1000); // nothing to draw while hidden (another app, screen off)
  return () => { off(); clearInterval(t); window.removeEventListener("resize", refit); closeOpen = null; open = null; };
}
