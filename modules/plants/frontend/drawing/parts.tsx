import type { ReactNode } from 'react'
import type { Look } from './look'

/* The tones every drawing is made of (index.css): a notebook cover's four, and a deeper one for dark leaves. */
export const deep = 'cover-deep'
export const strong = 'cover-strong'
export const mid = 'cover-mid'
export const light = 'cover-light'
export const bright = 'cover-bright'

export type Point = [number, number]

const round = (n: number) => Math.round(n * 100) / 100
const at = (...p: number[]) => p.map(round).join(' ')

/** The way an angle points: 0 is straight up, 90 to the right. */
export const toward = (angle: number, length = 1): Point => {
  const a = (angle * Math.PI) / 180
  return [Math.sin(a) * length, -Math.cos(a) * length]
}

/**
 * A leaf's outline from its right half, base to tip: each piece is a line's end (2 numbers) or a curve (6). The left
 * half is the same, mirrored.
 */
function outline(start: Point, half: number[][]): string {
  const path = [`M${at(...start)}`]
  const ends = [start, ...half.map((s) => s.slice(-2) as Point)]
  for (const s of half) path.push(`${s.length === 2 ? 'L' : 'C'}${at(...s)}`)
  for (let i = half.length - 1; i >= 0; i--) {
    const [x, y] = ends[i]
    const s = half[i]
    path.push(s.length === 2 ? `L${at(-x, y)}` : `C${at(-s[2], s[3], -s[0], s[1], -x, y)}`)
  }
  return `${path.join('')}Z`
}

/** Leaves 10 long, growing up from 0,0. */
const LEAVES = {
  oval: outline([0, 0], [[3.6, -1.6, 4, -7.4, 0, -10]]),
  round: outline([0, 0], [[5.8, 0.2, 6.2, -9.4, 0, -9.6]]),
  heart: outline(
    [0, -1.2],
    [
      [1.4, 1.2, 5.4, 0.8, 5.4, -3],
      [5.2, -6.4, 1.6, -8.2, 0, -11],
    ],
  ),
  // A Swiss cheese plant's: a heart cut in from its edge.
  split: outline(
    [0, -1.2],
    [
      [1.2, 1, 4.4, 1.4, 6, -0.6],
      [2.2, -2.1],
      [6.7, -1.7],
      [6.9, -2.9, 6.8, -3.8, 6.4, -4.7],
      [2.2, -4.2],
      [6.1, -5.4],
      [5.7, -6.5, 5, -7.4, 4.2, -8.1],
      [1.7, -6.4],
      [3.6, -8.6],
      [2.4, -9.7, 1, -10.4, 0, -11.6],
    ],
  ),
  arrow: outline(
    [0, -1.6],
    [
      [1, 0.4, 2.6, 2.6, 3.9, 2.4],
      [4.6, -1.8, 2.8, -7, 0, -11.5],
    ],
  ),
  lobed: outline(
    [0, 0],
    [
      [1, 1, 3, 1.2, 4.2, 0.2],
      [3.9, -1.2, 3.4, -2, 2.8, -2.8],
      [3.8, -2.8, 5.2, -3.6, 6, -5],
      [4.6, -5.6, 3.2, -5.7, 2.3, -5.8],
      [2.2, -7.4, 1.2, -9.4, 0, -10.8],
    ],
  ),
  lance: outline([0, 0], [[2, -2.4, 1.7, -7, 0, -10.5]]),
  fleshy: outline(
    [0, 0],
    [
      [1.6, -0.2, 3.4, -3.4, 3, -7],
      [2.8, -9, 1, -9.6, 0, -10.4],
    ],
  ),
}
type Shape = keyof typeof LEAVES

const VEINS = 'M0-1.2V-9M0-2.4 2.7-4.4M0-2.4-2.7-4.4M0-4.6 2.6-6.6M0-4.6-2.6-6.6'

const drawn = (leaf: Look['leaf']): Shape => (leaf in LEAVES ? (leaf as Shape) : 'lance')

