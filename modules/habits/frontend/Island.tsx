import clsx from 'clsx'
import { parseISO } from 'date-fns'
import { Backdrop, Drawing } from '@/components/Backdrop'
import type { Habit } from './api'
import { iso, monday } from './progress'
import { Plant } from './Plant'
import { timesOf } from './times'

/** How much of the picture's width the island takes, and how high it stands above the water. */
const LEFT = 5
const RIGHT = 95
const RISE = 20

/** Height of the ground at `x` percent across. */
const ground = (x: number) => RISE * Math.sin((Math.PI * (x - LEFT)) / (RIGHT - LEFT)) ** 0.7

const coast = Array.from({ length: 31 }, (_, i) => {
  const x = LEFT + ((RIGHT - LEFT) * i) / 30
  return `${x.toFixed(1)} ${(RISE - ground(x)).toFixed(2)}`
}).join('L')

/**
 * How grown a habit's plant is this week, from 0 on Monday to 1 once it has been done as often as aimed for. Each of
 * several times a day counts for its share, so every tick shows.
 */
export function growth(h: Habit, today: string): number {
  const start = iso(monday(parseISO(today)))
  const times = timesOf(h)
  const whole = h.days.filter((day) => day >= start).length
  const partly = Object.entries(h.parts ?? {})
    .filter(([day]) => day >= start)
    .reduce((sum, [, done]) => sum + done.length / times.length, 0)
  return Math.min(1, (whole + partly) / h.per_week)
}

/**
 * The habits as an island, a plant for each. They are seedlings on Monday, grow with every tick and flower as the
 * week's aim comes near, and each stands out once today is done. Decoration: the list says all of it in words.
 */
export function Island({ habits, today }: { habits: Habit[]; today: string }) {
  const apart = Math.min(15, 78 / habits.length)
  const crowded = Math.max(0.45, Math.min(1, 7 / habits.length))
  return (
    <div data-light="dawn" className="harbour relative mx-auto h-36 w-full max-w-2xl animate-fade md:harbour-edges" aria-hidden>
      <div className="harbour-haze absolute inset-x-0 top-0 h-[74%]" />
      <div className="harbour-sea absolute inset-x-0 bottom-0 h-[26%]" />
      {habits.map((h, i) => {
        const x = 50 + (i - (habits.length - 1) / 2) * apart
        return (
          <Plant
            key={h.id}
            kind={i}
            grown={growth(h, today)}
            className={clsx(
              'absolute h-20 origin-bottom -translate-x-1/2 transition-colors duration-700',
              h.days.includes(today) ? 'harbour-grown' : 'harbour-resting',
            )}
            style={{ left: `${x}%`, bottom: `calc(${24 + ground(x)}% - 3px)`, scale: String(crowded) }}
          />
        )
      })}
      <svg viewBox={`0 0 100 ${RISE}`} preserveAspectRatio="none" className="absolute inset-x-0 bottom-[24%] h-[20%] w-full">
        <path className="harbour-near" d={`M${coast}Z`} />
      </svg>
    </div>
  )
}

/** The same island at the side of the page, behind it, on a wide window. */
export function IslandBehind({ main, habits, today }: { main: HTMLElement | null; habits: Habit[]; today: string }) {
  return (
    <Backdrop main={main} hills={1} sun={(v) => ({ x: v.side * 0.5 })}>
      {(v) => {
        const width = v.side * 0.86
        const from = v.right + v.side * 0.07
        const apart = Math.min(74 * v.grow, (width * 0.8) / habits.length)
        // Plants may touch, but not hide each other.
        const size = Math.min(v.grow, Math.max(0.3, apart / 46))
        if (!habits.length) return null
        return (
          <>
            {habits.map((h, i) => {
              const x = width / 2 + (i - (habits.length - 1) / 2) * apart
              return (
                <Plant
                  key={h.id}
                  kind={i}
                  grown={growth(h, today)}
                  className={clsx(
                    'absolute h-[122px] origin-bottom -translate-x-1/2 transition-colors duration-700',
                    h.days.includes(today) ? 'harbour-grown' : 'harbour-resting',
                  )}
                  style={{ left: from + x, bottom: v.h - v.horizon - 22 + 2 * ground((x / width) * 100), scale: String(size) }}
                />
              )
            })}
            <Drawing>
              <svg x={from} y={v.horizon - 20} width={width} height={40} viewBox={`0 0 100 ${RISE}`} preserveAspectRatio="none">
                <path className="harbour-near" d={`M${coast}Z`} />
              </svg>
            </Drawing>
          </>
        )
      }}
    </Backdrop>
  )
}
