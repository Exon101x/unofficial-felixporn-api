"""Small browser interface for resolving and playing videos."""

UI_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Felixdl</title>
  <style>
    :root { color-scheme: dark; font: 16px system-ui, sans-serif; background: #10131a; color: #eef1f7; }
    body { margin: 0; padding: 2rem 1rem; }
    main { max-width: 760px; margin: auto; }
    h1 { margin-bottom: .3rem; }
    p { color: #b6bdcc; }
    form, section { background: #1a1f2a; border: 1px solid #303849; border-radius: 12px; padding: 1.2rem; margin: 1rem 0; }
    .row { display: flex; gap: .6rem; align-items: end; }
    .row > * { flex: 1; }
    #collections li { margin: .6rem 0; overflow-wrap: anywhere; }
    label { display: block; font-weight: 600; margin: .8rem 0 .35rem; }
    input, select, button { box-sizing: border-box; font: inherit; border-radius: 7px; padding: .7rem; }
    input, select { width: 100%; color: inherit; background: #10131a; border: 1px solid #465169; }
    button { color: white; background: #635bdb; border: 0; cursor: pointer; margin-top: 1rem; }
    button.secondary { background: #343c4d; }
    button:disabled { opacity: .6; cursor: wait; }
    video { display: block; width: 100%; max-height: 65vh; margin-top: 1rem; background: black; }
    a { color: #b8b2ff; }
    #message { min-height: 1.5em; overflow-wrap: anywhere; }
    [hidden] { display: none !important; }
  </style>
</head>
<body>
<main>
  <h1>Felixdl</h1>
  <p>Resolve a video, choose a quality, then play or download it.</p>
  <form id="login">
    <label for="key">API key</label>
    <input id="key" type="password" autocomplete="current-password" required>
    <button id="loginButton">Sign in</button>
  </form>
  <form id="resolve" hidden>
    <label for="target">Video URL, slug, or ID</label>
    <input id="target" placeholder="Paste a video link or enter a slug" required>
    <button id="resolveButton">Resolve video</button>
    <button id="logout" class="secondary" type="button">Sign out</button>
  </form>
  <p id="message" role="status" aria-live="polite"></p>
  <section id="result" hidden>
    <h2 id="title"></h2>
    <p id="details"></p>
    <label for="quality">Quality</label>
    <select id="quality"></select>
    <video id="player" controls playsinline preload="none"></video>
    <p><a id="download">Download this quality</a>
       <button id="favorite" class="secondary" type="button">Add to favorites</button>
       <button id="addToPlaylist" class="secondary" type="button">Add to playlist</button></p>
  </section>
  <section id="browse" hidden>
    <h2>Browse and filter</h2>
    <form id="browseForm">
      <label for="browseQuery">Search</label>
      <input id="browseQuery" placeholder="Search videos">
      <div class="row">
        <div><label for="browseCategory">Category</label><input id="browseCategory"></div>
        <div><label for="browseTag">Tag</label><input id="browseTag"></div>
      </div>
      <div class="row">
        <div><label for="durationMin">Min duration (seconds)</label><input id="durationMin" type="number" min="0"></div>
        <div><label for="durationMax">Max duration (seconds)</label><input id="durationMax" type="number" min="0"></div>
      </div>
      <div class="row">
        <div><label for="uploadedAfter">Uploaded after</label><input id="uploadedAfter" type="date"></div>
        <div><label for="uploadedBefore">Uploaded before</label><input id="uploadedBefore" type="date"></div>
      </div>
      <label for="browseSort">Sort this page</label>
      <select id="browseSort">
        <option value="newest">Newest first</option>
        <option value="oldest">Oldest first</option>
        <option value="title">Title</option>
        <option value="duration">Duration</option>
      </select>
      <button>Search / browse</button>
    </form>
    <p id="browsePage"></p>
    <button id="browsePrevious" class="secondary" type="button" disabled>Previous page</button>
    <button id="browseNext" class="secondary" type="button" disabled>Next page</button>
    <ul id="browseItems"></ul>
  </section>
  <section id="library" hidden>
    <h2>Your library</h2>
    <div class="row">
      <div>
        <label for="playlistName">New playlist</label>
        <input id="playlistName" maxlength="64" placeholder="Playlist name">
      </div>
      <button id="createPlaylist" type="button">Create</button>
    </div>
    <label for="playlistSelect">Playlist</label>
    <select id="playlistSelect"></select>
    <button id="deletePlaylist" class="secondary" type="button" disabled>Delete playlist</button>
    <button id="showFavorites" class="secondary" type="button">Show favorites</button>
    <ul id="collections"></ul>
  </section>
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
  let sessionRevision = 0;
  let browseRequest = 0;

  function showSignedIn(signedIn) {
    sessionRevision += 1;
    browseRequest += 1;
    login.hidden = signedIn;
    resolveForm.hidden = !signedIn;
    library.hidden = !signedIn;
    browseSection.hidden = !signedIn;
    message.textContent = signedIn ? "Signed in. Your API key stays in a protected, browser-session cookie." : "";
    if (signedIn) {
      refreshPlaylists();
    } else {
      video = null;
      player.removeAttribute("src");
      player.load();
      result.hidden = true;
      favorites = false;
      browsePage = 1;
      browseHasNext = false;
      collections.replaceChildren();
      browseItems.replaceChildren();
      playlistSelect.replaceChildren();
    }
  }

  async function api(path, options = {}) {
    const revision = sessionRevision;
    const response = await fetch(path, options);
    if (!response.ok) {
      if (response.status === 401 && revision === sessionRevision) showSignedIn(false);
      await responseError(response);
    }
    return response.status === 204 ? null : response.json();
  }

  async function refreshPlaylists(preferredId = null) {
    const revision = sessionRevision;
    try {
      const data = await api("/api/playlists");
      if (revision !== sessionRevision) return;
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
      if (data.playlists.length) {
        if (favorites) await showFavorites();
        else await showPlaylist();
      }
      else collections.replaceChildren();
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  }

  async function showPlaylist() {
    if (!playlistSelect.value) return;
    const revision = sessionRevision;
    const playlistId = playlistSelect.value;
    favorites = false;
    const data = await api(`/api/playlists/${encodeURIComponent(playlistId)}`);
    if (revision === sessionRevision && !favorites && playlistSelect.value === playlistId) {
      renderItems(data.items, false, playlistId);
    }
  }

  function renderItems(items, fromFavorites, playlistId = null) {
    collections.replaceChildren();
    for (const item of items) {
      const revision = sessionRevision;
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
          if (revision !== sessionRevision) return;
          if (fromFavorites && favorites) await showFavorites();
          else if (!fromFavorites && !favorites && playlistSelect.value === playlistId) {
            await showPlaylist();
            await refreshPlaylists();
          }
          else {
            return;
          }
        } catch (error) {
          if (revision === sessionRevision) message.textContent = error.message;
        }
      });
      li.append(link, " ", remove);
      collections.append(li);
    }
  }

  async function showFavorites() {
    const revision = sessionRevision;
    favorites = true;
    const data = await api("/api/favorites");
    if (revision === sessionRevision && favorites) renderItems(data.items, true);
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
    const revision = ++sessionRevision;
    browseRequest += 1;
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
      if (revision !== sessionRevision) return;
      document.querySelector("#key").value = "";
      showSignedIn(true);
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  resolveForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const revision = sessionRevision;
    const button = document.querySelector("#resolveButton");
    button.disabled = true;
    result.hidden = true;
    message.textContent = "Resolving video…";
    try {
      const params = new URLSearchParams({url: document.querySelector("#target").value});
      const resolved = await api(`/api/resolve?${params}`);
      if (revision !== sessionRevision) return;
      video = resolved;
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
      if (revision === sessionRevision) message.textContent = error.message;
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
    const revision = sessionRevision;
    const target = video.page_url;
    try {
      await api("/api/favorites", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({target})
      });
      if (revision !== sessionRevision) return;
      message.textContent = "Added to favorites.";
      await refreshPlaylists();
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  });

  document.querySelector("#addToPlaylist").addEventListener("click", async () => {
    if (!video || !playlistSelect.value) {
      message.textContent = "Create or select a playlist first.";
      return;
    }
    const revision = sessionRevision;
    const playlistId = playlistSelect.value;
    const target = video.page_url;
    try {
      await api(`/api/playlists/${encodeURIComponent(playlistId)}/items`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({target})
      });
      if (revision !== sessionRevision) return;
      message.textContent = "Added to playlist.";
      await refreshPlaylists();
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  });

  document.querySelector("#createPlaylist").addEventListener("click", async () => {
    const revision = sessionRevision;
    const input = document.querySelector("#playlistName");
    const name = input.value.trim();
    if (!name) return;
    try {
      const created = await api("/api/playlists", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({name})
      });
      if (revision !== sessionRevision) return;
      input.value = "";
      await refreshPlaylists(created.id);
      message.textContent = "Playlist created.";
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  });

  playlistSelect.addEventListener("change", () => {
    const revision = sessionRevision;
    showPlaylist().catch((error) => {
      if (revision === sessionRevision) message.textContent = error.message;
    });
  });

  document.querySelector("#deletePlaylist").addEventListener("click", async () => {
    if (!playlistSelect.value || playlistSelect.selectedOptions[0].dataset.name === "Favorites") return;
    const revision = sessionRevision;
    const playlistId = playlistSelect.value;
    try {
      await api(`/api/playlists/${encodeURIComponent(playlistId)}`, {method: "DELETE"});
      if (revision !== sessionRevision) return;
      await refreshPlaylists();
      message.textContent = "Playlist deleted.";
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  });

  async function loadBrowse(page = 1) {
    const revision = sessionRevision;
    const request = ++browseRequest;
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
    try {
      const data = await api(`/api/browse?${params}`);
      if (revision !== sessionRevision || request !== browseRequest) return;
      browsePage = data.page;
      browseHasNext = Boolean(data.next_page);
      document.querySelector("#browsePage").textContent =
        `Page ${data.page} · ${data.returned} shown (${data.count} matching on this upstream page)`;
      document.querySelector("#browsePrevious").disabled = browsePage <= 1;
      document.querySelector("#browseNext").disabled = !browseHasNext;
      browseItems.replaceChildren();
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
    } catch (error) {
      if (revision === sessionRevision && request === browseRequest) {
        message.textContent = error.message;
      }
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
    const revision = sessionRevision;
    showFavorites().catch((error) => {
      if (revision === sessionRevision) message.textContent = error.message;
    });
  });

  document.querySelector("#logout").addEventListener("click", async () => {
    showSignedIn(false);
    const revision = sessionRevision;
    try {
      const response = await fetch("/ui/session", {method: "DELETE"});
      if (!response.ok) await responseError(response);
    } catch (error) {
      if (revision === sessionRevision) message.textContent = error.message;
    }
  });

  const initialRevision = sessionRevision;
  fetch("/ui/session").then((response) => {
    if (initialRevision === sessionRevision) showSignedIn(response.ok);
  }).catch((error) => {
    if (initialRevision === sessionRevision) {
      showSignedIn(false);
      message.textContent = error.message;
    }
  });
</script>
</body>
</html>
"""
