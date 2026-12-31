import type { ReactNode } from 'react'
import { chooser, Shore } from '@/components/Shore'
import type { Look } from './look'
import { bend, Blade, bright, deep, Flower, Frond, Leaf, light, Line, mid, path, type Point, strong, toward } from './parts'

const SIZE = { small: 0.68, medium: 1, large: 1.4 }
/** How far a plant stands above its pot, which leaves it room under the top of the picture. */
const HEIGHT = { low: 27, middling: 40, tall: 52 }
/** Tones for leaves next to one another. */
const TONES = { green: [strong, mid], dark: [deep, strong], pale: [mid, light] }

interface Growing {
  look: Look
  size: number
  height: number
  /** The tone of the nth leaf. */
  tone: (n: number) => string
  /** A little unevenness, from -1 to 1, the same each time for the same plant. */
  uneven: (n: number) => number
}

const range = (n: number) => Array.from({ length: n }, (_, i) => i)
const spread = (i: number, n: number) => (n === 1 ? 0 : (i / (n - 1)) * 2 - 1)
/** From the outside in, so what stands in the middle is drawn last. */
const outsideIn = (n: number) => range(n).sort((a, b) => Math.abs(spread(b, n)) - Math.abs(spread(a, n)))
/** From the middle out, so what leans forward is drawn last. */
const insideOut = (n: number) => outsideIn(n).reverse()
const SOIL: Point = [0, 1]

/** Flowers on stems of their own, above the leaves. */
function Risen({ g, count, to, size = 1 }: { g: Growing; count: number; to: number; size?: number }) {
  if (g.look.flower === 'none') return null
  return (
    <>
      {range(count).map((i) => {
        const lean = spread(i, count) * 24 + g.uneven(i + 60) * 4 + (count === 1 ? 6 : 0)
        const { ctrl, tip } = bend(SOIL, lean, to * (1 - 0.14 * (i % 2)), 0)
        return (
          <g key={i}>
            <Line d={path('M', SOIL, 'Q', ctrl, tip)} />
            <Flower x={tip[0]} y={tip[1]} size={size} look={g.look} />
          </g>
        )
      })}
    </>
  )
}

/** A round head of leaves, each turned outward from its middle, with flowers or fruit among them. */
function Crown({ g, centre: [cx, cy], rx, ry, flat }: { g: Growing; centre: Point; rx: number; ry: number; flat?: boolean }) {
  const { look, size } = g
  const wide = look.leaf === 'fingers' ? 1.35 : 1
  const length = 11.5 * size
  const count = Math.round(
    Math.min(46, (rx * ry * (look.leaf === 'needle' ? 11 : look.leaf === 'lance' ? 8 : 5.6)) / (length * length * wide)),
  )
  const spots = range(count).map((i) => {
    const r = Math.sqrt((i + 0.4) / count)
    const a = i * 137.5
    const [dx, dy] = toward(a, r)
    return { x: cx + dx * rx, y: cy + (flat && dy > 0 ? dy * 0.45 : dy) * ry, a: ((a + 180) % 360) - 180, i }
  })
  const flowers = look.flower === 'fruit' ? 5 : 6
  return (
    <>
      <ellipse cx={cx} cy={cy} rx={rx * 0.7} ry={ry * (flat ? 0.6 : 0.7)} className={look.tone === 'pale' ? light : mid} opacity=".9" />
      {spots.toReversed().map(({ x, y, a, i }) => {
        const [bx, by] = toward(a, length * 0.4)
        return (
          <Leaf
            key={i}
            x={x - bx}
            y={y - by}
            angle={a + g.uneven(i) * 14}
            length={length}
            leaf={look.leaf}
            marking={look.marking}
            tone={g.tone(i)}
          />
        )
      })}
      {look.flower !== 'none' &&
        range(flowers).map((i) => {
          const [dx, dy] = toward(i * (360 / flowers) + 25 + g.uneven(i + 40) * 12, i ? 0.72 : 0.2)
          return <Flower key={i} x={cx + dx * rx} y={cy + (flat && dy > 0 ? dy * 0.4 : dy) * ry} size={flat ? 1.35 : 1.15} look={look} />
        })}
    </>
  )
}

