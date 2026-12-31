# Plan: Outlook and IMAP email

Status: agreed, 31 December 2026, with the recommendations under "To decide". All three steps are built: `backend/app/mailboxes/` holds the interface, with Gmail, Outlook and IMAP behind it. Outlook has only been tried against a stand-in for Microsoft (`modules/mail/tests/pretend_graph.py`), so it needs trying by hand with real accounts. The project's registration is built in (`SHIPPED_CLIENT_ID`), and isn't publisher verified yet. IMAP has been tried against a real Dovecot (`modules/mail/tests/real_imap.py`), but no provider's own server. What differs from step 3 below: the server's own message ids (OBJECTID) aren't used, so conversations are found by `References` everywhere; an email is recognised by its headers and the last server to handle it; the words inside promotions aren't searched; and servers that don't say what changed are compared instead. File names and counts are from the code on that day, and provider rules from the pages linked at the end; check both again before starting.

## The short version

Email works only with Gmail. Two additions would cover nearly everyone else:

- **Outlook**: Outlook.com, Hotmail and Microsoft 365, through the Microsoft Graph API.
- **IMAP**: iCloud, Fastmail, Yahoo, AOL, GMX, paid Zoho plans and most email on someone's own domain.

Do it in three steps, each its own set of pull requests:

| Step | What someone gets | Size, with tests | Risk |
| --- | --- | --- | --- |
| 1. Groundwork | Nothing new; Gmail works exactly as before | 1,500 to 2,000 lines changed | Medium: it moves working code |
| 2. Outlook | Outlook mail on the Email page, in search and in Ask | 2,000 to 2,500 lines | Medium: sign-in rules and sending |
| 3. IMAP | The same for the rest | 3,000 to 3,500 lines | High: servers differ, and Harbour does work that Gmail and Outlook do themselves |

