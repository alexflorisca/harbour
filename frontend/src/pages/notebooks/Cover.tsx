import { Shore } from '../../components/Shore'
import { DRAWINGS } from './drawings'

/**
 * The front of a notebook that has no photo of its own: one or two things its title is about, standing on the shore of
 * the harbour.
 */
export function Cover({ name, drawing }: { name: string; drawing: string[] }) {
  // Names this version can't draw are left out.
  const things = drawing.filter((d) => d in DRAWINGS).slice(0, 2)
  if (!things.length) things.push('page')
  const spots =
    things.length === 1
      ? [{ x: 80, scale: 1.15 }]
      : [
          { x: 57, scale: 1 },
          { x: 117, scale: 0.76 },
        ]
  return (
    <Shore name={name} width={160}>
      <path className="harbour-shore" d="M0 88q80-12 160 0v12H0Z" />
      {things.map((thing, i) => (
        <g key={thing} transform={`translate(${spots[i].x} 88) scale(${spots[i].scale})`}>
          {DRAWINGS[thing]}
        </g>
      ))}
    </Shore>
  )
}
