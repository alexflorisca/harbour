import { useQuery } from '@tanstack/react-query'
import { ListChecks, type LucideIcon } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { api, type FoundRecord, type Task } from '../../api'
import { DriveText } from '../DriveText'
import type { Nav } from '../../lib/nav'
import { openInside } from '../../lib/openLink'
import { openRecord, recordDate, recordIcon, recordLabel, useFoundRecords } from '../../lib/records'
import { whenLabel, matchTasks, tasksOnly } from '../../lib/tasks'

/**
 * What a search finds that isn't an item: open tasks for a search of tasks alone, otherwise calendar events,
 * tasks (done ones too), contacts and module records. None when the list is narrowed to a notebook, tag or view.
 */
export function useSearchHits(nav: Nav) {
  const everything = !!nav.q && !nav.notebook && !nav.tag && (nav.view === 'all' || !nav.view)
  const onlyTasks = tasksOnly(nav.q)
  const openTasks = useQuery({ queryKey: ['tasks', 'open', null], queryFn: () => api.tasks(false), enabled: everything })
  const { records } = useFoundRecords(nav.q, everything && !onlyTasks)
  return {
    tasks: everything && onlyTasks ? matchTasks(openTasks.data ?? [], nav.q, 50) : [],
    records: everything && !onlyTasks ? records.slice(0, 6) : [],
  }
}

/** The tasks and records a search found, above the items. */
export default function SearchHits({ tasks, records }: { tasks: Task[]; records: FoundRecord[] }) {
  const navigate = useNavigate()
  const hits = [
    ...tasks.map((t) => ({
      key: t.id,
      icon: ListChecks,
      title: t.text,
      detail: whenLabel(t) || 'Task',
      open: () => openInside(`/tasks?task=${t.id}`),
    })),
    ...records.map((r) => ({
      key: `${r.kind}:${r.id}`,
      icon: recordIcon(r.kind),
      title: r.title,
      detail: `${recordLabel(r.kind)}${r.date ? ` · ${recordDate(r.date)}` : ''}`,
      open: () => openRecord(r.link, navigate),
    })),
  ]
  if (!hits.length) return null
  return (
    <ul className="mb-2 space-y-px border-b border-line pb-2">
      {hits.map(({ key, ...hit }) => (
        <Hit key={key} {...hit} />
      ))}
    </ul>
  )
}

function Hit({ icon: Icon, title, detail, open }: { icon: LucideIcon; title: string; detail: string; open: () => void }) {
  return (
    <li>
      <button
        onClick={open}
        className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2 text-left text-[0.9375rem] hover:bg-panel md:text-sm"
      >
        <Icon size={14} className="shrink-0 text-accent" />
        <span className="min-w-0 flex-1 truncate">
          <DriveText text={title} />
        </span>
        <span className="shrink-0 text-xs text-faint">{detail}</span>
      </button>
    </li>
  )
}
