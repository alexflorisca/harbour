# Connecting Outlook

Gmail comes with [Google](google.md), and iCloud, Yahoo, Fastmail and the rest are [connected with a password](other-email.md). Outlook.com, Hotmail, Live and Microsoft 365 mail is added under **Settings → Connections → Other email accounts**, and shows on the Email page, in search and in Ask beside Gmail or without it.

> New, and so far tried only against a stand-in for Microsoft, not real accounts. If something goes wrong with yours, [say so](https://github.com/alexflorisca/harbour/issues).

## Add your account

There is nothing to set up first. Click **Add an Outlook account**, copy the code, and type it at the page Microsoft opens. Do the same for each account.

A work or school account may say that an administrator has to approve Harbour first. That's your organisation's setting; only they can change it.

## What's different from Gmail

- **Folders, not labels.** An email is in one folder, so its menu has **Move to folder**.
- **Archive** moves an email to Outlook's Archive folder, and **Move to trash** to Deleted Items. Undo puts each email back in the folder it came from, or the inbox if that folder has been thrown away since. Harbour never deletes an email for good.
- **Search** in Harbour understands names, words, `from:`, `to:`, `subject:`, `has:attachment`, `is:unread`, `before:` and `after:`. One Outlook can't do is said on the page.
- **An email that can't be read** is shown as such, with a word to open it in Outlook, and tried again. So are files that couldn't be listed, and links to files in OneDrive, which hold no file to show or send on.
- **Invitations** are answered by email. The event isn't put in Outlook's calendar, which Harbour doesn't read.
- Promotions are told apart by the emails' own words.

## What is kept

Your sign-in is encrypted, with a key kept in a file beside the database (`data/secret.key`, or your own in `HARBOUR_SECRET_KEY`). Neither goes into the Google Drive backup, so after bringing one back you sign in again. Of your mail, Harbour keeps what it does for Gmail: each email's subject, sender and text, for search.

**Disconnect** removes the account, its sign-in and its mail from Harbour, and changes nothing in Outlook. To take back the permission too, remove Harbour from the apps in [your Microsoft account](https://account.microsoft.com/privacy/app-access).

## Using your own registration

Microsoft only lets in apps it knows. Harbour comes with a registration made by its maker, which every Harbour signs in through unless you give it another. It only tells Microsoft which app is asking: your sign-in and your mail go between Microsoft and your Harbour, and its maker sees neither. Were Microsoft ever to block that registration, it would stop for everyone using it. If you'd rather not depend on it, or your organisation wants its own, register Harbour yourself.

An app has to belong to a Microsoft directory. A work account has one. A personal account gets one with a free Azure account; without it, Microsoft says that creating apps outside a directory "has been deprecated". Registering is free and Harbour uses nothing you pay for.

1. With a personal account, [sign up for a free Azure account](https://azure.microsoft.com/pricing/purchase-options/azure-account) first. Microsoft asks for a card to check who you are. It makes a directory for you, called **Default Directory**.
2. Open the [Microsoft Entra admin center](https://entra.microsoft.com) with that account, then **Entra ID**, **App registrations** and **New registration**. If you have several directories, the settings icon at the top switches between them.
3. Call it Harbour. Under **Supported account types**, choose **Any Entra ID Tenant + Personal Microsoft accounts**. The one Microsoft suggests, a single tenant, keeps personal addresses out. Leave the redirect address empty.
4. Click **Register**. Under **Manage**, open **Authentication**, then its **Settings** tab, turn on **Allow public client flows** and save.
5. Copy the **Application (client) ID** from the **Overview**. In Harbour, under **Other email accounts**, click **Use your own Microsoft registration** and paste it. It isn't a secret.

No permissions need adding there: Harbour asks for them when you sign in. It asks to read and change your mail, to send it, and to read your name and address.

If you'd rather be sent to Microsoft and back than type a code, add a client secret too, and `<your address>/api/mailboxes/outlook/callback` as a redirect address of the kind **Web**.

Both can also be set as `HARBOUR_MICROSOFT_CLIENT_ID` and `_SECRET` in [`backend/.env`](configuration.md).

Accounts added from then on use yours. One added before goes on as it was until you sign in to it again.
