import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { Link } from 'react-router-dom'
import type { CalendarEvent } from '../../api'
import { Boat } from '../../components/Scene'
import { eventPage } from '../../lib/events'
import { along, lightAt, sunHeight } from '../../lib/light'
import { stillToCome } from './day'

/** Boats keep this much of the view's width between them, so events close together can each be tapped. */
const APART = 0.075
const MOST_BOATS = 5

/** Keeps the sun, the moon and boats clear of the view's edges. */
const across = (part: number) => 7 + part * 78

/**
 * The view over the harbour that Home opens on. Its light follows the time of day, and the horizon is the day
 * itself, morning on the left and night on the right: the sun stands at now, and each boat still out is an event
 * to come, at the hour it starts. Nothing in it moves on its own. With `glides`, a new time takes the sun and the light
 * there gently.
 */
export function Harbour({ now, events, glides }: { now: Date; events: CalendarEvent[]; glides?: boolean }) {
  const light = lightAt(now.getHours())
  const night = light === 'night'
  const height = night ? 1 : sunHeight(now)
  // The moon hangs clear of the lighthouse and its beam.
  const x = night ? 60 : across(along(now))

  const coming = stillToCome(events, now).filter((e) => parseISO(e.start) > now)
  let last = -1
  const boats = coming.slice(0, MOST_BOATS).map((event) => {
    last = Math.max(along(parseISO(event.start)), last + APART)
    return { event, x: across(Math.min(last, 1 + APART)) }
  })

  return (
    <div data-light={light} className={clsx('harbour absolute inset-0 overflow-hidden [--sea:4.9rem] md:[--sea:6.2rem]', glides && 'harbour-glides')}>
      <div className="harbour-sky absolute inset-x-0 top-0 bottom-(--sea)" />
      {night && <Stars />}

      {/* As high as it goes, it still clears the greeting above it. */}
      <div
        className="harbour-orb absolute bottom-(--sea) size-14 -translate-x-1/2 [--highest:3rem] md:size-16 md:[--highest:6.5rem]"
        style={{ left: `${x}%`, marginBottom: `calc(${height.toFixed(3)} * var(--highest) - 1.75rem)` }}
        aria-hidden
      >
        {night ? <Moon /> : <div className="harbour-sun size-full rounded-full" />}
      </div>

      <svg className="absolute inset-x-0 bottom-(--sea) h-[20%] w-full" viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden>
        <path className="harbour-far" d="M0 58C90 30 170 34 260 60S430 92 520 82s170-46 280-40 150 26 200 20v38H0Z" />
        <path className="harbour-near" d="M0 74c70-14 150-10 220 8s120 18 180 18H0Z" />
      </svg>

      <div className="harbour-sea absolute inset-x-0 bottom-0 h-(--sea)" />
      <Glints x={x} />
      <Lighthouse lit={night || light === 'dusk'} />

      {boats.map(({ event, x: at }, i) => (
        <Link
          key={`${event.id}@${event.start}`}
          to={eventPage(event)}
          aria-label={`${event.title}, ${format(parseISO(event.start), 'HH:mm')}`}
          title={`${format(parseISO(event.start), 'HH:mm')} ${event.title}`}
          className="tap absolute bottom-[calc(var(--sea)-0.5rem)] flex w-7 -translate-x-1/2 animate-enter flex-col items-center text-accent"
          style={{ left: `${at}%`, animationDelay: `${160 + i * 80}ms` }}
        >
          <svg viewBox="0 0 28 28" className="size-7" aria-hidden>
            <Boat />
          </svg>
          {i === 0 && (
            <span className="absolute top-full mt-0.5 text-2xs font-semibold text-ink tabular-nums" aria-hidden>
              {format(parseISO(event.start), 'HH:mm')}
            </span>
          )}
        </Link>
      ))}
    </div>
  )
}

function Moon() {
  return (
    <svg viewBox="0 0 64 64" className="harbour-moon size-full" aria-hidden>
      <path d="M40 10a23 23 0 1 0 14 32A19 19 0 0 1 40 10Z" />
    </svg>
  )
}

/** Clear of the date and greeting, which take the top left. */
const STARS = [
  [6, 70],
  [19, 82],
  [35, 72],
  [48, 88],
  [66, 26],
  [74, 52],
  [83, 34],
  [93, 58],
]

function Stars() {
  return (
    <div className="absolute inset-x-0 top-0 h-[60%]" aria-hidden>
      {STARS.map(([x, y], i) => (
        <span
          key={x}
          className={clsx('harbour-star absolute rounded-full', i % 3 ? 'size-[3px]' : 'size-1')}
          style={{ left: `${x}%`, top: `${y}%` }}
        />
      ))}
    </div>
  )
}

/** The sun or moon on the water: a few short lines beneath it, wider as they come nearer. */
function Glints({ x }: { x: number }) {
  return (
    <div className="harbour-orb absolute bottom-0 h-(--sea) w-24 -translate-x-1/2" style={{ left: `${x}%` }} aria-hidden>
      {[36, 28, 48].map((width, i) => (
        <span
          key={i}
          className="harbour-glint absolute h-0.5 -translate-x-1/2 rounded-full"
          style={{ width, left: `${[50, 58, 48][i]}%`, top: `${38 + i * 17}%`, opacity: 0.7 - i * 0.2 }}
        />
      ))}
    </div>
  )
}

function Lighthouse({ lit }: { lit: boolean }) {
  return (
    <svg viewBox="0 0 150 120" className="absolute right-0 bottom-[calc(var(--sea)-0.4rem)] h-[38%]" aria-hidden>
      {lit && (
        <>
          <linearGradient id="harbour-beam" x1="1" x2="0" y1="0" y2="0">
            <stop stopColor="var(--glow)" stopOpacity=".6" />
            <stop offset="1" stopColor="var(--glow)" stopOpacity="0" />
          </linearGradient>
          <path className="harbour-beam" fill="url(#harbour-beam)" d="M108 24 0 6v42l108-18Z" />
        </>
      )}
      <path className="harbour-land" d="M48 120c12-14 30-22 52-25s38-3 50-6v31Z" />
      <path className="harbour-tower" d="M103 34h12l4 62H99Z" />
      <path className="harbour-band" d="M101.7 54h14.600l1.1 17h-16.800Z" />
      <path className="harbour-land" d="M100 31h18v4h-18zM103 20l6-6 6 6Z" />
      <path className={lit ? 'harbour-lamp' : 'harbour-tower'} d="M104 20h10v11h-10z" />
    </svg>
  )
}
