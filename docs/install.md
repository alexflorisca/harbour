# Installing Harbour

- [On a Mac or Linux computer](#on-a-mac-or-linux-computer)
- [On Windows](#on-windows)
- [With Docker](#with-docker)
- [Reach it from your phone](#reach-it-from-your-phone)
- [Share it with friends](#share-it-with-friends)
- [Updating](#updating), [backups](#backups), [removing it](#removing-it) and [when something goes wrong](#when-something-goes-wrong)

You need about 5 GB of disk for Harbour and its models, and 8 GB of memory is comfortable. [Smaller computers](configuration.md#on-a-small-computer) can turn the models off.

## On a Mac or Linux computer

```bash
git clone https://github.com/alexflorisca/harbour.git
cd harbour
./install.sh
```

The script asks before it installs anything outside the folder. It:

1. installs [uv](https://docs.astral.sh/uv/), which runs the server, if you don't have it;
2. offers to install Tesseract, OCRmyPDF and ffmpeg with Homebrew, apt, dnf or pacman. They read scans and recordings;
3. builds the web app, with a private copy of Node.js if yours is missing or too old;
4. installs the Python packages into `backend/.venv`;
5. offers to start Harbour now and at every login.

Open http://localhost:8000. **Add sample notes** in the empty library fills it with made-up ones to try.

`backend/service.sh` looks after the running server: `restart`, `logs` or `uninstall`. If you'd rather start it by hand, run `uv run --no-dev harbour serve` in `backend/`. On a Linux server, `loginctl enable-linger` keeps it going after you log out.

## On Windows

You need Windows 10 or 11, and no administrator account.

1. [Download Harbour](https://github.com/alexflorisca/harbour/archive/refs/heads/main.zip) and unzip it somewhere it can stay, such as your user folder. Or, with Git, `git clone https://github.com/alexflorisca/harbour.git`.
2. Open **install.cmd** in the folder. If Windows says it protected your PC, choose **More info**, then **Run anyway**.

It does the same as the script above, asking first: it installs uv, offers Tesseract, OCRmyPDF and ffmpeg (Windows may ask permission for these), builds the web app, and offers to start Harbour now and whenever you log in, without a window. Task Manager's **Startup apps** can switch that off.

Open http://localhost:8000. The log is `%LOCALAPPDATA%\Harbour Server\server.log`. To look after the running server, in a terminal in Harbour's folder:

```powershell
powershell -ExecutionPolicy Bypass -File backend\service.ps1 restart    # or stop, start, logs, uninstall, run
```

On a computer with an ARM processor, set `UV_PYTHON` to `cpython-3.12-windows-x86_64-none` first (`setx UV_PYTHON cpython-3.12-windows-x86_64-none`, then open a new window): some of Harbour's libraries come only for Intel, which Windows runs there too.


## With Docker

```bash
git clone https://github.com/alexflorisca/harbour.git
cd harbour
./install.sh --docker
```

This makes a sign-in token, builds the image and starts Harbour at http://localhost:8000. The token is printed at the end and kept in `backend/.env`. Your data is in the `recall-data` volume, and the models in `recall-models`.

Harbour won't start in Docker without `HARBOUR_APP_TOKEN`, since a container can be reached from outside. To run Compose yourself, put a long random one in `backend/.env` and run `docker compose up -d --build`.

## Reach it from your phone

Your phone needs Harbour at an `https://` address: the phone apps, the microphone and offline mode all need one. Google sign-in does too, anywhere but localhost.

### With Tailscale

The least work, and private: only your own devices can open it.

1. Install [Tailscale](https://tailscale.com/download) on the computer and the phone, signed in to the same account.
2. [Turn on HTTPS](https://tailscale.com/docs/how-to/set-up-https-certificates) for your network. The computer's name then appears in a public list of certificates, so pick one you don't mind being seen.
3. On the computer, run `tailscale serve --bg 8000`. It prints your address, such as `https://my-mac.tail1234.ts.net`.
4. Set these in `backend/.env` and restart Harbour:

   ```bash
   HARBOUR_PUBLIC_URL=https://my-mac.tail1234.ts.net
   HARBOUR_APP_TOKEN=a-long-random-string    # openssl rand -hex 32
   ```

5. Open the address on your phone and sign in with the token. Add it to the home screen, or build the [Android app](apps.md).

### With a domain

Put Harbour behind a reverse proxy that handles HTTPS, such as Caddy, or a Cloudflare Tunnel. Set `HARBOUR_PUBLIC_URL` to the address, and `HARBOUR_APP_TOKEN` to a long random string.

- Pass the original `Host` header through, or set `HARBOUR_PUBLIC_URL` to the address in the browser. Otherwise Harbour refuses changes as cross-site.
- After 10 wrong tokens in 10 minutes from one address, Harbour refuses that address for the rest of the 10 minutes. Behind a proxy on another machine or container, set `FORWARDED_ALLOW_IPS` to the proxy's address, so Harbour sees each visitor's own.

Anyone who gets the token can read everything. Keep Harbour off the open internet unless you need it there.

## Share it with friends

Friends can have their own Harbour on your server, each with a separate library only they can see. Someone at home can share a task list with you, such as the shopping, from its page on Tasks; nothing else is shared.

1. [Set up Google](google.md) with an **External**, published app, and put the client in `backend/.env` as `HARBOUR_GOOGLE_CLIENT_ID` and `HARBOUR_GOOGLE_CLIENT_SECRET`. A client pasted in Settings isn't enough here.
2. Set `HARBOUR_OWNER_EMAIL` to your Google address and restart. You then sign in with Google too, and keep the library you have.
3. Make the server reachable for them over HTTPS, with a domain, Tailscale sharing or Tailscale Funnel. Set `HARBOUR_PUBLIC_URL` to that address, and add `<that address>/api/integrations/gdrive/callback` as a redirect URI on your Google client.
4. Invite them under **Settings → Invites**. The invite message is copied for you: they open the link, tap **Sign in with Google**, and that's it.

On their first visit they get the same short welcome as you did, and Home shows what Harbour is reading for them, with how long it should take.

You run the server, so you could open their library's files. Tell them that.

## Updating

```bash
git pull
./install.sh            # or ./install.sh --docker, or install.cmd on Windows
```

Without Git, download Harbour again and unzip it over the folder you have: your data and settings aren't in the download, so they stay.

Harbour brings the database up to date when it starts, and keeps a daily copy from before.

## Backups

Everything is in `backend/data` (the `recall-data` volume in Docker): the database, your files, and the sign-ins to anything you connected. Copy the folder while Harbour is stopped, or use:

- **Daily database copies**, kept for a week in `backend/data/backups`. These don't include files.
- **Google Drive backup**, in Settings: files every 15 minutes, the database daily. `uv run harbour restore` brings it back on a new computer.
- **Export**: `uv run harbour export ~/harbour.zip` writes everything as plain files, to use anywhere (add `--leave-out journal` to leave a part out). The same zip brings it all back into another Harbour: `uv run harbour import ~/harbour.zip`, or Settings → Import.

If either of the first two stops working, a line on Home says so and leads to the reason. When it's only the connection to Google, it waits a day first.

## Removing it

```bash
backend/service.sh uninstall    # or: docker compose down; on Windows, backend\service.ps1 uninstall
```

Then delete the folder, which deletes your data with it. In Docker the data stays until `docker compose down --volumes`. Models are cached in `~/.cache/huggingface`, which other programs may use too.

## When something goes wrong

- **Nothing at localhost:8000**: look at `backend/service.sh logs` (`backend\service.ps1 logs` on Windows), or `docker compose logs`.
- **`{"detail":"Not Found"}` instead of a page**: the web app isn't built. Run `./install.sh` again.
- **Scans aren't read**: Settings → Data shows what Harbour found. Install `tesseract` and `ocrmypdf`, then restart. Other languages need their Tesseract pack and `HARBOUR_OCR_LANGUAGES`.
- **The first recording, title or search is slow**: its model is downloading.
- **"cross-site request refused"**: `HARBOUR_PUBLIC_URL` isn't the address in the browser.
- **Google shows an error**: see [Google](google.md#when-google-shows-an-error).

Still stuck? [Open an issue](https://github.com/alexflorisca/harbour/issues) with what you ran and what it said. Take out tokens and anything private first.
