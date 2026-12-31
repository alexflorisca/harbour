# Email

The Gmail inbox at `/email`, sorted the way a person reads it. Ideas taken from other mail apps:

- **HEY** (37signals): the inbox split into the people who matter (Imbox), newsletters (The Feed) and receipts and
  notices (Paper Trail), with the place chosen for a sender remembered;
  Reply later.
- **Superhuman and Shortwave**: a summary of what came in, archiving as the main action (swipe right on phones),
  and clearing everything that's done in one go.
- **Gmail**: its own Important and category labels as hints, and the unsubscribe link mailing lists send.

## How new mail arrives

Gmail tells Harbour when something happens in a mailbox (`backend/app/mailboxes/gmail_push.py`, set up in `docs/google.md`).
Only the new emails are then read and put on the page (`inbox._show_arrived`), which takes about half a second. An open page
holds a question to Harbour (`/api/mail/changed`, `frontend/arrivals.ts`) that is answered the moment the inbox is another.
In case a notice is lost, Gmail is also asked, one small request, every 15 seconds while a page is open and every minute
otherwise. Mailboxes that don't tell, Gmail without the set-up among them, are asked every 3 seconds and every 15. The full
refresh follows in the background: what was read or archived elsewhere, the summary and offers. Gmail's searches, which that refresh lists the inbox with, can leave out new mail for some seconds, so mail that
has just arrived is checked by itself before it is taken off the page.

## How mail is sorted

The latest message someone else sent in a conversation decides where it goes, in this order: a place chosen for the
sender (or their domain), starred, someone you've written to (from `correspondents`) or a conversation you're in,
mail in Gmail's Promotions tab, less the newsletters and receipts in it (Promotions), mailing lists and Gmail's Social and
Forums (Newsletters), no-reply senders, Gmail's Updates and subjects
about orders, bookings, codes and bills (Receipts and notices), Gmail's Important label, and otherwise the list as well,
marked `new` on the server because they have never been written to.

The page is one list of everyone who wrote (`important` and `new` alike), under the day they did, with Reply later before
it and newsletters, promotions and receipts folded after it. A sender's place can be changed at the foot of an open email ("Goes to Newsletters").

**Dealt with** means read, not starred, not kept for Reply later, and either a newsletter, promotion or receipt, or
a conversation you've answered, or one last active more than three days ago. "Archive dealt with" can also take read
mail older than the 30 days the page shows. Archiving only removes the Inbox label; Undo puts the last batch back, together with any archived in the two minutes before it. On the page, archive and unsubscribe take mail away the moment they are tapped and a burst of taps shares one notification that counts what is on its way and what is done. Archives go one request at a time, with whatever was tapped meanwhile in the next. When Harbour or Gmail doesn't answer they are tried again after 1, 2, 4… seconds for about two minutes (`persist.ts`), saying nothing; after that the mail comes back and the notification says so once.

On a phone, an open email closes by sliding it down, from its header or from the top of the message. This is off while
a reply is being written, so a slip of the finger can't lose it. Sliding it sideways does what sliding its row does in
the list, wherever the email was opened: right archives it, left opens the Reply later menu (or Remind me).

## What's on offer

Promotions are listed by what they offer: who from, the offer in a few words with its code and conditions, and its last
day, where the subject and first words would be. A tap opens the email. After a refresh the AI reads each new one once
(`offers.py`, table `mail_offers`), the words in its pictures' descriptions included; fewer than five new ones wait up to
half an hour, to be asked about together. Those that save something come first, then ones only showing products or news, and offers that have ended last. Without an AI, or for an email with private
details in it, the subject shows as usual.

## Replying and forwarding

