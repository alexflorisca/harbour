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
            className="press absolute h-[76px] w-[84px] -translate-x-1/2 origin-bottom"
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

function Sailing({ name }: { name: string }) {
  const said = name.length > LONGEST ? `${name.slice(0, LONGEST - 1)}…` : name
  const type = said.length > 8 ? 10.5 : 12
  // The sail is cut to fit the name, and the hull to fit the sail.
  const sail = Math.max(38, said.length * type * 0.6 + 12)
  const from = -35
  const to = sail - 3
  return (
    <svg viewBox={`${(from + to) / 2 - 42} -56 84 76`} className="size-full overflow-visible" aria-hidden>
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

/** Where each boat lies at the sides of a wide page, nearest first: across, its waterline below the horizon, and how big. */
const AT_SIDES: ((v: View) => [number, number, number])[] = [
  (v) => [v.side * 0.6, 74, 2.1],
  (v) => [v.right + v.side * 0.36, 82, 2],
  (v) => [v.side * 0.22, 28, 1.45],
  (v) => [v.right + v.side * 0.76, 26, 1.4],
  (v) => [v.side * 0.8, 4, 1],
]

/** The harbour behind the whole page, on a wide window. The boats on it are `BoatsAtSides`, as they can be tapped. */
export function Waters({ main }: { main: HTMLElement | null }) {
  return <Backdrop main={main} hills={1} sun={(v) => ({ x: v.right + v.side * 0.7, y: v.horizon - 96 })} />
}

export function BoatsAtSides({ main, near }: { main: HTMLElement | null; near: Boat[] }) {
  return (
    <Afloat main={main} aria-label="People you emailed lately">
      {(v) =>
        near.map((b, i) => {
          // Where there's less room they are smaller and further apart in depth, but a name can still be read.
          const [x, down, size] = AT_SIDES[i](v)
          const room = Math.min(1, v.side / 270)
          return (
            <Link
              key={b.person.id}
              to={contactPage(b.person.id)}
              aria-label={b.person.name ?? b.name}
              className="press boat-behind absolute h-[76px] w-[84px] origin-[50%_74%]"
              style={{ left: x - 42, top: v.horizon + down * (2 - room) - 56, scale: String(Math.max(0.75, size * room)), zIndex: 5 - i }}
            >
              <Sailing name={b.name} />
            </Link>
          )
        })
      }
    </Afloat>
  )
}
