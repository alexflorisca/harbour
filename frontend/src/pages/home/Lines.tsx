import { useQueryClient } from '@tanstack/react-query'
import { Check, Gift, Sunrise, type LucideIcon } from 'lucide-react'
import { format, isToday, isTomorrow, parseISO } from 'date-fns'
import { Fragment, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type CalendarEvent, type Task } from '../../api'
import { eventPage } from '../../lib/events'
import { contactPage } from '../../lib/people'
import { row } from '../../lib/rows'
import { showError } from '../../lib/showError'
import { refreshShown } from '../../lib/ticked'
import type { Birthday } from '../contacts/birthdays'
import { doneWords, type Done, type Piece } from './day'
import { birthdayOf, isPlanned, presentFor } from './present'

/** Words with the things in them that open. */
export function Pieces({ of, rows }: { of: Piece[]; rows?: boolean }) {
  return of.map((piece, i) =>
    typeof piece === 'string' ? (
      <Fragment key={i}>{piece}</Fragment>
    ) : (
      <Link key={i} {...(rows && row())} to={piece.to} className="rounded-sm text-ink transition hover:text-accent">
        {piece.text}
      </Link>
    ),
  )
}

/** One quiet line on Home, for something said in a sentence. */
function Line({ icon: Icon, children, action }: { icon: LucideIcon; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-start gap-3 text-[0.9375rem] leading-snug text-muted">
      <Icon size={18} strokeWidth={1.9} className="mx-[3px] mt-px shrink-0 text-accent" aria-hidden />
      <p className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-3 gap-y-1.5 font-medium">
        <span className="font-normal text-pretty [&_a]:font-medium">{children}</span>
        {action}
      </p>
    </div>
  )
}

export function BirthdayLine({ birthday: b, tasks, now }: { birthday: Birthday; tasks?: Task[]; now: Date }) {
  const qc = useQueryClient()
  const plan = async () => {
    const present = presentFor(b, now)
    try {
      const { id } = await api.addTask(present)
      const due = parseISO(present.due)
      const when = isToday(due) ? 'today' : isTomorrow(due) ? 'tomorrow' : format(due, 'EEEE')
      toast(`Added “${present.text.replace('@', '')}” for ${when}`, {
        action: { label: 'Undo', onClick: () => void api.deleteTask(id).then(() => refreshShown(qc), showError) },
      })
    } catch (e) {
      showError(e)
    }
    refreshShown(qc)
  }
  // On the day itself it's too late to start.
  const plannable = b.days > 0 && tasks && !isPlanned(b, tasks, now)
  return (
    <Line
      icon={Gift}
      action={
        plannable && (
          <button {...row()} onClick={() => void plan()} className="press tap shrink-0 text-sm font-medium text-accent hover:underline">
            Plan a present
          </button>
        )
      }
    >
      <Pieces rows of={[{ text: birthdayOf(b), to: contactPage(b.person.id) }, ` is ${b.when}.`]} />
    </Line>
  )
}

export const TomorrowLine = ({ first }: { first: CalendarEvent }) => (
  <Line icon={Sunrise}>
    <Pieces
      rows
      of={['Tomorrow starts with ', { text: first.title, to: eventPage(first) }, ` at ${format(parseISO(first.start), 'HH:mm')}.`]}
    />
  </Line>
)

export const DoneLine = ({ done }: { done: Done[] }) => (
  <Line icon={Check}>
    <Pieces rows of={[...doneWords(done), '.']} />
  </Line>
)
