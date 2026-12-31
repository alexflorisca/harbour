# Connecting iCloud, Yahoo, Fastmail and other email

Gmail comes with [Google](google.md), and Outlook has [a sign-in of its own](outlook.md). Any other account whose provider lets mail apps in (by IMAP and SMTP) is added with a password under **Settings → Connections → Other email accounts**. It shows on the Email page, in search and in Ask, beside the others or without them.

> New, and so far tried only against a mail server of our own, not these providers. If something goes wrong with yours, [say so](https://github.com/alexflorisca/harbour/issues).

## Add your account

Click **Add another provider** and type your address. Harbour knows the servers of the ones below; for another, or your own domain, pick who runs it or fill in the IMAP and SMTP servers its help pages list. It tries both reading and sending before it keeps anything.

| Provider | What to do first |
| --- | --- |
| iCloud | Make an [app-specific password](https://support.apple.com/102654). For an address on your own domain, pick iCloud and give your iCloud address too |
| Fastmail | Make an [app password](https://www.fastmail.com/help/clients/apppassword.html). The Basic plan doesn't allow it |
| Yahoo | Make an [app password](https://help.yahoo.com/kb/SLN15241.html), where your account offers it |
| AOL | Make an app password under Security in your account |
| GMX | [Turn on POP3 and IMAP](https://support.gmx.com/pop-imap/toggle.html). GMX turns it off again if it isn't used |
| Zoho | [Turn on IMAP](https://www.zoho.com/mail/help/imap-access.html), which the free plan doesn't allow. If the server names it shows differ from Harbour's, type them under **Change the servers** |
| Proton | Run [Proton Mail Bridge](https://proton.me/mail/bridge), which needs a paid plan, on Harbour's computer, and use the password it shows |

An app password works for one app and can be taken back at the provider without changing your own, so use one wherever it's offered. Harbour only connects encrypted, to a server that can prove who it is. The one exception is an app on Harbour's own computer, such as Bridge: it makes its own certificate, and Harbour asks before trusting it.

**Tuta** has no way in for other apps. **Gmail** and **Outlook** addresses are connected in their own way, which does more.

Renaming a folder at your provider that you've left out of Harbour brings its mail in, as Harbour takes it for a new one: leave it out again in Settings.

If the account has no folder for archived mail, sent mail, the trash or spam, Settings says so and can make it.

A few servers have no safe way to move an email, only to copy it and then empty out everything marked for deletion. Harbour doesn't do that: there it reads and answers, and archiving and the trash stay off.

## What's different from Gmail

- **Folders, not labels.** An email is in one folder, so its menu has **Move to folder**.
- **Archive** moves an email to the account's archive folder, and **Move to trash** to its trash. Undo puts each email back in the folder it came from, or the inbox if that folder has been thrown away since. Harbour never deletes an email for good.
- **Search** in Harbour understands names, words, `from:`, `to:`, `subject:`, `has:attachment`, `is:unread`, `before:` and `after:`. Spam, the trash and mail not read yet are searched by the mail server, so how well depends on it.
- **An email that can't be read** is shown as such, with a word to open it in another app, and tried again. One the mail server can't even name isn't shown: Harbour asks for it again within a minute, then less and less often.
- **A server that turns Harbour away**, as some do for too many sign-ins, is left alone for up to ten minutes at a time.
- **Invitations** are answered by email. The event isn't put in that account's calendar, which Harbour doesn't read.
- Promotions are told apart by the emails' own words.

## What is kept

Your password is encrypted, with a key kept in a file beside the database (`data/secret.key`, or your own in `HARBOUR_SECRET_KEY`). Neither goes into the Google Drive backup, so after bringing one back you type it again. Of your mail, Harbour keeps what it does for Gmail: each email's subject, sender and text, for search.

**Disconnect** removes the account, its password and its mail from Harbour, and changes nothing in the mailbox. To be sure, delete the app password at the provider too.