A reply is written right under the email it answers, which is marked down its side and named at the top of the reply
("Replying to Sam Lee", when, and how it starts). Reply at the bottom answers the latest email from someone else; in a
longer conversation each email has its own Reply and Forward. Forward in the … menu sends on the latest. To can be changed, Cc and Bcc are a tap away, and "Reply
to everyone" puts the others in Cc. Addresses are offered while typing, from Google Contacts and the people you write
to. Files can be added to either. Forwarding (`conversation.forward`) sends the email as it came, with its pictures and files up to Gmail's 25 MB,
through Gmail's upload address, since the ordinary one takes only a few megabytes.

## Emails that come back

**Reply later** asks when: this evening, tomorrow morning, Monday morning, a day from the calendar, or no day. With a day
the conversation leaves the list and comes back at the top on that day, or sooner if someone writes in it. Without one it
stays at the top. It stays in Gmail's inbox untouched, and stays on the page past the 30 days shown (`mail_threads.until`).

**Remind me if nobody replies** (the bell while writing, or on an open email where yours was the last word) picks a day
too (`nudges.py`, table `mail_nudges`). On that day Harbour looks the conversation up in Gmail. If someone has answered,
the reminder goes without a word; otherwise the email shows at the top under "No reply yet", until it's put away, put off
or written to again. An answer that comes sooner takes the reminder away. Out of office replies aren't answers, and
deleting the email ends its reminder. When Gmail can't be reached the reminder waits and tries again. An answer sent as a
new conversation isn't noticed.

The phone alerts about both when they come back (`alerts.py`), an unanswered one only once Gmail has been asked.

A line at the foot of the page says how many are still to come back, and opens the list of them.

## Waiting for a reply

Contacts names who is waiting for a reply (`waiting.py`, table `mail_waiting`). After each refresh the AI reads the
conversations that could need one and that it hasn't seen as they stand: the last two weeks' inbox mail from people,
first-time writers included, unanswered and sent to you rather than copied. It gets up to three of the latest messages
without what they quote. Conversations with private details are never sent to an AI elsewhere. A name counts only when
the AI is sure, or when the email is kept for Reply later, which needs no AI.

Nothing shows on Contacts until it's turned on at `/email/waiting`, which lists what the AI thought of each email to put
right. Those corrections go with its next question. "Dismiss" beside "Needs a reply" on an open email is for one answered some other
way, so it doesn't count as a mistake. Either holds until another message arrives.

It doesn't see emails that were archived, or an answer sent as a new conversation.

## Invitations

An email that came with a calendar file hands it to the page (`Message.calendar`), and the Calendar module shows it above
the message (`Invitation` in `frontend/src/module.ts`; `modules/calendar/backend/invitation.py`). The event is looked up
in the calendar of the account the email is in, so its time and your answer are as they are now. Answering changes the
event there, which tells the sender. One that isn't in the calendar is answered with a calendar reply by email, then
added. Google's own Yes, No and Maybe links in the message do the same, and its links to the event open it in Harbour.
Google's API has no way to propose a new time, so a note is the place to suggest one.

## Writing a new email

New email (or C) opens a composer that works as Gmail's does: a window at the bottom right on desktop, which folds to
its title bar or opens out, and the whole screen on phones. It has From (with several accounts), To, Cc and Bcc, a
subject, simple formatting, and files by picking, pasting or dropping, up to 25 MB.

Drafts are Harbour's own (`drafts.py`, tables `mail_drafts` and `mail_draft_files`, files in the library's
`mail-drafts` folder), not Gmail's: saved a second after each change and listed on the page to carry on with from any
device. A discarded one can be brought back for a day.

Send marks the draft `waiting` and queues a `mail_send` job for ten seconds later; Undo makes it a draft again. The
job sends it from the server, so the page can be closed. An email is never sent twice: if Gmail refuses it, or the
connection drops so that nobody can tell, the draft comes back marked `failed` with the reason. Lines are sent as
`div`s, as Gmail writes them, with a plain-text copy.

## All of Gmail

Searching from the page looks through every email, not only the inbox, with Gmail's own search, and the drop-down
beside it opens Starred, Sent, Spam, Trash or one of your labels (`browse.py`). Nothing found this way is kept.

