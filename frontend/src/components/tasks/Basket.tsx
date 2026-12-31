import clsx from 'clsx'
import type { ReactNode } from 'react'
import { Backdrop, Drawing, QUAY, Quay } from '../Backdrop'

/** What goes in, in order. Drawn around where each stands on the basket's rim. */
const FOOD: ReactNode[] = [
  // Bread
  <path key="0" className="harbour-gull" d="M131 60c-2-12 0-20 7-20s10 8 7 20Z" />,
  // An apple
  <g key="1">
    <path className="cover-bright" d="M108 58a11 11 0 1 1 14 0Z" />
    <path className="harbour-near" d="M114 38c1-6 5-8 9-8-1 5-4 8-9 8Z" />
  </g>,
  // A carrot
  <g key="2">
    <path className="cover-strong" d="M121 60 131 26c2-5 8-3 7 2L133 60Z" />
    <path className="harbour-near" d="M131 27c-3-7 0-11 3-14 2 4 5 7 4 14Z" />
  </g>,
  // Milk
  <g key="3">
    <path className="harbour-gull" d="M92 60V38l4-6v-5h7v5l4 6v22Z" />
    <path className="cover-mid" d="M92 44h15v9H92Z" />
  </g>,
  // A pear
  <g key="4">
    <path className="cover-bright" d="M147 60c-4-7 0-12 3-15 1-5 7-5 8 0 3 3 6 9 2 15Z" />
    <path className="harbour-near" d="M153 41c0-5 3-7 6-7 0 4-2 7-6 7Z" />
  </g>,
]
const MOST = FOOD.length

/** The shopping list's picture, behind its page on a wide window: a basket on the quay that fills as things are `bought`. */
export function BasketBehind({ main, bought }: { main: HTMLElement | null; bought: number }) {
  return (
    <Backdrop main={main} hills={1} sun={(v) => ({ x: v.top ? v.w * 0.62 : v.side * 0.5 })}>
      {(v) => {
        const size = Math.min(v.top ? 1.35 : 2 * v.grow, v.side / 130)
        return (
          <Drawing>
            <Quay v={v} on="right" />
            <g
              data-bought={Math.min(bought, MOST)}
              transform={`translate(${v.right + v.side * 0.52 - 125 * size} ${v.horizon + QUAY - 110 * size}) scale(${size})`}
            >
              <path className="basket-handle" fill="none" strokeWidth="3.5" d="M86 60C88 6 162 6 164 60" />
              {/* From behind the basket, so what isn't bought yet waits inside it, out of sight. */}
              {FOOD.map((thing, i) => (
                <g
                  key={i}
                  className={clsx('transition-[opacity,translate] duration-700 ease-in-out', i >= bought && 'translate-y-6 opacity-0')}
                >
                  {thing}
                </g>
              ))}
              <path className="cover-mid" d="M80 60h90l-9 44a7 7 0 0 1-7 6H96a7 7 0 0 1-7-6Z" />
              <path
                className="harbour-gulls"
                fill="none"
                strokeWidth="1.6"
                opacity=".55"
                d="M84 74h82M86.500 86h77M89 98h72M104 63l5 46M125 63v46M146 63l-5 46"
              />
              <rect className="cover-strong" x="77" y="56" width="96" height="8" rx="4" />
            </g>
          </Drawing>
        )
      }}
    </Backdrop>
  )
}
