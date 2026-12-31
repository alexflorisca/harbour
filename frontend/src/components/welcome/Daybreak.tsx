import clsx from 'clsx'
import { Boat } from '../Scene'

/** Stars, as across, down and how bright. They keep to the sky. */
const STARS = Array.from({ length: 64 }, (_, i) => [(i * 61.8) % 100, (i * 37.3 + i * i * 0.7) % 88, 0.25 + (i % 4) * 0.18])

/**
 * The harbour behind the welcome. It is night when someone arrives, with the lighthouse's beam going slowly over the
 * water, and each step brings the morning on, until it is the light Home has. How far on it is comes from `data-hour`
 * on the `daybreak` around it (index.css).
 */
export function Daybreak() {
  return (
    <div className="fixed inset-0 overflow-hidden" aria-hidden>
      <div className="daybreak-sky absolute inset-x-0 top-0 h-(--sea)" />
      <div className="daybreak-dark absolute inset-x-0 top-0 h-(--sea)">
        {STARS.map(([x, y, opacity], i) => (
          <span
            key={i}
            className={clsx('absolute rounded-full bg-white', i % 5 ? 'size-0.5' : 'size-[3px]', i > 34 && 'max-lg:hidden')}
            style={{ left: `${x}%`, top: `${y}%`, opacity }}
          />
        ))}
      </div>
      <div className="daybreak-sun absolute rounded-full" />
      <svg className="absolute inset-x-0 top-(--sea) h-[6dvh] w-full lg:h-[12dvh] -translate-y-full" viewBox="0 0 100 100" preserveAspectRatio="none">
        <path className="daybreak-far" d="M0 58C12 28 20 40 32 64S52 92 64 82 84 50 100 46V101H0Z" />
        <path className="daybreak-near" d="M56 101C70 94 78 70 86 60S96 50 100 44V101Z" />
      </svg>
      <div className="daybreak-sea absolute inset-x-0 top-(--sea) bottom-0" />
      <div className="daybreak-glints absolute top-(--sea) flex -translate-x-1/2 flex-col items-center gap-2.5 pt-3 lg:gap-3.5">
        {[70, 44, 100].map((width, i) => (
          <span key={width} className="h-0.5 rounded-full bg-white" style={{ width: `${width}%`, marginLeft: `${i * 8}%`, opacity: 0.55 - i * 0.15 }} />
        ))}
      </div>
      <svg viewBox="0 0 28 28" className="daybreak-boat absolute top-(--sea) left-[36%] size-7 -translate-y-[62%] lg:size-12">
        <Boat />
      </svg>
      <div className="daybreak-light absolute">
        <div className="daybreak-dark absolute inset-0">
          <div className="daybreak-beam absolute" />
        </div>
        <svg viewBox="0 0 40 140" className="absolute inset-0 size-full">
          <path className="daybreak-roof" d="M9 28 20 14l11 14Z" />
          <path className="daybreak-tower" d="M12 27h16v15H12zM11 46h18l5 94H6Z" />
          <path className="daybreak-dark fill-white" d="M12 27h16v15H12z" />
          <path className="daybreak-roof" d="M8.500 41h23a1.500 1.500 0 0 1 1.500 1.500v2a1.500 1.500 0 0 1-1.500 1.500h-23A1.500 1.500 0 0 1 7 44.500v-2A1.500 1.500 0 0 1 8.500 41Z" />
          <path className="daybreak-band" d="M9.700 70h20.600l1.400 26H8.300Z" />
        </svg>
        <div className="daybreak-dark daybreak-glow absolute rounded-full" />
      </div>
    </div>
  )
}
