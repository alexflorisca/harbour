import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Book, LayoutGrid, List, Plus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Notebook } from '../api'
import { EmptyState } from '../components/EmptyState'
import PageHeader, { HeaderButton } from '../components/PageHeader'
import Loading from '../components/Loading'
import { useAddHere } from '../lib/addHere'
import { ask, askText } from '../lib/ask'
import { useLayout } from '../lib/layout'
import { useNav } from '../lib/nav'
import { useScrolledHairline } from '../lib/scrolled'
import { notebookId, useModules } from '../modules'
import { showError } from '../lib/showError'
import { NotebookCard } from './notebooks/NotebookCard'
import { CoverPicker } from './notebooks/CoverPicker'

const KEY = ['notebooks']

/**
 * Every notebook as a card with a drawing of what it's about: open one, make a new one, rename, delete or change
 * its cover, to another drawing or a photo of your own.
 */
export default function NotebooksPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const qc = useQueryClient()
  const nav = useNav()
  const notebooks = useQuery({
    queryKey: KEY,
    queryFn: api.notebooks,
    // The drawing for a new notebook is chosen a few seconds after it's made.
    refetchInterval: (q) => (q.state.data?.some((n) => n.cover_pending) ? 3000 : false),
  })
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const { links } = useModules()
  const [picking, setPicking] = useState<Notebook | null>(null)
  // Cards by default; the list is plainer and fits more notebooks on screen.
  const [layout, setLayout] = useLayout('notebooks', 'grid')
  const grid = layout === 'grid'

  // Notebooks a module keeps (Recipes for Cooking, Receipts) open from their own page and keep their name.
  const keptBy = new Map<string, string>()
  for (const link of links) {
    const id = link.notebook && notebookId(caps.data, link.notebook)
    if (id) keptBy.set(id, link.label)
  }
  if (caps.data?.receipts_notebook) keptBy.set(caps.data.receipts_notebook, 'Receipts')

  const refresh = () => qc.invalidateQueries({ queryKey: KEY })
  const create = useMutation({
    mutationFn: api.createNotebook,
    onSuccess: () => refresh(),
    onError: showError,
  })

  const newNotebook = async () => {
    const name = await askText({ title: 'New notebook', action: 'Create', input: { placeholder: 'Notebook name' } })
    if (name?.trim()) create.mutate(name.trim())
  }

  const rename = async (nb: Notebook) => {
    const name = await askText({ title: `Rename ${nb.name}`, action: 'Rename', input: { value: nb.name, placeholder: 'Notebook name' } })
    if (!name?.trim() || name.trim() === nb.name) return
    try {
      await api.renameNotebook(nb.id, name.trim())
      refresh()
    } catch (e) {
      showError(e)
    }
  }

  const remove = async (nb: Notebook) => {
    const notes = nb.count === 1 ? 'its note' : `all ${nb.count} of its notes`
    const yes = await ask({
      title: `Delete ${nb.name}?`,
      body: nb.count ? `This moves ${notes} to trash too. You can restore them from there.` : 'It has no notes.',
      action: nb.count ? `Delete notebook and ${nb.count === 1 ? 'note' : `${nb.count} notes`}` : 'Delete notebook',
      danger: true,
    })
    if (!yes) return
    try {
      await api.deleteNotebook(nb.id)
      qc.setQueryData<Notebook[]>(KEY, (list) => list?.filter((n) => n.id !== nb.id))
      refresh()
      qc.invalidateQueries({ queryKey: ['items'] })
      qc.invalidateQueries({ queryKey: ['stats'] })
      if (nb.count) toast(`Moved ${nb.count === 1 ? 'one note' : `${nb.count} notes`} to trash`)
    } catch (e) {
      showError(e)
    }
  }

  const floating = useAddHere('Notebook', newNotebook)
  const list = notebooks.data ?? []

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader
        title="Notebooks"
        icon={Book}
        ground="bg"
        hairline={hairline}
        actions={
          <>
            <HeaderButton
              icon={grid ? List : LayoutGrid}
              aria-label={grid ? 'Show as a list' : 'Show as icons'}
              title={grid ? 'Show as a list' : 'Show as icons'}
              onClick={() => setLayout(grid ? 'list' : 'grid')}
            />
            {!floating && <HeaderButton icon={Plus} label="New notebook" compact busy={create.isPending} onClick={newNotebook} />}
          </>
        }
      />

      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto w-full max-w-5xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <Loading query={notebooks} what="your notebooks" />
          {notebooks.data && !list.length && (
            <EmptyState
              icon={<Book size={22} />}
              title="No notebooks yet"
              action={
                <button onClick={newNotebook} className="btn-primary">
                  <Plus size={15} /> New notebook
                </button>
              }
            >
              Notebooks keep related notes together. Each gets a drawing of what it’s about, which you can change.
            </EmptyState>
          )}
          <ul className={grid ? 'grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4' : 'mx-auto max-w-2xl space-y-1'}>
            {list.map((nb, n) => (
              <NotebookCard
                key={nb.id}
                notebook={nb}
                row={!grid}
                delay={Math.min(n, 12) * 30}
                keptBy={keptBy.get(nb.id)}
                onOpen={() => nav.go({ view: 'all', notebook: nb.id, tag: null, item: null, q: '' })}
                onRename={() => rename(nb)}
                onCover={() => setPicking(nb)}
                onDelete={() => remove(nb)}
              />
            ))}
          </ul>
        </div>
      </div>
      {picking && <CoverPicker notebook={picking} onClose={() => setPicking(null)} onChanged={refresh} />}
    </main>
  )
}
