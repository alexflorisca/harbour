import { createPortal } from 'react-dom'
import { sheetHost } from '../lib/leaving'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FileUp, NotebookPen, Search } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api } from '../api'
import { Harbour } from '../pages/home/Harbour'
import SetupProgress from './SetupProgress'

/** A short hello for someone invited to this Harbour, on their first visit: what it does, what it is reading for
 * them now and how long that takes, and three ways to start. Seen once, on any device. */
export default function Welcome() {
  const qc = useQueryClient()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const [closed, setClosed] = useState(false)
  if (closed || !caps.data || caps.data.welcomed !== false || !caps.data.account) return null
  const first = caps.data.account.name.split(' ')[0]
  const google = caps.data.gdrive_connected || caps.data.gmail_connected

  const done = () => {
    setClosed(true)
    api.markWelcomed().then(
      () => qc.invalidateQueries({ queryKey: ['capabilities'] }),
      () => {},
    )
  }

  return createPortal(
    <div className="fixed inset-0 z-50 flex animate-fade items-center justify-center p-4 scrim">
      <div
        role="dialog"
        aria-labelledby="welcome-title"
        className="max-h-full w-full max-w-md animate-pop overflow-y-auto rounded-2xl bg-panel p-6 shadow-float"
      >
        <div className="relative -mx-6 -mt-6 h-40 md:h-56 [&>.harbour]:[--ground:var(--panel)]">
          <Harbour now={new Date()} events={[]} />
        </div>
        <h2 id="welcome-title" className="mt-4 text-2xl font-bold tracking-[-0.02em]">
          {first ? `Welcome, ${first}` : 'Welcome to Harbour'}
        </h2>
        <p className="mt-1.5 text-[0.9375rem] text-muted">
          Your notes, files and email in one calm place, all searchable. Everything here is yours alone.
        </p>

        {google && (
          <>
            <p className="mt-5 text-[0.8125rem] font-medium text-ink">
              Google is connected. Harbour is reading what’s already there, so you can search it:
            </p>
            <SetupProgress className="mt-2" always />
          </>
        )}

        <ul className="mt-5 space-y-3">
          <Tip icon={<NotebookPen size={16} />} title="Write anything">
            A note, a list, a recipe. Add photos, scans and recordings to any note.
          </Tip>
          <Tip icon={<FileUp size={16} />} title="Bring what you have">
            Drop in PDFs, photos of letters and Word documents. Notes from Evernote, Notion and other apps come in from Settings, under Import.
          </Tip>
          <Tip icon={<Search size={16} />} title="Find it again">
            Search everything at once, or ask a question in your own words.
          </Tip>
        </ul>

        <button onClick={done} className="btn-primary mt-6 w-full">
          Start using Harbour
        </button>
      </div>
    </div>,
    sheetHost(),
  )
}

function Tip({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-raised text-accent">{icon}</span>
      <span className="text-sm">
        <span className="font-medium">{title}</span>
        <span className="block text-muted">{children}</span>
      </span>
    </li>
  )
}
