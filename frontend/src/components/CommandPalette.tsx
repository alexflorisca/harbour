import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Command } from 'cmdk'
import { ArrowLeft, AudioLines, Book, Columns2, Hash, Keyboard, ListChecks, Loader2, Plus, Search, Settings, ShoppingCart, Sparkles, Users, X } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { askedBeside, closeBeside, markBeside, openBeside, toggleBeside, useSplit, useSplitNavigate, wantsBeside } from '../lib/split'
import { useIsMobile } from '../lib/useIsMobile'
import { openGoogleFile } from '../lib/driveLinks'
import { openInside, openLink } from '../lib/openLink'
import { forNotesOnly } from '../lib/search'
import { useSearchPlaces } from '../lib/searchPlaces'
import { api, type ListItem } from '../api'
import { complete } from '../lib/operators'
import { matchTasks, tasksOnly, whenLabel } from '../lib/tasks'
import { rememberSearch } from '../lib/recent'
import { openRecord, recordDate, recordIcon, recordLabel, useFoundRecords } from '../lib/records'
import type { NewKind, SearchHit } from '../module'
import { useModules } from '../modules'
import { keys } from '../lib/keys'
import { useHints } from '../lib/shortcuts'
import { startMeeting } from '../lib/meetings'
import PlusStar from './PlusStar'
import { ItemRows, PlaceRows, RecordRows, TaskRows, ThisSearch, useSavedSearch } from './palette/results'
import { Pills, PlaceHeading, Recent, AskRow, SearchTips, groupClass, rowClass } from './palette/parts'
import { Preview, type Previewed } from './palette/Preview'

/** How many of the page's own are listed above everything else, and when they're all that's searched. */
const FIRST = 4
const NARROWED = 30

const said = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(' · ') || undefined

interface Props {
  open: boolean
  /** The address of the page it was opened on: what that page holds comes first. */
  from: string
  onOpenChange: (open: boolean) => void
  onNewNote: () => void
  /** The kinds of note modules make, each with what starts one. */
  creators: (NewKind & { run: () => void })[]
  onAddTask: () => void
  /** Absent when spoken commands are turned off. */
  onCommand?: () => void
  onType: () => void
  onShortcuts: () => void
}

