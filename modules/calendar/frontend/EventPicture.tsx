import { parseISO } from 'date-fns'
import type { CalendarEvent } from '@/api'
import { Boat } from '@/components/Scene'
import { along, lightAt, sunHeight } from '@/lib/light'

const WIDTH = 448
/** Where the water starts, out of 120. */
const SHORE = 88

/**
 * An event as Home shows it: a boat on the day's horizon, early on the left and late on the right, beside the sun or
 * the moon as it will stand at that hour. All day is the middle of the day. Always decoration; the time is written under it.
 */
export default function EventPicture({ event: e }: { event: CalendarEvent }) {
  const start = parseISO(e.start)
  if (e.all_day) start.setHours(13, 0)
  const light = lightAt(start.getHours())
  const night = light === 'night'
  // Clear of the buttons on the right, which the sun would sit behind.
  const x = 60 + along(start) * 270
  const y = night ? 34 : SHORE - 8 - sunHeight(start) * 46

  return (
    <div data-light={light} className="harbour on-panel absolute inset-0 overflow-hidden" aria-hidden>
      <div className="harbour-sky absolute inset-x-0 top-0 h-[73.4%]" />
      <div className="harbour-sea absolute inset-x-0 bottom-0 h-[26.6%]" />
      <svg viewBox={`0 0 ${WIDTH} 120`} preserveAspectRatio="xMidYMax slice" className="absolute inset-0 size-full">
        {night ? (
          <>
            <g className="harbour-lamp">
              {[
                [36, 30],
                [112, 18],
                [176, 44],
                [236, 22],
                [302, 48],
                [404, 62],
              ].map(([cx, cy]) => (
                <circle key={cx} cx={cx} cy={cy} r="1.200" />
              ))}
            </g>
            <path
              className="harbour-moon"
              transform={`translate(${x - 58} 12) scale(.55)`}
              d="M40 10a23 23 0 1 0 14 32A19 19 0 0 1 40 10Z"
            />
          </>
        ) : (
          <>
            <circle className="harbour-disc" cx={x} cy={y} r="30" opacity=".12" />
            <circle className="harbour-disc" cx={x} cy={y} r="15" />
          </>
        )}
        <path className="harbour-far" d={`M0 70c50-20 92-16 150 0s112 16 176 4 90-16 122-10v${SHORE - 64}H0Z`} />
        <path className="harbour-near" d={`M0 80c40-8 70-5 104 4s50 4 60 4H0ZM330 ${SHORE}c24-12 60-14 118-13v13Z`} />
        <g className="harbour-glints" strokeWidth="1.75" strokeLinecap="round">
          <path d={`M${x - 26} 101h20`} opacity=".7" />
          <path d={`M${x + 8} 107h24`} opacity=".5" />
          <path d={`M${x - 12} 113h26`} opacity=".3" />
        </g>
        <g className="text-accent" transform={`translate(${x + 14} ${SHORE - 31}) scale(1.5)`}>
          <Boat />
        </g>
      </svg>
    </div>
  )
}
