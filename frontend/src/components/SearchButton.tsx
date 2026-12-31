import { Search } from 'lucide-react'
import { useLocation } from 'react-router-dom'
import { useOpenSearch } from '../lib/search'

/** Opens the search, with what this page holds first. In the same corner of every page. */
export default function SearchButton() {
  const open = useOpenSearch()
  const { pathname, search } = useLocation()
  return (
    <button
      type="button"
      onClick={() => open(pathname + search)}
      aria-label="Search"
      title="Search"
      className="press tap relative grid size-8 shrink-0 place-items-center rounded-full text-muted transition hover:bg-raised hover:text-ink"
    >
      <Search className="size-5 md:size-4" />
    </button>
  )
}
