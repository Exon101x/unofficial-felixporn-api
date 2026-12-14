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
    <p><a id="download">Download this quality</a></p>
  </section>
</main>
<script>
  const login = document.querySelector("#login");
  const resolveForm = document.querySelector("#resolve");
  const message = document.querySelector("#message");
  const result = document.querySelector("#result");
  const player = document.querySelector("#player");
  const qualitySelect = document.querySelector("#quality");
  let video = null;

  function showSignedIn(signedIn) {
    login.hidden = signedIn;
    resolveForm.hidden = !signedIn;
    message.textContent = signedIn ? "Signed in. Your API key stays in a protected, browser-session cookie." : "";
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
      const response = await fetch(`/api/resolve?${params}`);
      if (!response.ok) {
        if (response.status === 401) showSignedIn(false);
        await responseError(response);
      }
      video = await response.json();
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
