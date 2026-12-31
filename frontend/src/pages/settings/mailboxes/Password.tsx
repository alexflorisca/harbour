// Connecting an email account by its address and a password, for every provider without a sign-in of its own.
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type ImapAccount, type MailAccount, type MailProvider } from '../../../api'
import Choose from '../../../components/Choose'
import FormSheet, { Labelled } from '../../../components/FormSheet'
import { ask } from '../../../lib/ask'
import { showError } from '../../../lib/showError'

const OTHER = 'other'

const domainOf = (email: string) => email.trim().toLowerCase().split('@')[1] ?? ''

/** What a provider is called in the list, told apart where two have the same name. */
const called = (p: MailProvider, all: MailProvider[]) =>
  all.filter((o) => o.name === p.name).length > 1 ? `${p.name} (${p.domains[0]})` : p.name

/** `again` is an account whose password has to be typed afresh: it keeps its servers. */
export function PasswordForm({
  providers,
  again,
  onConnected,
  onClose,
}: {
  providers: MailProvider[]
  again?: MailAccount
  onConnected: (account: MailAccount) => void
  onClose: () => void
}) {
  const [email, setEmail] = useState(again?.email ?? '')
  const [password, setPassword] = useState('')
  const [picked, setPicked] = useState<string | null>(null)
  const [reading, setReading] = useState({ host: '', port: '993' })
  const [sending, setSending] = useState({ host: '', port: '465' })
  const [user, setUser] = useState('')
  const [byHand, setByHand] = useState(false)

  const domain = domainOf(email)
  const guessed = providers.find((p) => p.domains.includes(domain))
  const chosen = picked ?? guessed?.id ?? OTHER
  const provider = again ? undefined : providers.find((p) => p.id === chosen)
  // Asked once the address is whole, and only when that doesn't say.
  const asks = !again && domain.includes('.') && (!guessed || picked !== null)
  const servers = !again && domain.includes('.') && (byHand || !provider)
  const ownDomain = !!provider && !provider.domains.includes(domain)
  // iCloud knows people by their iCloud address, whatever domain their email is on.
  const needsUser = provider?.id === 'icloud' && ownDomain && domain.includes('.')

  const change = () => {
    if (provider) {
      const [imap, smtp] = (ownDomain && provider.own) || [provider.imap[0], provider.smtp[0]]
      setReading({ host: imap, port: String(provider.imap[1]) })
      setSending({ host: smtp, port: String(provider.smtp[1]) })
    }
    setByHand(true)
  }
  const type = (typed: string) => {
    setEmail(typed)
    // A choice or servers for one provider aren't kept for another, which would be sent the wrong password.
    if (domainOf(typed) !== domain) pick(null)
  }
  const pick = (id: string | null) => {
    setPicked(id)
    setByHand(false)
    setReading({ host: '', port: '993' })
    setSending({ host: '', port: '465' })
  }

  const connect = useMutation({
    mutationFn: async () => {
      const account: ImapAccount = { email: email.trim(), password }
      if (provider) account.provider = provider.id
      if (servers) {
        account.imap = { host: reading.host.trim(), port: Number(reading.port) }
        account.smtp = { host: sending.host.trim(), port: Number(sending.port) }
      }
      if ((servers || needsUser) && user.trim()) account.user = user.trim()
      const said = await api.imapConnect(account)
      if (said.account) return said.account
      const sure = await ask({
        title: 'Trust this mail app?',
        body: `The mail app on Harbour’s computer proves itself with a certificate it made. That’s usual for Proton Mail Bridge. Harbour will accept only this one: ${said.certificate.slice(0, 16)}…`,
        action: 'Trust it',
      })
      return sure ? (await api.imapConnect({ ...account, certificate: said.certificate })).account : null
    },
    onSuccess: (account) => {
      if (!account) return
      toast.success(`${account.email} connected`, { description: 'Harbour reads its mail in the background.' })
      onConnected(account)
    },
    onError: showError,
  })

  const port = (typed: string) => /^\d{1,5}$/.test(typed) && Number(typed) > 0 && Number(typed) < 65536
  const ready =
    /^\S+@\S+\.\S+$/.test(email.trim()) &&
    !!password.trim() &&
    (!needsUser || !!user.trim()) &&
    (!servers || (!!reading.host.trim() && !!sending.host.trim() && port(reading.port) && port(sending.port)))

  return (
    <FormSheet
      title={again ? `Sign in again to ${again.email}` : 'Add an email account'}
      action={connect.isPending ? 'Connecting…' : 'Connect'}
      ready={ready}
      changed={!!password || (!again && !!email)}
      onSubmit={() => connect.mutateAsync().catch(() => {})}
      onClose={onClose}
    >
      {!again && (
        <Labelled label="Email address">
          <input
            className="field"
            type="email"
            autoFocus
            value={email}
            onChange={(e) => type(e.target.value)}
            placeholder="you@example.com"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
          />
        </Labelled>
      )}
      {asks && (
        <Labelled label="Who it’s with">
          <Choose
            label="Who it’s with"
            value={chosen}
            options={[...providers.map((p) => ({ value: p.id, label: called(p, providers) })), { value: OTHER, label: 'Someone else' }]}
            onChange={pick}
          />
        </Labelled>
      )}
      {provider && (
        <p className="rounded-xl bg-raised px-3 py-2.5 text-sm text-muted">
          {provider.how}{' '}
          {provider.link && (
            <a
              href={provider.link}
              target="_blank"
              rel="noopener noreferrer"
              className="whitespace-nowrap text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
            >
              How to do that
            </a>
          )}
        </p>
      )}
      {servers && !provider && (
        <p className="text-sm text-muted">
          Your provider’s help pages list these, under IMAP or “other mail apps”. If it offers app passwords, use one of those.
        </p>
      )}
      <Labelled label="Password">
        <input
          className="field"
          type="password"
          autoFocus={!!again}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="off"
        />
      </Labelled>
      {servers && (
        <>
          <ServerFields label="Reading (IMAP)" value={reading} onChange={setReading} placeholder="imap.example.com" />
          <ServerFields label="Sending (SMTP)" value={sending} onChange={setSending} placeholder="smtp.example.com" />
        </>
      )}
      {(servers || needsUser) && (
        <Labelled label={needsUser ? 'Your iCloud address' : 'User name, if it isn’t the address'}>
          <input
            className="field"
            value={user}
            onChange={(e) => setUser(e.target.value)}
            placeholder={needsUser ? 'you@icloud.com' : undefined}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
          />
        </Labelled>
      )}
      {provider && !servers && (
        <button type="button" onClick={change} className="text-xs text-muted hover:text-ink hover:underline">
          Change the servers
        </button>
      )}
      <p className="text-xs text-faint">
        Harbour tries reading and sending before keeping anything. The password is kept encrypted, where Harbour runs, and is only ever given
        to {servers ? 'the servers above' : (provider?.name ?? 'your provider')}.
      </p>
    </FormSheet>
  )
}

function ServerFields({
  label,
  value,
  onChange,
  placeholder,
}: {
  label: string
  value: { host: string; port: string }
  onChange: (value: { host: string; port: string }) => void
  placeholder: string
}) {
  return (
    <Labelled label={label}>
      <div className="flex gap-2">
        <input
          className="field"
          aria-label={`${label} server`}
          value={value.host}
          onChange={(e) => onChange({ ...value, host: e.target.value })}
          placeholder={placeholder}
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
        />
        <input
          className="field max-w-20"
          aria-label={`${label} port`}
          inputMode="numeric"
          value={value.port}
          onChange={(e) => onChange({ ...value, port: e.target.value })}
        />
      </div>
    </Labelled>
  )
}
