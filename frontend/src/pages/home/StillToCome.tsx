import clsx from 'clsx'
import { Link } from 'react-router-dom'
import type { CalendarEvent } from '../../api'
import { eventPage } from '../../lib/events'
import { row } from '../../lib/rows'
import { besideEvent, startOf } from './day'

const MOST = 4

/** The rest of today's appointments, soonest first. A long day shows the next few. */
export function StillToCome({ events, now }: { events: CalendarEvent[]; now: Date }) {
  // One more takes no more room than saying so.
  const shown = events.length > MOST + 1 ? events.slice(0, MOST) : events
  return (
    <section aria-label="Still to come today" className="animate-enter [animation-delay:40ms]">
      <ul className="-my-2">
        {shown.map((e) => {
          const at = startOf(e, now)
          const beside = besideEvent(e, now)
          return (
            <li key={`${e.id}@${e.start}`} className="-mx-2">
              <Link
                {...row()}
                to={eventPage(e)}
                className="flex items-baseline gap-3.5 rounded-lg px-2 py-2 transition-colors hover:text-accent"
              >
                <span
                  className={clsx(
                    'min-w-[2.875rem] shrink-0 text-[0.9375rem] tabular-nums',
                    at === 'Now' ? 'font-semibold text-accent' : 'text-muted',
                  )}
                >
                  {at}
                </span>
                <span className="line-clamp-2 min-w-0 flex-1 text-[1.0625rem] leading-snug font-semibold tracking-tight">{e.title}</span>
                {beside && <span className="max-w-[40%] shrink-0 truncate text-sm text-muted">{beside}</span>}
              </Link>
            </li>
          )
        })}
      </ul>
      {shown.length < events.length && (
        <Link {...row()} to="/calendar" className="mt-2 inline-block py-1.5 text-sm text-muted hover:text-ink">
          {events.length - shown.length} more
        </Link>
      )}
    </section>
  )
}
