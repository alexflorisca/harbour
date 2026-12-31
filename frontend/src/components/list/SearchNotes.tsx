import { CalendarDays, X } from 'lucide-react'
import type { api } from '../../api'
import { useNav } from '../../lib/nav'
import SaveSearch from './SaveSearch'

/** How a search was read: the spelling it was corrected to and the dates it understood, each with a way out. */
export default function SearchNotes({ list }: { list: Awaited<ReturnType<typeof api.list>> | undefined }) {
  const nav = useNav()
  return (
    <div className="flex items-center gap-2 px-3 pb-2 text-xs text-muted">
      {list?.corrected && (
        <span>
          Showing results for <span className="font-medium text-ink">{list.corrected}</span>
          {list.uncorrected && (
            <>
              {' · '}
              <button onClick={() => nav.go({ q: list.uncorrected!, item: null })} className="underline hover:text-ink">
                search for “{nav.q}”
              </button>
            </>
          )}
        </span>
      )}
      {list?.understood?.map((u) => (
        <span key={u.label} className="flex items-center gap-1 rounded-lg bg-accent-soft py-0.5 pr-1 pl-1.5 text-accent">
          <CalendarDays size={12} />
          {u.label}
          <button
            onClick={() => nav.go({ q: u.without, item: null })}
            title="Search without this date"
            className="tap rounded-lg p-0.5 hover:bg-accent/15"
          >
            <X size={11} />
          </button>
        </span>
      ))}
      <SaveSearch query={nav.q} name={list?.corrected || nav.q} />
    </div>
  )
}