An open email can be starred, marked unread, labelled, reported as spam, moved to the trash or put back in the inbox.
Trash and spam take the whole conversation and have Undo (`inbox.archive` with a `label`); Harbour never deletes mail
for good, Gmail does after 30 days.

An email opens the same way from anywhere: `frontend/links.ts` recognises links to a Gmail conversation and to an
address to write to, and `Overlay` shows the email, or a new one, over the page the link was on.

## Text size

A message's text follows Settings → Text size (`frontend/fit.ts`): its main text is brought up to Harbour's reading
size, headings stay bigger, and small print stays readable. A newsletter wider than the screen is narrowed to fit;
only what still doesn't fit, such as a table with many columns, is shrunk.

## Zooming in

On a touch screen, pinch an open email to zoom in, up to five times, or double tap (away from links) to zoom in and
back out. One finger then moves around it. It's for text inside pictures, which the text size can't reach. Zoomed in,
the email only slides down to close from its header, and answering goes back to full size.

## Permissions

Reading needs `gmail.readonly`, which Harbour already asks for. Archiving, marking read and replying need
`gmail.modify`; Google connected before this module only grants it after connecting again, which the page offers.

## Summary

Without Claude, the summary is written from the sorting. With `ANTHROPIC_API_KEY` set, each refresh asks Claude for a
short summary of the last day's mail (subjects, senders and Gmail's previews only), kept until the mail changes.

The page keeps a light copy of the last 30 days of the inbox (`mail_messages`, `mail_inbox`), refreshed every five
minutes and when the page opens. Bodies are read from Gmail only when a conversation is opened, and once by the AI to see
whether someone is waiting for a reply; they aren't kept.

## Unsubscribing

Mailings with a List-Unsubscribe header get an Unsubscribe button in the list. An open email has it at the top, wherever
the email was found, and also when only the mailing's own text has an unsubscribe link. Harbour leaves the list in the background, in
this order, until something confirms it (`unsubscribe.py`):

1. A one-click POST (RFC 8058). If the list answers with a page still asking something, that page is worked through;
   if it redirects, which the standard forbids because the POST can be lost, the next step is tried too.
2. The list's page. `unsubscribe_page.py` reads it and decides what to fill in and press: a button, your address, a
   choice of how much to leave, a preference centre, a list to tick, a reason, or a link, over several pages if need
   be. It leaves only the list the email came from: it never picks "unsubscribe from all", and a page with several
   lists that doesn't say which one this is, is left for you to finish. Forms are sent directly; pages that need their
   scripts are done in Chrome, Chromium, Edge or Brave without a window and with an empty profile (`browser.py`), if
   the computer has one. `HARBOUR_BROWSER` names the browser, or turns this off with `off`.
3. An email to the list's mailto address.
4. The unsubscribe link in the email itself.

It never signs in or solves a captcha, and only reaches public https addresses, never ones inside your own network.
If nothing confirms it, the page is offered to open by hand. The sender's inbox mail is archived either way (Undo
brings it back) and the list is remembered in `mail_unsubscribed`.

Mail that comes after leaving (`left.py`) is archived at each refresh, and the list is left again, every way it
offers, at most once in three days and four times in all. The company's other lists are
never touched. Only mailings are touched: orders, receipts and codes, and mail that is starred, answered
or kept for later, stay. On services that send for many people (Substack, WordPress), only the one newsletter is left.
The line at the bottom of the page counts what was kept out, and opens the list, where a sender can be allowed again.

## Several accounts

With more than one Google account's Gmail ticked, mail from all of them shows together, each row marked with its
account. Each account can be given a label of your own (Settings → Connections → Google, such as Work or
Personal; stored as `account_label` per account), shown instead of the address. A drop-down beside the page title shows
all accounts or one at a time (remembered on the device); one account shown gets its own summary, and clearing
what's dealt with, older read mail included, stays within it.
