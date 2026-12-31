import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Command } from 'cmdk'
import { BookmarkCheck, BookmarkPlus, List, ListChecks, type LucideIcon } from 'lucide-react'
import { toast } from 'sonner'
import { api, type FoundRecord, type ListItem, type Task } from '../../api'
import { DriveText } from '../DriveText'
import { driveParts } from '../../lib/driveLinks'
import { Highlight, ItemGlyph, smartDate, Snippet } from '../../lib/format'
import { rememberSearch } from '../../lib/recent'
import type { SearchHit } from '../../module'
import { recordDate, recordIcon, recordLabel } from '../../lib/records'
import { showError } from '../../lib/showError'
import { whenLabel } from '../../lib/tasks'
import { groupClass, MeaningBadge, rowClass } from './parts'

export function TaskRows({ tasks, query, onOpen }: { tasks: Task[]; query: string; onOpen: (task: Task) => void }) {
  return tasks.map((t) => (
    <Command.Item key={t.id} value={`task:${t.id}`} onSelect={() => onOpen(t)} className={rowClass}>
      <ListChecks size={16} className="shrink-0 text-faint" />
      <span className="truncate">
        {driveParts(t.text).some((p) => typeof p !== 'string') ? <DriveText text={t.text} /> : <Highlight text={t.text} query={query} />}
      </span>
      <span className="ml-auto shrink-0 text-xs text-faint">
        {[t.list && `#${t.list}`, whenLabel(t) || (!t.list && 'Task')].filter(Boolean).join(' · ')}
      </span>
    </Command.Item>
  ))
}

/** Calendar events, contacts and module records, which live outside notes. */
export function RecordRows({ records, query, onOpen }: { records: FoundRecord[]; query: string; onOpen: (record: FoundRecord) => void }) {
  return records.map((r) => {
    const Icon = recordIcon(r.kind)
    return (
      <Command.Item key={`${r.kind}:${r.id}`} value={`record:${r.kind}:${r.id}`} onSelect={() => onOpen(r)} className={rowClass}>
        <Icon size={16} className="shrink-0 text-faint" />
        <span className="truncate">
          <Highlight text={r.title} query={query} />
        </span>
        <span className="ml-auto shrink-0 text-xs text-faint">
          {[recordLabel(r.kind), r.date && recordDate(r.date)].filter(Boolean).join(' · ')}
        </span>
      </Command.Item>
    )
  })
}

export function ItemRows({ items, query, onOpen }: { items: ListItem[]; query: string; onOpen: (item: ListItem) => void }) {
  return items.map((item) => (
    <Command.Item key={item.id} value={item.id} onSelect={() => onOpen(item)} className="flex cursor-pointer gap-3 rounded-lg px-3 py-2.5">
      <ItemGlyph item={item} size={16} className="mt-0.5 shrink-0 text-faint" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate text-[0.9375rem] font-medium md:text-sm">
            {item.title ? <Highlight text={item.title} query={query} /> : 'Untitled'}
          </span>
          {item.match === 'meaning' && <MeaningBadge />}
          <span className="ml-auto shrink-0 text-2xs text-faint">{smartDate(item.updated_at)}</span>
        </div>
        {item.snippet && (
          <p className="mt-0.5 line-clamp-2 text-[0.8125rem] text-muted">
            <Snippet text={item.snippet} />
          </p>
        )}
      </div>
    </Command.Item>
  ))
}

/** What one kind of place found: a plant with its picture, an email by who wrote it. */
export function PlaceRows({
  hits,
  query,
  icon: Icon,
  onOpen,
}: {
  hits: SearchHit[]
  query: string
  icon: LucideIcon
  onOpen: (hit: SearchHit) => void
}) {
  return hits.map((h) =>
    h.item ? (
      <ItemRows key={h.id} items={[h.item]} query={query} onOpen={() => onOpen(h)} />
    ) : (
      <Command.Item key={h.id} value={`here:${h.id}`} onSelect={() => onOpen(h)} className={rowClass}>
        {h.picture ?? <Icon size={16} className="shrink-0 text-faint" />}
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">
            <Highlight text={h.title} query={query} />
          </span>
          {h.detail && (
            <span className="block truncate text-[0.8125rem] text-muted">
              <Highlight text={h.detail} query={query} />
            </span>
          )}
        </span>
        {h.note && <span className="shrink-0 text-xs text-faint">{h.note}</span>}
      </Command.Item>
    ),
  )
}

/** Whether the search is saved, and saving it, under its words with any typos corrected. */
export function useSavedSearch(q: string, corrected: string | null | undefined, open: boolean) {
  const qc = useQueryClient()
  const saved = useQuery({ queryKey: ['searches'], queryFn: api.searches, enabled: open })
  const alreadySaved = !!q && !!saved.data?.some((s) => s.query === q)
  const save = useMutation({
    mutationFn: (query: string) => api.saveSearch((corrected || query).slice(0, 100), query),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['searches'] })
      toast.success('Search saved', { description: 'It’s under Saved searches in the sidebar.' })
    },
    onError: showError,
  })
  return { alreadySaved, saving: save.isPending, save: () => save.mutate(q) }
}

/** What to do with the search itself. */
export function ThisSearch({ q, search, onSeeAll }: { q: string; search: ReturnType<typeof useSavedSearch>; onSeeAll: () => void }) {
  const { alreadySaved, saving, save } = search
  return (
    <Command.Group heading="This search" className={groupClass}>
      <Command.Item value="search:all" onSelect={onSeeAll} className={rowClass}>
        <List size={15} className="text-faint" />
        See all results for “{q}”
      </Command.Item>
      <Command.Item
        value="search:save"
        disabled={alreadySaved || saving}
        onSelect={() => {
          rememberSearch(q)
          save()
        }}
        className={rowClass}
      >
        {alreadySaved ? (
          <>
            <BookmarkCheck size={15} className="text-accent" />
            Saved in the sidebar
          </>
        ) : (
          <>
            <BookmarkPlus size={15} className="text-faint" />
            Save this search
          </>
        )}
      </Command.Item>
    </Command.Group>
  )
}