export default function CommandPalette({ open, from, onOpenChange, onNewNote, creators, onAddTask, onCommand, onType, onShortcuts }: Props) {
  // Shift+Enter or Shift-click opens a result side by side, on desktop.
  const navigate = useSplitNavigate()
  const qc = useQueryClient()
  const mobile = useIsMobile()
  const split = useSplit()
  const { links } = useModules()
  const [input, setInput] = useState('')
  const [q, setQ] = useState('')
  const [selected, setSelected] = useState('')
  const list = useRef<HTMLDivElement>(null)
  // Whether someone has moved the highlight since they last typed.
  const moved = useRef(false)
  // The one kind of thing the search is narrowed to, by its pill.
  const [only, setOnly] = useState<string | null>(null)
  const { here, places } = useSearchPlaces(from)
  const narrowed = places.find((p) => p.id === only)
  const place = narrowed ?? here

  useEffect(() => {
    const t = setTimeout(() => setQ(input.trim()), 60)
    return () => clearTimeout(t)
  }, [input])
  useEffect(() => {
    if (open) api.warmSearch()
    else {
      setInput('')
      setOnly(null)
      moved.current = false
    }
  }, [open])

  const everything = open && !narrowed
  const results = useQuery({
    queryKey: ['palette', q],
    queryFn: ({ signal }) => api.list({ q, limit: 20 }, signal),
    enabled: everything && q.length > 0 && !tasksOnly(q),
    placeholderData: keepPreviousData,
    refetchInterval: (query) => (query.state.data?.meaning_pending ? 1000 : false),
  })
  const openTasks = useQuery({ queryKey: ['tasks', 'open', null], queryFn: () => api.tasks(false), enabled: open })
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, enabled: open })
  const asksPlace = open && !!place && (place.notes || !forNotesOnly(q))
  const found = useQuery({
    queryKey: ['search-place', place?.id, place === here ? from : null, q, narrowed ? NARROWED : FIRST],
    queryFn: ({ signal }) =>
      place!.find(q, {
        qc,
        caps: caps.data,
        here: place === here ? new URL(from, 'http://x') : null,
        limit: narrowed ? NARROWED : FIRST,
        signal,
      }),
    enabled: asksPlace,
    // Only this place's own: another's results would be wrong under its name.
    placeholderData: (before, query) => (query?.queryKey[1] === place?.id ? before : undefined),
    // Most look at what's kept on the device, which works with no connection.
    networkMode: 'always',
    retry: false,
  })
  const placeHits = asksPlace ? (found.data ?? []) : []
  const listed = new Set(placeHits.flatMap((h) => [h.id, h.href ?? h.id]))
  const taskHits = (q && everything ? matchTasks(openTasks.data ?? [], q, tasksOnly(q) ? 20 : 5) : []).filter(
    (t) => !listed.has(`task:${t.id}`),
  )
  const records = useFoundRecords(q, everything && q.length > 0 && !tasksOnly(q), true)
  const shownTasks = new Set(taskHits.map((t) => t.id))
  const recordHits =
    q && everything && !tasksOnly(q)
      ? records.records.filter((r) => !listed.has(`${r.kind}:${r.id}`) && !(r.kind === 'task' && shownTasks.has(r.id))).slice(0, 4)
      : []
  const notebooks = useQuery({ queryKey: ['notebooks'], queryFn: api.notebooks, enabled: open })
  const tags = useQuery({ queryKey: ['tags'], queryFn: api.tags, enabled: open })
  const completions = complete(
    input,
    (tags.data ?? []).map((t) => t.name),
    (notebooks.data ?? []).map((n) => n.name),
  )
  const question = input.trim()
  const looksLikeQuestion = /\?$|^(what|when|where|who|why|how|which|did|do|does|is|are|can|should)\b/i.test(question)

  const close = () => onOpenChange(false)
  const run = (fn: () => void) => () => {
    close()
    fn()
  }
  const matches = (label: string) => !input || label.toLowerCase().includes(input.toLowerCase())
  // Results arrive one kind after another, each above what was already there, so the first one is highlighted again as
  // they come, until someone moves the highlight. The page's own go before anything else.
  const best = placeHits[0]
  const bestRow = best && (best.item ? best.item.id : `here:${best.id}`)
  useEffect(() => {
    if (!open || moved.current) return
    const first = bestRow ?? list.current?.querySelector<HTMLElement>('[cmdk-item]:not([aria-disabled="true"])')?.dataset.value
    if (first) setSelected(first)
  })
  const hits =
    q && everything && !tasksOnly(q)
      ? (results.data?.items ?? []).filter((i) => !listed.has(`item:${i.id}`) && !(i.email && listed.has(i.email.link)))
      : []
  const previewed = (): Previewed | null => {
    const item = [...placeHits.flatMap((h) => h.item ?? []), ...hits].find((i) => i.id === selected)
    if (item) return { item }
    const task = taskHits.find((t) => `task:${t.id}` === selected)
    if (task) return { icon: ListChecks, label: 'Task', title: task.text, detail: said(task.list && `#${task.list}`, whenLabel(task)) }
    const record = recordHits.find((r) => `record:${r.kind}:${r.id}` === selected)
    if (record?.kind === 'contact') return { person: record.id, name: record.title }
    if (record) return { icon: recordIcon(record.kind), label: recordLabel(record.kind), title: record.title, detail: said(record.date && recordDate(record.date)) }
    const hit = placeHits.find((h) => `here:${h.id}` === selected)
    if (hit?.id.startsWith('contact:')) return { person: hit.id.slice('contact:'.length), name: hit.title }
    if (hit && place) return { icon: place.icon, label: place.label, title: hit.title, detail: said(hit.detail, hit.note) }
    return null
  }
  // Beside whatever was searched for; the few likely things a page offers first are left as they are.
  const beside = !mobile && (!!q || !!narrowed) && placeHits.length + taskHits.length + recordHits.length + hits.length > 0
  const preview = beside ? previewed() : null
  // The highlighted result is the likeliest to be opened, so fetch it now.
  const previewId = preview && 'item' in preview ? preview.item.id : undefined
  useEffect(() => {
    if (previewId) qc.prefetchQuery({ queryKey: ['item', previewId], queryFn: () => api.get(previewId) })
  }, [previewId, qc])

  /** Keeps the search among the recent ones, unless it was made in the journal. */
  const remember = () => {
    if (!here?.private) rememberSearch(q)
  }
  // Enter pressed before the results for what was typed arrived would open an old one.
  const old = (query: { isPlaceholderData: boolean }) => query.isPlaceholderData || q !== input.trim()
  const openItem = (item: ListItem, to: string) =>
    run(() => {
      remember()
      if (q && !here?.private) void api.searchOpened(q, item.id)
      if (openGoogleFile(item.drive)) return
      if (!item.email || !openInside(item.email.link)) navigate(to)
    })()
  /** Over this page where that can be, unless it was asked for beside it. */
  const openHere = (to: string) => {
    if (askedBeside() || !openInside(to)) navigate(to)
  }
  const openHit = (h: SearchHit) => {
    if (old(found)) return
    if (h.item) return openItem(h.item, h.to ?? `/?item=${h.item.id}`)
    run(() => {
      if (q) remember()
      if (h.href) openLink(h.href)
      else if (h.to) openHere(h.to)
    })()
  }
  const more = asksPlace && place?.more?.(q)
  const missing = narrowed || (place && !hits.length && !taskHits.length && !recordHits.length) ? q && place?.missing?.(q) : null
  const waiting = results.isFetching || records.isFetching || found.isFetching

  const search = useSavedSearch(q, results.data?.corrected, open)

  const { hint, goHint } = useHints()
  const actions: { label: string; icon: ReactNode; fn: () => void; hint?: string }[] = [
    { label: 'New note', icon: <Plus size={15} />, fn: onNewNote, hint: hint('app.note') },
    ...creators.map((k) => ({ label: k.label, icon: <k.icon size={15} />, fn: k.run })),
    { label: 'Transcribe a meeting', icon: <Users size={15} />, fn: () => startMeeting() },
    { label: 'New task', icon: <ListChecks size={15} />, fn: onAddTask, hint: hint('app.task') },
    { label: 'Add with AI', icon: <PlusStar size={15} />, fn: onType, hint: hint('app.ai') },
    ...(onCommand ? [{ label: 'Speak', icon: <AudioLines size={15} />, fn: onCommand, hint: hint('app.speak') }] : []),
    { label: 'Tasks', icon: <ListChecks size={15} />, fn: () => navigate('/tasks'), hint: goHint('t') },
    { label: 'Shopping list', icon: <ShoppingCart size={15} />, fn: () => navigate('/shopping'), hint: goHint('y') },
    ...(mobile
      ? []
      : split.url
        ? [{ label: 'Close the side page', icon: <Columns2 size={15} />, fn: closeBeside }]
        : [
            { label: 'Open Tasks side by side', icon: <Columns2 size={15} />, fn: () => openBeside('/tasks') },
            { label: 'Open side by side', icon: <Columns2 size={15} />, fn: toggleBeside, hint: '⇧↵ on any result' },
          ]),
    ...links.flatMap((l) =>
      l.palette && l.to ? [{ label: l.label, icon: <l.icon size={15} />, fn: () => navigate(l.to!), hint: l.key && goHint(l.key) }] : [],
    ),
    { label: 'Settings', icon: <Settings size={15} />, fn: () => navigate('/settings'), hint: goHint('s') },
    ...(mobile ? [] : [{ label: 'Keyboard shortcuts', icon: <Keyboard size={15} />, fn: onShortcuts, hint: hint('app.shortcuts') }]),
    { label: 'Ask a question', icon: <Sparkles size={15} />, fn: () => navigate('/ask'), hint: goHint('a') },
  ]

  return (
    <Command.Dialog
      open={open}
      onOpenChange={onOpenChange}
      shouldFilter={false}
      value={selected}
      onValueChange={setSelected}
      label="Search"
      onKeyDownCapture={(e) => {
        if (e.key === 'Enter' && wantsBeside(e, mobile)) markBeside()
        // The arrows, Home and End, and the Ctrl+N, P, J and K that cmdk takes too.
        if (/^(Arrow(Up|Down)|Home|End)$/.test(e.key) || (e.ctrlKey && /^[npjk]$/.test(e.key))) moved.current = true
      }}
      onClickCapture={(e) => wantsBeside(e, mobile) && markBeside()}
      overlayClassName="fixed inset-0 z-[61] animate-fade scrim"
      contentClassName={clsx(
        'fixed z-[62] overflow-hidden bg-panel max-md:inset-0 max-md:animate-fade max-md:[&>[cmdk-root]]:flex max-md:[&>[cmdk-root]]:h-full max-md:[&>[cmdk-root]]:flex-col',
        'md:top-[10vh] md:left-1/2 md:max-w-[94vw] md:-translate-x-1/2 md:animate-pop md:rounded-2xl md:shadow-float',
        beside ? 'md:w-[980px]' : 'md:w-[640px]',
      )}
    >
      <div className="flex shrink-0 items-center gap-1 px-2 pt-[calc(0.625rem+env(safe-area-inset-top))] pb-1.5 md:border-b md:border-line md:px-4 md:py-0">
        <button
          onClick={close}
          aria-label="Close search"
          className="press grid size-10 shrink-0 place-items-center rounded-full text-muted active:bg-raised md:hidden"
        >
          <ArrowLeft size={20} />
        </button>
        <div className="mr-2 flex h-11 min-w-0 flex-1 items-center gap-2.5 rounded-xl bg-raised px-3.5 md:mr-0 md:h-13 md:gap-3 md:bg-transparent md:px-0">
          <Search size={17} className="shrink-0 text-faint" />
          <Command.Input
            autoFocus
            value={input}
            onValueChange={(v) => {
              moved.current = false
              setInput(v)
              api.warmSearch()
            }}
            placeholder={narrowed ? `Search ${narrowed.label}` : 'Search everything'}
            enterKeyHint="search"
            className="h-full min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-faint md:text-[0.9375rem]"
          />
          {waiting && <Loader2 size={15} className="shrink-0 animate-spin text-faint" />}
          {input && (
            <button
              onClick={() => setInput('')}
              aria-label="Clear search"
              className="tap relative -mr-1 shrink-0 p-1 text-faint hover:text-ink"
            >
              <X size={16} />
            </button>
          )}
        </div>
      </div>
      <Pills
        places={places}
        only={narrowed?.id ?? null}
        onPick={(id) => {
          moved.current = false
          setOnly(id)
        }}
      />
      {hits.length > 0 && results.data?.corrected && (
        <p className="shrink-0 px-5 py-1.5 text-xs text-muted">
          Showing results for <span className="font-medium text-ink">{results.data.corrected}</span>
        </p>
      )}
      <div className="flex min-h-0 max-md:flex-1">
        <Command.List
          ref={list}
          // Rows moving under a resting pointer aren't the pointer moving, though some browsers say so.
          onPointerMoveCapture={(e) => (e.movementX || e.movementY ? (moved.current = true) : e.stopPropagation())}
          className="min-w-0 flex-1 overflow-y-auto overscroll-contain p-2 pb-[calc(1rem+env(safe-area-inset-bottom))] md:max-h-[64vh] md:pb-2"
        >
          {q &&
            everything &&
            (results.data || tasksOnly(q)) &&
            !hits.length &&
            !taskHits.length &&
            !recordHits.length &&
            !placeHits.length &&
            !waiting && (
              <div className="px-3 py-8 text-center text-sm text-muted">
                Nothing matches “{q.trim()}”
                <SearchTips />
              </div>
            )}
          {!input && everything && (
            <Recent
              onSearch={setInput}
              onOpen={(id) => {
                close()
                navigate(`/?item=${id}`)
              }}
            />
          )}
          {completions.length > 0 && (place?.notes || everything) && (
            <Command.Group heading="Filter" className={groupClass}>
              {completions.map((c) => (
                <Command.Item key={c.value} value={`filter:${c.value}`} onSelect={() => setInput(c.value)} className={rowClass}>
                  {c.hint === 'notebook' ? <Book size={15} className="text-faint" /> : <Hash size={15} className="text-faint" />}
                  {c.label}
                  {c.hint && <span className="ml-auto text-xs text-faint">{c.hint}</span>}
                </Command.Item>
              ))}
            </Command.Group>
          )}
          {everything && caps.data?.ask && question.length > 2 && looksLikeQuestion && (
            <Command.Group heading="Ask" className={groupClass}>
              <AskRow question={question} onSelect={run(() => navigate('/ask', { state: { q: question } }))} />
            </Command.Group>
          )}
          {place && asksPlace && (placeHits.length > 0 || more || q) && (
            <Command.Group
              heading={
                <PlaceHeading
                  label={place.label}
                  more={more || null}
                  onMore={(to) =>
                    run(() => {
                      if (q) remember()
                      navigate(to)
                    })()
                  }
                />
              }
              className={groupClass}
            >
              <PlaceRows hits={placeHits} query={q} icon={place.icon} onOpen={openHit} />
              {q && !placeHits.length && !found.isFetching && (
                <p className="px-3 py-2 text-sm text-muted">
                  {found.isError ? `Couldn’t search here. ${(found.error as Error).message}` : 'Nothing here matches.'}
                </p>
              )}
              {missing && !placeHits.length && !waiting && (
                <Command.Item
                  value="missing"
                  onSelect={run(() => navigate(missing.to, { state: missing.state }))}
                  className={clsx(rowClass, 'font-medium text-accent')}
                >
                  <Plus size={16} className="shrink-0" />
                  <span className="truncate">{missing.label}</span>
                </Command.Item>
              )}
            </Command.Group>
          )}
          {(taskHits.length > 0 || recordHits.length > 0 || hits.length > 0) && (
            <Command.Group heading={place && asksPlace ? 'Everywhere else' : 'Results'} className={groupClass}>
              <TaskRows
                query={q}
                tasks={taskHits}
                onOpen={(t) =>
                  run(() => {
                    remember()
                    openHere(`/tasks?task=${t.id}`)
                  })()
                }
              />
              <RecordRows
                query={q}
                records={recordHits}
                onOpen={(r) => {
                  if (old(records)) return
                  run(() => {
                    remember()
                    openRecord(r.link, navigate)
                  })()
                }}
              />
              <ItemRows
                items={hits}
                query={results.data?.corrected || q}
                onOpen={(item) => !old(results) && openItem(item, `/?${new URLSearchParams({ q, item: item.id })}`)}
              />
            </Command.Group>
          )}
          {q && !tasksOnly(q) && (hits.length > 0 || recordHits.length > 0) && (
            <ThisSearch
              q={q}
              search={search}
              onSeeAll={run(() => {
                remember()
                navigate(`/?${new URLSearchParams({ q })}`)
              })}
            />
          )}
          {everything && caps.data?.ask && question.length > 2 && !looksLikeQuestion && (
            <Command.Group heading="Ask" className={groupClass}>
              <AskRow question={question} onSelect={run(() => navigate('/ask', { state: { q: question } }))} />
            </Command.Group>
          )}
          {/* On a phone the + and the menu do these, so they show only when they're what was typed. */}
          {everything && (input || !mobile) && actions.some((a) => matches(a.label)) && (
            <Command.Group heading="Actions" className={groupClass}>
              {actions
                .filter((a) => matches(a.label))
                .map((a) => (
                  <Command.Item key={a.label} value={a.label} onSelect={run(a.fn)} className={rowClass}>
                    <span className="text-faint">{a.icon}</span>
                    {a.label}
                    {a.hint && <kbd className="ml-auto rounded bg-raised px-1.5 text-2xs text-muted touch:hidden">{keys(a.hint)}</kbd>}
                  </Command.Item>
                ))}
            </Command.Group>
          )}
          {everything && (input || !mobile) && notebooks.data?.some((n) => matches(n.name) && !listed.has(`notebook:${n.id}`)) && (
            <Command.Group heading="Notebooks" className={groupClass}>
              {notebooks.data
                .filter((n) => matches(n.name) && !listed.has(`notebook:${n.id}`))
                .slice(0, 8)
                .map((n) => (
                  <Command.Item key={n.id} value={`nb-${n.id}`} onSelect={run(() => navigate(`/?notebook=${n.id}`))} className={rowClass}>
                    <Book size={15} className="text-faint" />
                    {n.name}
                    <span className="ml-auto text-xs text-faint">{n.count}</span>
                  </Command.Item>
                ))}
            </Command.Group>
          )}
          {!q && !mobile && everything && <SearchTips />}
        </Command.List>
        {beside && <Preview of={preview} />}
      </div>
    </Command.Dialog>
  )
}
