# Security

Harbour holds people's notes, email and bank data, so security problems matter here.

**Please don't open a public issue.** [Report it privately](https://github.com/alexflorisca/harbour/security/advisories/new) on GitHub, with how to reproduce it and what someone could do with it. Use made-up data. Harbour is looked after by one person in their spare time, so allow a week or so for an answer.

Only the latest version on `main` gets fixes.

## What Harbour protects against

- Other websites, and other people on your network, reaching your library.
- What's inside emails, web pages, calendar invites and files that other people send you.
- People you invite reading each other's libraries.

## What it can't

- Someone with your app token, or an account on the computer it runs on with your permissions.
- Whoever runs the server. If a friend invites you to theirs, they could open your library's files.
- Harbour keeps its data and sign-ins on disk without encrypting them. Turn on disk encryption (FileVault, LUKS).

## Running it safely

Set `HARBOUR_APP_TOKEN` to a long random string if anything but your own computer can reach Harbour, use HTTPS, and prefer a private network such as Tailscale to the open internet. See [Reach it from your phone](docs/install.md#reach-it-from-your-phone).

`HARBOUR_OPEN_TO_CLAUDE` opens one thing to the internet: the tools Claude's apps use, and their sign-in. `backend/app/door.py` answers everything that comes from outside, before the app sees it. See [Harbour in Claude's apps](docs/claude.md).
