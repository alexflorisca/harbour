<div align="center">

<img src="site/assets/logo-120.png" width="72" alt="">

# Harbour

**A calm, private place to organise your life, on your own computer.**

Notes, scanned post, recordings, tasks, calendar, email, money and more, all searchable together.

[Install](#install) · [What it does](docs/features.md) · [Connect Google](docs/google.md) · [Contributing](CONTRIBUTING.md)

</div>

![Harbour's Home page, with the day's calendar and tasks](docs/screenshots/home.png)

## Why Harbour

- **Everything in one search.** Notes, PDFs, photos of letters, recordings, Google Drive, Gmail, tasks and events, by what they say or what they mean. Or ask a question and get an answer with links to where it came from.
- **It's yours.** Harbour runs on your computer and keeps your data there. There's no Harbour account and no tracking. You can export everything as plain files whenever you like.
- **It does the tidying.** Scans become text, recordings become transcripts, receipts and bookings are recognised, and new notes find their notebook.
- **AI if you want it.** Search, transcription and reading scans run on your computer. Add Claude, ChatGPT, Gemini, a local model in Ollama or [others](docs/ai.md) for better answers and summaries, or don't.

![A search for car insurance, with the matching note open](docs/screenshots/search.png)

## What's in it

| | |
| --- | --- |
| **Notes** | Rich text, checklists, tables, code, files, scans and recordings. Moves in from Evernote, Apple Notes, Notion, Obsidian, Google Keep and more |
| **Tasks** | Typed as you'd say them: "call the plumber tomorrow #home", "bins out every Tuesday" |
| **Calendar and meetings** | Google Calendar, and meetings transcribed on your computer |
| **Email** | Gmail, there the moment it arrives, sorted into people, newsletters, promotions and paper trail, with a short summary |
| **Money** | Left to spend until payday, worked out from your bank or a statement |
| **Everyday life** | Recipes and meal plans, habits, plants, receipts and a private journal |
| **Everywhere** | Web app that works offline, apps for Android, iPhone, Mac, Windows and Linux, a Chrome clipper, a [Raycast extension](extension/raycast/README.md), and [MCP](docs/features.md#ai-agents-mcp) for AI agents |

Most of these are modules you can turn off. The [full list](docs/features.md) has the detail.

## Install

On a Mac or Linux computer:

```bash
git clone https://github.com/alexflorisca/harbour.git
cd harbour
./install.sh
```

On Windows, [download Harbour](https://github.com/alexflorisca/harbour/archive/refs/heads/main.zip), unzip it somewhere it can stay, and open **install.cmd**.

Or with Docker:

```bash
git clone https://github.com/alexflorisca/harbour.git
cd harbour
./install.sh --docker
```

Then open **http://localhost:8000** and choose **Add sample notes** to look around. The script asks before installing anything outside the folder, and running it again after `git pull` updates Harbour.

You'll want about 5 GB of disk and 8 GB of memory. The first recording, scan or search by meaning downloads the model it needs. [Installing Harbour](docs/install.md) covers what the script does, smaller computers, servers, backups and problems.

## Set up what you want

Harbour works as it is. Everything below is optional and can wait.

| To | You need | Guide |
| --- | --- | --- |
| Search Drive, Gmail, Calendar and Contacts | A free Google Cloud project, about 15 minutes | [Connecting Google](docs/google.md) |
| Read Outlook, Hotmail or Microsoft 365 mail | Your Microsoft account | [Connecting Outlook](docs/outlook.md) |
| Read iCloud, Yahoo, Fastmail or other mail | An app password from your provider | [Connecting other email](docs/other-email.md) |
| Get better answers, summaries and tags | A key for an AI, or Ollama | [Choosing an AI](docs/ai.md) |
| Use it on your phone | An HTTPS address; Tailscale is the easy way | [Reach it from your phone](docs/install.md#reach-it-from-your-phone) |
| Install the Android, iPhone, Mac, Windows, Linux or Chrome apps | Harbour running at an HTTPS address, for a phone | [Apps](docs/apps.md) |
| Give friends their own library | Google sign-in | [Share it with friends](docs/install.md#share-it-with-friends) |
| Sync your bank | Starling, Monzo or an EEA bank | [Money](modules/finance/README.md) |
| Name plants from photos | Free Pl@ntNet and Perenual keys | [Plants](modules/plants/README.md) |
| Change anything else | A line in `backend/.env` | [Settings](docs/configuration.md) |

## Privacy

Harbour has no servers of its own and collects nothing. It contacts other services only for what you turn on, and to download its models from Hugging Face. If you choose an AI from a company, the text a feature needs, which can include your notes and email, is sent to that company. Harbour cuts out the passwords, bank and card numbers and identity details it recognises first, though it can miss some. [What leaves the computer](docs/privacy.md) lists everything Harbour sends anywhere, and [Connecting Google](docs/google.md#what-harbour-asks-for) lists each permission and what it's for.

Found a security problem? Please [report it privately](SECURITY.md).

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) has how to run it for development, how the code is laid out and how to test it. A new feature is often best as a [module](docs/modules.md): one folder with its own API, pages and tests.

Harbour is young and made mostly for one household so far, so expect rough edges and a British accent. It used to be called Recall, a name you'll still find inside it.

## Support Harbour

Harbour is free. If you find it useful, you can [buy me a coffee](https://buymeacoffee.com/alexflorisca).

## Licence

[GNU Affero General Public License v3.0](LICENSE). You can use, change and share Harbour. If you let other people use a changed version, you must offer them its source.
