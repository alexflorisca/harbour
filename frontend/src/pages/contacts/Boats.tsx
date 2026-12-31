import { Link } from 'react-router-dom'
import { Afloat, Backdrop, type View } from '../../components/Backdrop'
import { lightAt } from '../../lib/light'
import { contactPage } from '../../lib/people'
import type { Boat } from './near'

/** Where each boat lies, nearest first: percent across, its waterline in pixels down, and how big it looks from here. */
const WATER = [
  [50, 150, 1.12],
  [16, 131, 1],
  [84, 131, 1],
  [35, 100, 0.82],
  [63, 98, 0.82],
]

/**
 * The people there was email with last, each in a boat with their name on its sail: the latest in front, the others
 * further out. A boat opens what the person's row does.
 */
export function Boats({ near }: { near: Boat[] }) {
  return (
    <nav
      aria-label="People you emailed lately"
      data-light={lightAt(new Date().getHours())}
      className="harbour on-panel harbour-edges relative mb-3 -mx-4 h-[172px] animate-fade overflow-hidden md:mx-0"
    >
      <div className="harbour-haze absolute inset-x-0 top-0 h-[88px]" />
      <div className="harbour-sun absolute top-[28px] left-[88%] size-[22px] -translate-x-1/2 rounded-full" />
      <svg viewBox="0 0 1000 100" preserveAspectRatio="none" className="absolute inset-x-0 top-[62px] h-[26px] w-full" aria-hidden>
        <path className="harbour-far" d="M0 50C90 4 170 14 290 46S480 80 610 72s230-52 390-24v52H0Z" />
      </svg>
      <div className="harbour-sea absolute inset-x-0 top-[88px] bottom-0" />
      {near.map((b, i) => {
        const [x, y, size] = WATER[i]
        return (
          <Link
            key={b.person.id}
            to={contactPage(b.person.id)}
            aria-label={b.person.name ?? b.name}
            className="press pointer-events-none absolute h-[76px] w-[84px] -translate-x-1/2 origin-bottom"
            style={{ left: `${x}%`, top: y - 76 + 14, scale: String(size), zIndex: 5 - i }}
          >
            <Sailing name={b.name} />
          </Link>
        )
      })}
    </nav>
  )
}

/** The longest name a sail takes whole. */
const LONGEST = 11

/** A boat's measures: the sail is cut to fit the name, and the hull to fit the sail. */
function shape(name: string) {
  const said = name.length > LONGEST ? `${name.slice(0, LONGEST - 1)}…` : name
  const type = said.length > 8 ? 10.5 : 12
  const sail = Math.max(38, said.length * type * 0.6 + 12)
  const from = -35
  const to = sail - 3
  return { said, type, sail, from, to, width: to - from + 3 }
}

function Sailing({ name }: { name: string }) {
  const { said, type, sail, from, to } = shape(name)
  return (
    <svg viewBox={`${(from + to) / 2 - 42} -56 84 76`} className="size-full overflow-visible" aria-hidden>
      {/* What can be tapped: the boat's own outline, not the box around it, which may lie over another boat. */}
      <path
        className="pointer-events-auto fill-transparent"
        d={`M-4-56C${sail * 0.4}-48 ${sail * 0.95}-27 ${sail + 1} 0H${to}c-4 13-11 18-20 18H${from + 20}c-9 0-16-5-20-18C-26-18-14-34-4-56Z`}
      />
      <path className="harbour-tower" d={`M-2-52C${sail * 0.4}-46 ${sail * 0.92}-27 ${sail}-6H-2Z`} />
      <path className="harbour-disc" d="M-6-46C-14-34-26-18-32-6h26Z" />
      <path className="harbour-gulls" strokeWidth="2" d="M-4-54V0" />
      <text x={sail / 2 - 2} y="-11" textAnchor="middle" fontSize={type} fontWeight="650" className="fill-accent dark:fill-ink">
        {said}
      </text>
      <path className="harbour-band" d={`M${from} 0H${to}c-4 13-11 18-20 18H${from + 20}c-9 0-16-5-20-18Z`} />
      <path className="harbour-tower" opacity=".85" d={`M${from} 0H${to}l-1 3.5H${from + 1}Z`} />
    </svg>
  )
}

/** How far a boat reaches above and below its waterline, before it's sized. */
const ABOVE = 54
const BELOW = 18

/** How big each is where there's room, and the least one behind should be to be read and tapped. */
const SIZE = [2.1, 2, 1.45, 1.4, 1.1]
const LEAST = 0.7

interface Berth {
  /** Whose boat it is, counted from the nearest. */
  i: number
  /** Its middle, its waterline below the horizon, and how big it is. */
  x: number
  down: number
  size: number
}

