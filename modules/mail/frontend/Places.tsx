import clsx from 'clsx'
import { ChevronDown } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import Card from '@/components/Card'
import Collapse from '@/components/Collapse'
import { PlaceholderRows } from '@/components/Placeholder'
import { BOX_LABEL, FOLDED, type Box, type Inbox, type Thread } from './api'
import { useArchive } from './archive'
import { byDay, unanswered, whenOf, wrote } from './days'
import { Row } from './Row'
import { Unanswered } from './Unanswered'

/** Everyone who wrote, under the day they did, with newsletters, promotions and receipts folded at the end. */
export function Places({ v, onOpen }: { v: Inbox; onOpen: (id: string) => void }) {
  const later = v.later ?? []
  const quiet = unanswered(v)
  const people = wrote(v)
  const folded = FOLDED.filter((box) => v[box]?.length)
  if (!v.refreshed_at && !people.length && !quiet.length)
    return (
      <Card>
        <PlaceholderRows rows={3} />
      </Card>
    )
  const photos = [...later, ...people].some((t) => t.photo)
  const rows = (threads: Thread[], dated: boolean) => (
    <Rows>
      {threads.map((t) => (
        <Row key={t.id} t={t} when={whenOf(t.at, dated)} photo={photos} canAct={v.can_act} onOpen={onOpen} />
      ))}
    </Rows>
  )
  return (
    <>
      {quiet.length > 0 && (
        <Group label="No reply yet">
          <Rows>
            {quiet.map((n) => (
              <Unanswered key={n.id} n={n} onOpen={onOpen} />
            ))}
          </Rows>
        </Group>
      )}
      {later.length > 0 && <Group label="Reply later">{rows(later, true)}</Group>}
      {byDay(people).map((d) => (
        <Group key={d.label} label={d.label}>
          {rows(d.threads, d.dated)}
        </Group>
      ))}
      {folded.length > 0 && (
        <Group label="Whenever you like">
          <div className="divide-y divide-line/60">
            {folded.map((box) => (
              <Folded key={box} box={box} threads={v[box]!} canAct={v.can_act} onOpen={onOpen} />
            ))}
          </div>
        </Group>
      )}
    </>
  )
}

function Group({ label, children }: { label: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="group-label mt-5 mb-1.5 px-1">{label}</h2>
      <Card className="py-1!">{children}</Card>
    </section>
  )
}

const Rows = ({ children }: { children: ReactNode }) => <ul className="-mx-2 divide-y divide-line/60">{children}</ul>

/** Newsletters, promotions or receipts: a line saying how many and who from, opened on a tap, and archived in one go. */
function Folded({ box, threads, canAct, onOpen }: { box: Box; threads: Thread[]; canAct: boolean; onOpen: (id: string) => void }) {
  const [open, setOpen] = useState(false)
  const archive = useArchive()
  return (
    <div>
      <div className="flex items-center gap-2">
        <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex min-w-0 flex-1 items-center gap-2 py-3 text-left">
          <span className="min-w-0 flex-1">
            <span className="block text-[0.9375rem]">
              {BOX_LABEL[box]} <span className="text-sm text-muted tabular-nums">{threads.length}</span>
            </span>
            {!open && (
              <span className="block truncate text-sm text-muted">{[...new Set(threads.map((t) => t.sender))].slice(0, 5).join(', ')}</span>
            )}
          </span>
          <ChevronDown size={16} className={clsx('shrink-0 text-faint transition-transform', open && 'rotate-180')} />
        </button>
        {open && canAct && (
          <button onClick={() => archive(threads)} className="btn-text btn-small shrink-0 animate-fade">
            Archive all
          </button>
        )}
      </div>
      <Collapse open={open}>
        <Rows>
          {threads.map((t) => (
            <Row key={t.id} t={t} canAct={canAct} onOpen={onOpen} />
          ))}
        </Rows>
      </Collapse>
    </div>
  )
}
