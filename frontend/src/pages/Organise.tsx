import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { Book, Check, Loader2, WandSparkles } from 'lucide-react'
import clsx from 'clsx'
import { useEffect, useState } from 'react'
import { openInside } from '../lib/openLink'
import { api, type ListItem } from '../api'
import TidyTabs from '../components/TidyTabs'
import { itemIcon, plural } from '../lib/format'
import Loading from '../components/Loading'
import { useScrolledHairline } from '../lib/scrolled'
import { EmptyState } from '../components/EmptyState'
import PageHeader from '../components/PageHeader'
import { showError } from '../lib/showError'
import { sayDone } from '../lib/undo'

/** Whether each item's suggested notebook is picked. */
type Picked = Record<string, boolean>

export default function OrganisePage() {
  const { hairline, onScroll } = useScrolledHairline()
  const qc = useQueryClient()
  const rows = useQuery({ queryKey: ['unfiled'], queryFn: api.unfiled })
  const groups = useQuery({ queryKey: ['unfiled', 'groups'], queryFn: api.suggestedNotebooks })
  const [picked, setPicked] = useState<Picked>({})

  // Start with the confident suggestions picked; a refetch keeps whatever the user already changed.
  useEffect(() => {
    if (!rows.data) return
    setPicked((p) => Object.fromEntries(rows.data.map((r) => [r.item.id, p[r.item.id] ?? !!r.notebook?.sure])))
  }, [rows.data])

  const toggle = (id: string) => setPicked((p) => ({ ...p, [id]: !p[id] }))

  const chosen = (rows.data ?? []).filter((r) => r.notebook && picked[r.item.id])
  const apply = useMutation({
    mutationFn: () => Promise.allSettled(chosen.map((r) => api.update(r.item.id, { notebook_id: r.notebook!.id }))),
    // Those that went through can be undone, even if another failed.
    onSuccess: (all) => {
      const done = all.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []))
      const failed = all.find((r) => r.status === 'rejected')
      if (done.length) sayMoved(qc, `Organised ${plural(done.length, 'item')}`, done)
      if (failed) showError(failed.reason)
      refresh(qc)
    },
  })

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-panel">
      <PageHeader
        title="Tidy up"
        icon={WandSparkles}
        hairline={hairline}
        actions={
          chosen.length > 0 && (
            <button onClick={() => apply.mutate()} disabled={apply.isPending} className="btn-primary btn-small flex h-8">
              {apply.isPending ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
              Organise {chosen.length}
            </button>
          )
        }
      >
        <div className="sm:w-72">
          <TidyTabs current="organise" />
        </div>
      </PageHeader>
      <div className="flex-1 animate-fade overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto max-w-3xl px-4 pt-6 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pb-8">
          <Loading query={rows} what="what needs tidying" />
          {groups.data && groups.data.length > 0 && (
            <section className="mb-8">
              <h2 className="mb-1 group-label">New notebooks</h2>
              <p className="mb-3 text-sm text-muted">These unfiled items belong together but don’t fit a notebook you have.</p>
              <div className="space-y-3">
                {groups.data.map((g) => (
                  <NewNotebook key={g.items.map((i) => i.id).join()} name={g.name} items={g.items} />
                ))}
              </div>
            </section>
          )}
          {rows.data && !rows.data.length && !groups.data?.length && (
            <EmptyState scene="shelf" title="Nothing to tidy">
              Items outside a notebook show up here when they look like items you’ve already filed.
            </EmptyState>
          )}
          {rows.data && rows.data.length > 0 && (
            <p className="mb-4 text-sm text-muted">
              These items aren’t in a notebook yet. Each suggestion comes from the items most like it; close matches are already picked.
            </p>
          )}
          {!!rows.data?.length && (
            <ul className="divide-y divide-line rounded-xl border border-line">
              {rows.data.map((r) => {
                const Icon = itemIcon(r.item)
                const on = !!picked[r.item.id]
                return (
                  <li key={r.item.id} className="flex items-start gap-3 px-4 py-3">
                    <Icon size={16} className="mt-0.5 shrink-0 text-faint" />
                    <div className="min-w-0 flex-1">
                      <button
                        onClick={() => openInside(`/?item=${r.item.id}`, true)}
                        className="block max-w-full truncate text-left text-sm font-medium hover:text-accent"
                      >
                        {r.item.title || 'Untitled'}
                      </button>
                      {r.item.preview && <p className="line-clamp-1 text-xs text-muted">{r.item.preview}</p>}
                      <div className="mt-1.5 flex flex-wrap gap-1.5">
                        {r.notebook && (
                          <button
                            onClick={() => toggle(r.item.id)}
                            aria-pressed={on}
                            className={clsx(
                              'flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs',
                              on
                                ? 'border-accent bg-accent-soft text-accent'
                                : 'border-dashed border-line text-muted hover:border-accent/40',
                            )}
                          >
                            {on && <Check size={11} />}
                            {r.notebook.name}
                          </button>
                        )}
                      </div>
                    </div>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      </div>
    </main>
  )
}

function refresh(qc: QueryClient) {
  for (const key of ['unfiled', 'items', 'stats', 'notebooks']) void qc.invalidateQueries({ queryKey: [key] })
}

/** Everything on this page was in no notebook, so that's where Undo puts it. */
function sayMoved(qc: QueryClient, said: string, items: { id: string }[]) {
  const back = () => api.bulk({ ids: items.map((i) => i.id), action: 'move', notebook_id: null })
  sayDone(said, back, () => refresh(qc))
}

function NewNotebook({ name: suggested, items }: { name: string; items: ListItem[] }) {
  const qc = useQueryClient()
  const [name, setName] = useState(suggested)
  const create = useMutation({
    mutationFn: async () => {
      const notebook = await api.createNotebook(name.trim())
      await api.bulk({ ids: items.map((i) => i.id), action: 'move', notebook_id: notebook.id })
      return notebook
    },
    onSuccess: (notebook) => {
      sayMoved(qc, `Moved ${plural(items.length, 'item')} to ${notebook.name}`, items)
      refresh(qc)
    },
    onError: showError,
  })
  return (
    <div className="rounded-xl border border-line p-3">
      <div className="flex items-center gap-2">
        <Book size={15} className="shrink-0 text-accent" />
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          aria-label="Notebook name"
          className="min-w-0 flex-1 rounded-lg bg-transparent px-1 py-0.5 font-medium outline-none focus:ring-2 focus:ring-accent/20"
        />
        <button onClick={() => create.mutate()} disabled={!name.trim() || create.isPending} className="btn-outline btn-small flex shrink-0">
          {create.isPending ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} />} Create with {items.length} items
        </button>
      </div>
      <ul className="mt-2 flex flex-wrap gap-1.5 pl-6">
        {items.slice(0, 8).map((i) => (
          <li key={i.id}>
            <button
              onClick={() => openInside(`/?item=${i.id}`, true)}
              className="max-w-56 truncate rounded-lg bg-raised px-2 py-0.5 text-xs text-muted hover:text-ink"
            >
              {i.title || 'Untitled'}
            </button>
          </li>
        ))}
        {items.length > 8 && <li className="px-1 py-0.5 text-xs text-faint">and {items.length - 8} more</li>}
      </ul>
    </div>
  )
}