const HABITS: Record<Look['habit'], (g: Growing) => ReactNode> = {
  // Leaves on stalks of their own: a peace lily, a Swiss cheese plant.
  stalks: (g) => {
    const { look, size, height } = g
    const narrow = look.leaf === 'lance' || look.leaf === 'oval'
    const length = (narrow ? 19 : 14.5) * size
    const count = size > 1 ? 7 : size < 1 ? 13 : 9
    return (
      <>
        <Risen g={g} count={look.leaf === 'heart' || size < 1 ? 3 : 2} to={height + 4} size={1.25} />
        {insideOut(count).map((i) => {
          const s = spread(i, count)
          const angle = s * 66 + g.uneven(i) * 5
          const reach = Math.max(8, height - length * 0.72) * (1 - 0.3 * Math.abs(s)) * (i % 2 ? 0.72 : 1)
          const { ctrl, tip } = bend(SOIL, angle, reach, 0)
          return (
            <g key={i}>
              <Line d={path('M', SOIL, 'Q', ctrl, tip)} width={1.3} />
              <Leaf
                x={tip[0]}
                y={tip[1]}
                angle={angle * (narrow ? 1.05 : 1.45)}
                length={length}
                leaf={look.leaf}
                marking={look.marking}
                tone={g.tone(i)}
              />
            </g>
          )
        })}
      </>
    )
  },

  // Down over the edge of a hanging shelf.
  trailing: (g) => {
    const { look, size } = g
    const length = (look.leaf === 'bead' ? 6.4 : 9.5) * Math.min(size, 1.15)
    const strands = 7
    return (
      <>
        {outsideIn(strands).map((n) => {
          const s = spread(n, strands)
          const over = s * 20 + g.uneven(n) * 1.5
          // Longest at the sides, so the pot shows between.
          const drop = 9 + 30 * s * s + g.uneven(n + 9) * 5
          const from: Point = [s * 6, 0]
          const lip: Point = [over * 0.86, -3]
          const end: Point = [over * 1.12, drop]
          const line = (t: number): Point => [lip[0] + (end[0] - lip[0]) * t, lip[1] + (end[1] - lip[1]) * t]
          const leaves = Math.round((drop + 5) / (length * (look.leaf === 'bead' ? 0.42 : 0.5)))
          return (
            <g key={n}>
              <Line d={path('M', from, 'Q', [over * 0.6, -8], lip, 'L', end)} width={0.9} />
              {range(leaves + 1).map((i) => {
                const [x, y] = line(i / leaves)
                const side = i === leaves ? 0 : i % 2 ? 1 : -1
                return (
                  <Leaf
                    key={i}
                    x={x + (look.leaf === 'bead' ? side * 0.9 : 0)}
                    y={y}
                    angle={180 - side * 58}
                    length={length * (1 - 0.35 * (i / leaves))}
                    leaf={look.leaf}
                    marking={look.marking}
                    tone={g.tone(i + n)}
                  />
                )
              })}
              {n % 3 !== 0 && <Flower x={end[0]} y={line(0.45)[1]} size={0.8} look={look} />}
            </g>
          )
        })}
        {outsideIn(7).map((i) => {
          const s = spread(i, 7)
          return (
            <Leaf
              key={i}
              x={s * 9}
              y={look.leaf === 'bead' ? -2 - (1 - Math.abs(s)) * 3 : 0}
              angle={s * 80}
              length={length * 1.05}
              leaf={look.leaf}
              marking={look.marking}
              tone={g.tone(i)}
            />
          )
        })}
      </>
    )
  },

  // Up a trellis.
  climbing: (g) => {
    const { look, size, height } = g
    const top = height + 4
    const length = 11 * Math.min(size, 1.25)
    const wave = (t: number, way: number): Point => [Math.sin(t * Math.PI * 2.4) * 9 * way, 1 - t * (top - 2)]
    const leaves = Math.round(top / (length * 0.42))
    return (
      <>
        <Line d={`M-7 1-11-${top}M7 1 11-${top}M0 1V-${top + 3}M-8-${top * 0.3}H8M-9.5-${top * 0.6}H9.5M-11-${top * 0.9}H11`} width={1.1} />
        {[-1, 1].map((way) => (
          <g key={way}>
            <Line
              d={range(25)
                .map((i) => path(i ? 'L' : 'M', wave(i / 24, way)))
                .join('')}
              width={1.2}
            />
            {range(leaves).map((i) => {
              const [x, y] = wave((i + 0.6) / leaves, way)
              const side = (i % 2 ? 1 : -1) * way
              return (
                <Leaf
                  key={i}
                  x={x}
                  y={y}
                  angle={side * 68 + g.uneven(i) * 14}
                  length={length}
                  leaf={look.leaf}
                  marking={look.marking}
                  tone={g.tone(i + (way > 0 ? 1 : 0))}
                />
              )
            })}
          </g>
        ))}
        {range(5).map((i) => {
          const [x, y] = wave(0.24 + i * 0.18, i % 2 ? 1 : -1)
          return <Flower key={i} x={x} y={y} size={1.05} look={look} />
        })}
      </>
    )
  },

  // A trunk and a head of leaves.
  tree: (g) => {
    const { height } = g
    const ry = height * 0.33
    const centre: Point = [0, -(height - ry)]
    return (
      <>
        <Line d={path('M', [0, 2], 'Q', [g.uneven(1) * 3, -height * 0.25], centre)} width={2.6} />
        <Line d={path('M', [0, -height * 0.3], 'L', [7, centre[1]], 'M', [0, -height * 0.24], 'L', [-7, centre[1]])} width={1.6} />
        <Crown g={g} centre={centre} rx={Math.min(24, ry * 1.25)} ry={ry} />
      </>
    )
  },

  // A mound of leaves from the soil up.
  bush: (g) => <Crown g={g} centre={[0, -g.height * 0.42]} rx={Math.min(28, g.height * 0.62)} ry={g.height * 0.5} flat />,

  // Upright stems with leaves all the way: a ZZ plant, a jade plant, basil.
  stems: (g) => {
    const { look, size, height } = g
    const needles = look.leaf === 'needle'
    const count = needles ? 5 : size < 1 ? 4 : 3
    const length = (needles ? 8 : 11.5) * size
    const lean = needles ? 40 : 46
    return (
      <>
        {outsideIn(count).map((n) => {
          const s = spread(n, count)
          const long = (height - length * 0.7) * (1 - 0.16 * Math.abs(s) - (n % 2 ? 0.1 : 0))
          const { ctrl, tip, along } = bend(SOIL, s * lean, long, 0.03)
          const pairs = Math.max(3, Math.round(long / (length * (needles ? 0.28 : 0.62))))
          return (
            <g key={n}>
              <Line d={path('M', SOIL, 'Q', ctrl, tip)} width={look.leaf === 'fleshy' ? 2.2 : 1.4} />
              {range(pairs).map((i) => {
                const t = 0.24 + (0.72 * i) / pairs
                const [x, y] = along(t)
                return [-1, 1].map((side) => (
                  <Leaf
                    key={`${i} ${side}`}
                    x={x}
                    y={y}
                    angle={s * lean * t + side * (56 - 14 * t)}
                    length={length * (1 - 0.25 * t)}
                    leaf={look.leaf}
                    marking={look.marking}
                    tone={g.tone(n + (side > 0 ? 1 : 0))}
                  />
                ))
              })}
              {look.flower === 'none' || (look.flower === 'fruit' && n % 2) ? (
                <Leaf x={tip[0]} y={tip[1]} angle={s * 44} length={length * 0.8} leaf={look.leaf} marking={look.marking} tone={g.tone(n)} />
              ) : look.flower === 'fruit' ? (
                <Flower x={along(0.62)[0] + 3} y={along(0.62)[1] + 3} size={1.05} look={look} />
              ) : (
                <Flower x={tip[0]} y={tip[1] - 1} size={1.05} look={look} />
              )}
            </g>
          )
        })}
      </>
    )
  },

  // Thick leaves round one middle: an aloe, an echeveria.
  rosette: (g) => {
    const { look, height } = g
    const long = Math.min(34, height * 0.92)
    const layers = [
      { count: 7, by: 1, fan: 74 },
      { count: 6, by: 0.78, fan: 82 },
      { count: 5, by: 0.52, fan: 70 },
    ]
    const wide = look.leaf === 'fleshy' || look.leaf === 'oval' || look.leaf === 'round'
    return (
      <>
        <Risen g={g} count={look.size === 'small' || look.height === 'low' ? 3 : 1} to={height + 9} size={1.35} />
        {layers.map(({ count, by, fan }, layer) =>
          outsideIn(count).map((i) => {
            const angle = spread(i, count) * fan + g.uneven(i + layer * 10) * 3
            const length = long * by * (1 - 0.14 * Math.abs(spread(i, count)))
            const tone = g.tone(i + layer)
            return wide ? (
              <Leaf key={`${layer} ${i}`} x={0} y={1} angle={angle} length={length} leaf={look.leaf} marking={look.marking} tone={tone} />
            ) : (
              <Blade
                key={`${layer} ${i}`}
                from={SOIL}
                angle={angle}
                length={length}
                width={6.4 * g.size}
                marking={look.marking}
                tone={tone}
              />
            )
          }),
        )}
      </>
    )
  },

  // Swords: a snake plant.
  upright: (g) => {
    const count = g.size > 1 ? 6 : 8
    return (
      <>
        <Risen g={g} count={1} to={g.height + 6} size={1.2} />
        {outsideIn(count).map((i) => {
          const s = spread(i, count)
          return (
            <Blade
              key={i}
              from={[s * 7, 1]}
              angle={s * 17 + g.uneven(i) * 3}
              length={g.height * (1 - 0.3 * Math.abs(s) - (i % 2 ? 0.14 : 0))}
              width={5.6 * g.size}
              marking={g.look.marking}
              tone={g.tone(i)}
            />
          )
        })}
      </>
    )
  },

  // A fountain of long leaves: a spider plant, a grass.
  arching: (g) => {
    const count = g.size > 1 ? 11 : 17
    return (
      <>
        {insideOut(count).map((i) => {
          const s = spread(i, count)
          return (
            <Blade
              key={i}
              from={[s * 4, 1]}
              angle={s * 70 + g.uneven(i) * 5}
              length={g.height * (i % 2 ? 0.8 : 1)}
              droop={0.08 + 0.4 * Math.abs(s)}
              width={3.3 * g.size}
              marking={g.look.marking}
              tone={g.tone(i)}
            />
          )
        })}
        <Risen g={g} count={3} to={g.height + 3} size={1.1} />
      </>
    )
  },

  // Bare canes with a tuft on top: a dracaena, a yucca.
  cane: (g) => {
    const canes: [number, number][] =
      g.look.height === 'low'
        ? [[0, 0.5]]
        : [
            [-5, 0.36],
            [4, 0.62],
          ]
    return (
      <>
        {canes.map(([x, by], n) => {
          const top: Point = [x * 1.7, -g.height * by]
          const count = 13
          return (
            <g key={x}>
              <Line d={path('M', [x, 2], 'L', top)} width={3} />
              {insideOut(count).map((i) => {
                const s = spread(i, count)
                return (
                  <Blade
                    key={i}
                    from={top}
                    angle={s * 104 + g.uneven(i + n * 20) * 5}
                    length={g.height * 0.42 * (i % 2 ? 0.84 : 1)}
                    droop={0.05 + 0.22 * Math.abs(s)}
                    width={3.1 * g.size}
                    marking={g.look.marking}
                    tone={g.tone(i)}
                  />
                )
              })}
              <Flower x={top[0]} y={top[1] - 3} size={1.1} look={g.look} />
            </g>
          )
        })}
      </>
    )
  },

  // Ferns, and palms when tall.
  fronds: (g) => {
    const palm = g.look.height === 'tall'
    const count = palm ? 9 : 13
    return (
      <>
        {insideOut(count).map((i) => {
          const s = spread(i, count)
          return (
            <Frond
              key={i}
              from={[s * 3, 1]}
              angle={s * (palm ? 58 : 80) + g.uneven(i) * 5}
              length={g.height * (palm ? 1 : 0.98) * (i % 2 ? 0.8 : 1)}
              droop={(palm ? 0.02 : 0.06) + (palm ? 0.22 : 0.38) * Math.abs(s)}
              leaflet={(palm ? 12 : 5.6) * g.size}
              bare={palm ? 0.36 : 0.1}
              tone={g.tone(i)}
            />
          )
        })}
      </>
    )
  },

  // A tall cactus, with arms.
  column: (g) => {
    const top = g.height * 0.86
    const ribs = (x: number, from: number, to: number, w: number) =>
      [-0.26, 0, 0.26].map((at) => (
        <path
          key={at}
          d={`M${x + at * w} ${-from}V${-to}`}
          className="cover-vein"
          strokeWidth=".9"
          strokeLinecap="round"
          strokeDasharray=".1 2.6"
        />
      ))
    const w = 13 * Math.min(g.size, 1.1)
    return (
      <>
        <Arm d={`M0 ${-top * 0.34}H${w * 0.98}V${-top * 0.7}`} />
        <Arm d={`M0 ${-top * 0.5}H${-w * 0.94}V${-top * 0.8}`} />
        <rect x={-w / 2} y={-top} width={w} height={top + 2} rx={w / 2} className={g.tone(0)} />
        {ribs(0, 2, top - 5, w)}
        <Flower x={0} y={-top} size={1} look={g.look} />
        <Flower x={-w * 0.94} y={-top * 0.84} size={0.7} look={g.look} />
      </>
    )
  },

  // A round cactus.
  globe: (g) => {
    const r = 15 * Math.min(g.size, 1.15)
    return (
      <>
        <ellipse cx="0" cy={-r * 0.82} rx={r} ry={r * 0.95} className={g.tone(0)} />
        {[-0.72, -0.38, 0, 0.38, 0.72].map((x) => (
          <path
            key={x}
            d={`M0 ${-r * 1.72}Q${x * r * 1.9} ${-r * 0.82} 0 ${r * 0.1}`}
            className="cover-vein"
            fill="none"
            strokeWidth="1.1"
            strokeLinecap="round"
            strokeDasharray=".1 2.8"
          />
        ))}
        <Flower x={0} y={-r * 1.76} size={1.15} look={g.look} />
      </>
    )
  },

  // Pad on pad: a prickly pear.
  pads: (g) => {
    const pads: [number, number, number, number][] = [
      [0, 1, 0, 23],
      [-5, -17, -42, 17],
      [5, -18, 34, 18],
      [-2, -21, -6, 17],
      [14, -31, 12, 12],
    ]
    return (
      <>
        {pads.map(([x, y, angle, length], i) => {
          const [tx, ty] = toward(angle, length * 0.98)
          return (
            <g key={angle}>
              <Leaf x={x} y={y} angle={angle} length={length} leaf="round" marking="spotted" tone={g.tone(i)} />
              {i > 0 && <Flower x={x + tx} y={y + ty} size={0.7} look={g.look} />}
            </g>
          )
        })}
      </>
    )
  },

  // A few leaves low down and the flower above: a tulip, an orchid.
  bulb: (g) => {
    const { look, height } = g
    const orchid = look.flower === 'orchid'
    const broad = look.leaf === 'oval' || look.leaf === 'round' || look.leaf === 'heart'
    const spray = bend(SOIL, 30, height + 9, 0.16)
    return (
      <>
        {orchid ? (
          <>
            <Line d={path('M', SOIL, 'Q', spray.ctrl, spray.tip)} />
            {[0.98, 0.84, 0.7, 0.55].map((t, i) => {
              const [x, y] = spray.along(t)
              return <Flower key={t} x={x + (i % 2 ? 3 : -2)} y={y + (i % 2 ? 3.5 : 0)} size={1.2 + i * 0.1} look={look} />
            })}
          </>
        ) : (
          <Risen g={g} count={look.size === 'large' ? 1 : 3} to={height} size={look.size === 'large' ? 2.1 : 1.6} />
        )}
        {insideOut(broad ? 5 : 7).map((i) => {
          const s = spread(i, broad ? 5 : 7)
          return broad ? (
            <Leaf
              key={i}
              x={s * 3}
              y={1}
              angle={s * 74 + g.uneven(i) * 5}
              length={20}
              leaf={look.leaf}
              marking={look.marking}
              tone={g.tone(i)}
            />
          ) : (
            <Blade
              key={i}
              from={[s * 5, 1]}
              angle={s * 42 + g.uneven(i) * 5}
              length={height * (i % 2 ? 0.52 : 0.68)}
              droop={0.1 * Math.abs(s)}
              width={4}
              marking={look.marking}
              tone={g.tone(i)}
            />
          )
        })}
      </>
    )
  },
}

