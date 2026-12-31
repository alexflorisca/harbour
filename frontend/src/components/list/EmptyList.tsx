import { Folder, Inbox, Pin } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { Nav } from '../../lib/nav'
import { EmptyState, NoMatches } from '../EmptyState'
import SampleNotes from '../SampleNotes'

/** For an empty library: notes to bring over, or made-up ones to try it with. */
function Start() {
  return (
    <div className="flex flex-wrap justify-center gap-2">
      <Link to="/settings?tab=import" className="btn-primary">
        Bring notes from another app
      </Link>
      <SampleNotes />
    </div>
  )
}

/** What stands in for a list with nothing in it. `whole` when it's the whole library, not one notebook or tag. */
export default function EmptyList({ q, view, whole, newLabel }: Pick<Nav, 'q' | 'view'> & { whole: boolean; newLabel: string }) {
  if (q) return <NoMatches q={q} />
  if (view === 'trash')
    return (
      <EmptyState scene="basket" title="Trash is empty" className="pt-4 pb-10">
        Deleted items wait here until the trash is emptied.
      </EmptyState>
    )
  if (view === 'drive') return <EmptyState icon={<Folder size={22} />} title="This folder is empty" className="pt-10 pb-10" />
  if (view === 'pinned')
    return (
      <EmptyState icon={<Pin size={22} />} title="Nothing pinned yet" className="pt-10 pb-10">
        Pin something to keep it here.
      </EmptyState>
    )
  return (
    <EmptyState icon={<Inbox size={22} />} title="Nothing here yet" className="pt-10 pb-10" action={whole && <Start />}>
      {newLabel.replace('New', 'Add a')}, or drop files anywhere.
    </EmptyState>
  )
}
