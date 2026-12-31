// Settings: put the sidebar's entries in any order, move some under More or hide them, and show folders as sections.
import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { ArrowDown, ArrowUp, GripVertical, PanelLeft, RotateCcw } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import Choose from '../../components/Choose'
import { api } from '../../api'
import { useModules } from '../../modules'
import {
  allRows,
  displayOf,
  EMPTY,
  linkId,
  ownId,
  put,
  useSaveSidebarLayout,
  useSidebarLayout,
  type Display,
  type Show,
  type Spot,
} from '../../lib/sidebar'
import { setSidebarMode, useSidebarMode, type SidebarMode } from '../../lib/sidebarMode'
import { foldersKept, setFoldersKept } from '../../lib/sidebarFolders'
import Tabs from '../../components/Tabs'
import type { NavLink } from '../../module'
import { Card, Switch } from './parts'
import { sayDone } from '../../lib/undo'

const SHOWS: { id: Show; label: string }[] = [
  { id: 'shown', label: 'In the sidebar' },
  { id: 'more', label: 'Under More' },
  { id: 'hidden', label: 'Hidden' },
]

// For a page, which can also go in one of the groups.
const ALONE: { value: Spot | 'hidden'; label: string }[] = [
  { value: 'shown', label: 'On its own' },
  { value: 'more', label: 'Under More' },
  { value: 'hidden', label: 'Hidden' },
]

const MODES: { id: SidebarMode; label: string }[] = [
  { id: 'expanded', label: 'Expanded' },
  { id: 'collapsed', label: 'Icons only' },
  { id: 'hover', label: 'Icons, open on hover' },
]

const select = 'field field-small flex w-auto items-center gap-1.5 text-left'
const DISPLAYS: { value: Display; label: string }[] = [
  { value: 'folder', label: 'Folder' },
  { value: 'section', label: 'Section' },
]

