import { Check, Clock } from 'lucide-react'
import { useRef } from 'react'
import { Swipe } from '@/components/Swipe'
import { smartDate } from '@/lib/format'
import { type NudgeRow } from './api'
import { useComeBack, useNudgeMenu } from './comeBack'
import { IconButton } from './Row'

/** An email you sent that nobody has answered. Swiped or ticked, its reminder goes; the email itself stays as it is. */
export function Unanswered({ n, onOpen }: { n: NudgeRow; onOpen: (id: string) => void }) {
  const row = useRef<HTMLDivElement>(null)
  const { nudge, putAway } = useComeBack()
  const done = () => void putAway(n.id)
  const { menu, open } = useNudgeMenu({ now: n.at, onPick: (at) => void nudge(n.id, at, n), onClear: done })
  return (
    <>
      <Swipe
        onTick={done}
        collapseOnTick
        snooze={[{ label: 'Later', onClick: () => row.current && open(row.current) }]}
        wrapperClassName="group"
      >
        <div ref={row} className="relative flex items-start gap-3 px-2 py-3">
          <button onClick={() => onOpen(n.id)} className="min-w-0 flex-1 text-left">
            <span className="flex items-baseline gap-2">
              <span className="min-w-0 flex-1 truncate text-[0.9375rem] text-ink/80">To {n.to}</span>
              <span className="shrink-0 text-xs text-faint">{smartDate(n.sent_at)}</span>
            </span>
            <span className="block truncate text-sm text-muted">{n.subject}</span>
          </button>
          <div className="reveals absolute top-1/2 right-1 hidden -translate-y-1/2 gap-0.5 rounded-full bg-panel p-0.5 opacity-0 shadow-card transition group-hover:opacity-100 group-has-[:focus-visible]:opacity-100 md:flex">
            <IconButton label="Remind me again later" onClick={(e) => open(e.currentTarget)}>
              <Clock size={15} />
            </IconButton>
            <IconButton label="Done with this" onClick={done}>
              <Check size={15} />
            </IconButton>
          </div>
        </div>
      </Swipe>
      {menu}
    </>
  )
}
