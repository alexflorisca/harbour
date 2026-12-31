# Settings

Everything here is optional: Harbour runs with none of it, and AI, Google and the modules' keys are set in the app under Settings.

These go in `backend/.env`. `install.sh` makes it from [`backend/.env.example`](../backend/.env.example), which lists more of them with notes. Restart Harbour after a change: `backend/service.sh restart`, or `docker compose up -d`.

| Setting | What it does |
| --- | --- |
| `ANTHROPIC_API_KEY` | Turns on auto-organise with Claude. The model is set by `HARBOUR_AI_MODEL` (default `claude-opus-5-5`; Quick add uses the faster `claude-sonnet-5-6` unless you choose a model). |
| `HARBOUR_AI_PROVIDER` | Which AI to ask by default: `claude`, `claude_code`, `openai` (ChatGPT), `gemini`, `xai` (Grok), `mistral`, `deepseek`, `groq`, `openrouter`, `ollama` or `custom` (any OpenAI-compatible API). Usually chosen in Settings → Connections → AI instead, where keys and models can be set too. Keys also come from each provider's usual variable (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY`, `MISTRAL_API_KEY`, `DEEPSEEK_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`), and `HARBOUR_AI_MODEL_<PROVIDER>` sets a provider's model. |
| `HARBOUR_STORAGE_BACKEND=s3` plus `HARBOUR_S3_*` and AWS keys | Store files in S3 instead of on local disk. The SQLite database stays local. |
| `HARBOUR_WHISPER_MODEL` | `tiny`, `base`, `small` (default), `medium` or `large-v3`. Larger models are more accurate but slower. |
| `HARBOUR_LAYOUT` | `docling` (default) or `off`. |
| `HARBOUR_AUTO_TITLES` | `local` (default, about 3 GB download on first use), `heuristic` (first sentence) or `off`. |
| `HARBOUR_RERANK` | `local` (default, about 90 MB download on first start) or `off`. Reorders the top results of longer searches by how well each answers the query. |
| `HARBOUR_OCR_LANGUAGES` | Tesseract languages, e.g. `eng+fra`. |
| `HARBOUR_APP_TOKEN` | Requires a token for the UI, API and MCP. Required when serving on anything other than localhost (including Docker). |
| `HARBOUR_MAX_FILE_MB` | Largest single file accepted: uploads, attachments and each file in an imported zip (default 1024). |
| `HARBOUR_LOCAL_BACKUPS` | How many daily database copies to keep in `data/backups` (default 7, `0` turns them off). To restore one, stop the server and `gunzip -c data/backups/recall-<date>.db.gz > data/recall.db`. |
| `HARBOUR_BROWSER` | The browser that works through unsubscribe pages in the background, by command or path. Harbour finds Chrome, Chromium, Edge or Brave by itself; `off` leaves such pages for you to open. |
| `HARBOUR_GOOGLE_CLIENT_ID` / `_SECRET` | The Google client for Drive, Gmail, Calendar and sign-in, if you'd rather set it here than paste it in Settings. Needed here to turn on accounts. See [Google](google.md). |
| `HARBOUR_GMAIL_PUSH_KEY` | Lets Gmail tell Harbour when an email arrives, for everyone who uses this server. See [Have new email arrive at once](google.md#6-have-new-email-arrive-at-once). |
| `HARBOUR_MICROSOFT_CLIENT_ID` / `_SECRET` | Your own app registered with Microsoft for Outlook mail, in place of the one Harbour comes with. It can also be pasted in Settings. The secret is only for signing in by redirect. See [Outlook](outlook.md). |
| `HARBOUR_SECRET_KEY` | A key of your own for encrypting the sign-ins of email accounts besides Google's. Without one, Harbour makes `data/secret.key`. Changing it means signing in to them again. |
| `HARBOUR_ENABLEBANKING_APP_ID` / `_KEY` | Turns on open banking sync in Money for EEA banks. Starling needs no setting. See [Money](../modules/finance/README.md). |
| `HARBOUR_PUBLIC_URL` | The address you open Harbour at (default `http://localhost:8000`). Google, Monzo and AI agents are sent here. |
| `HARBOUR_OPEN_TO_CLAUDE` | `true` lets Claude's phone, web and desktop apps in from the internet, and nobody else. Set it before opening Harbour with Tailscale Funnel. See [Harbour in Claude's apps](claude.md). |
| `HARBOUR_CLAUDE_ADDRESSES` | Where Claude's apps connect from, as a JSON list, if [Anthropic's addresses](https://platform.claude.com/docs/en/api/ip-addresses) change. |
| `HARBOUR_DATA_DIR` | Where the database and files are kept (default `backend/data`). |
| `HARBOUR_OWNER_EMAIL` | Turns on accounts, so friends can have a library each. See [Share it with friends](install.md#share-it-with-friends). |
| `HARBOUR_IMAP_*` | Turns emails in a folder into notes. See [Capturing](features.md#capturing). |

## On a small computer

Harbour runs its own models for transcription, titles, search and page layout. They download the first time they're needed, several GB in all, and take 2 to 3 GB of memory while in use. To do without:

```bash
HARBOUR_AUTO_TITLES=heuristic   # the first sentence, or your AI, titles notes
HARBOUR_VOICE_COMMANDS=rules    # spoken commands are read by rules
HARBOUR_ENTITIES=off            # people and places aren't linked
HARBOUR_LAYOUT=off              # documents show as plain text
HARBOUR_RERANK=off              # long searches are ordered less well
HARBOUR_WHISPER_MODEL=tiny      # quicker transcription, more mistakes
HARBOUR_SEMANTIC=off            # search matches words, not meaning
```
