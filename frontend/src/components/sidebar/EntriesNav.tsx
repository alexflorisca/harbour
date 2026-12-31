import { useRef, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { put, useSaveSidebarLayout } from '../../lib/sidebar'
import { useDragRows } from './useDragRows'
import { useSidebarState } from './useSidebar'

/** The sidebar's list, whose rows can be dragged to where they should be. A line shows where one would land. */
export function EntriesNav({ className, children }: { className?: string; children: ReactNode }) {
  const nav = useRef<HTMLElement>(null)
  const { layout, rows, folders } = useSidebarState()
  const save = useSaveSidebarLayout()
  const held = useDragRows(nav, {
    canGroup: (id) => id.startsWith('link:'),
    open: (id) => folders.toggle(id),
    onDrop: (id, { spot, by }) => save.mutate(put(layout, rows, id, spot, by)),
  })
  const label = held && (rows.entries.find((e) => e.id === held.id) ?? rows.links.find((l) => `link:${l.label}` === held.id))
  return (
    <nav ref={nav} className={className}>
      {children}
      {/* Part of the sidebar as far as the mouse is concerned, so one that opens on hover stays open during a drag. */}
      {held &&
        label &&
        createPortal(
          <div className="fixed inset-0 z-60 cursor-grabbing">
            {held.drop && (
              <div
                data-drop-line
                className="absolute h-0.5 -translate-y-1/2 rounded-full bg-accent"
                style={{ top: held.drop.top, left: held.drop.left, width: held.drop.width }}
              />
            )}
            <div
              className="absolute flex items-center gap-2.5 rounded-lg bg-panel px-3 py-1.5 text-sm font-medium text-ink shadow-float"
              style={{ left: held.x + 10, top: held.y - 16 }}
            >
              <label.icon size={16} className="text-accent" />
              {label.label}
            </div>
          </div>,
          document.body,
        )}
    </nav>
  )
}
