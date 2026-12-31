import clsx from 'clsx'
import { Check, Receipt, Search } from 'lucide-react'
import type { ReactNode } from 'react'

/** How tall each bar of the voice is, in rem. */
const VOICE = [7, 13, 20, 11, 24, 16, 9, 18, 22, 12, 6, 14, 19, 9, 5].map((h) => h / 16)

/** What Harbour does, as five small examples over the water. The lighthouse's beam lights each up as it passes. */
export function Panels() {
  return (
    <ul className="grid grid-cols-2 gap-3 lg:gap-5">
      <Panel i={0} lit="top" says="Find anything with one search" className="col-span-2">
        <span className="daybreak-well -mx-1 -mt-1 flex items-center gap-2 rounded-full px-3 py-1.5 lg:gap-3 lg:px-4 lg:py-2.5">
          <Search strokeWidth={2} className="daybreak-tint size-[1.15em]" /> boiler warranty
        </span>
      </Panel>
      <Panel i={1} lit="middle" says="Say it, and it’s captured">
        <span className="flex h-6 items-center gap-[3px] lg:h-8">
          {VOICE.map((height, i) => (
            <span key={i} className="daybreak-voice w-[3px] rounded-full lg:w-1" style={{ height: `${height}rem` }} />
          ))}
        </span>
        <span className="daybreak-quiet mt-1.5 block">“Book the boiler service”</span>
      </Panel>
      <Panel i={2} lit="middle" says="See only what matters now">
        <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 leading-tight">
          <span className="daybreak-well daybreak-tint rounded-lg px-2 py-1.5 font-semibold tabular-nums">13:00</span>
          <span>
            Lunch
            <br />
            with Sam
          </span>
        </span>
      </Panel>
      <Panel i={3} lit="bottom" says="Recipes fill your shopping list">
        <span className="flex items-center gap-2">
          <span className="daybreak-voice daybreak-tick grid size-[1.15em] shrink-0 place-items-center rounded-full">
            <Check strokeWidth={3.5} className="size-[0.7em]" />
          </span>
          Arborio rice
        </span>
        <span className="mt-1.5 flex items-center gap-2">
          <span className="daybreak-quiet size-[1.15em] shrink-0 rounded-full border-[1.5px] border-current" /> 2 lemons
        </span>
      </Panel>
      <Panel i={4} lit="bottom" says="Payments find their receipts">
        <span className="flex flex-wrap justify-between gap-x-2">
          Garden shop <span className="tabular-nums">£24.00</span>
        </span>
        <span className="daybreak-tint mt-1.5 flex items-center gap-1.5 font-semibold">
          <Receipt strokeWidth={2} className="size-[1.15em] shrink-0" /> Receipt found
        </span>
      </Panel>
    </ul>
  )
}

function Panel({
  i,
  lit,
  says,
  className,
  children,
}: {
  i: number
  /** How high it is, which says when the beam gets to it. */
  lit: 'top' | 'middle' | 'bottom'
  says: string
  className?: string
  /** The example, which is only a picture: `says` is what it shows. */
  children: ReactNode
}) {
  return (
    <li className={clsx('animate-enter', className)} style={{ animationDelay: `${400 + i * 250}ms`, animationDuration: '1.2s' }}>
      <div
        className="daybreak-panel relative flex h-full flex-col justify-between gap-2.5 overflow-hidden rounded-2xl border p-3 text-xs text-white lg:gap-7 lg:rounded-3xl lg:p-5 lg:text-base"
      >
        <span className="daybreak-lit absolute inset-0" data-lit={lit} aria-hidden />
        <span className="relative block" aria-hidden>
          {children}
        </span>
        <span className="relative text-[0.8125rem] leading-tight font-semibold text-balance lg:text-base lg:leading-tight">{says}</span>
      </div>
    </li>
  )
}
