import type { ReactNode } from 'react'

/** Choices that are always the same for the same name, so each thing keeps a view of its own: the nth, from 0 up to `of`. */
export function chooser(name: string): (n: number, of: number) => number {
  let h = 2166136261
  for (const ch of name) h = Math.imul(h ^ ch.codePointAt(0)!, 16777619)
  // The last few letters alone would leave names that end alike looking alike.
  h ^= h >>> 15
  h = Math.imul(h, 2246822507)
  const seed = (h ^ (h >>> 13)) >>> 0
  return (n, of) => (Math.imul(seed ^ (n * 0x9e3779b9), 2654435761) >>> 0) % of
}

const LIGHTS = ['dawn', 'day', 'dusk'] as const
/** Where the water starts, out of 100. */
const SHORE = 74

/** A line of hills across `width`, standing on the shore. */
function hills(heights: number[], width: number): string {
  const step = width / (heights.length - 1)
  const points = heights.map((h, i) => [i * step, SHORE - h])
  const curves = points.slice(1).map(([x, y], i) => {
    const [px, py] = points[i]
    return `C${px + step / 2} ${py} ${x - step / 2} ${y} ${x} ${y}`
  })
  return `M0 ${points[0][1]}${curves.join('')}V${SHORE}H0Z`
}

/**
 * The harbour behind a drawing that stands where a photo would (a notebook's cover, a plant), 100 tall and `width`
 * wide. The light, the sun and the hills come from the name, so two alike still differ. Always decoration; the name
 * is beside it.
 */
export function Shore({ name, width, children }: { name: string; width: number; children: ReactNode }) {
  const pick = chooser(name)
  return (
    <div data-light={LIGHTS[pick(9, LIGHTS.length)]} className="harbour relative size-full overflow-hidden" aria-hidden>
      <div className="harbour-sky absolute inset-0" />
      <svg viewBox={`0 0 ${width} 100`} preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full">
        {/* On the left, clear of a card's menu. */}
        <circle className="harbour-disc" cx={14 + pick(2, 20)} cy={20 + pick(10, 14)} r={7 + pick(11, 3)} opacity=".7" />
        <path
          className="harbour-far"
          d={hills(
            Array.from({ length: 5 }, (_, i) => 8 + pick(i + 12, 20)),
            width,
          )}
        />
        <path className="harbour-sea-top" d={`M0 ${SHORE}h${width}v26H0Z`} />
        {children}
      </svg>
    </div>
  )
}
