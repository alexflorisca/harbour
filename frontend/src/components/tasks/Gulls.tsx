import clsx from 'clsx'
import { Fragment, useEffect, useState } from 'react'
import type { Task } from '../../api'
import { lightAt } from '../../lib/light'
import { Backdrop, Drawing, QUAY, Quay } from '../Backdrop'
import { onRail, todayLine, todaysTasks, type TodayTask } from './today'

/** The rail, across the width of the picture in percent, and down from its top in pixels. */
const FROM = 9
const TO = 68
const RAIL = 72

/** Where each gull flies to, in the same measures, and how big it looks from here. They stay clear of the sun. */
const SKY = [
  [62, 30, 1],
  [70, 14, 0.8],
  [54, 46, 0.9],
  [88, 16, 0.75],
  [46, 20, 0.75],
  [93, 38, 0.65],
  [38, 38, 0.7],
  [55, 10, 0.65],
  [30, 18, 0.6],
  [96, 24, 0.55],
  [22, 32, 0.6],
  [40, 8, 0.5],
]

/**
 * Today's tasks as the gulls show them.
 *
 * `settled` is false while either list is being fetched: a task leaves one before it joins the other, and its gull
 * shouldn't vanish in between.
 *
 * `toBuy` is the shopping list: what's ticked off that is one gull, for the shop.
 *
 * `of` is the list they are on. Another list's gulls are there at once, in the same picture.
 */
export function useGulls({
  of,
  open,
  done = [],
  toBuy,
  settled,
}: {
  of: string | null
  open?: Task[]
  done?: Task[]
  toBuy: string
  settled: boolean
}): TodayTask[] {
  const now = () => ({ of, known: !!open, tasks: todaysTasks(open ?? [], done, toBuy) })
  const [shown, setShown] = useState(now)
  if (shown.of !== of || (open && !shown.known)) setShown(now())
  useEffect(() => {
    if (settled) setShown(now())
  }, [of, open, done, toBuy, settled]) // eslint-disable-line react-hooks/exhaustive-deps
  return shown.tasks
}

/**
 * Today's tasks as gulls on a harbour rail, one each. Ticking a task sends its gull off, and the others stay where
 * they are, until the rail is empty. The line of words above says the same, and is all there is when the picture is
 * `behind` the whole page.
 *
 * With nothing for today the rail is there without gulls, so that every list looks the same and nothing moves between them.
 */
export function Gulls({ of, tasks, behind }: { of: string | null; tasks: TodayTask[]; behind?: boolean }) {
  const line = <p className="animate-enter text-lg font-medium text-ink">{todayLine(tasks)}</p>
  if (behind) return <div className="mb-4">{line}</div>
  const gulls = onRail(tasks)
  // A few sit together at one end; more of them close up, and get smaller once the rail is full.
  const apart = Math.min(8, (TO - FROM - 4) / gulls.length)
  const size = gulls.length > 8 ? 0.85 : 1
  return (
    <div className="mb-4">
      {line}
      <div
        data-light={lightAt(new Date().getHours())}
        className="harbour on-panel harbour-edges relative -mx-4 h-[112px] animate-fade overflow-hidden md:mx-0"
        aria-hidden
      >
        <div className="harbour-haze absolute inset-x-0 top-0 h-[74%]" />
        <div className="harbour-sun absolute top-[34px] left-[80%] size-[26px] -translate-x-1/2 rounded-full" />
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" className="absolute inset-x-0 bottom-[26%] h-6 w-full">
          <path className="harbour-far" d="M0 58C90 24 170 28 260 56S430 90 520 80s170-50 280-44 150 26 200 20v44H0Z" />
        </svg>
        <div className="harbour-sea absolute inset-x-0 bottom-0 h-[26%]" />
        <div className="harbour-glint absolute top-[91px] left-[80%] h-0.5 w-6 -translate-x-1/2 rounded-full opacity-80" />
        <div className="harbour-glint absolute top-[98px] left-[80%] h-0.5 w-4 -translate-x-1/3 rounded-full opacity-50" />
        <svg viewBox="0 0 100 112" preserveAspectRatio="none" className="absolute inset-0 size-full">
          {[12, 36, 60].map((x) => (
            <path key={x} className="harbour-near" d={`M${x} ${RAIL + 5}h1.3v40h-1.3Z`} />
          ))}
          <path className="harbour-tower" d={`M4 ${RAIL}h${TO - 4}v6H4Z`} />
        </svg>
        <Fragment key={of}>
          {gulls.map((g, i) => {
            const [x, y, far] = SKY[i]
            return (
              <svg
                key={g.key}
                viewBox="-16 -16 32 32"
                className="absolute size-8 -translate-1/2 overflow-visible transition-[left,top,scale] duration-[1400ms] ease-in-out"
                style={
                  g.done
                    ? { left: `${x}%`, top: y, scale: far }
                    : { left: `${FROM + (i + 0.5) * apart}%`, top: RAIL - 4 * size, scale: size }
                }
              >
                <Gull away={g.done} />
              </svg>
            )
          })}
        </Fragment>
      </div>
    </div>
  )
}

