"""Small browser interface for resolving and playing videos."""

UI_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#10120f">
  <meta name="description" content="Felixdl video library and streaming console">
  <title>Felixdl — Video workspace</title>
  <style>
    :root {
      color-scheme: dark;
      font: 15px/1.55 Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: #10120f;
      color: #f2f2eb;
      --surface: #181b17;
      --surface-raised: #1e221d;
      --surface-soft: #242920;
      --line: #30362e;
      --line-strong: #424a3e;
      --text: #f2f2eb;
      --muted: #9da496;
      --accent: #c6f36b;
      --accent-strong: #a9df47;
      --accent-ink: #1a2410;
      --danger: #ff9a8b;
      --radius: 18px;
      --shadow: 0 24px 70px #0005;
    }
    * { box-sizing: border-box; }
    body {
      min-width: 320px;
      min-height: 100vh;
      margin: 0;
      background:
        radial-gradient(ellipse at 82% -15%, #77934123, transparent 34rem),
        radial-gradient(ellipse at 4% 28%, #56826d12, transparent 32rem),
        #10120f;
    }
    body::before {
      position: fixed;
      z-index: -1;
      inset: 0;
      background-image: linear-gradient(#ffffff04 1px, transparent 1px), linear-gradient(90deg, #ffffff04 1px, transparent 1px);
      background-size: 44px 44px;
      content: "";
      mask-image: linear-gradient(to bottom, #0008, transparent 75%);
      pointer-events: none;
    }
    button, input, select { font: inherit; }
    button, a, input, select, summary { -webkit-tap-highlight-color: transparent; }
    button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, summary:focus-visible {
      outline: 2px solid var(--accent);
      outline-offset: 3px;
    }
    a { color: var(--accent); text-decoration: none; }
    a:hover { color: #ddff9f; }
    .shell { width: min(1120px, calc(100% - 48px)); margin: 0 auto; }
    .topbar {
      position: sticky;
      z-index: 3;
      top: 0;
      border-bottom: 1px solid #ffffff0d;
      background: #10120fe8;
      backdrop-filter: blur(18px);
    }
    .topbar-inner { display: flex; min-height: 76px; align-items: center; justify-content: space-between; gap: 24px; }
    .brand { display: inline-flex; align-items: center; gap: 12px; color: var(--text); font-size: 18px; font-weight: 760; letter-spacing: -.04em; }
    .brand-mark {
      display: grid;
      width: 38px;
      height: 38px;
      place-items: center;
      border: 1px solid #d5f89a44;
      border-radius: 13px;
      background: linear-gradient(145deg, #c6f36b22, #c6f36b08);
      color: var(--accent);
    }
    .brand-mark svg { width: 20px; height: 20px; }
    .brand small { display: block; margin-top: -3px; color: var(--muted); font-size: 10px; font-weight: 550; letter-spacing: .13em; text-transform: uppercase; }
    .top-links { display: flex; align-items: center; gap: 22px; color: var(--muted); font-size: 13px; }
    .top-links a { color: inherit; }
    .top-links a:hover { color: var(--text); }
    .top-status { display: inline-flex; align-items: center; gap: 8px; color: var(--muted); font-size: 12px; }
    .status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent); box-shadow: 0 0 14px #c6f36b99; }
    main { padding: 54px 0 72px; }
    .hero { display: flex; align-items: end; justify-content: space-between; gap: 30px; margin: 0 0 32px; }
    .eyebrow { display: inline-flex; align-items: center; gap: 8px; margin: 0 0 14px; color: var(--accent); font-size: 11px; font-weight: 750; letter-spacing: .16em; text-transform: uppercase; }
    .eyebrow::before { width: 18px; height: 1px; background: var(--accent); content: ""; }
    h1, h2, h3, p { margin-top: 0; }
    h1 { max-width: 650px; margin-bottom: 12px; font-size: clamp(34px, 5vw, 54px); font-weight: 650; letter-spacing: -.055em; line-height: 1.06; }
    h1 span { color: var(--accent); }
    .hero-copy { max-width: 590px; margin: 0; color: var(--muted); font-size: 15px; }
    .hero-chip { display: inline-flex; flex: 0 0 auto; align-items: center; gap: 9px; padding: 10px 13px; border: 1px solid var(--line); border-radius: 99px; background: #181b17b8; color: #c6ccbf; font-size: 11px; }
    .hero-chip strong { color: var(--text); font-weight: 650; }
    .hero-chip svg { width: 15px; height: 15px; color: var(--accent); }
    .workspace-nav { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 26px; padding: 6px; border: 1px solid #ffffff0b; border-radius: 14px; background: #171a16bd; }
    .workspace-nav a { padding: 9px 14px; border-radius: 9px; color: var(--muted); font-size: 13px; font-weight: 620; }
    .workspace-nav a:hover { background: #ffffff08; color: var(--text); }
    .panel, form.panel {
      margin: 0 0 20px;
      padding: clamp(20px, 3vw, 30px);
      border: 1px solid var(--line);
      border-radius: var(--radius);
      background: linear-gradient(145deg, #1d211c, #171a16 70%);
      box-shadow: var(--shadow);
    }
    .panel-head { display: flex; align-items: start; justify-content: space-between; gap: 16px; margin-bottom: 22px; }
    .panel-head h2, .section-title { margin: 0 0 5px; font-size: 19px; font-weight: 660; letter-spacing: -.025em; }
    .panel-head p, .helper { margin: 0; color: var(--muted); font-size: 13px; }
    .panel-icon { display: grid; width: 38px; height: 38px; flex: 0 0 auto; place-items: center; border: 1px solid var(--line); border-radius: 12px; background: #ffffff05; color: var(--accent); }
    .panel-icon svg { width: 18px; height: 18px; }
    label { display: block; margin: 0 0 7px; color: #d7dbd1; font-size: 12px; font-weight: 650; }
    input, select {
      width: 100%;
      min-height: 46px;
      padding: 0 13px;
      border: 1px solid var(--line-strong);
      border-radius: 10px;
      background: #11140f;
      color: var(--text);
      transition: border-color .16s ease, box-shadow .16s ease;
    }
    input::placeholder { color: #737b6f; }
    input:hover, select:hover { border-color: #596250; }
    input:focus, select:focus { border-color: #b7e65f; box-shadow: 0 0 0 3px #c6f36b1c; outline: 0; }
    .form-row { display: flex; align-items: end; gap: 12px; }
    .form-row > * { min-width: 0; flex: 1; }
    .input-action { display: flex; gap: 10px; }
    .input-action input { min-width: 0; flex: 1; }
    .button {
      display: inline-flex;
      min-height: 44px;
      align-items: center;
      justify-content: center;
      gap: 8px;
      padding: 0 16px;
      border: 1px solid transparent;
      border-radius: 10px;
      background: var(--accent);
      color: var(--accent-ink);
      cursor: pointer;
      font-size: 13px;
      font-weight: 720;
      white-space: nowrap;
      transition: transform .16s ease, background .16s ease, border-color .16s ease;
    }
    .button:hover { transform: translateY(-1px); background: #d5fa8b; color: var(--accent-ink); }
    .button:active { transform: translateY(0); }
    .button.secondary { border-color: var(--line-strong); background: #252a23; color: #e5e8df; }
    .button.secondary:hover { border-color: #626b58; background: #2d332a; color: #fff; }
    .button.subtle { border-color: transparent; background: transparent; color: var(--muted); }
    .button.subtle:hover { background: #ffffff0a; color: var(--text); }
    .button:disabled { transform: none; opacity: .48; cursor: not-allowed; }
    .button svg { width: 16px; height: 16px; }
    .form-note { display: flex; align-items: center; gap: 7px; margin: 13px 0 0; color: var(--muted); font-size: 11px; }
    .form-note svg { width: 14px; height: 14px; color: #abb39f; }
    #login { max-width: 590px; }
    #key { letter-spacing: .06em; }
    #message {
      display: none;
      margin: 0 0 20px;
      padding: 12px 15px;
      border: 1px solid #c6f36b38;
      border-radius: 11px;
      background: #c6f36b0d;
      color: #dce8ca;
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    #message:not(:empty) { display: block; }
    #result { overflow: hidden; }
    .video-heading { display: flex; align-items: start; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
    #title { margin: 0 0 5px; font-size: clamp(19px, 3vw, 25px); letter-spacing: -.03em; overflow-wrap: anywhere; }
    #details { margin: 0; color: var(--muted); font-size: 12px; }
    .quality-field { width: min(180px, 38%); flex: 0 0 auto; }
    .player-wrap { overflow: hidden; border: 1px solid #ffffff12; border-radius: 14px; background: #080907; }
    video { display: block; width: 100%; max-height: 68vh; aspect-ratio: 16 / 9; background: #080907; object-fit: contain; }
    .video-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-top: 16px; }
    .video-actions .button { margin: 0; }
    .video-actions .spacer { flex: 1; }
    .section { scroll-margin-top: 100px; }
    .section + .section { margin-top: 36px; }
    .section-heading { display: flex; align-items: end; justify-content: space-between; gap: 20px; margin: 0 0 16px; }
    .section-heading h2 { margin: 0 0 4px; font-size: 21px; font-weight: 650; letter-spacing: -.035em; }
    .section-heading p { margin: 0; color: var(--muted); font-size: 13px; }
    .section-kicker { color: var(--accent); font-size: 10px; font-weight: 720; letter-spacing: .14em; text-transform: uppercase; }
    details.filters { margin-top: 17px; border-top: 1px solid #ffffff0d; padding-top: 15px; }
    details.filters summary { width: fit-content; color: #c9cfc1; cursor: pointer; font-size: 12px; font-weight: 650; }
    .filter-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 15px; margin-top: 16px; }
    .filter-grid > div { min-width: 0; }
    .filter-grid .wide { grid-column: 1 / -1; }
    .filter-grid .date-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .browse-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 18px 0 10px; }
    #browsePage { margin: 0; color: var(--muted); font-size: 12px; }
    .pagination { display: flex; gap: 7px; }
    .pagination .button { min-height: 36px; padding: 0 11px; font-size: 11px; }
    .item-list { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
    .item-list li {
      display: flex;
      min-height: 54px;
      align-items: center;
      justify-content: space-between;
      gap: 14px;
      padding: 9px 11px 9px 15px;
      border: 1px solid #ffffff0c;
      border-radius: 11px;
      background: #ffffff03;
    }
    .item-list li > a { min-width: 0; color: #e4e8dd; font-size: 13px; font-weight: 560; overflow-wrap: anywhere; }
    .item-list li > a:hover { color: var(--accent); }
    .item-list .button { min-height: 34px; padding: 0 11px; font-size: 11px; }
    .library-tools { display: grid; grid-template-columns: minmax(0, 1fr) minmax(220px, .75fr); align-items: end; gap: 12px; }
    .library-tools > div { min-width: 0; }
    .library-actions { display: flex; flex-wrap: wrap; gap: 8px; }
    #collections { margin-top: 20px; }
    .empty-note { padding: 20px 14px; border: 1px dashed var(--line-strong); border-radius: 11px; color: var(--muted); font-size: 12px; text-align: center; }
    footer { display: flex; justify-content: space-between; gap: 16px; margin-top: 54px; padding-top: 18px; border-top: 1px solid #ffffff0d; color: #858d7f; font-size: 11px; }
    footer a { color: #acb39f; }
    [hidden] { display: none !important; }
    @media (max-width: 700px) {
      .shell { width: min(100% - 30px, 560px); }
      .topbar-inner { min-height: 66px; }
      .top-links { gap: 14px; }
      .top-status { display: none; }
      main { padding-top: 38px; }
      .hero { display: block; }
      .hero-chip { margin-top: 19px; }
      .form-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .input-action { align-items: stretch; }
      .input-action .button { padding: 0 12px; }
      .library-tools { grid-template-columns: 1fr; }
    }
    @media (max-width: 480px) {
      .shell { width: calc(100% - 24px); }
      .topbar-inner { gap: 10px; }
      .brand { gap: 9px; font-size: 16px; }
      .brand-mark { width: 34px; height: 34px; border-radius: 11px; }
      .top-links { gap: 11px; font-size: 11px; }
      main { padding-top: 30px; }
      h1 { font-size: 37px; }
      .hero-copy { font-size: 13px; }
      .workspace-nav { gap: 2px; }
      .workspace-nav a { padding: 8px 10px; font-size: 11px; }
      .panel, form.panel { padding: 18px 15px; border-radius: 15px; }
      .input-action { display: grid; grid-template-columns: 1fr; }
      .form-row { gap: 10px; }
      .filter-grid { grid-template-columns: 1fr; }
      .filter-grid .wide { grid-column: auto; }
      .video-heading { display: block; }
      .quality-field { width: 100%; margin-top: 15px; }
      .video-actions .spacer { display: none; }
      .video-actions .button { flex: 1 1 calc(50% - 8px); }
      .section-heading { align-items: start; }
      .browse-toolbar { align-items: start; flex-direction: column; }
      .item-list li { padding-left: 11px; }
      footer { flex-direction: column; gap: 6px; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { scroll-behavior: auto !important; transition-duration: .01ms !important; }
    }
  </style>
</head>
<body>
<header class="topbar">
  <div class="shell topbar-inner">
    <a class="brand" href="/" aria-label="Felixdl home">
      <span class="brand-mark" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none"><path d="M7 4h11M7 4v16m0-9h9" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/><circle cx="18" cy="17" r="2" fill="currentColor"/></svg>
      </span>
      <span>felixdl<small>video workspace</small></span>
    </a>
    <nav class="top-links" aria-label="Utility navigation">
      <a href="/docs" target="_blank" rel="noreferrer">API docs</a>
      <span class="top-status"><span class="status-dot"></span>Private workspace</span>
    </nav>
  </div>
</header>
<main class="shell">
  <section class="hero" aria-labelledby="welcomeTitle">
    <div>
      <p class="eyebrow">Your media workspace</p>
      <h1 id="welcomeTitle">Find it. Play it.<br><span>Keep it organized.</span></h1>
      <p class="hero-copy">Resolve videos in seconds, stream in your preferred quality, and keep your favorites and playlists together.</p>
    </div>
    <div class="hero-chip">
      <svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 2.5 16 5v4.3c0 3.8-2.6 6.7-6 8.2-3.4-1.5-6-4.4-6-8.2V5l6-2.5Z" stroke="currentColor" stroke-width="1.5"/><path d="m7.5 9.8 1.7 1.7 3.5-3.7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
      <strong>Private by design</strong><span>·</span> Your key stays in a secure cookie
    </div>
  </section>
  <nav class="workspace-nav" aria-label="Workspace sections">
    <a href="#resolve">Resolve</a>
    <a href="#browse">Browse</a>
    <a href="#library">My library</a>
  </nav>
  <form id="login" class="panel">
    <div class="panel-head">
      <div><p class="section-kicker">Welcome back</p><h2>Sign in to your workspace</h2><p>Your API key connects this private session to your library.</p></div>
      <span class="panel-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="M8 10V7a4 4 0 1 1 8 0v3m-9 0h10a2 2 0 0 1 2 2v7H5v-7a2 2 0 0 1 2-2Z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg></span>
    </div>
    <label for="key">API key</label>
    <div class="input-action">
      <input id="key" type="password" autocomplete="current-password" placeholder="Enter your API key" required>
      <button id="loginButton" class="button" type="submit">Continue <span aria-hidden="true">→</span></button>
    </div>
    <p class="form-note"><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 2.5 16 5v4.3c0 3.8-2.6 6.7-6 8.2-3.4-1.5-6-4.4-6-8.2V5l6-2.5Z" stroke="currentColor" stroke-width="1.4"/><path d="M8 10h4" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/></svg> Protected with an HttpOnly, SameSite session cookie. Your key is never stored in page code.</p>
  </form>
  <form id="resolve" class="panel section" hidden>
    <div class="panel-head">
      <div><p class="section-kicker">Quick resolve</p><h2>What would you like to watch?</h2><p>Paste a video link, or search with a slug or ID.</p></div>
      <span class="panel-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none"><path d="m10 8 6 4-6 4V8Z" fill="currentColor"/><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.5"/></svg></span>
    </div>
    <label for="target">Video URL, slug, or ID</label>
    <div class="input-action">
      <input id="target" placeholder="https://… or enter a video slug" required>
      <button id="resolveButton" class="button" type="submit"><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" stroke="currentColor" stroke-width="1.8"/><path d="m13 13 4 4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>Resolve video</button>
    </div>
    <p class="form-note">Your resolved links are private to this workspace.</p>
  </form>
  <p id="message" role="status" aria-live="polite"></p>
  <section id="result" class="panel section" hidden>
    <div class="video-heading">
      <div><p class="section-kicker">Now playing</p><h2 id="title"></h2><p id="details"></p></div>
      <div class="quality-field"><label for="quality">Stream quality</label><select id="quality"></select></div>
    </div>
    <div class="player-wrap"><video id="player" controls playsinline preload="none"></video></div>
    <div class="video-actions">
      <a id="download" class="button" href="#"><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 3v9m0 0 3.5-3.5M10 12 6.5 8.5M4 13v3h12v-3" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>Download</a>
      <button id="favorite" class="button secondary" type="button"><span aria-hidden="true">♡</span> Add to favorites</button>
      <button id="addToPlaylist" class="button secondary" type="button"><span aria-hidden="true">＋</span> Add to playlist</button>
      <span class="spacer"></span>
      <button id="logout" class="button subtle" type="button">Sign out</button>
    </div>
  </section>
  <section id="browse" class="section" hidden>
    <div class="section-heading">
      <div><p class="section-kicker">Explore</p><h2>Browse videos</h2><p>Search and refine the latest videos from the source.</p></div>
    </div>
    <form id="browseForm" class="panel">
      <label for="browseQuery">Search videos</label>
      <div class="input-action">
        <input id="browseQuery" placeholder="Try a title or keyword">
        <button class="button" type="submit"><svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" stroke="currentColor" stroke-width="1.8"/><path d="m13 13 4 4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>Search</button>
      </div>
      <details class="filters">
        <summary>Filters and sorting</summary>
        <div class="filter-grid">
          <div><label for="browseCategory">Category</label><input id="browseCategory" placeholder="Any category"></div>
          <div><label for="browseTag">Tag</label><input id="browseTag" placeholder="Any tag"></div>
          <div class="date-row wide">
            <div><label for="durationMin">Minimum duration (seconds)</label><input id="durationMin" type="number" min="0" placeholder="No minimum"></div>
            <div><label for="durationMax">Maximum duration (seconds)</label><input id="durationMax" type="number" min="0" placeholder="No maximum"></div>
          </div>
          <div class="date-row wide">
            <div><label for="uploadedAfter">Uploaded after</label><input id="uploadedAfter" type="date"></div>
            <div><label for="uploadedBefore">Uploaded before</label><input id="uploadedBefore" type="date"></div>
          </div>
          <div><label for="browseSort">Sort results</label><select id="browseSort">
            <option value="newest">Newest first</option><option value="oldest">Oldest first</option>
            <option value="title">Title</option><option value="duration">Duration</option>
          </select></div>
        </div>
      </details>
    </form>
    <div class="browse-toolbar">
      <p id="browsePage">Search to see results here.</p>
      <div class="pagination">
        <button id="browsePrevious" class="button secondary" type="button" disabled>← Previous</button>
        <button id="browseNext" class="button secondary" type="button" disabled>Next →</button>
      </div>
    </div>
    <ul id="browseItems" class="item-list"></ul>
  </section>
  <section id="library" class="section" hidden>
    <div class="section-heading">
      <div><p class="section-kicker">Saved for later</p><h2>Your library</h2><p>Keep favorite videos close and group the rest into playlists.</p></div>
    </div>
    <div class="panel">
      <div class="library-tools">
        <div><label for="playlistName">Create a playlist</label><input id="playlistName" maxlength="64" placeholder="e.g. Watch later"></div>
        <button id="createPlaylist" class="button" type="button">＋ Create playlist</button>
        <div><label for="playlistSelect">Your playlists</label><select id="playlistSelect"></select></div>
        <div class="library-actions">
          <button id="deletePlaylist" class="button secondary" type="button" disabled>Delete playlist</button>
          <button id="showFavorites" class="button secondary" type="button">♡ Favorites</button>
        </div>
      </div>
      <ul id="collections" class="item-list"></ul>
    </div>
  </section>
  <footer><span>Felixdl <span aria-hidden="true">·</span> Your private video workspace</span><a href="/docs" target="_blank" rel="noreferrer">API documentation ↗</a></footer>
</main>
<script>
  const login = document.querySelector("#login");
  const resolveForm = document.querySelector("#resolve");
  const message = document.querySelector("#message");
  const result = document.querySelector("#result");
  const player = document.querySelector("#player");
  const qualitySelect = document.querySelector("#quality");
  const library = document.querySelector("#library");
  const browseSection = document.querySelector("#browse");
  const playlistSelect = document.querySelector("#playlistSelect");
  const collections = document.querySelector("#collections");
  const browseItems = document.querySelector("#browseItems");
  let video = null;
  let favorites = false;
  let browsePage = 1;
  let browseHasNext = false;
  let collectionView = 0;

  function showSignedIn(signedIn) {
    login.hidden = signedIn;
    resolveForm.hidden = !signedIn;
    library.hidden = !signedIn;
    browseSection.hidden = !signedIn;
    message.textContent = signedIn ? "Signed in. Your API key stays in a protected, browser-session cookie." : "";
    if (signedIn) {
      refreshPlaylists();
    } else {
      collectionView += 1;
      video = null;
      player.removeAttribute("src");
      player.load();
      result.hidden = true;
      collections.replaceChildren();
      browseItems.replaceChildren();
      playlistSelect.replaceChildren();
    }
  }

  async function api(path, options = {}) {
    const response = await fetch(path, options);
    if (!response.ok) {
      if (response.status === 401) showSignedIn(false);
      await responseError(response);
    }
    return response.status === 204 ? null : response.json();
  }

  async function refreshPlaylists(preferredId = null) {
    try {
      const data = await api("/api/playlists");
      const currentId = preferredId || playlistSelect.value;
      playlistSelect.replaceChildren();
      for (const item of data.playlists) {
        const option = document.createElement("option");
        option.value = item.id;
        option.textContent = `${item.name} (${item.item_count})`;
        option.dataset.name = item.name;
        playlistSelect.append(option);
      }
      if (currentId && data.playlists.some((item) => item.id === currentId)) {
        playlistSelect.value = currentId;
      }
      document.querySelector("#deletePlaylist").disabled =
        !playlistSelect.selectedOptions.length || playlistSelect.selectedOptions[0].dataset.name === "Favorites";
      if (data.playlists.length) await showPlaylist();
      else collections.replaceChildren();
    } catch (error) {
      message.textContent = error.message;
    }
  }

  async function showPlaylist() {
    if (!playlistSelect.value) return;
    const playlistId = playlistSelect.value;
    const view = ++collectionView;
    favorites = false;
    const data = await api(`/api/playlists/${encodeURIComponent(playlistId)}`);
    if (view === collectionView && !favorites && playlistSelect.value === playlistId) {
      renderItems(data.items, false, playlistId, view);
    }
  }

  function renderItems(items, fromFavorites, playlistId, view) {
    collections.replaceChildren();
    if (!items.length) {
      const empty = document.createElement("li");
      empty.className = "empty-note";
      empty.textContent = fromFavorites
        ? "No favorites yet. Add a video here while watching."
        : "This playlist is empty. Add a video from the player controls.";
      collections.append(empty);
      return;
    }
    for (const item of items) {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = item.page_url;
      link.textContent = item.title;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "secondary";
      remove.textContent = "Remove";
      remove.addEventListener("click", async () => {
        const route = fromFavorites ? `/api/favorites/${item.video_id}` :
          `/api/playlists/${encodeURIComponent(playlistId)}/items/${item.video_id}`;
        try {
          await api(route, {method: "DELETE"});
          if (view !== collectionView) return;
          if (fromFavorites && favorites) await showFavorites();
          else if (!fromFavorites && !favorites && playlistSelect.value === playlistId) {
            await showPlaylist();
            await refreshPlaylists();
          }
        } catch (error) { message.textContent = error.message; }
      });
      li.append(link, " ", remove);
      collections.append(li);
    }
  }

  async function showFavorites() {
    const view = ++collectionView;
    favorites = true;
    const data = await api("/api/favorites");
    if (view === collectionView && favorites) renderItems(data.items, true, null, view);
  }

  async function responseError(response) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {}
    throw new Error(detail);
  }

  login.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.querySelector("#loginButton");
    button.disabled = true;
    message.textContent = "Signing in…";
    try {
      const response = await fetch("/ui/session", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({api_key: document.querySelector("#key").value})
      });
      if (!response.ok) await responseError(response);
      document.querySelector("#key").value = "";
      showSignedIn(true);
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  resolveForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.querySelector("#resolveButton");
    button.disabled = true;
    result.hidden = true;
    message.textContent = "Resolving video…";
    try {
      const params = new URLSearchParams({url: document.querySelector("#target").value});
      video = await api(`/api/resolve?${params}`);
      document.querySelector("#title").textContent = video.title;
      document.querySelector("#details").textContent =
        `${video.slug || video.id} · ID ${video.id}`;
      qualitySelect.replaceChildren();
      for (const quality of video.qualities) {
        const option = document.createElement("option");
        option.value = quality.label;
        option.textContent = `${quality.label}p`;
        qualitySelect.append(option);
      }
      if (!video.qualities.length) throw new Error("No playable qualities were found.");
      qualitySelect.value = video.qualities.at(-1).label;
      updatePlayer();
      result.hidden = false;
      message.textContent = "";
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  function updatePlayer() {
    const quality = video.qualities.find((item) => item.label === qualitySelect.value);
    if (!quality) return;
    player.src = `/api/stream/${video.id}-${quality.label}.mp4`;
    const download = document.querySelector("#download");
    download.href = `/api/download/${video.id}-${quality.label}.mp4`;
    download.download = `${video.slug || video.id}-${quality.label}.mp4`;
  }
  qualitySelect.addEventListener("change", updatePlayer);

  document.querySelector("#favorite").addEventListener("click", async () => {
    if (!video) return;
    try {
      await api("/api/favorites", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({target: video.page_url})
      });
      message.textContent = "Added to favorites.";
      await refreshPlaylists();
    } catch (error) { message.textContent = error.message; }
  });

  document.querySelector("#addToPlaylist").addEventListener("click", async () => {
    if (!video || !playlistSelect.value) {
      message.textContent = "Create or select a playlist first.";
      return;
    }
    try {
      await api(`/api/playlists/${encodeURIComponent(playlistSelect.value)}/items`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({target: video.page_url})
      });
      message.textContent = "Added to playlist.";
      await refreshPlaylists();
    } catch (error) { message.textContent = error.message; }
  });

  document.querySelector("#createPlaylist").addEventListener("click", async () => {
    const input = document.querySelector("#playlistName");
    const name = input.value.trim();
    if (!name) return;
    try {
      const created = await api("/api/playlists", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name})
      });
      input.value = "";
      await refreshPlaylists(created.id);
      message.textContent = "Playlist created.";
    } catch (error) { message.textContent = error.message; }
  });

  playlistSelect.addEventListener("change", () => showPlaylist().catch((error) => {
    message.textContent = error.message;
  }));

  document.querySelector("#deletePlaylist").addEventListener("click", async () => {
    if (!playlistSelect.value || playlistSelect.selectedOptions[0].dataset.name === "Favorites") return;
    try {
      await api(`/api/playlists/${encodeURIComponent(playlistSelect.value)}`, {method: "DELETE"});
      await refreshPlaylists();
      message.textContent = "Playlist deleted.";
    } catch (error) { message.textContent = error.message; }
  });

  async function loadBrowse(page = 1) {
    const params = new URLSearchParams({page: String(page), sort: document.querySelector("#browseSort").value});
    const fields = {
      q: "#browseQuery", category: "#browseCategory", tag: "#browseTag",
      duration_min: "#durationMin", duration_max: "#durationMax",
      uploaded_after: "#uploadedAfter", uploaded_before: "#uploadedBefore"
    };
    for (const [name, selector] of Object.entries(fields)) {
      const value = document.querySelector(selector).value.trim();
      if (value) params.set(name, value);
    }
    const data = await api(`/api/browse?${params}`);
    browsePage = data.page;
    browseHasNext = Boolean(data.next_page);
    document.querySelector("#browsePage").textContent =
      `Page ${data.page} · ${data.returned} shown (${data.count} matching on this upstream page)`;
    document.querySelector("#browsePrevious").disabled = browsePage <= 1;
    document.querySelector("#browseNext").disabled = !browseHasNext;
    browseItems.replaceChildren();
    if (!data.items.length) {
      const empty = document.createElement("li");
      empty.className = "empty-note";
      empty.textContent = "No matching videos on this page. Try another search or adjust your filters.";
      browseItems.append(empty);
    }
    for (const item of data.items) {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = item.page_url;
      link.textContent = item.title;
      const load = document.createElement("button");
      load.type = "button";
      load.className = "secondary";
      load.textContent = "Resolve";
      load.addEventListener("click", () => {
        document.querySelector("#target").value = item.page_url;
        resolveForm.requestSubmit();
      });
      li.append(link, " ", load);
      browseItems.append(li);
    }
  }

  document.querySelector("#browseForm").addEventListener("submit", (event) => {
    event.preventDefault();
    loadBrowse(1).catch((error) => { message.textContent = error.message; });
  });
  document.querySelector("#browsePrevious").addEventListener("click", () => {
    loadBrowse(Math.max(1, browsePage - 1)).catch((error) => { message.textContent = error.message; });
  });
  document.querySelector("#browseNext").addEventListener("click", () => {
    if (browseHasNext) loadBrowse(browsePage + 1).catch((error) => { message.textContent = error.message; });
  });
  document.querySelector("#showFavorites").addEventListener("click", () => {
    showFavorites().catch((error) => { message.textContent = error.message; });
  });

  document.querySelector("#logout").addEventListener("click", async () => {
    await fetch("/ui/session", {method: "DELETE"});
    player.removeAttribute("src");
    player.load();
    result.hidden = true;
    showSignedIn(false);
  });

  fetch("/ui/session").then((response) => showSignedIn(response.ok));
</script>
</body>
</html>
"""
