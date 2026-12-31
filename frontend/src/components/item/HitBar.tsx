import { ChevronDown, ChevronUp, X } from 'lucide-react'
import type { SearchHits } from '../../lib/hits'
import { keys } from '../../lib/keys'
import { useKeydown } from '../../lib/useKeydown'

/** "3 of 12" with previous and next, for stepping through the search words in an item. ⌘G and ⇧⌘G work too. */
export default function HitBar({ hits }: { hits: SearchHits }) {
  const { go } = hits
  useKeydown((e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'g') {
      e.preventDefault()
      go(e.shiftKey ? -1 : 1)
    }
  })
  return (
    <div className="pointer-events-none sticky top-3 z-10 flex h-0 justify-end px-4">
      <div className="pointer-events-auto flex h-8 items-center gap-0.5 rounded-full border border-line bg-bg/95 pr-1 pl-3 text-xs text-muted shadow-card backdrop-blur">
        <span className="mr-1 tabular-nums">
          {hits.index + 1} of {hits.count}
        </span>
        <button onClick={() => go(-1)} title={keys('Previous match (⇧⌘G)')} className="tap rounded-full p-1 hover:bg-raised hover:text-ink">
          <ChevronUp size={14} />
        </button>
        <button onClick={() => go(1)} title={keys('Next match (⌘G)')} className="tap rounded-full p-1 hover:bg-raised hover:text-ink">
          <ChevronDown size={14} />
        </button>
        <button onClick={hits.clear} title="Hide highlights" className="tap rounded-full p-1 hover:bg-raised hover:text-ink">
          <X size={13} />
        </button>
      </div>
    </div>
  )
}
