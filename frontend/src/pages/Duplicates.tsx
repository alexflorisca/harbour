import clsx from 'clsx'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { openInside } from '../lib/openLink'
import { api, type DuplicateGroup } from '../api'
import TidyTabs from '../components/TidyTabs'
import { friendlyDate, itemIcon } from '../lib/format'
import Loading from '../components/Loading'
import { useScrolledHairline } from '../lib/scrolled'
import { EmptyState } from '../components/EmptyState'
import PageHeader from '../components/PageHeader'
import { WandSparkles } from 'lucide-react'
import { showError } from '../lib/showError'
import { sayDone } from '../lib/undo'

export default function DuplicatesPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const groups = useQuery({ queryKey: ['duplicates'], queryFn: api.duplicates })

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-panel">
      <PageHeader title="Tidy up" icon={WandSparkles} hairline={hairline}>
        <div className="sm:w-72">
          <TidyTabs current="duplicates" />
        </div>
      </PageHeader>
      <div className="flex-1 animate-fade overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto max-w-3xl px-4 pt-6 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pb-8">
          <Loading query={groups} what="your duplicates" />
          {groups.data && !groups.data.length && (
            <EmptyState scene="copies" title="No duplicates">
              Files uploaded twice and notes with the same text show up here.
            </EmptyState>
          )}
          {groups.data?.map((g) => (
            <Group key={g.items.map((i) => i.id).join()} group={g} />
          ))}
        </div>
      </div>
    </main>
  )
}

/** How long a fold takes; matches the `duration-500` on the folding boxes. */
const FOLD_MS = 500
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** Folds its children away by animating their height, the same way ticked rows leave elsewhere. */
function Fold({ folded, className, children }: { folded: boolean; className?: string; children: ReactNode }) {
  return (
    <div
      inert={folded}
      className={clsx(
        'grid transition-[grid-template-rows,opacity] duration-500 ease-sheet',
        folded ? 'grid-rows-[0fr] opacity-0' : 'grid-rows-[1fr]',
        className,
      )}
    >
      {/* Spacing lives inside the clipped box, so a folded row closes to nothing. */}
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  )
}

/**
 * One set of duplicates. Keeping one folds the others away, then the whole set once it has nothing left to
 * compare; "Not duplicates" folds the set at once. The list is refreshed only after the fold, so nothing jumps.
 */
function Group({ group }: { group: DuplicateGroup }) {
  const qc = useQueryClient()
  const [kept, setKept] = useState<string | null>(null)
  const [gone, setGone] = useState(false)
  const done = () => {
    qc.invalidateQueries({ queryKey: ['duplicates'] })
    qc.invalidateQueries({ queryKey: ['items'] })
    qc.invalidateQueries({ queryKey: ['stats'] })
  }
  const keep = useMutation({
    mutationFn: async (id: string) => {
      // The others start folding as soon as the button is pressed; the trash runs alongside.
      const others = group.items.filter((i) => i.id !== id).map((i) => i.id)
      await Promise.all([Promise.all(others.map((i) => api.trash(i))), wait(FOLD_MS)])
      setGone(true)
      await wait(FOLD_MS)
      return others
    },
    onMutate: (id) => setKept(id),
    onSuccess: (ids) => sayDone(`Moved ${ids.length} to trash`, () => api.bulk({ ids, action: 'restore' }), done),
    onError: (e) => {
      setKept(null)
      setGone(false)
      showError(e)
    },
    onSettled: done,
  })
  const dismiss = useMutation({
    mutationFn: async () => {
      setGone(true)
      await Promise.all([api.dismissDuplicates(group.items.map((i) => i.id)), wait(FOLD_MS)])
    },
    onSuccess: done,
    onError: (e) => {
      setGone(false)
      showError(e)
    },
  })
  const busy = keep.isPending || dismiss.isPending

  return (
    <Fold folded={gone}>
      <section className="mb-5 rounded-xl border border-line">
        <div className="flex items-center gap-2 px-4 py-2 text-xs text-muted">
          {group.match === 'same' ? 'Identical' : 'Nearly identical text'}
          <button onClick={() => dismiss.mutate()} disabled={busy} className="ml-auto rounded-lg px-2 py-1 hover:bg-raised hover:text-ink">
            Not duplicates
          </button>
        </div>
        <ul>
          {group.items.map((item) => {
            const Icon = itemIcon(item)
            const leaving = kept !== null && kept !== item.id
            return (
              <li key={item.id}>
                <Fold folded={leaving}>
                  <div className="flex flex-wrap items-start gap-3 border-t border-line px-4 py-3 sm:flex-nowrap">
                    {item.file?.mime.startsWith('image/') ? (
                      <img src={item.file.url} alt="" className="size-12 shrink-0 rounded-lg border border-line object-cover" />
                    ) : (
                      <div className="grid size-12 shrink-0 place-items-center rounded-lg bg-raised text-faint">
                        <Icon size={18} />
                      </div>
                    )}
                    <button onClick={() => openInside(`/?item=${item.id}`, true)} className="min-w-0 flex-1 basis-[calc(100%-3.75rem)] text-left sm:basis-0">
                      <span className="block truncate text-sm font-medium hover:text-accent">{item.title || 'Untitled'}</span>
                      <span className="block text-xs text-faint">
                        Added {friendlyDate(item.created_at)}
                        {item.notebook_name && ` · ${item.notebook_name}`}
                      </span>
                      {item.preview && <span className="mt-1 line-clamp-2 block text-xs text-muted">{item.preview}</span>}
                    </button>
                    {kept === item.id ? (
                      <span className="ml-15 flex shrink-0 items-center gap-1 rounded-lg border border-accent sm:ml-0 px-2.5 py-1 text-xs text-accent">
                        <Check size={12} className="animate-tick" /> Kept
                      </span>
                    ) : (
                      <button onClick={() => keep.mutate(item.id)} disabled={busy} className="btn-outline btn-small ml-15 flex shrink-0 sm:ml-0">
                        <Check size={12} /> Keep this one
                      </button>
                    )}
                  </div>
                </Fold>
              </li>
            )
          })}
        </ul>
      </section>
    </Fold>
  )
}
