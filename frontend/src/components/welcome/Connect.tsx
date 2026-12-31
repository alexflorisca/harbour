import { useQuery } from '@tanstack/react-query'
import { AtSign, Check, Globe, Loader2, Sparkles, Upload, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { api, type Capabilities } from '../../api'
import { useGoogleConnect } from '../../lib/useGoogleConnect'
import SetupProgress from '../SetupProgress'
import { CONNECT, WELCOME } from './address'

/** What can be brought in. Google comes back here once it's connected; the rest are set up on their page in Settings. */
export function Connect({ caps, onLeave }: { caps: Capabilities; onLeave: (to: string) => void }) {
  const google = useGoogleConnect(() => api.googleConnect(`/home?${WELCOME}=${CONNECT}`))
  const mail = !caps.modules_off.includes('mail')
  const boxes = useQuery({ queryKey: ['mailboxes'], queryFn: api.mailboxes, enabled: mail }).data
  const outlook = boxes?.accounts.some((a) => a.kind === 'outlook')
  const connections = () => onLeave('/settings?tab=connections')

  return (
    <>
      <p className="mt-2 animate-enter text-[0.9375rem] text-pretty text-muted [animation-delay:60ms]">
        Connect what you use. It can all wait: it’s in Settings whenever you want it.
      </p>
      <ul className="mt-5 divide-y divide-line/60">
        <Row
          icon={Globe}
          title="Google"
          done={caps.google_linked && 'Connected'}
          button={caps.gdrive_configured ? 'Connect' : 'Set up'}
          busy={google.isPending}
          onClick={() => (caps.gdrive_configured ? google.mutate() : connections())}
        >
          {caps.gdrive_configured || caps.google_linked
            ? 'Gmail, Calendar, Contacts and Drive.'
            : 'Gmail, Calendar, Contacts and Drive. Takes about ten minutes, once.'}
        </Row>
        {mail && boxes && (outlook || boxes.outlook.configured || boxes.outlook.can_set_up) && (
          <Row icon={AtSign} title="Outlook" done={outlook && 'Connected'} button="Set up" onClick={connections}>
            Outlook, Hotmail and Microsoft 365 email.
          </Row>
        )}
        <Row icon={Sparkles} title="An AI" done={caps.ai && (caps.ai_name ?? 'Ready')} button="Choose" onClick={connections}>
          Answers questions about what you keep here.
        </Row>
        <Row icon={Upload} title="Notes from another app" button="Choose" onClick={() => onLeave('/settings?tab=import')}>
          Evernote, Notion, Apple Notes and more.
        </Row>
      </ul>
      {(caps.gmail_connected || caps.gdrive_connected) && <SetupProgress className="mt-4" />}
    </>
  )
}

function Row({
  icon: Icon,
  title,
  done,
  button,
  busy,
  onClick,
  children,
}: {
  icon: LucideIcon
  title: string
  /** Said instead of the button once there's nothing to do. */
  done?: string | false
  button: string
  busy?: boolean
  onClick: () => void
  children: ReactNode
}) {
  return (
    <li className="flex flex-wrap items-center gap-x-3.5 gap-y-2 py-3.5">
      <span className="grid size-10 shrink-0 place-items-center rounded-full bg-raised text-accent" aria-hidden>
        <Icon size={18} strokeWidth={1.75} />
      </span>
      <span className="min-w-0 flex-1 basis-36">
        <span className="block text-[0.9375rem] font-medium">{title}</span>
        <span className="block text-sm text-muted">{children}</span>
      </span>
      {done ? (
        <span className="ml-auto flex shrink-0 items-center gap-1.5 text-sm text-muted">
          <Check size={16} strokeWidth={2.5} className="animate-tick text-accent" aria-hidden /> {done}
        </span>
      ) : (
        <button onClick={onClick} disabled={busy} aria-label={`${button}: ${title}`} className="btn-soft ml-auto shrink-0">
          {busy && <Loader2 size={15} className="animate-spin" />} {button}
        </button>
      )}
    </li>
  )
}