The sizes are estimates. For comparison, AI add (#139) added about 2,200 lines.

Outlook goes first. It has stable ids, conversations and a list of changes, as Gmail does, so it tests the groundwork before IMAP stretches it.

**The main catch:** Microsoft's recommended setting for organisations doesn't let their staff connect an app like this to their mail; an administrator has to approve it. Personal Outlook.com and Hotmail accounts belong to no organisation, so nobody else has to approve. So expect step 2 to suit personal accounts straight away and work accounts only where IT agrees.

## Where the code is now

- `backend/app/gmail_index.py` reads all mail for search. `modules/mail/backend/inbox.py` keeps the inbox. Both, and nine other files, call Gmail directly, in about 60 places.
- Gmail's own shapes are used throughout: message JSON with `payload.parts`, label ids (`INBOX`, `UNREAD`, `STARRED`, `SENT`, `TRASH`, `SPAM`), search text such as `in:inbox is:unread`, and history ids.
- `gdrive.using(account)` sets the account in effect, and jobs carry it. Mail tables already have an `account` column. This works for any account id, not only Google's.
- `items.source = 'gmail'` marks an email in about 40 files, and in the database's indexes.
- `gmail_index.web_link` makes a `mail.google.com` address for each conversation. Tasks and events store it, and `thread_of` reads the conversation back out of it.
- Sorting leans on Gmail's categories for promotions and social mail.
- `backend/app/mailin.py` already reads one IMAP folder to turn emails into notes. It is a separate feature with its own settings, and stays so.

Most features need no provider work once those calls go through one place: the summary, Reply later, reminders when nobody answers, offers, receipts, bookings, trips, tasks that notice, contacts from mail, and Ask.

## Step 1: groundwork

### One interface

Add `backend/app/mailboxes/` with `gmail.py`, later `outlook.py` and `imap.py`, and a function that returns the one for the account in effect. It is in the core because search uses it as well as the Email module.

| Call | What it does |
| --- | --- |
| `changes(since)` | New, changed and removed messages since a marker, and the next marker. Says when the marker is too old and a full read is needed |
| `scan(cursor)` | Every message worth indexing, a page at a time, able to carry on after a restart |
| `inbox()` | What is in the inbox, with unread, starred and has-a-file |
| `conversation(id)`, `message(id)`, `attachment(id, part)` | For reading |
| `find(query, place, cursor)` | Search and places: starred, sent, spam, trash |
| `mark(ids, read=, starred=)` | Read or unread, starred or not |
| `move(ids, to)` | Archive, inbox, trash, spam or a folder. Returns what is needed to undo exactly this |
| `folders()` | Labels or folders to choose from |
| `send(message, thread)` | Returns the sent message's id and conversation |
| `can` | What the account supports: act, labels or folders, a web page to open |

Say what is meant (`move(ids, "archive")`) and leave each provider to do it. Don't make Outlook and IMAP imitate Gmail's label calls or search text.

### One shape for a message

Keep the message shape the code reads today, headers and parts, as Harbour's own. Add one converter from a standard email file (RFC 822). Graph and IMAP can both supply that file, so `render.py`, `body_text`, attachments, receipts and invitations carry on unchanged.

### Ids

Graph's ids are too long for the patterns in `routes.py`, and IMAP's change when a message moves. Harbour gives messages and conversations from new providers short ids of its own, and a `mail_ids` table maps them to the provider's. Gmail keeps its ids, so nothing stored has to change.

### Links

Email from a new provider gets a link inside Harbour, `/email?mail=<conversation>`. `thread_of`, `links.ts` and whatever else reads a link must take both forms. "Open in Gmail" becomes "Open in Outlook" where there is a web page, and is hidden for IMAP.

### Names

- Keep `source = 'gmail'` in the database, meaning "an email from a connected mailbox". Renaming it would touch every library, index and export for nothing anyone sees, and `email` is already the source of notes made by email. Say so in a comment in `schema.py`.
- Change the words people see: "Gmail" only where it is Gmail, "email" elsewhere.

### Sorting without Gmail's categories

Gmail keeps using its categories. For the others, decide from what the email says: list headers, `SELLING` and `kind_of` in `sorting.py`. The same test keeps promotions out of the search index and receipts in it. Measure it by hiding the categories on Gmail mail and comparing the answers, before anyone relies on it.

### Secrets

An app password opens a mailbox until someone cancels it, so it needs better care than today's plain values in `kv`:

- Encrypt sign-ins and passwords, with a key kept outside the database (a file only the server's user can read, or an environment variable).
- Add the new names to `SECRET_KEYS` in `drive_backup.py`, and leave them out of exports.
- Never log them or put them in an error message.

### Fix on the way (done)

`mailin.py` and the Email page both used the setting `mail_error`, one as plain text and the other as JSON, so a failure in one could stop the other opening. `mailin` now has its own, `mailin_error`.

### Done when

- Every existing Gmail test passes with its assertions unchanged.
- No file outside `mailboxes/gmail.py` builds a Gmail address or search.
- A shared set of tests describes what every provider must do, and Gmail passes it.

## Step 2: Outlook

### Connecting

- Permissions: `Mail.ReadWrite`, `Mail.Send`, `User.Read`, `offline_access`. Ask for calendar, contacts and files only when Harbour can use them.
- Refresh tokens last 90 days and are replaced each time they are used. Save the new one every time, behind a lock for the account. This differs from Google.
- An app must be registered in a Microsoft directory. A personal account with none has to create one first, which is more setup than Google asks for.

Two ways to sign in:

| | Redirect, as with Google | Code typed at Microsoft's page |
| --- | --- | --- |
| Registration | Each server's owner makes one | One for the project, shipped with Harbour |
| Address | HTTPS, or localhost for testing | Any |
| Setup for whoever runs the server | Get a directory, register an app, paste its id and secret | None |
| Catch | A lot to ask of someone at home | Organisations can block it, and Microsoft advises them to |

Recommended: offer the code by default, with the redirect for servers that have their own registration. The project's registration should be publisher verified, which is free but needs a verified Microsoft partner account and a domain. It removes the "unverified" warning. It is not a way round an organisation's consent settings.

When an administrator has to approve, say so plainly and give the person a link to send to them.

### Reading

- Ask for immutable ids (`Prefer: IdType="ImmutableId"`), which survive a move between folders.
- Changes are listed per folder, so keep a marker for each. Check the inbox every 15 seconds and the other folders every 5 minutes.
- The limits are 10,000 requests in 10 minutes and four at once for a mailbox. Checking the inbox that often uses about 40. Reuse `Pace` with its own budget, and obey `Retry-After`.
- For the first read, list messages with their bodies, many to a page, rather than one request each.
- A list of changes with a date filter stops at 5,000 messages. Use the ordinary list for the first read, and the list of changes afterwards.

### What Gmail's ideas become

| In Harbour | In Outlook |
| --- | --- |
| In the inbox | In the Inbox folder |
| Archive | Move to Archive |
| Undo | Move back to the folder it came from |
| Star | Flag |
| Trash, spam | Move to Deleted Items, Junk Email |
| Labels | Folders, one for each email: "Move to folder" |
| Conversation | `conversationId`, across folders |

Categories could be offered as labels later. Folders are what people there use, and IMAP has them too.

### Searching

Read what is typed into a small query (words, `from:`, `to:`, `subject:`, `has:attachment`, `is:unread`, `is:starred`, dates) and let each provider write its own. Gmail still gets the text as typed, so nothing is lost there. Outlook returns at most 1,000 results for a search. Say when a term isn't supported, rather than ignoring it.

### Sending

Make a draft from the finished email, then send it: sending in one call doesn't return the id that reminders need. As now, never retry a send that may have gone. Large files go up separately, in pieces.

### Try first

A day-one script against a real personal account, before the rest is built:

1. Can a personal account connect with these permissions, using the typed code?
2. Does a reply made from a finished email join the right conversation, for both people?
3. Does a draft keep its immutable id once it is sent?
4. Can a page of messages include all their headers?
5. How do the lists of changes show a message moved between folders?

If replies join the wrong conversation, use Graph's own "create reply" and fill in the draft.

## Step 3: IMAP

### Connecting

Ask for an email address and an app password. Fill in the servers for known providers, and offer the server names and ports by hand for the rest. Test reading and sending before saving. If either fails, say which.

| Provider | Servers known | What people need to know |
| --- | --- | --- |
| iCloud | `imap.mail.me.com` 993, `smtp.mail.me.com` 587 | App-specific password |
| Fastmail | `imap.fastmail.com` 993, `smtp.fastmail.com` 465 | App password. Not on Basic plans |
| Yahoo | To confirm | App password, which Yahoo doesn't offer on every account. Signing in with Yahoo needs its approval |
| AOL | To confirm | Expected to work as Yahoo does; check |
| GMX | To confirm | IMAP is off until turned on in GMX's settings, and goes off again if unused |
| Zoho | To confirm | Not on the free plan |
| Proton | This computer | Paid plan, and Proton's Bridge app running beside Harbour. Only for a server on the person's own computer |

Gmail and Outlook addresses are pointed to their own connections. Microsoft is ending plain passwords for sending from its business accounts too.

### Safety

- Always encrypted, with certificates checked. The one exception is Bridge on the same computer, where the person accepts its certificate.
- On a server with several people, connect only to public addresses, by the checks in `app/public.py`, and only on mail ports. Otherwise anyone invited could use Harbour to probe its network.
- **Nothing is ever deleted for good.** IMAP has no permission that rules it out, as Gmail's does, so the code has to: no plain `EXPUNGE`, anywhere. Move with `MOVE`. Without it, copy, check the copy, then remove exactly that message with `UID EXPUNGE`. If a server has neither, the account is read-only.
- Reading never marks a message as read (`BODY.PEEK`).

### Reading

- Use `IMAPClient` (BSD licence), which has `MOVE`, `IDLE`, special folders and the sign-in methods. Keep one or two connections for each account, since some providers allow few.
- Find Sent, Archive, Trash and Junk by their special-use marks, then by common names, then by asking. With no Archive folder, ask before making one.
- Every 15 seconds ask for the inbox's state on an open connection. Where the server keeps change numbers (`CONDSTORE`), fetch only what changed. Elsewhere compare the flags of recent messages, and look for removed ones every few minutes.
- For search, fetch the headers and text parts only, not the files.

### Ids and conversations

- A message's number belongs to its folder and changes when it moves. A `mail_places` table holds where each message is now (folder, `UIDVALIDITY`, number), and Harbour's own id stays the same.
- Recognise a message by its `Message-ID` together with its sender, date and subject. The `Message-ID` alone can be forged or repeated.
- When `UIDVALIDITY` changes, every number is void: match the messages again before acting on any.
- Before moving or marking, check that the number still belongs to the message meant. If not, look again, and change nothing if it isn't clear.
- Use the server's conversation ids where it has them (`OBJECTID`). Otherwise build conversations from `References` and `In-Reply-To`. Don't join by subject alone. When a late email links two conversations, keep the older id and move what hangs on the other (Reply later, reminders, tasks).

### Searching and sending

- Search Harbour's own index first: IMAP searches one folder at a time and servers vary. Ask the server for spam, trash and anything not indexed.
- Send by SMTP, then put a copy in Sent, unless the server has done so. Look for it first. Leave Bcc out of what is sent and keep it in the copy.
- If the connection drops after the email was handed over, say it may have gone, and don't send it again.
- If some addresses are refused, name them.

## In the app

- Settings → Connections gets **Email accounts**, with Outlook and Other email beside Google. Each can have a label, as Google accounts do, and be removed, which drops what Harbour read from it.
- The Email page already has a tab for each account. Nothing about its layout needs to change.
- Show "Labels" for Gmail and "Move to folder" for the others.
- Contacts and "me" must count the new addresses (`contacts.my_addresses`).
- Several pages treat "Gmail connected" as "email connected"; look for `gmail_connected`.
- Invitations: the answer goes from the mailbox the invitation came to, and the event goes to the calendar the person writes to. Without a connected calendar, the answer is still sent, and the page says the event wasn't saved.
- Update `docs/features.md`, `docs/privacy.md` and `docs/google.md`, and add a page for connecting other email.

## Not included

- **Outlook calendar, contacts and OneDrive.** Each is a piece of work like step 2. Calendar matters most, and needs the same kind of groundwork in `gcal.py`.
- **Signing in to Harbour with Microsoft.** With accounts on, people sign in with Google. Someone with only an Outlook address could connect their mail but not get in. A server meant for the public needs this, or a link sent by email, before it can welcome them.
- Shared mailboxes, Exchange servers run by an organisation itself, POP, and encrypted email (S/MIME, PGP).
- Notifications pushed by Microsoft. They need a public address, and checking often is enough for a small server. A large one should use them.

## Testing

- The shared tests from step 1 run against a pretend Gmail, a pretend Graph and a real IMAP server in a container (Dovecot, with and without `MOVE`, `CONDSTORE` and `OBJECTID`). Pretend servers must answer as the real ones do, awkward answers included.
- What would hurt most, tested first: nothing deleted for good, undo puts back only what was moved, no email sent twice, a renumbered folder never moves the wrong message, and one account's failure doesn't stop the others.
- By hand, on accounts made for testing: Outlook.com, a Microsoft 365 trial, iCloud, Fastmail, Yahoo and GMX. Use made-up mail only, and never put real mail or addresses in a test.
- Call each provider supported only once it has been tried by hand.

## To decide

1. **Whose Microsoft registration?** Recommended: one for the project, using the typed code, so people have nothing to set up.
2. **Labels or folders for Outlook?** Recommended: folders, as for IMAP.
3. **How much mail to read at first over IMAP?** Recommended: all of it, newest first, as with Gmail, so search is useful within minutes.

## Sources

Read on 30 December 2026. Some were saved copies from earlier in the autumn, and Outlook's request limits came from a copy of Microsoft's page: confirm those first.

- Microsoft: [consent policies](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/manage-app-consent-policies), [publisher verification](https://learn.microsoft.com/en-ca/entra/identity-platform/publisher-verification-overview), [registering in a directory](https://learn.microsoft.com/en-us/entra/identity-platform/reference-breaking-changes), [redirect addresses](https://learn.microsoft.com/entra/identity-platform/reply-url), [signing in with a code](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code), [blocking that](https://learn.microsoft.com/entra/identity/conditional-access/policy-block-authentication-flows), [refresh tokens](https://learn.microsoft.com/uk-ua/entra/identity-platform/refresh-tokens)
- Microsoft Graph: [changes in a folder](https://learn.microsoft.com/en-us/graph/delta-query-messages), [immutable ids](https://learn.microsoft.com/en-us/graph/outlook-immutable-id), [search](https://learn.microsoft.com/sv-se/graph/search-query-parameter), [limits](https://learn.microsoft.com/en-us/graph/throttling-limits), [sending a finished email](https://learn.microsoft.com/en-us/graph/outlook-send-mime-message), [passwords for sending](https://techcommunity.microsoft.com/blog/exchange/reminder-smtp-auth-basic-authentication-will-be-disabled-by-default-soon/4583078)
- Others: [iCloud](https://support.apple.com/en-uz/102525), [Fastmail](https://www.fastmail.com/help/articles/1500000278342/), Yahoo [app passwords](https://help.yahoo.com/kb/SLN15241.html) and [sign-in](https://senders.yahooinc.com/developer/developer-access), [GMX](https://support.gmx.com/pop-imap/toggle.html), [Zoho](https://www.zoho.com/mail/zohomail-pricing.html), [Proton Bridge](https://proton.me/mail/bridge), [IMAP object ids](https://datatracker.ietf.org/doc/html/rfc8474), [IMAPClient](https://pypi.org/project/IMAPClient/)
