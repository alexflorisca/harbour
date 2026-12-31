# Money

Track and plan money with as little typing as possible: bank accounts sync on their own, transactions sort
themselves into categories, regular bills and payday are found from the transactions, and the month comes down to
one number, what's left to spend.

## What it does

- **This month.** Left to spend until the next payday, about how much a day that is, and a tide that falls as
  it's spent. How it adds up opens the bar splitting income into bills, goals and spending. Bills coming up in the next fortnight. Spending by category against a usual month
  (the three before it). Balances and the total across accounts.
- **Spending.** Every transaction, newest first, searchable. Tap a category to change it; every other transaction
  from the same place moves too, and new ones arrive in it. Tap the payment itself for its receipt: what was bought,
  the last day to return it and the end of its warranty.
- **Plan.** Income, payday and regular bills are worked out from the transactions and can be corrected. Goals take an
  amount and a date, and their monthly share comes off what's left to spend.
- **Accounts.** Connect a bank (read-only), or keep an account by hand and import a CSV or OFX statement.
- **Help Money learn.** Up to three places Harbour couldn't sort (by money spent this quarter), each with a few likely
  answers. A joint account (two names with "&") is offered as "Between my accounts" or "Shared bills". One answer sorts
  every payment from there and isn't asked again.
- **Pace.** One line comparing spending so far with a usual month by the same day.
- **Hide amounts.** The eye in the header blurs every figure on Money and Home, remembered on the device.
- **Home.** A Money card with what's left and any bill due in the next three days.

How a payment finds its receipt (`backend/receipts.py`): the amount is exactly the same, the bank's name for the shop
shares a word with the receipt's, and the payment is from 2 days before the receipt to 6 days after (shops often charge
when they send an order). The closest in days wins, and each receipt goes with one payment. When it's less sure, the
payment offers likely receipts instead ("Is it one of these receipts?"). A receipt can also be found and chosen by hand,
for several payments if an order was charged in parts, or taken off; that choice is kept. A
receipt that arrives late, or is corrected, still finds its payment.

A receipt in another currency is matched when the shop and days fit and its total is within a fifth of what was paid, at
a rough exchange rate.

Payments also find receipts the email rules missed. After each bank sync, Harbour looks at the emails within 6 days of
every recent payment without one: an email from the same shop (or a receipt that names it) with the exact amount in it
becomes a receipt, however its subject is worded. If the email's total was misread as less than what was paid, it is put
right. If an order was charged in parts, its receipt goes with each part. Transfers, cash and card bills are left out.
Of the mail Gmail puts under Promotions, only what reads as a receipt is looked at (`app/gmail_index.py`).

How the numbers are found (`backend/plan.py`):

- *Categories* come from a learned rule for the place, then a list of UK merchants and words (`categories.py`),
  then the bank's own category. When the word list grows, older guesses are brought up to date on start; nothing set
  by hand moves. Card and pay-later repayments (Amex, Klarna) have their own category.

- A *regular payment* is the same merchant at a steady interval (weekly, fortnightly or yearly), or, for monthly ones,
  around the same day of the month in at least three months. Days are clustered round the month, so pay landing
  anywhere from the 27th to the 1st is one payment, a bill paid around the 4th and the 20th is two, and an odd
  expense from an employer leaves the pay alone. Amounts must stay within 35% for pay, 25% for bills, or 5% for
  anything else, so a weekly shop is not a bill. A bill that changed shows its new price and what it was. One that
  stops coming drops out after a missed cycle.
- *Payday* is the day the largest regular pay lands. A payday at a weekend moves to the Friday before. Without one,
  the month is the calendar month.
- *Left to spend* = income (what's expected or arrived, whichever is more) − bills due this month (paid and still to
  come) − goals' monthly share − flexible spending so far. Transfers between your own accounts (the same amount out
  of one and into another within three days) are neither spending nor income.

## Bank sync

Every bank is read through a provider in `backend/banks/` with the same few calls (accounts, balance, transactions,
and bank details where the bank lists them apart), so syncing, the account cards and the Money page work the same
whichever bank it is. Connecting is the one part that differs, so the page asks for what that bank needs:

| Bank | Connects with | History | Syncs |
| --- | --- | --- | --- |
| Starling | a read-only personal access token, pasted | two years, any time | hourly |
| Monzo | its own OAuth sign-in, then approval in the Monzo app | everything in the first 5 minutes, then 90 days | hourly |
| Others (Enable Banking) | the bank's own site, through open banking | as far as the bank allows | every 6 hours |

Savings pots (Starling Spaces, Monzo pots) show as savings accounts, with uids starting `space:`, and money moved into
or out of them counts as set aside, not spent. The bank's own spending category fills in when a merchant's name says
nothing.

**Adding a bank:** write `backend/banks/<bank>.py` with a session class (see `Session` in `base.py`) and a
`PROVIDER`, list it in `backend/banks/__init__.py`, and add its connect steps to `BANKS` in `frontend/banks.tsx`.
Token banks need nothing else; OAuth banks also give `authorize` and `exchange`, and come back to
`/money/back/<bank>`.