/** One leaf, its base at x, y. */
export function Leaf({
  x,
  y,
  angle,
  length,
  leaf,
  marking,
  tone,
}: {
  x: number
  y: number
  angle: number
  length: number
  leaf: Look['leaf']
  marking: Look['marking']
  tone: string
}) {
  const place = `translate(${at(x, y)}) rotate(${round(angle)}) scale(${round(length / 10)})`
  if (leaf === 'bead') return <circle cx={round(x)} cy={round(y)} r={round(length / 3.4)} className={tone} />
  if (leaf === 'needle') return <path d={LEAVES.lance} transform={`${place} scale(.55 1)`} className={tone} />
  if (leaf === 'fingers')
    return (
      <g transform={place} className={tone}>
        {[-105, 105, -68, 68, -33, 33, 0].map((a) => (
          <path key={a} d={LEAVES.oval} transform={`rotate(${a}) scale(${a ? '.42 .8' : '.46 .95'})`} />
        ))}
      </g>
    )
  const d = LEAVES[drawn(leaf)]
  const pale = tone === light
  return (
    // Edged all round, so leaves over one another stay apart.
    <g transform={place} className={pale ? 'cover-line' : 'cover-vein'} strokeWidth={round(3.5 / length)}>
      {marking === 'edged' ? (
        <>
          <path d={d} className={pale ? mid : light} />
          <path d={d} className={tone} transform="translate(0 -1.3) scale(.66 .74)" />
        </>
      ) : (
        <path d={d} className={tone} />
      )}
      {marking === 'striped' && <path d={LEAVES.lance} className={pale ? mid : light} transform="translate(0 -1.2) scale(.6 .78)" />}
      {marking === 'spotted' &&
        [
          [-1.4, -3, 0.6],
          [1.5, -4.2, 0.7],
          [-0.9, -6, 0.6],
          [0.6, -7.8, 0.4],
        ].map(([cx, cy, r]) => <circle key={cy} cx={cx} cy={cy} r={r} className={pale ? mid : light} />)}
      {marking === 'veined' && (
        <path d={VEINS} className={pale ? 'cover-line' : 'cover-vein'} fill="none" strokeWidth=".55" strokeLinecap="round" />
      )}
      {/* The midrib, faintly, so leaves over one another stay apart. */}
      {marking === 'plain' && leaf !== 'fleshy' && (
        <path
          d="M0-1.5V-8"
          className={pale ? 'cover-line' : 'cover-vein'}
          fill="none"
          strokeWidth=".45"
          strokeLinecap="round"
          opacity=".5"
        />
      )}
    </g>
  )
}

/** A point along a stem or a long leaf that sets off at an angle and gives way to its own weight. */
export function bend(
  [x, y]: Point,
  angle: number,
  length: number,
  droop: number,
): { ctrl: Point; tip: Point; along: (t: number) => Point } {
  const [cx, cy] = toward(angle * 0.55, length * 0.6)
  const [tx, ty] = toward(angle, length)
  const ctrl: Point = [x + cx, y + cy]
  const tip: Point = [x + tx, y + ty + droop * length]
  const along = (t: number): Point => [
    (1 - t) ** 2 * x + 2 * t * (1 - t) * ctrl[0] + t * t * tip[0],
    (1 - t) ** 2 * y + 2 * t * (1 - t) * ctrl[1] + t * t * tip[1],
  ]
  return { ctrl, tip, along }
}

function bladePath(from: Point, angle: number, length: number, droop: number, width: number): string {
  const { ctrl, tip } = bend(from, angle, length, droop)
  const [px, py] = toward(angle * 0.55 + 90, width / 2)
  const [bx, by] = [px * 0.6, py * 0.6]
  return `M${at(from[0] - bx, from[1] - by)}Q${at(ctrl[0] - px * 1.6, ctrl[1] - py * 1.6, ...tip)}Q${at(ctrl[0] + px * 1.6, ctrl[1] + py * 1.6, from[0] + bx, from[1] + by)}Z`
}

