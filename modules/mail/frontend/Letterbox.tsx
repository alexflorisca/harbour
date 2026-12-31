import clsx from 'clsx'
import { Backdrop, Drawing, QUAY, Quay } from '@/components/Backdrop'
import { lightAt } from '@/lib/light'
import type { Inbox } from './api'
import { envelopes } from './days'

/** The top of the quay, in sixtieths of the strip's height. The letterbox stands on it. */
const TOP = 45

/**
 * A letterbox on the quay, as full as the inbox: fewer letters look out of it as mail is archived, until it's empty
 * and its flag folds down. A thin strip on a phone, since the summary above it can be long,
 * and about twice the size on desktop. The list says the same.
 */
export function Letterbox({ v }: { v: Inbox }) {
  const full = envelopes(v)
  return (
    <div
      data-light={lightAt(new Date().getHours())}
      className="harbour harbour-edges relative -mx-5 mt-2 h-[60px] animate-fade overflow-hidden md:-mx-1 md:mt-4 md:h-[120px]"
      aria-hidden
    >
      <div className="harbour-haze absolute inset-x-0 top-0 h-[38px] md:h-[76px]" />
      <div className="harbour-sun harbour-sun-small absolute top-[11px] left-[16%] size-3.5 md:top-[20px] md:size-6 -translate-x-1/2 rounded-full" />
      <svg viewBox="0 0 1000 100" preserveAspectRatio="none" className="absolute inset-x-0 top-6 h-3.5 w-full md:top-[50px] md:h-[26px]">
        <path className="harbour-far" d="M0 58C90 24 170 28 260 56S430 90 520 80s170-50 280-44 150 26 200 20v44H0Z" />
      </svg>
      <div className="harbour-sea absolute inset-x-0 top-[38px] bottom-0 md:top-[76px]" />
      <div className="harbour-glint absolute top-[44px] left-[16%] h-[1.5px] w-4 md:top-[87px] md:h-0.5 md:w-6 -translate-x-1/2 rounded-full opacity-80" />
      <div className="harbour-glint absolute top-[49px] left-[16%] h-[1.5px] w-2.5 md:top-[95px] md:h-0.5 md:w-4 -translate-x-1/3 rounded-full opacity-50" />
      <svg viewBox="0 0 100 60" preserveAspectRatio="none" className="absolute inset-0 size-full">
        {[62, 77, 92].map((x) => (
          <path key={x} className="harbour-near" d={`M${x} ${TOP + 3}h.8v12h-.8Z`} />
        ))}
        <path className="harbour-tower" d={`M58 ${TOP}h42v3.5H58Z`} />
      </svg>
      <svg
        viewBox="0 0 60 42"
        className="absolute bottom-[25%] left-[82%] h-[42px] w-[60px] -translate-x-1/2 overflow-visible md:h-[80px] md:w-[114px]"
      >
        <Box full={full} />
      </svg>
    </div>
  )
}

/** The letterbox itself, 60 by 42 and standing on the ground, with `full` letters of five in it. */
function Box({ full }: { full: number }) {
  return (
    <g data-letters={full}>
      <path className="harbour-near" d="M36 26h4v16h-4Z" />
      {/* The far wall of the box, then the letters in a square stack, then the near side over them. */}
      <path className="cover-strong" d="M20 28V17a7.5 8 0 0 1 15 0v11Z" />
      {[4, 3, 2, 1, 0].map((i) => (
        <g key={i} className={clsx('transition-[opacity,translate] duration-700 ease-in-out', i >= full && '-translate-x-2 opacity-0')}>
          <g transform={`translate(${16.5 - i * 1.7} ${13.8 - i * 0.55})`}>
            <rect className="harbour-gull" x=".5" y=".5" width="21" height="13" rx="1.8" />
            <path
              className="harbour-gulls"
              strokeWidth="1.1"
              strokeLinejoin="round"
              strokeLinecap="round"
              fill="none"
              d="M2.3 2.4 11 8.2l8.7-5.8"
            />
          </g>
        </g>
      ))}
      <path className="cover-bright" d="M25.5 9H46a8 8 0 0 1 8 8v11H25.5Z" />
      <path className="cover-mid" d="M20 28h34v1.5H20Z" />
      <path
        className={clsx('cover-strong origin-[45px_18px] transition-[rotate] duration-700 ease-in-out', !full && '-rotate-90')}
        d="M44 20V2.5h8V8h-6v12Z"
      />
    </g>
  )
}

/** The same behind the whole page, on a wide window. Without `v` there's no telling how full it is yet, and only the quay is there. */
export function LetterboxBehind({ main, v }: { main: HTMLElement | null; v?: Inbox }) {
  return (
    <Backdrop main={main} hills={1} sun={(p) => ({ x: p.side * 0.5 })}>
      {(p) => {
        // Closer to the edge of a narrow side, but never cut off by it.
        const size = Math.min(3.4 * p.grow, p.side / 90)
        return (
          <Drawing>
            <Quay v={p} on="right" />
            {v && (
              <g transform={`translate(${p.right + p.side * (p.top ? 0.45 : 0.36)} ${p.horizon + QUAY - 42 * size}) scale(${size})`}>
                <Box full={envelopes(v)} />
              </g>
            )}
          </Drawing>
        )
      }}
    </Backdrop>
  )
}
