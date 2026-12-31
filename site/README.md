# Harbour website

The marketing site: a home page, privacy policy and terms, as plain HTML and CSS with no build step.

- `index.html`, `privacy.html`, `terms.html`: the pages.
- `assets/site.css`, `assets/site.js`: styles (tokens from `docs/design-system`) and the small scripts. Download links are constants at the top of `site.js`.
- `assets/logo-*.png`: the logo as PNG. `logo-120.png` is the one for Google Cloud's OAuth branding page.
- `assets/shots/`: screenshots of the real app holding made-up data, each in light and dark. Retake them when a page they show changes, and never use a real library.
- `assets/video/`: the home page video (one minute, 1920x1080, captions drawn in, music written for it with no samples) and the still shown before it plays. Everything in it is made up. Keep each file under 25 MB, the most Cloudflare serves, and raise the `?v=` in `index.html` when the video changes, because browsers keep it for a day.
- `downloads/`: the installers for Mac, Windows and Linux. `Harbour.dmg` is ad-hoc signed, with no server address in it (leave `HARBOUR_SERVER_URL` unset when making a new one).
- The Android app isn't here: its button gets `Harbour.apk` from the repository's latest release, so new versions need no change to the site. Mark any other kind of release as not the latest (`gh release create --latest=false`), or the button breaks.

## Hosting (Cloudflare)

The site is at https://harbourapp.alexflorisca.workers.dev/. The first part of that address is the worker's name, so if it changes, change `name` in `wrangler.jsonc` and the link preview addresses at the top of `site/index.html` too.

`wrangler.jsonc` at the repo root deploys `site/` as static assets on Cloudflare Workers. In Cloudflare's Git setup, leave the build command empty and use `npx wrangler deploy` as the deploy command; every push to `main` deploys. `_headers` sets download types and caching, and `.assetsignore` keeps this README off the site.

To preview locally: `python3 -m http.server -d site 8080`.
