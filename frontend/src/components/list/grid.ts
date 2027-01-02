import { useQuery } from '@tanstack/react-query'
import { useContext } from 'react'
import { api } from '../../api'
import { useLayout } from '../../lib/layout'
import { useNav } from '../../lib/nav'
import { SideContext } from '../../lib/split'
import { useIsMobile } from '../../lib/useIsMobile'
import { notebookId, useModules } from '../../modules'

/** Tiles as wide as fit, at least ~150px: two abreast in the list column, more when the list fills the page. */
export const TILE_GRID = 'grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-2 md:gap-3'
/** Bigger tiles when the list fills the page. */
export const WIDE_TILE_GRID = 'grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-3'

/** The module keeping the notebook being looked at, if one does: what it shows above the list, and how it's laid out. */
export function useListLayout() {
  const nav = useNav()
  const { listHeaders } = useModules()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const header = listHeaders.find((h) => nav.notebook && nav.notebook === notebookId(caps.data, h.notebook))
  const photos = !!header?.photos
  const receipts = !!nav.notebook && nav.notebook === caps.data?.receipts_notebook
  const scope = photos ? header.notebook : 'items'
  const fallback = photos ? 'grid' : 'list'
  const [layout] = useLayout(scope, fallback)
  return { Header: header?.Header, title: header?.title, photos, receipts, scope, fallback, grid: layout === 'grid' } as const
}

/**
 * Whether the item list fills the page instead of sitting in its column: on desktop, in icon view, with nothing
 * open and not in the side page. App uses it to give the list the whole width.
 */
export function useWideList() {
  const nav = useNav()
  const mobile = useIsMobile()
  const inSide = useContext(SideContext)
  const { grid } = useListLayout()
  return grid && !nav.item && !mobile && !inSide
}
