import clsx from 'clsx'
import { format, parseISO } from 'date-fns'
import { useId, type CSSProperties } from 'react'
import { Link } from 'react-router-dom'
import type { CalendarEvent } from '../../api'
import { Afloat, Backdrop, Drawing, Glints as WideGlints, type View } from '../../components/Backdrop'
import { Boat } from '../../components/Scene'
import { eventPage } from '../../lib/events'
import { along, lightAt, sunHeight } from '../../lib/light'
import { stillToCome } from './day'

/** Boats keep this much of the view's width between them, so events close together can each be tapped. */
const APART = 0.075
const MOST_BOATS = 5

/** Keeps the sun, the moon and boats clear of the view's edges. */
const across = (part: number) => 7 + part * 78

/** The events that have a boat: those still to start today, the next ones first. */
const atSea = (events: CalendarEvent[], now: Date) =>
  stillToCome(events, now)
    .filter((e) => parseISO(e.start) > now)
    .slice(0, MOST_BOATS)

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

  let last = -1
  const boats = atSea(events, now).map((event) => {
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
      <Lighthouse lit={night || light === 'dusk'} className="absolute right-0 bottom-[calc(var(--sea)-0.4rem)] h-[38%]" />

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

function Lighthouse({ lit, className, style }: { lit: boolean; className: string; style?: CSSProperties }) {
  const beam = useId()
  return (
    <svg viewBox="0 0 150 120" className={className} style={style} aria-hidden>
      {lit && (
        <>
          <linearGradient id={beam} x1="1" x2="0" y1="0" y2="0">
            <stop stopColor="var(--glow)" stopOpacity=".6" />
            <stop offset="1" stopColor="var(--glow)" stopOpacity="0" />
          </linearGradient>
          <path className="harbour-beam" fill={`url(#${beam})`} d="M108 24 0 6v42l108-18Z" />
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

/** Where the water begins in a band across the top: lower than on other pages, as the greeting stands on the sky. */
const BAND = 236

/** The lighthouse's size on a wide page, and how much of the right side it takes. */
const towerOf = (v: View) => (v.top ? 235 : 285 * Math.min(v.grow, v.side / 330))

/** Where a time stands on a wide page: the first half of the day on the left, the rest on the right, clear of the middle. */
function atSide(part: number, v: View, right = v.side * 0.8) {
  return part < 0.5 ? v.side * 0.1 + part * 2 * v.side * 0.8 : v.right + v.side * 0.1 + (part - 0.5) * 2 * right
}

/** The moon is clear of the greeting in a band: between it and the lighthouse, or under it where there's no room there. */
function moonAt(v: View) {
  if (!v.top) return { x: v.side * 0.5, y: v.h * 0.2 }
  return v.w < 640 ? { x: v.w * 0.3, y: 122 } : { x: v.w * 0.58, y: 60 }
}

/** The same view behind the whole page, on a wide window. Its boats are `BoatsAtSides`, as they can be tapped. */
export function HarbourBehind({ main, now }: { main: HTMLElement | null; now: Date }) {
  const light = lightAt(now.getHours())
  const night = light === 'night'
  return (
    <Backdrop
      main={main}
      hills={2}
      band={BAND}
      night={night}
      sun={night ? undefined : (v) => ({ x: v.top ? v.w * (0.6 + 0.14 * along(now)) : atSide(along(now), v, v.side * 0.5), y: v.horizon - 20 - sunHeight(now) * v.horizon * 0.5, size: 76 })}
      behind={(v) =>
        night && (
          <>
            <Drawing>
              {Array.from({ length: 46 }, (_, i) => {
                const u = ((i * 61.8) % 100) / 100
                return (
                  <circle
                    key={i}
                    className="backdrop-star"
                    cx={u < 0.5 ? u * 2 * (v.side - 20) : v.right + 20 + (u - 0.5) * 2 * v.side}
                    cy={((((i * 37.3 + i * i * 0.7) % 90) / 100) * v.horizon * 0.8).toFixed(1)}
                    r={i % 5 ? 1 : 1.6}
                    opacity={0.14 + (i % 4) * 0.1}
                  />
                )
              })}
            </Drawing>
            <div className="absolute size-18 -translate-x-1/2 opacity-70" style={{ left: moonAt(v).x, top: moonAt(v).y }}>
              <Moon />
            </div>
          </>
        )
      }
    >
      {(v) => (
        <>
          {night && <WideGlints x={moonAt(v).x} y={v.horizon + (v.top ? 10 : 0)} />}
          <Lighthouse
            lit={night || light === 'dusk'}
            className="absolute right-0"
            style={{ width: towerOf(v), height: towerOf(v) * 0.8, top: v.horizon + 6 - towerOf(v) * 0.8 }}
          />
        </>
      )}
    </Backdrop>
  )
}

/** How far apart boats are, so that each can be tapped and its time read. */
const CLEAR = 48

export function BoatsAtSides({ main, now, events }: { main: HTMLElement | null; now: Date; events: CalendarEvent[] }) {
  const boats = atSea(events, now)
  if (!boats.length) return null
  return (
    <Afloat main={main} band={BAND} aria-label="Still to come today">
      {(v) =>
        moored(boats, v).map(({ event, x, y }, i) => {
          const time = format(parseISO(event.start), 'HH:mm')
          return (
            <Link
              key={`${event.id}@${event.start}`}
              to={eventPage(event)}
              aria-label={`${event.title}, ${time}`}
              title={`${time} ${event.title}`}
              className="boat-behind absolute flex w-11 -translate-x-1/2 animate-enter flex-col items-center text-accent"
              style={{ left: x, top: y - 34, animationDelay: `${160 + i * 80}ms` }}
            >
              <svg viewBox="0 0 28 28" className="size-11" aria-hidden>
                <Boat />
              </svg>
              <span className="text-xs font-semibold text-ink tabular-nums" aria-hidden>
                {time}
              </span>
            </Link>
          )
        })
      }
    </Afloat>
  )
}

/** Each boat at its hour. One that would be on another moves along, and starts a nearer row where the side ends. */
export function moored(events: CalendarEvent[], v: View) {
  // In a band they share one row, as there's nothing between the two halves.
  if (v.top) {
    const most = v.w - towerOf(v) * 0.6 - 26
    let end = -99
    return events
      .map((event) => {
        end = Math.max(40 + along(parseISO(event.start)) * (most - 40), end + CLEAR)
        return { event, x: end, y: v.horizon }
      })
      .filter((b) => b.x <= v.w - 26)
  }
  const rows = [
    { end: 0, row: 0 },
    { end: 0, row: 0 },
  ]
  // The lighthouse stands on the right, and its shore is half its picture.
  const edge = 26
  const room = Math.max(v.side * 0.9 - towerOf(v) * 0.55 - edge, 0)
  const boats = events.map((event) => {
    const part = along(parseISO(event.start))
    const right = part >= 0.5
    const [from, to] = right ? [v.right + edge, v.right + edge + room] : [edge, v.side - edge]
    const last = rows[right ? 1 : 0]
    let x = Math.max(from + (part * 2 - (right ? 1 : 0)) * (to - from), last.end ? last.end + CLEAR : 0)
    if (x > to) {
      last.row++
      x = from + Math.min((last.row % 2) * 16, to - from)
    }
    last.end = x
    return { event, x, y: v.horizon + last.row * 64 }
  })
  // There may be no more water for the last ones.
  return boats.filter((b) => b.y + 28 < v.h)
}
