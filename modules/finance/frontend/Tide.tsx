import { CoinPile } from '@/components/Coins'
import { Boat } from '@/components/Scene'

/** The water's surface across 400, `y` down from the top, with a slow swell in it. */
const surface = (y: number, swell: number) => `M0 ${y}q25-${swell} 50 0t50 0 50 0 50 0 50 0 50 0 50 0 50 0V100H0Z`

const FULL = 34
const EMPTY = 84

/**
 * What's left to spend as the tide in the harbour: high on payday, lower as money goes out, with a boat that has come
 * as far across as the month has. The sun is a coin of the account's currency, and the water is read against a pile of
 * coins. The figures beside it say the same.
 */
export function Tide({ left, gone, symbol }: { left: number; gone: number; symbol: string }) {
  const y = EMPTY - (EMPTY - FULL) * Math.min(1, Math.max(0, left))
  // Clear of both edges, where the picture fades and the post stands.
  const x = 8 + 70 * Math.min(1, Math.max(0, gone))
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