### Starling

Starling has its own API, free for your own accounts, so Harbour reads it directly with a personal access token: no
open banking provider, no consent to renew every 90 days. The first sync reaches back two years.

1. Sign in at developer.starlingbank.com and open **Personal Access** (approve it in the Starling app if asked).
2. Create a token with only `account:read`, `account-list:read`, `account-identifier:read` (for the sort code and account number), `balance:read`, `transaction:read` and
   `savings-goal:read`. These can't move money.
3. In Harbour, Money → Accounts → Connect a bank → Starling Bank, and paste it. Revoking it in the portal ends access.

The token is kept in the library's database on the server.

### Monzo

Monzo's developer API is free for your own accounts too, but works differently from Starling's, which
`backend/banks/monzo.py` smooths over:

- There's no token to paste. You make an OAuth client at developers.monzo.com and sign in through Monzo's page, which
  emails a link (open it on the same device, so it comes back to the Harbour you're signed in to).
- A new sign-in can read nothing until it's approved in the Monzo app. Harbour shows "Approve Harbour in the Monzo
  app" and checks every few seconds; the connection is `waiting` until then, not broken.
- Full history can only be read in the first 5 minutes after approving; after that, only the last 90 days. The first
  sync runs the moment the app approves, and later syncs never ask further back than 89 days. If the first sync comes
  later, it falls back to 90 days.
- Access tokens last about 6 hours and each refresh token works once, so the new pair is saved before it's used and
  only one sync runs per connection at a time.
- Amounts are already signed pence, pending means `settled` is empty, declined ones are left out, and sort codes and
  account numbers come with the accounts.

Setting it up:

1. Sign in at developers.monzo.com and approve it in the Monzo app.
2. **Clients → New OAuth Client**: any name, **Confidential** (so Harbour gets refresh tokens), redirect URL
   `<Harbour's address>/money/back/monzo` (Money shows the exact one to copy; use the address you open Harbour at).
3. In Harbour, Money → Accounts → Connect a bank → Monzo, paste the client ID and secret, sign in, and approve in the
   app. Disconnecting signs Harbour out of Monzo.

The client secret and tokens are kept in the library's database on the server.

### Other banks (Enable Banking)

Banks connect through [Enable Banking](https://enablebanking.com), a regulated open banking provider. Its free
"restricted" mode only covers EEA banks: UK banks need a paid contract (checked December 2026). Access is read-only
(balances and transactions): Harbour can't move money, and the bank login is typed on
the bank's own site. Each API request is signed with a private key kept in a file on the server, so the session ids
in the database are useless without it. Banks ask for consent again every 90 to 180 days; Money shows "Reconnect"
two weeks before.

Syncs run every six hours (banks allow four unattended reads a day) and when asked. The first sync reaches back as far
as the bank allows. Pending transactions are replaced once they're booked.

Setting it up once:

1. Sign up at enablebanking.com and open the Control Panel.
2. Add an application: environment **Production**, redirect URL `<HARBOUR_PUBLIC_URL>/api/finance/bank/callback`
   (it must be https, so use the address you open Harbour at), and let the browser generate the key. Keep the `.pem` it
   downloads.
3. Click **Link accounts** on the application and approve each of your banks.
4. Put the key somewhere private (say `backend/data/enablebanking.pem`) and set in `backend/.env`:
   `HARBOUR_ENABLEBANKING_APP_ID=<the application id>` and `HARBOUR_ENABLEBANKING_KEY=data/enablebanking.pem`.
5. Restart Harbour, open Money → Accounts → Connect another bank.

## Choosing a provider

Researched December 2026:

| Provider | Free for one person? | Notes |
| --- | --- | --- |
| GoCardless Bank Account Data (Nordigen) | No longer | New sign-ups are closed. It was the usual choice for Actual Budget and Firefly III. |
| Enable Banking | EEA only | Free restricted mode reads accounts you link yourself, but not UK banks. |
| BankSync | £6 a month | UK banks through Salt Edge (FCA-registered), REST API with a key. Not built. |
| Starling, Monzo | Yes, own accounts | Their own developer APIs. Both are built in. Monzo needs approval in its app and only reads 90 days after the first 5 minutes. |
| Plaid | Barely | Free trial limited to about 10 live connections, then paid. |
| TrueLayer, Yapily | No | Free sandbox only; production is sales-led. |

Without bank sync, statement import covers any bank: CSV (date, description and either one amount or paid out /
paid in columns, as UK banks export them) or OFX/QFX.

## Ideas taken from other apps

- **Monzo, Emma, Snoop**: automatic categories, regular payments found on their own, "left to spend until payday".
- **Monarch**: flexible budgeting: fixed bills come off the top, one number for everything else, rather than a
  budget per category.
- **Copilot**: categories learn from each correction.
- **YNAB**: goals with a date turn into a monthly amount. Its line-by-line budgeting was left out as too much work.
- **PocketSmith**: looking ahead at bills to come.
- **Actual Budget, Firefly III**: local-first, with Enable Banking for bank data.