/**
 * Where the boats lie at the sides of a wide page. The nearest two are in front, one on each side, and the others in a
 * row behind them. None is over another, so every name can be read and every boat tapped. A side too narrow for a second
 * one behind leaves it out: the list has everyone.
 */
export function fleet(names: string[], v: Pick<View, 'h' | 'side' | 'right' | 'horizon' | 'grow'>): Berth[] {
  const sea = v.h - v.horizon
  const widths = names.map((name) => shape(name).width)
  const all = (some: number[], size: (i: number) => number) => some.reduce((sum, i) => sum + widths[i] * size(i), 0)
  const room = Math.min(v.grow, v.side / 270)
  return [0, 1].flatMap((side) => {
    const [front, ...rest] = names.map((_, i) => i).filter((i) => i % 2 === side)
    if (front === undefined) return []
    const behind = all(rest, () => LEAST) <= v.side - 24 ? rest : rest.slice(0, 1)
    const most = (i: number) => Math.max(LEAST, SIZE[i] * room)
    const fit = behind.length ? Math.min(1, (v.side - 24) / all(behind, most)) : 1
    const size = (i: number) => most(i) * fit
    const deepest = Math.max(0, ...behind.map(size)) * BELOW

    const big = Math.min(SIZE[front] * v.grow, (v.side - 12) / widths[front], (sea - 16 - deepest) / (ABOVE + BELOW))
    // Just far enough down for those behind to be clear of its sail.
    const down = Math.min(sea - 12 - big * BELOW, big * ABOVE + deepest + 26)
    const half = (big * widths[front]) / 2
    const x = Math.min(v.side - 6 - half, Math.max(6 + half, v.side * (side ? 0.42 : 0.55)))

    // The first is towards the edge of the page, a little nearer than the second.
    const gap = (v.side - all(behind, size)) / 4
    const start = side ? v.right : 0
    return [
      { i: front, x: start + x, down, size: big },
      ...behind.map((i, n) => {
        const inset = gap + (size(i) * widths[i]) / 2
        const clear = down - big * ABOVE - size(i) * BELOW - 4
        return {
          i,
          x: start + ((n === 0) === !side ? inset : v.side - inset),
          down: Math.max(0, Math.min(n ? 6 : 28, clear)),
          size: size(i),
        }
      }),
    ]
  })
}

/** How they lie across a band: which is where from the left, and how far each is down. The latest is in the middle. */
const ACROSS = [3, 1, 0, 2, 4]
const DOWN = [38, 24, 24, 8, 8]
const IN_BAND = [1.25, 1.1, 1.1, 0.95, 0.95]

/** The same in a band across the top: all in one row, so none is over another. */
export function row(names: string[], w: number): Berth[] {
  const order = ACROSS.filter((i) => i < names.length)
  const widths = names.map((name, i) => shape(name).width * IN_BAND[i])
  const all = widths.reduce((sum, width) => sum + width, 0)
  const fit = Math.min(1, (w - 24 - 6 * names.length) / all)
  const gap = (w - all * fit) / (names.length + 1)
  let from = 0
  return order.map((i) => {
    const x = from + gap + (widths[i] * fit) / 2
    from += gap + widths[i] * fit
    return { i, x, down: DOWN[i], size: IN_BAND[i] * fit }
  })
}

/** The harbour behind the whole page, on a wide window. The boats on it are `BoatsAtSides`, as they can be tapped. */
export function Waters({ main }: { main: HTMLElement | null }) {
  return <Backdrop main={main} hills={1} sun={(v) => ({ x: v.right + v.side * 0.7, y: v.top ? 88 : v.horizon - 96 * v.grow })} />
}

export function BoatsAtSides({ main, near }: { main: HTMLElement | null; near: Boat[] }) {
  return (
    <Afloat main={main} aria-label="People you emailed lately">
      {(v) =>
        (v.top
          ? row(
              near.map((b) => b.name),
              v.w,
            )
          : fleet(
              near.map((b) => b.name),
              v,
            )
        )
          .sort((a, b) => a.i - b.i)
          .map(({ i, x, down, size }) => (
            <Link
              key={near[i].person.id}
              to={contactPage(near[i].person.id)}
              aria-label={near[i].person.name ?? near[i].name}
              className="press boat-behind pointer-events-none absolute h-[76px] w-[84px] origin-[50%_74%]"
              style={{ left: x - 42, top: v.horizon + down - 56, scale: String(size) }}
            >
              <Sailing name={near[i].name} />
            </Link>
          ))
      }
    </Afloat>
  )
}
