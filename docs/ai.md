# Choosing an AI

Harbour works without one: search, transcription, scans and simple titles all run on your computer. An AI adds better answers in Ask, summaries, tags, meeting notes and reading photos.

Open **Settings → Connections → AI**, pick one, paste its key and press **Test it**. Nothing needs restarting.

| AI | What you need |
| --- | --- |
| Claude | A key from the [Anthropic console](https://console.anthropic.com/settings/keys) |
| Claude subscription | [Claude Code](https://claude.com/claude-code) installed and signed in on the computer Harbour runs on. No key. Not in Docker |
| ChatGPT | A key from [OpenAI](https://platform.openai.com/api-keys) |
| Gemini | A key from [Google AI Studio](https://aistudio.google.com/apikey) |
| Grok | A key from [xAI](https://console.x.ai) |
| Mistral, DeepSeek, Groq, OpenRouter | A key from the provider; Settings links to each |
| Ollama | [Ollama](https://ollama.com/download) on the same computer. Private and free, but slower and less capable |
| Anything else | The address of an OpenAI-compatible API, and its key if it has one |

Keys from these providers are paid for by use, separately from a ChatGPT or Claude subscription. Set a spending limit with the provider.

**What is sent:** the text a feature needs, such as a note to summarise, or the notes, emails and records that match your question. Passwords, bank and card numbers and identity details that Harbour recognises are cut out first, though it can miss some: see [what leaves the computer](privacy.md). With Ollama everything stays on your computer. The Journal is only sent when you ask it to look for patterns.

In Docker, `localhost` is the container. For Ollama on the same machine, use `http://host.docker.internal:11434/v1` (Docker Desktop).
