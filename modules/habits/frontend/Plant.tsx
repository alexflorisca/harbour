import type { CSSProperties, ReactNode } from 'react'

interface Kind {
  /** Height of the stem when fully grown. */
  height: number
  /** A leaf reaching right from where it joins the stem. */
  leaf: string
  /** Where each leaf joins the stem, and which side it's on. */
  leaves: [height: number, side: 1 | -1][]
  /** Drawn around the top of the stem. */
  flower: ReactNode
}

const PETALS = Array.from({ length: 8 }, (_, i) => i * 45)

/** Three kinds, so a row of them looks like it grew there. */
const KINDS: Kind[] = [
  {
    height: 47,
    leaf: 'M0 0C3-7 10-10 16-8 14-1 7 3 0 0Z',
    leaves: [[8, 1], [15, -1], [23, 1], [30, -1]],
    flower: (
      <>
        {PETALS.map((turn) => (
          <ellipse key={turn} cy="-6.5" rx="2.7" ry="4.6" transform={`rotate(${turn})`} />
        ))}
        <circle r="3.2" className="cover-light" />
      </>
    ),
  },
  {
    height: 43,
    leaf: 'M0 0C1-9 5-17 11-22 13-12 9-3 0 0Z',
    leaves: [[2, -1], [5, 1], [12, -1]],
    flower: <path d="M0 5C-6 5-8 0-7.5-10L-3.5-6 0-12 3.5-6 7.5-10C8 0 6 5 0 5Z" />,
  },
  {
    height: 51,
    leaf: 'M0 0C1-6 6-10 12-8 14-3 8 3 0 0Z',
    leaves: [[7, -1], [13, 1], [19, -1], [25, 1]],
    flower: (
      <>
        <ellipse cy="-8" rx="2.3" ry="3.8" />
        {[-3, 3, 9].flatMap((y) =>
          [-1, 1].map((side) => (
            <ellipse key={`${y} ${side}`} rx="2.4" ry="4" transform={`translate(${side * 3.4} ${y}) rotate(${side * 38})`} />
          )),
        )}
      </>
    ),
  },
]

const SEEDLING = 9
const between = (n: number) => Math.max(0, Math.min(1, n))

/** A plant's stem, and how far each part of it has come, when it is `grown` from 0 to 1. */
function parts(kind: Kind, grown: number) {
  const stem = SEEDLING + (kind.height - SEEDLING) * grown
  return {
    stem,
    // A leaf starts as the stem passes it and is full size well above it.
    leaves: kind.leaves.map(([at]) => between((stem - at - 4) / 22)),
    // It opens over the last days rather than on the very last, so a missed day still leaves a flower.
    flower: between((grown - 0.5) / 0.5),
  }
}

/** A plant standing on the bottom of its box, that eases to its new size whenever `grown` changes. */
export function Plant({ kind, grown, className, style }: { kind: number; grown: number; className?: string; style?: CSSProperties }) {
  const k = KINDS[kind % KINDS.length]
  const { stem, leaves, flower } = parts(k, grown)
  const part = 'transition-transform duration-700 ease-spring'
  return (
    <svg viewBox="-20 -64 40 64" className={className} style={style} fill="currentColor" overflow="visible">
      <path d="M-1.1 0-.8-1H.8L1.1 0Z" className={part} style={{ transform: `scaleY(${stem})` }} />
      {k.leaves.map(([at, side], i) => (
        <path key={at} d={k.leaf} className={part} style={{ transform: `translateY(${-at}px) scale(${side * leaves[i]}, ${leaves[i]})` }} />
      ))}
      <g className={part} style={{ transform: `translateY(${-stem}px)` }}>
        {/* The seedling's two leaves, which give way to the flower. */}
        <path
          d="M0 1C-1-6-6-9-12-9-12-3-7 1 0 1 1-5 6-8 11-7 11-2 7 1 0 1Z"
          className={part}
          style={{ transform: `scale(${0.7 * (1 - flower)})` }}
        />
        <g className={part} style={{ transform: `scale(${flower})` }}>
          {k.flower}
        </g>
      </g>
    </svg>
  )
}
