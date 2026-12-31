import type { ReactNode } from 'react'
import { Boat } from '../../components/Scene'

/* The four tones every drawing is made of (index.css). */
const strong = 'cover-strong'
const mid = 'cover-mid'
const light = 'cover-light'
const bright = 'cover-bright'

const box = (x: number, y: number, w: number, h: number, tone: string, rx = 0) => (
  <rect x={x} y={y} width={w} height={h} rx={rx} className={tone} />
)
const dot = (cx: number, cy: number, r: number, tone: string) => <circle cx={cx} cy={cy} r={r} className={tone} />
const shape = (d: string, tone: string) => <path d={d} className={tone} />
const line = (d: string, width = 2) => (
  <path d={d} className="cover-line" fill="none" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />
)
/** Lines of writing, each [x, y, width]. */
const writing = (...rows: [number, number, number][]) => rows.map(([x, y, w]) => <g key={`${x} ${y}`}>{box(x, y, w, 2.4, mid, 1.2)}</g>)

/**
 * What can stand on a notebook's cover. Each is drawn around x 0, standing on y 0, about 50 across and 50 tall.
 * The names are chosen from in backend/app/notebook_covers.py, which must list the same ones.
 */
export const DRAWINGS: Record<string, ReactNode> = {
  page: (
    <>
      {shape('M-28-32q14-5 28 2 14-7 28-2V-3Q14-8 0-1-14-8-28-3Z', mid)}
      {shape('M-25-35q13-4 24 3v29q-11-7-24-3ZM25-35q-13-4-24 3v29q11-7 24-3Z', light)}
      {line('M-20-27q8-2 14 1M-20-20q8-2 14 1M-20-13q6-1.5 11 .5M6-26q7-3 14-1', 1.6)}
    </>
  ),
  house: (
    <>
      {box(9, -44, 7, 14, strong)}
      {box(-20, -27, 40, 27, light)}
      {shape('M-27-25 0-49l27 24Z', strong)}
      {box(-5, -16, 10, 16, mid, 1)}
      {box(-16, -20, 8, 8, bright, 1)}
      {box(8, -20, 8, 8, bright, 1)}
    </>
  ),
  key: (
    <g transform="rotate(-35 0 -24)">
      {shape('M-14-36a12 12 0 1 0 0 24 12 12 0 0 0 0-24Zm0 7.5a4.5 4.5 0 1 1 0 9 4.5 4.5 0 0 1 0-9Z', strong)}
      {shape('M-3-27h31v6h-4v7h-5v-7h-5v5h-5v-5H-3Z', strong)}
    </g>
  ),
  car: (
    <>
      {shape('M-16-19c3-9 6-13 12-13H7c6 0 10 6 14 13Z', mid)}
      {shape('M-12-20c2-6 4-9 8-9h2v9ZM1-29h5c4 0 7 4 10 9H1Z', light)}
      {shape('M-29-6v-8c0-4 3-6 8-6h42c6 0 9 4 9 9v5Z', strong)}
      {[-16, 17].map((x) => (
        <g key={x}>
          {dot(x, -6, 6, mid)}
          {dot(x, -6, 2.6, light)}
        </g>
      ))}
      {box(26, -15, 4, 4, bright, 2)}
    </>
  ),
  suitcase: (
    <>
      {line('M-7-36v-9H7v9', 3)}
      {box(-23, -36, 46, 34, strong, 5)}
      {box(-14, -36, 4, 34, mid)}
      {box(10, -36, 4, 34, mid)}
      {box(-5, -24, 10, 8, light, 1.5)}
      {box(-17, -2, 6, 3, mid, 1)}
      {box(11, -2, 6, 3, mid, 1)}
    </>
  ),
  plane: (
    <g transform="rotate(-14 0 -28)">
      {shape('M-6-30-18-48h7l17 18ZM-6-24-16-6h7L8-24Z', mid)}
      {shape('M-26-29-31-41h6l7 10H16c8 0 14 3 14 5s-6 5-14 5h-34c-5 0-8-4-8-8Z', strong)}
      {[-8, 0, 8].map((x) => (
        <g key={x}>{dot(x, -27, 1.7, light)}</g>
      ))}
    </g>
  ),
  mountain: (
    <>
      {shape('M-6 0 14-36 34 0Z', mid)}
      {shape('M-34 0-10-48 14 0Z', strong)}
      {shape('m-10-48 8.5 17-5-3-4 5-4-5-4.5 4Z', light)}
    </>
  ),
  pot: (
    <>
      {line('M-7-42q-4-4 0-8M5-42q-4-4 0-8', 2)}
      {box(-29, -24, 58, 5, mid, 2.5)}
      {shape('M-21-29h42V-9c0 6-4 9-9 9h-24c-5 0-9-3-9-9Z', strong)}
      {shape('M-23-30c0-6 11-8 23-8s23 2 23 8Z', mid)}
      {box(-3, -42, 6, 5, strong, 2)}
    </>
  ),
  food: (
    <>
      {dot(-9, -26, 9, bright)}
      {dot(7, -27, 10, mid)}
      {shape('M-3-28c0-9 4-15 11-17 2 8-1 15-7 18Z', strong)}
      {shape('M-27-24h54C27-9 18-2 9-2H-9c-9 0-18-7-18-22Z', light)}
      {box(-28, -26, 56, 4, strong, 2)}
      {box(-10, -3, 20, 3, mid, 1)}
    </>
  ),
  drink: (
    <>
      {line('M4-36 11-52h7', 2.5)}
      {shape('M-16-40h32L12-3c0 2-2 3-4 3H-8c-2 0-4-1-4-3Z', light)}
      {shape('M-14.5-29h29L12-3c0 2-2 3-4 3H-8c-2 0-4-1-4-3Z', strong)}
      {dot(-4, -20, 3.5, mid)}
      {dot(5, -12, 3, mid)}
      {dot(16, -40, 7, bright)}
      {dot(16, -40, 4.5, light)}
    </>
  ),
  money: (
    <>
      {[0, 1, 2, 3, 4].map((n) => (
        <g key={n}>{box(-25 + [0, 1.5, -1, 1, 0][n], -6 - n * 6.5, 24, 5.5, n % 2 ? mid : strong, 2.7)}</g>
      ))}
      {[0, 1].map((n) => (
        <g key={n}>{box(2 + n, -6 - n * 6.5, 24, 5.5, n % 2 ? mid : strong, 2.7)}</g>
      ))}
      {dot(14, -29, 12, bright)}
      {dot(14, -29, 8.5, light)}
      {dot(14, -29, 5, bright)}
    </>
  ),
  chart: (
    <>
      {box(-24, -16, 10, 16, mid, 1.5)}
      {box(-10, -26, 10, 26, mid, 1.5)}
      {box(4, -22, 10, 22, mid, 1.5)}
      {box(18, -38, 10, 38, strong, 1.5)}
      {line('M-20-26-5-38 9-32 23-48', 2.5)}
      {dot(23, -48, 3.5, bright)}
    </>
  ),
  receipt: (
    <>
      {shape('M-17-50h34V0l-5.7-4L5.7 0 0-4l-5.7 4-5.6-4L-17 0Z', light)}
      {writing([-11, -42, 14], [-11, -33, 22], [-11, -27, 18], [-11, -21, 22])}
      {box(-11, -13, 22, 4, strong, 1.5)}
    </>
  ),
  gift: (
    <>
      {box(-20, -24, 40, 24, light, 2)}
      {box(-24, -33, 48, 10, strong, 2)}
      {box(-4, -33, 8, 33, mid)}
      {shape('M0-33c-3-10-9-15-14-13-5 3-1 11 14 13ZM0-33c3-10 9-15 14-13 5 3 1 11-14 13Z', bright)}
    </>
  ),
  heart: (
    <>
      {shape('M0-2C-22-16-28-26-26-36c3-12 19-13 26-2 7-11 23-10 26 2 2 10-4 20-26 34Z', strong)}
      {line('M-20-24h10l5-9 7 17 5-8h12', 2.5)}
    </>
  ),
  stones: (
    <>
      {shape('M0-32c-2-10 3-17 12-19 2 9-2 17-12 19Z', bright)}
      <ellipse cx="0" cy="-28" rx="10" ry="5" className={light} />
      <ellipse cx="1" cy="-18" rx="17" ry="6.5" className={mid} />
      <ellipse cx="0" cy="-6" rx="25" ry="7" className={strong} />
    </>
  ),
  plant: (
    <>
      {shape('M-1-20c-3-16-2-25 3-33 7 11 7 22 1 33Z', strong)}
      {shape('M-2-20c-6-12-14-17-23-17 1 11 11 18 22 19ZM4-20c3-13 10-20 20-22 1 12-7 21-18 23Z', mid)}
      {shape('M-14-20h28l-4 18c0 1-1 2-3 2H-7c-2 0-3-1-3-2Z', light)}
      {box(-16, -23, 32, 6, strong, 1.5)}
    </>
  ),
  tree: (
    <>
      {box(-14, -18, 5, 18, strong)}
      {box(12, -12, 4, 12, strong)}
      {dot(-12, -32, 16, mid)}
      {dot(-17, -36, 6, light)}
      {shape('m14-42 12 18h-5l7 14H0l7-14H2Z', strong)}
    </>
  ),
  books: (
    <>
      {box(-24, -10, 48, 10, strong, 2)}
      {box(-20, -8, 44, 6, light)}
      {box(-20, -20, 42, 10, mid, 2)}
      {box(-20, -18, 38, 6, light)}
      <g transform="rotate(-12 0 -24)">
        {box(-17, -34, 38, 10, bright, 2)}
        {box(-17, -32, 34, 6, light)}
      </g>
    </>
  ),
  pencil: (
    <>
      <g transform="rotate(-6 -6 -24)">
        {box(-26, -46, 36, 46, light, 3)}
        {writing([-20, -38, 22], [-20, -31, 18], [-20, -24, 22], [-20, -17, 12])}
      </g>
      <g transform="translate(-2 -4) rotate(-58)">
        {shape('m0 0 10-4v8Z', light)}
        {shape('m0 0 4-1.6v3.2Z', strong)}
        {box(10, -4, 34, 8, strong)}
        {box(42, -4, 7, 8, mid, 2)}
      </g>
    </>
  ),
  quill: (
    <>
      {shape('M-6-8C-8-30 4-48 25-52 24-30 14-14-4-8Z', light)}
      {shape('M25-52C10-42 0-26-6-8 9-15 23-30 25-52Z', mid)}
      {line('M-12 0Q-4-26 20-46', 1.8)}
      {shape('M-26-12h20l3 9c0 2-1 3-3 3h-20c-2 0-3-1-3-3Z', strong)}
      {box(-23, -17, 14, 6, mid, 1)}
    </>
  ),
  laptop: (
    <>
      {box(-23, -38, 46, 32, strong, 3)}
      {box(-20, -35, 40, 26, light, 1)}
      {shape('M-31-6h62l-3 5c0 .6-1 1-2 1h-52c-1 0-2-.4-2-1Z', mid)}
      {box(-15, -30, 14, 16, bright, 1.5)}
      {writing([3, -29, 12], [3, -23, 9], [3, -17, 12])}
    </>
  ),
  code: (
    <>
      {box(-27, -44, 54, 42, light, 4)}
      {shape('M-27-34v-6c0-2 2-4 4-4h46c2 0 4 2 4 4v6Z', strong)}
      {[-21, -15, -9].map((x) => (
        <g key={x}>{dot(x, -39, 1.7, light)}</g>
      ))}
      {line('m-9-25-7 7 7 7M9-25l7 7-7 7M3-27-3-9', 2.5)}
    </>
  ),
  robot: (
    <>
      {box(-1.5, -52, 3, 9, mid)}
      {dot(0, -52, 3.5, bright)}
      {box(-27, -32, 5, 12, mid, 2)}
      {box(22, -32, 5, 12, mid, 2)}
      {box(-21, -44, 42, 33, strong, 8)}
      {box(-15, -37, 30, 19, light, 6)}
      {dot(-6.5, -28, 3, strong)}
      {dot(6.5, -28, 3, strong)}
      {shape('M-14-9h28c4 0 6 4 6 9h-40c0-5 2-9 6-9Z', mid)}
    </>
  ),
  briefcase: (
    <>
      {line('M-8-36v-7H8v7', 3)}
      {box(-27, -36, 54, 34, strong, 4)}
      {shape('M-27-32c0-2 2-4 4-4h46c2 0 4 2 4 4v9Q0-13-27-23Z', mid)}
      {box(-4, -22, 8, 8, light, 1.5)}
    </>
  ),
  people: (
    <>
      {dot(-17, -30, 7, mid)}
      {shape('M-30 0v-8c0-8 5-12 13-12S-4-16-4-8v8Z', mid)}
      {dot(17, -30, 7, mid)}
      {shape('M4 0v-8c0-8 5-12 13-12S30-16 30-8v8Z', mid)}
      {dot(0, -37, 8.5, bright)}
      {shape('M-15 0v-10c0-9 6-14 15-14s15 5 15 14V0Z', strong)}
    </>
  ),
  card: (
    <>
      <g transform="rotate(9 0 -20)">{box(-24, -38, 50, 31, mid, 3)}</g>
      <g transform="rotate(-5 0 -18)">
        {box(-28, -34, 52, 32, light, 3)}
        {dot(-17, -22, 6, strong)}
        {writing([-6, -26, 24], [-6, -20, 17], [-22, -10, 32])}
      </g>
    </>
  ),
  pictures: (
    <>
      <g transform="rotate(8 10 -26)">
        {box(-4, -50, 30, 36, light, 2)}
        {box(-1, -47, 24, 24, mid)}
        {dot(11, -35, 6, bright)}
      </g>
      <g transform="rotate(-7 -10 -20)">
        {box(-28, -38, 34, 38, light, 2)}
        {box(-25, -35, 28, 26, bright)}
        {shape('m-25-9v-6l9-10 8 8 5-5 6 6v7Z', strong)}
        {dot(-4, -29, 3, light)}
      </g>
    </>
  ),
  camera: (
    <>
      {shape('m-10-37 3-7H7l3 7Z', mid)}
      {box(-28, -38, 56, 36, strong, 5)}
      {dot(0, -20, 13, light)}
      {dot(0, -20, 8.5, mid)}
      {dot(-3, -23, 2.5, light)}
      {box(17, -33, 7, 4, light, 1.5)}
    </>
  ),
  film: (
    <>
      {box(-27, -28, 54, 28, strong, 3)}
      <g transform="rotate(-9 -27 -30)">
        {box(-27, -39, 54, 9, light, 1.5)}
        {shape('m-22-39h9l-5 9h-9ZM-4-39h9l-5 9h-9ZM14-39h9l-5 9H9Z', strong)}
      </g>
      {shape('M-6-22v16L9-14Z', light)}
    </>
  ),
  bulb: (
    <>
      {line('M-28-32h-4M28-32h4M-20-50l-3-3M20-50l3-3', 2.5)}
      {shape('M0-54c-12 0-20 9-20 19 0 9 6 12 9 20h22c3-8 9-11 9-20 0-10-8-19-20-19Z', bright)}
      {line('M-5-16-7-30l7 5 7-5-2 14', 2)}
      {box(-9, -14, 18, 5, strong, 2)}
      {box(-7, -8, 14, 4, mid, 2)}
      {box(-4, -3, 8, 3, strong, 1.5)}
    </>
  ),
  cap: (
    <>
      {shape('M-16-27v14c0 6 7 9 16 9s16-3 16-9v-14Z', mid)}
      {shape('M0-46 31-31 0-16-31-31Z', strong)}
      {line('M0-31 24-27v14', 2)}
      {shape('m21-14h6l1.5 10h-9Z', bright)}
    </>
  ),
  star: (
    <>
      {shape('m0-50 7.5 15.5 17 2.3L12-20.5l3 17L0-11.5l-15 8 3-17-12.5-11.7 17-2.3Z', bright)}
      {shape('m0-50 7.5 15.5 17 2.3L0-11.5Z', strong)}
      {dot(-27, -44, 2.5, light)}
      {dot(27, -47, 2, light)}
    </>
  ),
  ticket: (
    <>
      <g transform="rotate(-10 0 -22)">
        {shape('M-29-37h58v9a6 6 0 0 0 0 12v9h-58v-9a6 6 0 0 0 0-12Z', strong)}
        {[-33, -26, -19, -12].map((y) => (
          <g key={y}>{box(11, y, 2, 4, light, 1)}</g>
        ))}
        {line('m-18-14 14-16', 2.5)}
        {dot(-17, -28, 3.5, light)}
        {dot(-5, -16, 3.5, light)}
      </g>
    </>
  ),
  letter: (
    <>
      {box(-27, -38, 54, 36, light, 3)}
      {shape('M-27-35c0-2 1-3 3-3h48c2 0 3 1 3 3L0-16Z', mid)}
      {line('M-26-4-8-21M26-4 8-21', 1.6)}
      {dot(0, -17, 5, strong)}
    </>
  ),
  flask: (
    <>
      {shape('M-7-48H7v16L22-5c1 3-1 5-4 5h-36c-3 0-5-2-4-5L-7-32Z', light)}
      {shape('M-13-22h26L22-5c1 3-1 5-4 5h-36c-3 0-5-2-4-5Z', strong)}
      {box(-10, -51, 20, 5, mid, 2)}
      {dot(-5, -10, 3.5, light)}
      {dot(6, -15, 2.5, light)}
    </>
  ),
  music: (
    <>
      {shape('M-12-44 20-51v10l-32 7Z', strong)}
      {box(-15, -44, 4, 37, strong)}
      {box(17, -50, 4, 37, strong)}
      <ellipse cx="-18" cy="-6" rx="8" ry="6" className={bright} />
      <ellipse cx="14" cy="-12" rx="8" ry="6" className={bright} />
    </>
  ),
  ball: (
    <>
      {dot(0, -23, 23, light)}
      {shape('m0-33 10 7-4 11H-6l-4-11Z', strong)}
      {shape('M-5-45.5h10L0-40ZM21-32l2 10-7-3ZM-21-32l-2 10 7-3ZM13-4 6-6l8-6ZM-13-4l7-2-8-6Z', strong)}
      {line('M0-33v-7M10-26l6 1M6-15l1 9M-6-15l-1 9M-10-26l-6 1', 1.5)}
    </>
  ),
  teddy: (
    <>
      {dot(-13, -45, 6.5, strong)}
      {dot(13, -45, 6.5, strong)}
      {dot(-15, -13, 6.5, mid)}
      {dot(15, -13, 6.5, mid)}
      <ellipse cx="0" cy="-12" rx="15" ry="13" className={strong} />
      <ellipse cx="0" cy="-11" rx="8.5" ry="8" className={light} />
      {dot(0, -34, 15, mid)}
      <ellipse cx="0" cy="-29" rx="7" ry="5.5" className={light} />
      {dot(-6, -37, 1.8, strong)}
      {dot(6, -37, 1.8, strong)}
      {dot(0, -31, 2, strong)}
    </>
  ),
  paw: (
    <>
      {shape('M0-26c9 0 18 10 18 18 0 6-5 8-9 7-6-2-12-2-18 0-4 1-9-1-9-7 0-8 9-18 18-18Z', strong)}
      <ellipse cx="-21" cy="-28" rx="5.5" ry="7.5" className={bright} />
      <ellipse cx="21" cy="-28" rx="5.5" ry="7.5" className={bright} />
      <ellipse cx="-8" cy="-40" rx="6" ry="8.5" className={bright} />
      <ellipse cx="8" cy="-40" rx="6" ry="8.5" className={bright} />
    </>
  ),
  tools: (
    <>
      <g transform="rotate(38 0 -24)">
        {box(-3.5, -38, 7, 42, mid, 2)}
        {shape('M-14-50H9c5 0 8 4 9 9H-14Z', strong)}
      </g>
      <g transform="rotate(-38 0 -24)">
        {shape('M-4-34h8V2c0 5-8 5-8 0Z', bright)}
        {shape('M-10-52v9c0 6 4 10 10 10s10-4 10-10v-9l-6 1v9h-8v-9Z', strong)}
      </g>
    </>
  ),
  calendar: (
    <>
      {box(-25, -44, 50, 42, light, 4)}
      {shape('M-25-32v-8c0-2 2-4 4-4h42c2 0 4 2 4 4v8Z', strong)}
      {box(-14, -49, 4, 10, mid, 2)}
      {box(10, -49, 4, 10, mid, 2)}
      {[0, 1, 2, 3, 4, 5, 6, 7].map((n) => (
        <g key={n}>{box(-19 + (n % 4) * 10.5, n < 4 ? -26 : -15, 7, 7, n === 5 ? strong : mid, 1.5)}</g>
      ))}
    </>
  ),
  clock: (
    <>
      {dot(0, -25, 25, strong)}
      {dot(0, -25, 20, light)}
      {line('M0-38v13l9 6', 3)}
      {dot(0, -25, 2.5, strong)}
    </>
  ),
  archive: (
    <>
      {box(-23, -30, 46, 30, mid, 2)}
      {box(-27, -41, 54, 13, strong, 2)}
      {box(-9, -21, 18, 5, light, 2.5)}
    </>
  ),
  clothes: (
    <>
      {shape('m-10-46-19 9 6 14 7-3v26h32v-26l7 3 6-14-19-9c-3 6-17 6-20 0Z', strong)}
      {shape('M-10-46c3 6 17 6 20 0l4 2c-4 10-24 10-28 0Z', light)}
      {box(4, -28, 8, 8, mid, 1)}
    </>
  ),
  shield: (
    <>
      {shape('M0-50c8 5 15 7 23 7 1 21-6 35-23 43-17-8-24-22-23-43 8 0 15-2 23-7Z', strong)}
      {shape('M0-42c6 3 11 5 16 5 0 14-5 24-16 30Z', mid)}
      {line('m-9-26 7 7 13-14', 3.5)}
    </>
  ),
  speech: (
    <>
      {shape('M-24-48H8c4 0 7 3 7 7v12c0 4-3 7-7 7h-18l-9 8v-8h-5c-4 0-7-3-7-7v-12c0-4 3-7 7-7Z', strong)}
      {shape('M0-32h22c4 0 7 3 7 7v9c0 4-3 7-7 7h-2v8l-9-8H0c-4 0-7-3-7-7v-9c0-4 3-7 7-7Z', light)}
      {writing([-1, -24, 22], [-1, -18, 15])}
    </>
  ),
  bag: (
    <>
      {line('M-9-34v-5c0-12 18-12 18 0v5', 3)}
      {shape('M-21-36h42l4 33c0 2-1 3-3 3h-44c-2 0-3-1-3-3Z', strong)}
      {shape('M-9-28c0 12 18 12 18 0h-3c0 8-12 8-12 0Z', light)}
    </>
  ),
  phone: (
    <>
      {box(-14, -52, 28, 52, strong, 5)}
      {box(-11, -46, 22, 38, light, 1.5)}
      {box(-7, -41, 6, 6, bright, 1.5)}
      {box(1, -41, 6, 6, mid, 1.5)}
      {box(-7, -33, 6, 6, mid, 1.5)}
      {box(1, -33, 6, 6, bright, 1.5)}
      {dot(0, -4, 1.7, light)}
    </>
  ),
  game: (
    <>
      {shape('M-15-34h30c10 0 14 10 15 22 1 9-8 11-13 4l-4-5h-26l-4 5c-5 7-14 5-13-4 1-12 5-22 15-22Z', strong)}
      {box(-19, -25, 12, 4, light, 1)}
      {box(-15, -29, 4, 12, light, 1)}
      {dot(11, -20, 2.6, light)}
      {dot(17, -26, 2.6, light)}
    </>
  ),
  boat: (
    <g className="cover-boat" transform="translate(-28 -50) scale(2)">
      <Boat />
    </g>
  ),
  umbrella: (
    <>
      {box(-1.5, -44, 3, 44, light, 1)}
      {shape('M-28-26C-26-42-14-50 0-50s26 8 28 24c-6-4-12-4-18 0-6-4-14-4-20 0-6-4-12-4-18 0Z', strong)}
      {shape('M-10-26C-9-40-5-50 0-50s9 10 10 24c-6-4-14-4-20 0Z', bright)}
      {shape('M8 0c2-5 7-8 12-8s9 3 10 8Z', mid)}
    </>
  ),
  globe: (
    <>
      {shape('M-3-8h6v6h9V0h-24v-2h9Z', mid)}
      {dot(0, -29, 21, light)}
      {shape(
        'M-17-41c4-6 11-9 17-9 1 5-5 6-4 10 1 5 8 3 7 9-1 5-7 4-9 9-2 4-6 3-7-1-1-6-8-6-4-18ZM12-46c5 4 9 10 9 17-2 6-6 11-11 15-3-4 2-7 1-12-1-4-5-5-4-10 1-4 6-5 5-10Z',
        strong,
      )}
    </>
  ),
  bike: (
    <>
      {[-18, 18].map((x) => (
        <g key={x}>
          {dot(x, -11, 11, strong)}
          {dot(x, -11, 8, light)}
          {dot(x, -11, 2, strong)}
        </g>
      ))}
      {line('M-18-11-8-29h20L0-11h-18M0-11-10-34h-5M18-11 10-37h8', 2.8)}
    </>
  ),
  ring: (
    <>
      {dot(0, -18, 18, strong)}
      <circle cx="0" cy="-18" r="12" className="harbour-sea-top" />
      {shape('m-10-48h20l6 7L0-30l-16-11Z', bright)}
      {shape('m-10-48 5 7H-16ZM10-48l-5 7h11ZM-5-41H5L0-30Z', light)}
    </>
  ),
  rocket: (
    <g transform="rotate(24 0 -26)">
      {shape('M-6-10H6L0 4Z', bright)}
      {shape('M-10-26-19-12v5l9-4ZM10-26l9 14v5l-9-4Z', mid)}
      {shape('M0-56c9 8 12 18 12 28 0 7-2 13-4 18H-8c-2-5-4-11-4-18 0-10 3-20 12-28Z', strong)}
      {dot(0, -33, 5, light)}
    </g>
  ),
}
