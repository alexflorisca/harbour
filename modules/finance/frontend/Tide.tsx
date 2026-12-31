import { parseISO } from 'date-fns'
import { useId } from 'react'
import { Backdrop, Drawing, type View } from '@/components/Backdrop'
import { CoinPile } from '@/components/Coins'
import { Boat } from '@/components/Scene'
import type { Overview } from './api'
import { symbol } from './format'

/** The water's surface across 400, `y` down from the top, with a slow swell in it. */
const surface = (y: number, swell: number) => `M0 ${y}q25-${swell} 50 0t50 0 50 0 50 0 50 0 50 0 50 0 50 0V100H0Z`

interface Level {
  /** The share of the month's spending money that is left. */
  left: number
  /** How far through the month today is. */
  gone: number
  symbol: string
}

/** What the tide shows, or nothing when there's no saying what is left. */
export function tideOf(o: Overview): Level | undefined {
  if (!o.has_data || (o.basis !== 'balance' && o.income <= 0)) return
  const [from, to, today] = [o.start, o.end, o.today].map((d) => parseISO(d).getTime())
  return { left: o.left / Math.max(o.left + o.spent, 1), gone: (today - from) / Math.max(to - from, 1), symbol: symbol(o.currency) }
}

const part = (n: number) => Math.min(1, Math.max(0, n))

const FULL = 34
const EMPTY = 84

/**
 * What's left to spend as the tide in the harbour: high on payday, lower as money goes out, with a boat that has come
 * as far across as the month has. The sun is a coin of the account's currency, and the water is read against a pile of
 * coins. The figures beside it say the same.
 */
export function Tide({ left, gone, symbol }: Level) {
  const y = EMPTY - (EMPTY - FULL) * part(left)
  // Clear of both edges, where the picture fades and the post stands.
  const x = 8 + 70 * part(gone)
  return (
    <div data-light="dawn" className="harbour on-panel relative -mx-4 mt-1 h-28 overflow-hidden" aria-hidden>
      <div className="harbour-haze absolute inset-0" />
      <svg viewBox="0 0 40 112" className="absolute inset-y-0 right-[24%] h-full w-10">
        <circle className="harbour-disc" cx="20" cy="22" r="13" />
        <circle className="harbour-coin-rim" cx="20" cy="22" r="10.5" fill="none" strokeWidth="1" />
        <text
          className="harbour-coin-mark"
          x="20"
          y="22.5"
          fontSize={symbol.length > 1 ? 8 : 13}
          fontWeight="700"
          textAnchor="middle"
          dominantBaseline="central"
        >
          {symbol}
        </text>
      </svg>
      <svg viewBox="0 0 40 112" className="absolute inset-y-0 right-3 h-full w-10">
        <CoinPile x={20} y={112} count={13} />
      </svg>
      <svg viewBox="0 0 400 100" preserveAspectRatio="none" className="absolute inset-0 size-full">
        <path className="harbour-tide-far" d={surface(y - 2, 5)} />
        <path className="harbour-tide" d={surface(y + 2, 4)} opacity=".85" />
      </svg>
      <div className="absolute inset-x-0 bottom-0 bg-linear-to-b from-transparent to-panel" style={{ height: `${100 - y}%` }} />
      <svg
        viewBox="0 0 28 28"
        className="absolute size-8 -translate-x-1/2 text-accent"
        style={{ left: `${x}%`, top: `calc(${y}% - 1.6rem)` }}
      >
        <Boat />
      </svg>
    </div>
  )
}

/** Where the coin hangs in the sky. A band is low, and high water mustn't reach it. */
const coinAt = (v: View) => ({ x: v.right + v.side * 0.6, y: v.top ? 92 : v.horizon - 150 * v.grow })

/** The same behind the whole page, on a wide window. The boat skips the middle, which the figures are in. */
export function TideBehind({ main, level }: { main: HTMLElement | null; level?: Level }) {
  const id = useId()
  const gone = part(level?.gone ?? 0)
  return (
    <Backdrop
      main={main}
      horizon={level ? 0.9 - 0.42 * part(level.left) : 0.8}
      sun={(v) => ({ ...coinAt(v), size: 88 })}
      behind={(v) =>
        level && (
          <Drawing>
            <g opacity=".6" transform={`translate(${coinAt(v).x} ${coinAt(v).y}) scale(${v.grow})`}>
              <circle className="harbour-coin-rim" r="36" fill="none" strokeWidth="2.5" />
              <text
                className="harbour-coin-mark"
                y="2"
                fontSize={level.symbol.length > 1 ? 24 : 42}
                fontWeight="700"
                textAnchor="middle"
                dominantBaseline="central"
              >
                {level.symbol}
              </text>
            </g>
          </Drawing>
        )
      }
      water={(v) => (
        <Drawing>
          <linearGradient id={id} x2="0" y2="1">
            <stop className="backdrop-tide-top" />
            <stop offset="1" className="backdrop-tide-foot" />
          </linearGradient>
          <path className="backdrop-tide-far" d={waves(v.w, v.h, v.horizon - 4, 14)} />
          <path fill={`url(#${id})`} d={waves(v.w, v.h, v.horizon + 4, 10)} />
        </Drawing>
      )}
    >
      {(v) => {
        const x = gone < 0.5 ? v.side * (0.12 + gone * 1.5) : v.right + v.side * (0.13 + (gone - 0.5) * 1.5)
        return (
          level && (
            <svg viewBox="0 0 28 28" className="absolute size-19 origin-[50%_74%] -translate-x-1/2 text-accent" style={{ left: x, top: v.horizon - 56, scale: String(v.grow) }}>
              <Boat />
            </svg>
          )
        )
      }}
    </Backdrop>
  )
}

/** Water across the page from `y` down, with a slow swell. */
function waves(w: number, h: number, y: number, swell: number) {
  return `M0 ${y}${`q40-${swell} 80 0t80 0`.repeat(Math.ceil(w / 160))}V${h}H0Z`
}