export function SidebarCard() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const { links } = useModules()
  const layout = useSidebarLayout()
  const mode = useSidebarMode()
  const save = useSaveSidebarLayout()
  // The layout while something is being dragged, saved when it's let go.
  const [preview, setPreview] = useState<string[] | null>(null)
  const [dragging, setDragging] = useState<string | null>(null)
  const [keep, setKeep] = useState(foldersKept)
  const now = preview ? { ...layout, order: preview } : layout
  const rows = allRows(links, caps.data, now)
  const { links: placedLinks, entries, top, inside, ids } = rows
  const groups = [...new Set(links.flatMap((l) => (l.group ? [l.group] : [])))]
  const customised = [layout.order, layout.show, layout.display, layout.group].some((part) => Object.keys(part).length > 0)

  // Opened from the sidebar's "Customise sidebar": scroll this card into view.
  const card = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (window.location.hash === '#sidebar') card.current?.scrollIntoView({ block: 'start' })
  }, [])

  /** The rows a row moves among: the others in its group, or the entries. */
  const among = (id: string) => {
    const link = placedLinks.find((l) => ownId(l) === id)
    return link?.group ? inside(linkId(link)) : top
  }
  /** Every row, with one moved to another place among its own. */
  const moved = (id: string, to: number) => {
    const list = among(id).filter((x) => x !== id)
    list.splice(Math.max(0, Math.min(to, list.length)), 0, id)
    return [...list, ...ids.filter((x) => !list.includes(x))]
  }
  const dragOver = (id: string) => {
    if (!dragging || dragging === id) return
    const list = among(dragging)
    // An entry dragged over what's inside a group goes past the group.
    const link = placedLinks.find((l) => ownId(l) === id)
    const over = list.includes(id) ? id : link && linkId(link)
    if (over && over !== dragging && list.includes(over)) setPreview(moved(dragging, list.indexOf(over)))
  }
  const setShow = (id: string, show: Show) => {
    const next = { ...layout.show }
    if (show === 'shown') delete next[id]
    else next[id] = show
    save.mutate({ ...layout, order: ids, show: next })
  }
  /** Puts a link in a group, on its own, under More or out of sight. */
  const setPlace = (link: NavLink, place: Spot | 'hidden') => {
    const id = ownId(link)
    if (place === 'hidden') return setShow(id, 'hidden')
    // Going into a group, it goes to its end; coming out of one, just after it.
    const last = inside(place).findLast((x) => x !== id)
    const next = ids.filter((x) => x !== id)[ids.indexOf(id)]
    const by = last ? { after: last } : link.group && !place.startsWith('group:') ? { after: linkId(link) } : next ? { before: next } : null
    save.mutate(put(layout, rows, id, place, by))
  }
  const setDisplay = (id: string, display: Display) => save.mutate({ ...layout, order: ids, display: { ...layout.display, [id]: display } })

  return (
    <div ref={card} id="sidebar" className="scroll-mt-4">
      <Card
        icon={<PanelLeft size={18} />}
        title="Sidebar"
        description="Reorder it here or by dragging things in the sidebar itself, choose what goes in each folder, tuck what you use less under More, or hide it. Settings and Trash stay at the bottom."
      >
        <div className="hidden space-y-2 md:block">
          <p className="text-sm font-medium">Show the sidebar</p>
          <Tabs
            label="How the sidebar shows"
            current={mode}
            tabs={MODES.map((m) => ({ key: m.id, label: m.label, go: () => setSidebarMode(m.id) }))}
          />
          <p className="text-xs text-faint">
            {mode === 'expanded'
              ? 'The whole sidebar is always shown.'
              : mode === 'collapsed'
                ? 'The sidebar shows only its icons.'
                : 'The sidebar shows only its icons, and opens over the page when the mouse is on it.'}{' '}
            Kept for this device.
          </p>
        </div>
        <div className="flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium">Keep folders open</p>
            <p className="text-xs text-faint">
              {keep
                ? 'A folder you open in the sidebar stays open until you close it.'
                : 'Folders you open in the sidebar close again the next time Harbour opens.'}{' '}
              Kept for this device.
            </p>
          </div>
          <Switch
            label="Keep folders open"
            on={keep}
            onChange={(on) => {
              setFoldersKept(on)
              setKeep(on)
            }}
          />
        </div>
        <ul className="-my-1 divide-y divide-line/70" onDragOver={(e) => dragging && e.preventDefault()}>
          {ids.map((id) => {
            const link = placedLinks.find((l) => ownId(l) === id)
            const entry = entries.find((e) => e.id === id)
            const { icon: Icon, label } = (link ?? entry)!
            const show = layout.show[id] ?? 'shown'
            const display = entry && displayOf(entry, layout)
            const list = among(id)
            const i = list.indexOf(id)
            return (
              <li
                key={id}
                draggable
                onDragStart={(e) => {
                  e.dataTransfer.effectAllowed = 'move'
                  setDragging(id)
                  setPreview(ids)
                }}
                onDragEnter={() => dragOver(id)}
                onDrop={(e) => e.preventDefault()}
                onDragEnd={() => {
                  if (preview && preview.join() !== layout.order.join()) save.mutate({ ...layout, order: ids })
                  setPreview(null)
                  setDragging(null)
                }}
                className={clsx(
                  'flex flex-wrap items-center gap-x-2 gap-y-1.5 py-2.5',
                  dragging === id && 'opacity-50',
                  show === 'hidden' && 'text-faint',
                  link?.group && 'pl-7',
                )}
              >
                <GripVertical size={16} className="hidden shrink-0 cursor-grab text-faint md:block" aria-hidden />
                <Icon size={17} className={clsx('shrink-0', show === 'hidden' ? 'text-faint' : 'text-muted')} aria-hidden />
                <div className="min-w-0 flex-1 basis-24">
                  <p className={clsx('truncate', show !== 'hidden' && 'font-medium')}>{label}</p>
                  {entry?.hint && <p className="truncate text-xs text-faint">{entry.hint}</p>}
                </div>
                <div className="ml-auto flex items-center gap-1.5">
                  {display && (
                    <Choose
                      label={`How ${label} shows`}
                      value={show === 'more' ? 'folder' : display}
                      disabled={show !== 'shown'}
                      title={show === 'more' ? 'Everything under More is a folder' : undefined}
                      options={DISPLAYS}
                      onChange={(to) => setDisplay(id, to)}
                      className={select}
                    />
                  )}
                  {link ? (
                    <Choose
                      label={`Where ${label} shows`}
                      value={show !== 'shown' ? show : link.group ? (`group:${link.group}` as const) : 'shown'}
                      options={[...groups.map((g) => ({ value: `group:${g}` as const, label: `In ${g}` })), ...ALONE]}
                      onChange={(to) => setPlace(link, to)}
                      className={select}
                    />
                  ) : (
                    <Choose
                      label={`Where ${label} shows`}
                      value={show}
                      options={SHOWS.map((s) => ({ value: s.id, label: s.label }))}
                      onChange={(to) => setShow(id, to)}
                      className={select}
                    />
                  )}
                  <div className="flex shrink-0">
                    <button
                      aria-label={`Move ${label} up`}
                      disabled={i === 0}
                      onClick={() => save.mutate({ ...layout, order: moved(id, i - 1) })}
                      className="tap press rounded-lg p-1.5 text-faint hover:bg-raised hover:text-ink disabled:opacity-30"
                    >
                      <ArrowUp size={15} />
                    </button>
                    <button
                      aria-label={`Move ${label} down`}
                      disabled={i === list.length - 1}
                      onClick={() => save.mutate({ ...layout, order: moved(id, i + 1) })}
                      className="tap press rounded-lg p-1.5 text-faint hover:bg-raised hover:text-ink disabled:opacity-30"
                    >
                      <ArrowDown size={15} />
                    </button>
                  </div>
                </div>
              </li>
            )
          })}
        </ul>
        <div className="flex items-center justify-between gap-3 pt-1">
          <p className="text-xs text-faint">
            More appears near the end of the sidebar once something is in it. A section shows its contents under a heading, always open.
            Kept for every device.
          </p>
          {customised && (
            <button
              onClick={() =>
                save.mutate(EMPTY, {
                  onSuccess: () =>
                    sayDone(
                      'Sidebar reset',
                      () => save.mutateAsync(layout),
                      () => {},
                    ),
                })
              }
              className="press flex shrink-0 items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-sm text-muted hover:bg-raised hover:text-ink"
            >
              <RotateCcw size={14} /> Reset
            </button>
          )}
        </div>
      </Card>
    </div>
  )
}
