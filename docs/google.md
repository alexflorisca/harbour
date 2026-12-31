# Connecting Google

Harbour can bring in Google Drive, Gmail, Calendar and Contacts. Because it runs on your own computer, it signs in through a Google Cloud project of your own rather than one shared by everybody. That's free, needs no card, and takes about fifteen minutes, once. Skip it if you don't use Google.

Settle on Harbour's address first: `http://localhost:8000`, or your [HTTPS address](install.md#reach-it-from-your-phone) if you'll use it from other devices. Google sends you back there after signing in, so it has to match `HARBOUR_PUBLIC_URL`.

## 1. Make a project

Open [Create a project](https://console.cloud.google.com/projectcreate) in the Google Cloud console, call it Harbour and click **Create**. Check that it's the one selected at the top of the page from here on.

## 2. Turn on the APIs

Open [this link](https://console.cloud.google.com/flows/enableapi?apiid=drive.googleapis.com,gmail.googleapis.com,calendar-json.googleapis.com,people.googleapis.com), which offers all four at once, or turn each on by hand:

| API | For |
| --- | --- |
| [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) | Finding and opening your Drive files, and the backup |
| [Gmail API](https://console.cloud.google.com/apis/library/gmail.googleapis.com) | Email in search and the Email page |
| [Google Calendar API](https://console.cloud.google.com/apis/library/calendar-json.googleapis.com) | The calendar |
| [People API](https://console.cloud.google.com/apis/library/people.googleapis.com) | Names of people you know |

## 3. Set up the sign-in screen

Open [Google Auth Platform](https://console.cloud.google.com/auth/overview) and click **Get started**.

1. App name: Harbour. Support email: yours.
2. Audience: **External**.
3. Contact email: yours. Agree to the policy and click **Create**.
4. Under [Audience](https://console.cloud.google.com/auth/audience), click **Publish app** and confirm.

Publishing doesn't list Harbour anywhere. It matters because Google ends connections made by an app in **Testing** after 7 days. You don't need to send the app for verification for yourself and people you know: an unverified app can have up to 100 users.

> **Only one Google account?** Google also has a **Personal** audience, for an app only its maker can use. It has no 7-day limit and no "unverified app" warning. It can't be changed later, and other accounts are refused, so choose External if you have a second account or want to invite friends. Start from [the Personal page](https://console.cloud.google.com/auth/overview/personal), then carry on from step 4.

## 4. Create the client

Open [Clients](https://console.cloud.google.com/auth/clients) and click **Create client**.

1. Application type: **Web application**. Name: Harbour.
2. Under **Authorised redirect URIs**, add Harbour's address followed by `/api/integrations/gdrive/callback`:

   ```
   http://localhost:8000/api/integrations/gdrive/callback
   ```

   Settings → Connections → Google in Harbour shows yours to copy. Leave the JavaScript origins empty.
3. Click **Create** and keep the page open: Google shows the client secret only once.

## 5. Paste it into Harbour

In Harbour, open **Settings → Connections → Google**, paste the client ID and secret, and save. Then choose **Connect Google**.

Google says it hasn't verified the app. It's your own, so choose **Advanced**, then **Go to Harbour**. Leave the boxes ticked for what you want Harbour to use; you can change your mind in Settings.

To keep the client in a file instead, set `HARBOUR_GOOGLE_CLIENT_ID` and `HARBOUR_GOOGLE_CLIENT_SECRET` in `backend/.env` and restart. [Sharing with friends](install.md#share-it-with-friends) needs it there.

## 6. Have new email arrive at once

This lets Gmail tell Harbour the moment an email arrives, so a sign-in code is there when you look. It's done once by whoever runs the server, and covers everyone who uses it and every Gmail account they connect. If you skip it, or if it ever stops working, Harbour asks Gmail every few seconds while Email is open instead.

1. Open [Cloud Shell](https://shell.cloud.google.com/?show=terminal), Google's terminal in your browser, signed in with the account that made the project.
2. Paste this command there, with your client ID from step 4 in place of `CLIENT_ID`. Press Enter, and choose **Authorise** if Google asks.

   ```bash
   curl -fsSL https://raw.githubusercontent.com/alexflorisca/harbour/main/backend/scripts/instant-email.sh | bash -s CLIENT_ID
   ```

3. After about a minute it prints one long line starting `HARBOUR_GMAIL_PUSH_KEY=`. Add all of that line to `backend/.env`. It is a key, so don't share it.
4. Restart Harbour: `backend/service.sh restart`, or `docker compose up -d`. It can take a few minutes to start working.

If it can't work, **Settings → Connections → Google** tells the person who runs the server, with Google's reason. The server's log has it too.

**What it makes.** [The command](../backend/scripts/instant-email.sh) turns on Google's Pub/Sub in your project and makes three things in it, all called `harbour-mail`: a topic Gmail may write to, a subscription where its notices wait, and a service account that can read that subscription and nothing else. The key is for that service account. A notice names the mailbox and holds nothing about the email. Harbour fetches the notices itself, so its address needn't be reachable from the internet, and it asks for no new permission to your mail.

Pub/Sub is free up to [10 GiB a month](https://cloud.google.com/pubsub/pricing), and this uses a few MB. If your project belongs to an organisation, its rules may forbid the key or let only its own accounts write to the topic; the command says so.

**To undo it**, take the line out of `backend/.env` and restart, then delete the [topic, the subscription](https://console.cloud.google.com/cloudpubsub/topic/list) and the [service account](https://console.cloud.google.com/iam-admin/serviceaccounts).

## What Harbour asks for

| Permission | What Harbour does with it |
| --- | --- |
| Your name and email address | Shows which account is connected, and signs you in when accounts are on |
| See your Drive files (`drive.readonly`) | Reads their text for search, and opens them in the app |
| Change your Drive files (`drive`) | Adding, renaming, moving, copying, sharing and trashing files, when you ask. To show a Word, Excel or PowerPoint file it makes a copy in Google's format, and deletes it straight after |
| Files Harbour makes in Drive (`drive.file`) | The optional backup |
| Read Gmail (`gmail.readonly`) | Email in search and on the Email page |
| Change Gmail (`gmail.modify`) | Archiving, deleting, starring, labelling, unsubscribing, answering and writing email, when you ask |
| Calendar events (`calendar.events`) | Shows your calendar, and adds, changes and deletes events when you do |
| Contacts (`contacts.readonly`, `contacts.other.readonly`) | Recognises the people you know |
| Change contacts (`contacts`) | Saves the people you add in Harbour, and later changes to them. Anyone already in Google Contacts is only read |

What Harbour reads goes to the computer it runs on, not to the project's authors. If you set up an AI from a company such as Anthropic, OpenAI or Google, the text a feature needs, which can include email and files, is sent to it. To stop, disconnect in Harbour, and remove its access in [your Google account](https://myaccount.google.com/connections).

## When Google shows an error

- **`redirect_uri_mismatch`**: the redirect URI on the client isn't exactly the one Harbour uses: check `http` or `https`, the port, and that there's no slash at the end. Changes can take from five minutes to a few hours to work.
- **The redirect URI is refused**: apart from localhost, Google needs `https://` and a real domain name, not an address like `192.168.1.5`. A Tailscale `ts.net` address works.
- **`access_denied`, or "has not completed the verification process"**: the app is still in Testing. Publish it, or add your address as a test user.
- **`client_user_mismatch`**: the app's audience is Personal and you signed in with another account.
- **It disconnects every week**: the app is still in Testing. Publish it, then connect again.
- **"API has not been used in project"**: turn that API on (step 2), wait a few minutes and try again.
- **`invalid_client`**: the secret is wrong or was replaced. Make a new one on the client's page and paste it in. Google also deletes clients unused for six months, after an email to warn you.
