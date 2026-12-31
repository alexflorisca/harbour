# Harbour in Claude's apps

"Find me a lentil soup recipe and add it to Harbour", said to Claude on your phone. Claude's apps can save to your Harbour and look things up in it, wherever you are, while the computer it runs on is awake.

## What gets opened, and to whom

Claude's phone, web and desktop apps don't connect from your phone but from Anthropic's servers, so your Harbour needs an address they can reach. Harbour then answers the internet with one thing, the tools Claude uses and their sign-in, and only when all of these are true:

- the request is encrypted web traffic (HTTPS), the only kind Tailscale Funnel lets in;
- it comes from [Anthropic's own addresses](https://platform.claude.com/docs/en/api/ip-addresses);
- it carries a key you gave Claude yourself.

Anything else from outside gets an empty "not found": the app, its sign-in page, your files, every other address. Your own devices open Harbour over Tailscale as before.

You let Claude in on a page of your Harbour that opens only on your own devices, signed in. The key goes only to Claude, lasts an hour at a time, and ends when you disconnect it, or after 90 days without use.

Claude can read your notes, tasks and documents, and the emails and Google Drive files Harbour can search, and add new notes and tasks. It can also change a note or a task; earlier versions of a note are kept. It can't delete anything. It never sees the Journal, or the [private details Harbour holds back](privacy.md#to-agents-over-mcp).

## Open it, with Tailscale

You need Harbour [set up with Tailscale](install.md#with-tailscale) first, and signed in with a token or Google.

1. Add this to `backend/.env` and restart Harbour:

   ```bash
   HARBOUR_OPEN_TO_CLAUDE=true
   ```

2. Check that Harbour still opens on your phone. Only then, on the computer, run:

   ```bash
   tailscale funnel --bg 8000
   ```

   The first time, it may give you a link to allow Funnel for your network.

3. Check the door is shut to everyone else. With Tailscale off on your phone, open your Harbour address: there should be nothing there.

The order matters: without the setting, Funnel shows the internet your whole Harbour, with only its sign-in in front.

To close it again, run `tailscale serve --bg 8000`, which goes back to your own devices only.

This is for a Harbour reached through Tailscale. Behind another proxy, or for friends who open it over the internet, leave the setting off: it would shut them out.

## Add it to Claude

On a computer, in **Settings → Connections → Harbour in Claude**:

1. Download the plugin. It has your address in it, so don't pass it on.
2. In Claude, open [Customize → Plugins](https://claude.ai/customize/plugins), then **Add → Upload plugin**.
3. On the plugin's **Connectors** tab, connect Harbour, and allow it on the page that opens.

It then works in Claude on your phone too. The plugin is a connection to your Harbour, and a note telling Claude how you like things saved. To have only the connection, add the address shown there as a custom connector in Claude.

## When it doesn't work

- **The page to allow it says to turn on Tailscale**: do that on the device you're using, then load it again.
- **Claude can't reach Harbour**: is the computer awake? `tailscale funnel status` should say the address is on. A new address can take about ten minutes to work.
- **Claude says it has to connect again**: connect it on the plugin's Connectors tab.