/** A long strap of a leaf, as on a spider plant or a snake plant. */
export function Blade({
  from,
  angle,
  length,
  droop = 0,
  width,
  marking,
  tone,
}: {
  from: Point
  angle: number
  length: number
  droop?: number
  width: number
  marking: Look['marking']
  tone: string
}) {
  const other = tone === light ? mid : light
  const whole = bladePath(from, angle, length, droop, width)
  const inner = (part: number) => bladePath(from, angle, length * 0.97, droop, width * part)
  if (marking === 'edged')
    return (
      <>
        <path d={whole} className={other} />
        <path d={inner(0.5)} className={tone} />
      </>
    )
  return (
    <>
      <path d={whole} className={tone} />
      {marking === 'striped' && <path d={inner(0.36)} className={other} />}
      {(marking === 'spotted' || marking === 'veined') &&
        [0.25, 0.42, 0.59, 0.75].map((t) => {
          const [x, y] = bend(from, angle, length, droop).along(t)
          const [dx, dy] = toward(angle + 90, width * 0.24)
          return <path key={t} d={`M${at(x - dx, y - dy, x + dx, y + dy)}`} className="cover-vein" strokeWidth="1" strokeLinecap="round" />
        })}
    </>
  )
}

/** A frond: leaflets down both sides of a bending rib. One path, since a fern has hundreds. */
export function Frond({
  from,
  angle,
  length,
  droop,
  leaflet,
  bare = 0.12,
  tone,
}: {
  from: Point
  angle: number
  length: number
  droop: number
  /** The longest leaflet, partway along. */
  leaflet: number
  /** How much of the rib has none, from its base. */
  bare?: number
  tone: string
}) {
  const { ctrl, tip, along } = bend(from, angle, length, droop)
  const pairs = Math.max(7, Math.round((length * (1 - bare)) / (leaflet * 0.3)))
  const d: string[] = []
  for (let i = 0; i <= pairs; i++) {
    const t = bare + (1 - bare) * (i / pairs)
    const [x, y] = along(t)
    const [ax, ay] = along(Math.min(1, t + 0.02))
    const [bx, by] = along(Math.max(0, t - 0.02))
    const heading = (Math.atan2(ax - bx, by - ay) * 180) / Math.PI
    const long = leaflet * (0.35 + 0.65 * Math.sin(Math.PI * Math.min(1, 0.22 + (i / pairs) * 0.76)))
    for (const side of i === pairs ? [0] : [-1, 1]) {
      const way = heading + side * (62 - 22 * (i / pairs))
      const [lx, ly] = toward(way, long)
      const [wx, wy] = toward(way + 90, leaflet * 0.17)
      d.push(`M${at(x, y)}Q${at(x + lx / 2 + wx, y + ly / 2 + wy, x + lx, y + ly)}Q${at(x + lx / 2 - wx, y + ly / 2 - wy, x, y)}Z`)
    }
  }
  return (
    <>
      <path d={`M${at(...from)}Q${at(...ctrl, ...tip)}`} className="cover-line" fill="none" strokeWidth=".8" opacity=".6" />
      <path d={d.join('')} className={tone} />
    </>
  )
}

const ring = (count: number, piece: (angle: number) => ReactNode) =>
  Array.from({ length: count }, (_, i) => <g key={i}>{piece((360 / count) * i)}</g>)