/** The same behind the whole page, on a wide window: the rail is on the left, and they fly off over it. */
export function GullsBehind({ main, of, tasks }: { main: HTMLElement | null; of: string | null; tasks: TodayTask[] }) {
  const gulls = onRail(tasks)
  return (
    <Backdrop main={main} hills={3} sun={(v) => ({ x: v.right + v.side * 0.62 })}>
      {(v) => {
        const apart = Math.min(100 * v.grow, (v.side * 0.8) / gulls.length)
        // They may stand close, but not on each other.
        const size = Math.min(2 * v.grow, Math.max(0.5, apart / 26))
        return (
          <Drawing>
            <Quay v={v} on="left" />
            <Fragment key={of}>
              {gulls.map((g, i) => {
                const [x, y, far] = SKY[i]
                const to = g.done
                  ? [v.side * (0.1 + x * 0.008), v.horizon - (v.top ? 40 : 60) - (46 - y) * (v.top ? 2 : 7), far * 2]
                  : [v.side * 0.07 + (i + 0.5) * apart, v.horizon + QUAY - 4 * size, size]
                return (
                  <g
                    key={g.key}
                    className="transition-transform duration-[1400ms] ease-in-out"
                    style={{ transform: `translate(${to[0]}px, ${to[1]}px) scale(${to[2]})` }}
                  >
                    <Gull away={g.done} />
                  </g>
                )
              })}
            </Fragment>
          </Drawing>
        )
      }}
    </Backdrop>
  )
}

function Gull({ away }: { away: boolean }) {
  return (
    <>
      <g className={clsx('transition-opacity duration-300', away && 'opacity-0')}>
        <Sitting />
      </g>
      <path
        className={clsx('harbour-gulls transition-opacity duration-300', !away && 'opacity-0')}
        d="M-9 2q5-7 9 0 4-7 9 0"
        fill="none"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </>
  )
}

/** A gull at rest, looking out over the water. Its feet are at 4. */
function Sitting() {
  return (
    <>
      <path className="harbour-gulls" d="M-1-1v5M3-1v5" strokeWidth="1.2" />
      <path className="harbour-gull" strokeWidth=".8" d="M-12-2c4-1 5-6 11-7 2-6 10-6 10 0 0 5-3 9-10 9-4 0-7-1-11-2Z" />
      <path className="harbour-near" d="M-13-3c5-1 7-5 12-5 3 0 4 2 3 4-2 3-9 3-15 1Z" />
      <circle className="harbour-band" cx="5.5" cy="-9.5" r=".9" />
      <path className="harbour-band" d="M8.8-10l4.5 1.5-4.5 1Z" />
    </>
  )
}