const Arm = ({ d }: { d: string }) => (
  <path d={d} className="cover-line" fill="none" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" opacity=".55" />
)

/** The pot, its rim at 0 and its foot at 20: one of a few, so a page of plants looks collected rather than bought at once. */
function Pot({ pick }: { pick: (n: number, of: number) => number }) {
  const [body, trim] = [
    [light, mid],
    [bright, light],
    [light, strong],
  ][pick(30, 3)]
  switch (pick(31, 4)) {
    case 0:
      return (
        <>
          <path d="M-12 4h24L9.5 18.5c-.2 1-.8 1.5-1.7 1.5H-7.8c-.9 0-1.5-.5-1.7-1.5Z" className={body} />
          <rect x="-14" y="-1" width="28" height="6" rx="1.5" className={trim} />
        </>
      )
    case 1:
      return (
        <>
          <path d="M-13.5 0h27C15 9 11 20 6 20H-6C-11 20-15 9-13.5 0Z" className={body} />
          <path d="M-13.8 6h27.6c0 1.5-.3 3-.8 4.5h-26c-.5-1.5-.8-3-.8-4.5Z" className={trim} />
        </>
      )
    case 2:
      return (
        <>
          <rect x="-13" y="0" width="26" height="20" rx="3" className={body} />
          <path d="M-13 13.5h26V17a3 3 0 0 1-3 3h-20a3 3 0 0 1-3-3Z" className={trim} />
        </>
      )
    default:
      return (
        <>
          <path d="M-9 14-11 20M9 14l2 6" className="cover-line" strokeWidth="1.8" strokeLinecap="round" />
          <path d="M-13.5 0h27v9c0 4-3 7-7 7h-13c-4 0-7-3-7-7Z" className={body} />
          {[-8, 0, 8].map((x) => (
            <circle key={x} cx={x} cy="7.5" r="1.5" className={trim} />
          ))}
        </>
      )
  }
}

/** A plant drawn from what its kind looks like, in a pot on the windowsill with the harbour beyond. */
export function PlantDrawing({ name, look }: { name: string; look: Look }) {
  const pick = chooser(name)
  const tones = TONES[look.tone]
  const grown = HABITS[look.habit]({
    look,
    size: SIZE[look.size],
    height: HEIGHT[look.height],
    tone: (n) => tones[Math.abs(n) % 2],
    uneven: (n) => pick(n + 100, 201) / 100 - 1,
  })
  const hangs = look.habit === 'trailing'
  return (
    <Shore name={name} width={100}>
      <path className="harbour-tower" d="M0 90h100v10H0Z" />
      <path className="harbour-far" d="M0 90h100v1.5H0Z" />
      {hangs ? (
        <g transform="translate(50 40)">
          <path d="M-28 21V-45M28 21V-45" className="cover-line" strokeWidth=".8" />
          <rect x="-32" y="20" width="64" height="3" rx="1.5" className={strong} />
          <Pot pick={pick} />
          {grown}
        </g>
      ) : (
        <g transform="translate(50 71)">
          {grown}
          <Pot pick={pick} />
        </g>
      )}
    </Shore>
  )
}
