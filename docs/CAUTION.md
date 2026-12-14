# Caution

Read this before you run the service.

## Adults only

The upstream site serves adult material. Keep this service, its links and its
output away from anyone under 18.

## Law and rights

You are responsible for what you fetch and what you share.

* Use it only where this is lawful for you. Some countries block adult sites.
* Do not use it for material you have no right to copy.
* Never use it for private material, or for anything recorded without consent.
* Do not republish the files. The service makes links, not a library.

## The site's rules

This is a scraping front-end. It is not affiliated with the site.

* The site may block your IP, change its markup or remove a video at any time.
* Do not hammer it. Keep the cache on, and leave the rate limit in place.
* A blocked IP may show up as `502` or as `ok.ru refused the lookup: IP_BLOCKED`.
  Respect the upstream site's access restrictions and your network provider's
  terms; do not use this service to evade them.

## Your keys

* `FELIX_API_KEYS` protects your server. Do not publish a real key.
* `FELIX_ADMIN_KEY` can create/revoke managed API keys and view metrics. Keep it
  separate from API keys and never send it to ordinary clients.
* Managed API keys, favorites and playlists live in the SQLite database named
  by `FELIX_DATABASE_PATH`; protect and back it up like other private data.
* `.env` holds your keys and must stay out of git. It is in `.gitignore`.
* Anyone with a key can stream through your bandwidth.
* The browser UI keeps the key in an HttpOnly browser-session cookie. Use HTTPS
  when exposing the UI beyond localhost, and sign out on shared devices.
* If an environment key is exposed, replace it in `.env` and restart/recreate
  the service. Revoke a managed key through `/api/admin/keys`.

## Proxies

If you use `FELIX_PROXY`, check the provider's terms. The proxy sees your
traffic. Never paste a proxy URL with a password into an issue.

## No warranty

The code comes as it is. Upstream changes can break it without notice.
The authors are not liable for how you use it, or for anything it downloads.
