import type { ReactNode } from 'react'
import { CoinPile } from './Coins'

export type SceneName =
  'list' | 'letter' | 'beam' | 'sill' | 'island' | 'page' | 'coins' | 'mist' | 'people' | 'shelf' | 'copies' | 'basket' | 'diary' | 'luggage' | 'receipt'

/** The hour each scene is set at: see `.harbour` in index.css. */
const LIGHT: Record<SceneName, 'dawn' | 'day' | 'night'> = {
  list: 'dawn',
  letter: 'dawn',
  beam: 'night',
  sill: 'day',
  island: 'dawn',
  page: 'day',
  coins: 'day',
  mist: 'day',
  people: 'dawn',
  shelf: 'day',
  copies: 'day',
  basket: 'dawn',
  diary: 'night',
  luggage: 'dawn',
  receipt: 'day',
}

/**
 * A small picture for a page with nothing on it: what the page is for (a list, coins, a plant), standing in front of
 * the harbour on Home. Its edges fade into the page, so it is never a box. Always decoration; the words beside it say everything.
 */
export function Scene({ name }: { name: SceneName }) {
  return (
    <div data-light={LIGHT[name]} className="harbour scene relative h-36 w-64 max-w-full" aria-hidden>
      <div className="harbour-sky absolute inset-x-0 top-0 h-[65%]" />
      <div className="harbour-sea absolute inset-x-0 bottom-0 h-[35%]" />
      <svg viewBox="0 0 256 144" className="absolute inset-0 size-full">
        {SCENES[name]}
      </svg>
    </div>
  )
}

/** Where the water starts. */
const SHORE = 94

const Hills = () => <path className="harbour-far" d={`M0 80c24-10 48-9 76 0s54 12 84 8 60-14 96-8v${SHORE - 80}H0Z`} />

function Sun({ x, y, r = 15 }: { x: number; y: number; r?: number }) {
  return (
    <>
      <radialGradient id={`halo-${x}`}>
        <stop offset=".3" stopColor="var(--accent)" stopOpacity=".22" />
        <stop offset="1" stopColor="var(--accent)" stopOpacity="0" />
      </radialGradient>
      <circle fill={`url(#halo-${x})`} cx={x} cy={y} r={r * 3} />
      <circle className="harbour-disc" cx={x} cy={y} r={r} />
    </>
  )
}

/** Light on the water beneath the sun or a lamp. */
function Glints({ x }: { x: number }) {
  return (
    <g className="harbour-glints" strokeWidth="1.75" strokeLinecap="round">
      <path d={`M${x - 11} 106h22`} opacity=".8" />
      <path d={`M${x - 5} 115h17`} opacity=".55" />
      <path d={`M${x - 14} 124h27`} opacity=".3" />
    </g>
  )
}

/** Drawn in 28 by 28, sitting on the water at 21. */
export function Boat() {
  return (
    <>
      <path d="M13 3v16H4.5C8 15 11.5 9.5 13 3Z" fill="currentColor" opacity=".55" />
      <path d="M15 6c3.5 3.5 6 8 7 13h-7Z" fill="currentColor" />
      <path d="M3 21h22c-.8 2.7-2.6 4-5 4H8.5C6 25 4 23.7 3 21Z" fill="currentColor" />
    </>
  )
}