/** A flower about 10 across, its middle on 0,0. */
const FLOWERS: Record<Exclude<Look['flower'], 'none'>, (petal: string, heart: string) => ReactNode> = {
  daisy: (petal, heart) => (
    <>
      {ring(9, (a) => (
        <ellipse cx="0" cy="-3.6" rx="1.25" ry="2.4" transform={`rotate(${a})`} className={petal} />
      ))}
      <circle r="1.9" className={heart} />
    </>
  ),
  star: (petal, heart) => (
    <>
      {ring(5, (a) => (
        <path d={LEAVES.oval} transform={`rotate(${a}) scale(.52)`} className={petal} />
      ))}
      <circle r="1.2" className={heart} />
    </>
  ),
  spathe: (petal, heart) => (
    <g transform="translate(0 4) rotate(14)">
      <path d={LEAVES.heart} transform="scale(1 1.05)" className={petal} />
      <rect x="-.8" y="-7" width="1.6" height="6" rx=".8" className={heart} />
    </g>
  ),
  orchid: (petal, heart) => (
    <>
      {[0, 128, -128].map((a) => (
        <path key={a} d={LEAVES.oval} transform={`rotate(${a}) scale(.5)`} className={petal} />
      ))}
      {[78, -78].map((a) => (
        <path key={a} d={LEAVES.round} transform={`rotate(${a}) scale(.52)`} className={petal} />
      ))}
      <path d="M-1.3 0h2.6L0 3.2Z" className={heart} />
      <circle r="1.1" className={heart} />
    </>
  ),
  tulip: (petal, heart) => (
    <>
      <path d="M-3.6-5.5 0-2l3.6-3.5V0c0 2.8-1.6 4.5-3.6 4.5S-3.6 2.8-3.6 0Z" className={petal} />
      <path d="M0-6.5C2.6-3 2.4 2.5 0 4.5-2.4 2.5-2.6-3 0-6.5Z" className={heart} opacity=".55" />
    </>
  ),
  trumpet: (petal, heart) => (
    <>
      {ring(6, (a) => (
        <path d={LEAVES.oval} transform={`rotate(${a}) scale(.58)`} className={petal} />
      ))}
      <circle r="2.3" className={heart} />
      <circle r="1.2" className={petal} />
    </>
  ),
  rose: (petal, heart) => (
    <>
      {ring(5, (a) => (
        <circle cy="-2.2" r="2.7" transform={`rotate(${a})`} className={petal} />
      ))}
      <circle r="2.5" className={heart} opacity=".5" />
      <circle r="1.3" className={petal} />
    </>
  ),
  spike: (petal, heart) => (
    <>
      {[4, 1.6, -0.8, -3.2, -5.4].map((y, i) => (
        <g key={y}>
          <circle cx={-1.3 + i * 0.12} cy={y} r={1.6 - i * 0.15} className={petal} />
          <circle cx={1.3 - i * 0.12} cy={y - 0.6} r={1.6 - i * 0.15} className={i % 2 ? heart : petal} />
        </g>
      ))}
      <circle cy="-7.2" r=".9" className={petal} />
    </>
  ),
  cluster: (petal, heart) => (
    <>
      {ring(7, (a) => (
        <circle cy="-3" r="1.9" transform={`rotate(${a})`} className={petal} />
      ))}
      {ring(3, (a) => (
        <circle cy="-1.2" r="1.5" transform={`rotate(${a + 30})`} className={heart} opacity=".45" />
      ))}
    </>
  ),
  bells: (petal, heart) => (
    <>
      <path d="M0-5c2.6 0 3 3 3.2 5.2l1 2.3h-8.4l1-2.3C-3-2-2.6-5 0-5Z" className={petal} />
      <circle cy="3.2" r="1" className={heart} />
    </>
  ),
  fruit: (petal, heart) => (
    <>
      <circle r="3.8" className={petal} />
      <circle cx="-1.3" cy="-1.3" r=".9" className={heart} />
    </>
  ),
}

export function Flower({ x, y, size = 1, look }: { x: number; y: number; size?: number; look: Look }) {
  if (look.flower === 'none') return null
  const white = look.bloom === 'white'
  return (
    <g transform={`translate(${at(x, y)}) scale(${round(size)})`} className={white ? undefined : 'cover-vein'} strokeWidth=".45">
      {FLOWERS[look.flower](white ? light : bright, white ? bright : light)}
    </g>
  )
}

export const Line = ({ d, width = 1.4 }: { d: string; width?: number }) => (
  <path d={d} className="cover-line" fill="none" strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" />
)
export const path = (...p: (string | Point)[]) => p.map((s) => (typeof s === 'string' ? s : at(...s))).join(' ')
