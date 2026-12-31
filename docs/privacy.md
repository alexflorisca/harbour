# What leaves the computer

`backend/app/private.py` decides what may be sent. It looks for:

- **Secrets**: passwords, PINs, door and one-time codes, recovery phrases, API keys and tokens, SSH and other private keys, logins inside addresses. Also items titled as one, or as an identity document. Nothing of such an item is sent.
- **Details**: card numbers, IBANs, sort codes, account and policy numbers, passport, licence, tax, National Insurance, social security and health numbers, dates of birth, signed links. These are cut out as `[private]`.

Names, addresses, phone numbers, amounts and health or money matters in ordinary words are not covered. The rules go by wording and format, so they can miss a secret written in an unusual way, and can keep back a harmless note.

None of this applies when the AI runs on the same computer (Ollama, or another service at `localhost`): nothing leaves.

## To the AI

`ai.client()` cuts details from every message, whatever feature sends it. On top of that:

| Feature | When | What it does with private items |
|---|---|---|
| Automatic tags | By itself, when turned on | Skips an item with any secret or detail; cuts every long number from the rest |
| Titles, summaries and filing of new items | By itself | Skips the item |
| Notebook covers | By itself | Leaves out the titles |
| Mail summary | By itself | Leaves out the conversations |
| What promotions have on offer | By itself, for each new email that is selling something (in Gmail, only what it files under Promotions) | Doesn't send an email with any secret or detail; its subject is shown instead |
| Who is waiting for a reply | By itself, for unanswered emails sent to you in the last two weeks: up to three of a conversation's latest messages | Skips a conversation with any secret or detail |
| Whether an email means a task is done or waiting | By itself, for each new email to or from someone an open task is about, or in the conversation it was made from: that email and up to eight of those tasks | Doesn't send an email with any secret or detail, and goes by its wording here instead; leaves out tasks with any |
| Tasks and events from an email | When Create task or Add event is tapped: up to four of the conversation's latest messages | Leaves out a conversation with a secret and says so; cuts details otherwise |
| Steps of a task | When Break it down is tapped: the task's words and those of its subtasks | Sends nothing for a task with a secret; cuts details otherwise |
| Meeting write-ups | After a meeting | Leaves out what was said in those turns |
| Ask | When asked | Leaves out items with secrets and lists them under the answer; cuts details from the rest |
| Quick add | When asked, unless it is plain enough to read here: the words typed or said, with the titles of notes that could be meant, open tasks that share words with them, and the names of lists, habits and plants | Sends nothing when the words have a secret or detail, and goes by its own rules here instead; leaves out titles with any. What is said to be for the journal stays here, and so does anything said aloud that asks for nothing |
| Summarise | When asked | Refuses for an item with a secret; cuts details otherwise |
| Journal patterns | When its button is tapped | Leaves out the entries |
| Scan a list | When asked | Reads the photo here first and doesn't send it if it shows any. Without Tesseract, or in handwriting it can't read, there is nothing to go by |
| Things to do on a scanned or uploaded page | By itself, for one page added on its own | Reads it here first. Sends it only if it could be handwriting: never clear print (a photo of a printed list of short lines, read less surely, can pass for handwriting), nor a page that shows anything private, nor a photo with no writing in it. Without Tesseract, only pages from the document scanner are sent |
| Plant photos | When asked | Sent as they are, to the AI or Pl@ntNet |
| Recipe pictures, plant care and drawings | By itself | Cuts details |

## To agents, over MCP

An agent may pass on what it reads, so the rules always apply. Items with a secret come without their text, details are cut, photos and pages of such items, or ones not yet read, aren't shown, and a note with anything hidden can be added to but not renamed or rewritten.

**Claude's own apps**, once [Harbour is opened to them](claude.md) and the person has allowed it: what Claude looks up goes to Anthropic, as anything said to Claude does. The Journal isn't there to be read. Harbour keeps when each Claude was connected and last used, and only fingerprints of its keys.

## To your own small apps

A key made in **Settings → Connections**, such as the [Raycast extension](../extension/raycast/README.md)'s, lets an app on the person's own computer read and add things as they would. It is them looking, not an AI, so nothing is cut. It can only make the requests listed in `backend/app/app_keys.py`: never the journal's entries, the Money page, settings, deleting or sending. A search can still find a payment, as it does in the app. Harbour keeps only a fingerprint of the key.

## Elsewhere

- **Google Drive backup**, when turned on: every file and a daily copy of the database, to the person's own Drive. It is a full copy, so it holds everything, the journal and private notes included. It is not encrypted by Harbour. Sign-ins and keys are left out.
- **Google Drive**: files the person adds, and changes they make to names, folders and who a file is shared with. Google emails the people a file is shared with.
- **Gmail and Google Calendar**: emails the person sends, events they add, change or delete, answers to invitations (with any note; for one sent from outside Google, as an email to whoever sent it), and calendar searches, to their own account. Google emails an event's guests when the person asks for that, and whoever sent an invitation when it is answered. An event made from an email or a note carries its subject or title and its address, which guests don't see. Opening an event's place sends its address to Google Maps.
- **Outlook and other email accounts**, when connected: the same for mail there, to the person's own account. Answers to invitations go as emails. The sign-in or password is kept encrypted, and left out of the Drive backup; a password goes only to that account's own mail servers. For Outlook, Harbour signs in through its maker's registration with Microsoft unless given [another](outlook.md#using-your-own-registration); its maker sees neither the sign-in nor the mail.
- **Notices of new mail**, when Gmail is connected: Google passes the address of the mailbox and a number through Pub/Sub, in the person's own Google Cloud project. Nothing about the email goes with them.
- **Google Contacts** gets the name, numbers, email addresses and company of the people you add in Harbour, once you've allowed it when connecting Google. With each goes a mark, their id in Harbour, so nobody is added twice.
- **Contacts on a phone**, when the person asks for them in a phone app: names, nicknames, numbers, email addresses, companies and job titles are copied to the Harbour server, and again when they change. They're treated like Google contacts from there: found by search and used by Ask. Nothing is written to the phone, and on Android the app has no permission to (an iPhone has one permission for both). Turning it off in Settings removes the copy.
- **Recordings on a phone**, when the person turns this on in the Android app: each recording in the phone's Recordings folder, except phone calls, is copied to the Harbour server with its name and time. The words are written out there, on the computer, and the note is then treated like any other. Nothing on the phone is changed. Turning it off stops new ones; the notes stay.
- **Banks, Perenual, Pl@ntNet**: the person's own sign-in or key, and for plants the name or photo.
- **Evernote**, when the person connects their account to bring it in: their sign-in there, and requests to read their notes. Nothing is changed in it, and Harbour signs out and forgets it when the import ends.
- **Websites**: the address of a page being saved, its pictures, video titles, and unsubscribe pages.
- **Hugging Face**: downloads of the local models. Nothing is sent.

Search, transcription, text recognition, speaker recognition and the small title model run on the computer.
