import { Boat } from '@/components/Scene'

const WIDTH = 448
/** Where the water starts, out of 100. */
const SHORE = 74

/**
 * A trip as a crossing between two shores: the boat waits at the near one until the trip starts, is as far over as
 * the trip has gone, and lies at the far one once it's done. Always decoration; the words under it say the same.
 */
export default function Crossing({ share }: { share: number }) {
  const x = 96 + share * 222
  return (
    <div data-light="day" className="harbour scene relative h-28 animate-fade overflow-hidden" aria-hidden>
      <div className="harbour-sky absolute inset-x-0 top-0 h-[74%]" />
      <div className="harbour-sea absolute inset-x-0 bottom-0 h-[26%]" />
      <svg viewBox={`0 0 ${WIDTH} 100`} preserveAspectRatio="xMidYMax slice" className="absolute inset-0 size-full">
        <circle className="harbour-disc" cx="316" cy="32" r="28" opacity=".12" />
        <circle className="harbour-disc" cx="316" cy="32" r="13" />
        <path className="harbour-far" d={`M-60 58c60-18 110-14 170 2s90 10 150 4 130-26 250-12v${SHORE - 52}H-60Z`} />
        <path className="harbour-near" d={`M-60 50c60-10 108 2 150 24H-60ZM350 ${SHORE}c30-22 80-32 160-26v26Z`} />
        <g className="harbour-glints" strokeWidth="1.75" strokeLinecap="round">
          <path d={`M${x - 12} 84h22`} opacity=".7" />
          <path d={`M${x + 14} 91h24`} opacity=".45" />
        </g>
        <g className="text-accent" transform={`translate(${x} ${SHORE - 27}) scale(1.3)`}>
          <Boat />
        </g>
      </svg>
    </div>
  )
}
