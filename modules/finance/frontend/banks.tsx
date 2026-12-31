import { ExternalLink } from 'lucide-react'
import type { ReactNode } from 'react'

/**
 * What the Money page says about each bank it can connect. Everything else (the sheet, syncing, the account cards)
 * is the same for every bank. To add a bank: add its provider on the server (backend/banks/), then its words here.
 */
interface BankGuide {
  /** One line in the bank picker. */
  how: string
  /** Why it's safe, at the top of its connect sheet. */
  promise: string
  /** The steps to make what Harbour needs at the bank. `back` is the address the bank sends the browser back to. */
  steps: (back: string) => ReactNode
  /** What disconnecting does. */
  disconnect: string
  /** Where to approve Harbour after signing in, for banks that ask in their app. */
  approveIn?: string
  /** Shown when the connection can't read sort codes and account numbers. */
  noIdentifiers?: ReactNode
}

function Out({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="inline-flex items-center gap-0.5 text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
    >
      {children} <ExternalLink size={12} />
    </a>
  )
}

export function Code({ children }: { children: ReactNode }) {
  return <code className="rounded bg-raised px-1.5 py-0.5 text-2xs break-all">{children}</code>
}

const STARLING_SCOPES = ['account:read', 'account-list:read', 'account-identifier:read', 'balance:read', 'transaction:read', 'savings-goal:read']

export const BANKS: Record<string, BankGuide> = {
  starling: {
    how: 'With a read-only token from Starling',
    promise: 'Harbour reads Starling’s own API with a token that can only read. It can’t move money, and it keeps syncing every hour until you revoke the token.',
    steps: () => (
      <>
        <li>
          Sign in at <Out href="https://developer.starlingbank.com/">developer.starlingbank.com</Out> and open <b>Personal Access</b>.
        </li>
        <li>Approve it in the Starling app on your phone if asked.</li>
        <li>
          Create a token with only these read scopes:
          <span className="mt-1 flex flex-wrap gap-1">
            {STARLING_SCOPES.map((s) => (
              <Code key={s}>{s}</Code>
            ))}
          </span>
        </li>
        <li>Paste it here.</li>
      </>
    ),
    disconnect:
      'Harbour stops reading these accounts and forgets the token. What’s already here stays. You can revoke the token in Starling’s developer portal too.',
    noIdentifiers: (
      <>
        To show your sort code and account number here, add the <Code>account-identifier:read</Code> scope to your Starling token and
        connect again. You can also add them by hand.
      </>
    ),
  },
  monzo: {
    how: 'Sign in with Monzo, then approve in the app',
    promise:
      'Harbour reads Monzo’s own API for your accounts only. It never moves money, and it keeps syncing every hour until you disconnect.',
    steps: (back) => (
      <>
        <li>
          Sign in at <Out href="https://developers.monzo.com/">developers.monzo.com</Out> (Monzo emails you a link) and approve it in the
          Monzo app.
        </li>
        <li>
          Open <b>Clients</b> → <b>New OAuth Client</b>. Name it Harbour, set <b>Confidentiality</b> to <b>Confidential</b>, and use this
          redirect URL:
          <span className="mt-1 block">
            <Code>{back}</Code>
          </span>
        </li>
        <li>Paste its client ID and client secret here.</li>
        <li>
          Sign in on Monzo’s page, open the link Monzo emails you <b>on this device</b>, then approve Harbour in the Monzo app. Harbour
          brings in your whole history straight away: after five minutes Monzo only shares the last 90 days.
        </li>
      </>
    ),
    disconnect: 'Harbour stops reading these accounts and signs out of Monzo. What’s already here stays.',
    approveIn: 'the Monzo app',
  },
}

/** Where a bank that signs in on its own page sends the browser back to. */
export const backTo = (provider: string) => `${window.location.origin}/money/back/${provider}`