const SCENES: Record<SceneName, ReactNode> = {
  // Everything on the list ticked, as the sun goes down.
  list: (
    <>
      <Sun x={176} y={66} r={13} />
      <Hills />
      <path className="harbour-sea-top" d={`M0 ${SHORE}h256v12H0Z`} />
      <Glints x={186} />
      <g transform="rotate(-4 122 74)">
        <rect className="harbour-tower" x="88" y="30" width="66" height="84" rx="8" />
        {[48, 70, 92].map((y, i) => (
          <g key={y}>
            <circle cx="102" cy={y} r="6.5" className="harbour-disc" />
            <path
              d={`m99 ${y}l2.2 2.4 4-4.6`}
              className="harbour-glints"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
              fill="none"
            />
            <rect className="harbour-far" x="114" y={y - 2} width={[30, 24, 28][i]} height="4" rx="2" />
          </g>
        ))}
      </g>
    </>
  ),
  // A letter, folded into a boat and on its way.
  letter: (
    <>
      <Sun x={176} y={56} r={12} />
      <Hills />
      <Glints x={176} />
      <g transform="translate(96 66)">
        <path className="harbour-near" d="M22 0 6 26h32Z" />
        <path className="harbour-tower" d="M22 0v26H6Z" />
        <path className="harbour-band" d="M0 22h44l-9 14H9Z" />
        <path className="harbour-near" d="M0 22h44L22 36H9Z" />
      </g>
      <g className="harbour-gulls" strokeWidth="1.75" strokeLinecap="round" fill="none">
        <path d="M66 42q5-6 9 0 4-6 9 0" />
        <path d="M92 30q4-4.5 7 0 3-4.5 7 0" />
      </g>
    </>
  ),
  // A light to find things by.
  beam: (
    <>
      <linearGradient id="scene-beam" x1="1" x2="0" y1="0" y2="0">
        <stop stopColor="var(--glow)" stopOpacity=".75" />
        <stop offset="1" stopColor="var(--glow)" stopOpacity="0" />
      </linearGradient>
      <g className="harbour-lamp">
        <circle cx="60" cy="24" r="1.3" />
        <circle cx="98" cy="16" r="1" />
        <circle cx="122" cy="74" r="1" />
        <circle cx="206" cy="30" r="1.3" />
        <circle cx="222" cy="58" r="1" />
      </g>
      <Hills />
      <path fill="url(#scene-beam)" d="M160 37 34 14v50l126-23Z" />
      <path className="harbour-land" d="M106 100c14-10 30-14 52-15s44 5 60 15Z" />
      <path className="harbour-tower" d="M153 46h17l5 42h-27Z" />
      <path className="harbour-band" d="M151 60h21l1.7 13h-24.4Z" />
      <path className="harbour-land" d="M150 43h23v4h-23zM153 31l8.5-7 8.5 7Z" />
      <path className="harbour-lamp" d="M155 31h13v12h-13z" />
      <Glints x={112} />
    </>
  ),
  // A plant on the windowsill, with the water beyond.
  sill: (
    <>
      <Sun x={84} y={50} r={12} />
      <Hills />
      <path className="harbour-tower" d="M24 112h208v7H24Z" />
      <g className="text-accent" fill="currentColor">
        <path d="M133 92c-2-22-1-36 3-52-13 9-18 28-11 52Z" opacity=".75" />
        <path d="M134 92c1-20 9-34 25-42 1 19-6 35-20 43Z" opacity=".5" />
        <path d="M131 93c-5-14-15-22-30-23 2 14 13 23 28 25Z" opacity=".5" />
      </g>
      <path className="harbour-band" d="M116 90h34v5h-34zM118 95h30l-4 17h-22Z" />
    </>
  ),
  // Somewhere for something to grow.
  island: (
    <>
      <Sun x={168} y={52} r={12} />
      <Hills />
      <path className="harbour-near" d="M58 104c18-16 42-22 70-22s52 6 70 22Z" />
      <g className="text-accent" fill="currentColor">
        <path d="M127 84V66h2.5v18Z" />
        <path d="M128 70c-1-9-7-14-17-14 0 10 7 15 17 14Z" />
        <path d="M128.5 66c0-9 6-15 16-16 1 10-6 16-16 16Z" opacity=".6" />
      </g>
    </>
  ),
  // An open notebook and a pencil, ready to start.
  page: (
    <>
      <Sun x={92} y={38} r={12} />
      <Hills />
      <Glints x={48} />
      <path className="harbour-near" d="M70 62q30-9 58 3 28-12 58-3v53q-30-8-58 3-28-11-58-3Z" />
      <path className="harbour-tower" d="M75 58q28-8 53 4v51q-25-11-53-4ZM181 58q-28-8-53 4v51q25-11 53-4Z" />
      <g className="harbour-page-lines" strokeWidth="2.5" strokeLinecap="round" fill="none">
        <path d="M84 70q17-3 34 3M84 81q17-3 34 3M84 92q12-2 22 0M138 73q17-6 34-3" />
      </g>
      <g transform="translate(150 92) rotate(-42)">
        <path className="harbour-tower" d="M0 0l9-4v8Z" />
        <path className="harbour-band" d="M0 0l3.5-1.6v3.200ZM9-4h40v8H9Z" />
        <path className="harbour-near" d="M49-4h6a3 3 0 0 1 3 3v2a3 3 0 0 1-3 3h-6Z" />
      </g>
    </>
  ),
  // Coins on the quay, and a boat ready to go.
  coins: (
    <>
      <Sun x={92} y={44} r={13} />
      <Hills />
      <Glints x={78} />
      <CoinPile x={172} y={92} count={5} />
      <CoinPile x={196} y={92} count={3} />
      <path className="harbour-band" d="M150 92h106v6H150Z" />
      <path className="harbour-near" d="M158 98h5v20h-5zM184 98h5v20h-5zM210 98h5v20h-5zM236 98h5v20h-5z" />
      <g className="text-accent" transform="translate(100 66) scale(1.3)">
        <Boat />
      </g>
    </>
  ),
  // Three people, for a page of them.
  people: (
    <>
      <Sun x={184} y={48} r={11} />
      <Hills />
      <Glints x={190} />
      <g transform="translate(116 0)">
        <circle className="harbour-near" cx="-24" cy="60" r="9" />
        <path className="harbour-near" d="M-41 104V89c0-10 7-16 17-16s17 6 17 16v15Z" />
        <circle className="harbour-near" cx="24" cy="60" r="9" />
        <path className="harbour-near" d="M7 104V89c0-10 7-16 17-16s17 6 17 16v15Z" />
        <circle className="harbour-disc" cx="0" cy="50" r="11" />
        <path className="harbour-band" d="M-20 108V84c0-11 8-18 20-18s20 7 20 18v24Z" />
      </g>
    </>
  ),
  // Packed and waiting on the quay.
  luggage: (
    <>
      <Sun x={70} y={46} r={11} />
      <Hills />
      <Glints x={66} />
      <g transform="translate(132 0)">
        <path className="harbour-near" d="M-13 52V43a5 5 0 0 1 5-5H8a5 5 0 0 1 5 5v9H8v-9H-8v9Z" />
        <rect className="harbour-band" x="-34" y="50" width="68" height="54" rx="7" />
        <path className="harbour-near" d="M-22 50h7v54h-7zM15 50h7v54h-7z" />
        <rect className="harbour-disc" x="-7" y="66" width="14" height="12" rx="2" />
        <path className="harbour-tower" d="M-25 104h10v4h-10zM15 104h10v4H15z" />
      </g>
    </>
  ),
  // A till receipt, torn off at the foot.
  receipt: (
    <>
      <Sun x={84} y={44} r={12} />
      <Hills />
      <Glints x={76} />
      <g transform="rotate(4 134 74)">
        <path className="harbour-tower" d="M106 26h56v88l-7-5-7 5-7-5-7 5-7-5-7 5-7-5-7 5Z" />
        <g className="harbour-page-lines" strokeWidth="3" strokeLinecap="round">
          <path d="M123 38h22M115 52h20M147 52h6M115 62h15M147 62h6M115 72h22M147 72h6" />
        </g>
        <path className="harbour-disc" d="M114 84h40a3 3 0 0 1 0 8h-40a3 3 0 0 1 0-8Z" />
      </g>
    </>
  ),
  // Everything in its place.
  shelf: (
    <>
      <Sun x={186} y={44} r={11} />
      <Hills />
      <path className="harbour-tower" d="M56 108h144v7H56Z" />
      <path className="harbour-band" d="M74 56h13v52H74zM126 62h12v46h-12z" />
      <path className="harbour-near" d="M89 64h10v44H89zM140 54h14v54h-14z" />
      <path className="harbour-disc" d="M101 50h14v58h-14z" />
      <path className="harbour-tower" d="M77 64h7v4h-7zM104 60h8v4h-8zM143 64h8v4h-8zM129 70h6v3h-6z" />
      <path className="harbour-disc" d="m160 64 11-3 12 46-11 3Z" transform="translate(-2 -2)" />
    </>
  ),
  // The same page twice.
  copies: (
    <>
      <Sun x={74} y={50} r={11} />
      <Hills />
      <Glints x={70} />
      <g transform="rotate(7 150 76)">
        <rect className="harbour-near" x="122" y="36" width="54" height="72" rx="7" />
      </g>
      <g transform="rotate(-4 122 78)">
        <rect className="harbour-tower" x="96" y="40" width="54" height="72" rx="7" />
        <g className="harbour-page-lines" strokeWidth="3.500" strokeLinecap="round">
          <path d="M106 56h22M106 68h34M106 79h34M106 90h26" />
        </g>
      </g>
    </>
  ),
  // A basket with nothing in it.
  basket: (
    <>
      <Sun x={176} y={56} r={12} />
      <Hills />
      <Glints x={182} />
      <path className="harbour-near" d="M98 58h54l-6 52h-42Z" />
      <g className="harbour-page-lines" strokeWidth="2.5" strokeLinecap="round">
        <path d="m112 70 3 32M125 70v32M138 70l-3 32" />
      </g>
      <ellipse className="harbour-band" cx="125" cy="58" rx="29" ry="7" />
      <ellipse className="harbour-tower" cx="125" cy="58" rx="23" ry="4" />
    </>
  ),
  // A journal, closed and strapped shut for the night.
  diary: (
    <>
      <g className="harbour-lamp">
        <circle cx="54" cy="30" r="1.3" />
        <circle cx="84" cy="18" r="1" />
        <circle cx="206" cy="48" r="1.2" />
        <circle cx="222" cy="24" r="1" />
      </g>
      <path className="harbour-moon" d="M190 22a13 13 0 1 0 9 22 11 11 0 0 1-9-22Z" />
      <Hills />
      <Glints x={192} />
      <g transform="rotate(-6 124 78)">
        <path className="harbour-lamp" d="M104 38h50a4 4 0 0 1 4 4v72h-54Z" />
        <rect className="harbour-disc" x="94" y="34" width="58" height="78" rx="6" />
        <path className="harbour-band" d="M100 34h5v78h-5a6 6 0 0 1-6-6V40a6 6 0 0 1 6-6Z" />
        <path className="harbour-band" d="M94 68h64v9H94z" />
        <rect className="harbour-lamp" x="136" y="65" width="11" height="15" rx="3" />
        <circle className="harbour-band" cx="141.5" cy="72.5" r="2" />
        <path className="harbour-band" d="M118 112h7v14l-3.5-3.5-3.5 3.5Z" />
      </g>
    </>
  ),
  // Out of sight for now, but still there.
  mist: (
    <>
      <Hills />
      <g className="text-accent" opacity=".7" transform="translate(110 66) scale(1.3)">
        <Boat />
      </g>
      <g className="harbour-mist" strokeLinecap="round">
        <path d="M58 82h82" strokeWidth="9" opacity=".75" />
        <path d="M104 98h96" strokeWidth="10" opacity=".85" />
        <path d="M44 113h84" strokeWidth="8" opacity=".6" />
        <path d="M150 68h54" strokeWidth="7" opacity=".55" />
      </g>
    </>
  ),
}
