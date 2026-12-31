import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useCallback, useMemo } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type Capabilities, type Item } from '../api'
import type { Nav } from '../lib/nav'
import { STILL } from '../lib/pageMotion'
import { notebookId, useModules } from '../modules'
import { noteBegun } from './firstPage'

export const capitalised = (word: string) => word[0].toUpperCase() + word.slice(1)

/** Keeps a note just made and has the lists refresh behind it, so it opens at once. */
export function keepNew(qc: QueryClient, note: Item) {
  qc.setQueryData(['item', note.id], note)
  qc.invalidateQueries({ queryKey: ['items'] })
  qc.invalidateQueries({ queryKey: ['notebooks'] })
}

export const addressOfNew = (note: Item, notebook: string | null | undefined) =>
  `/?${new URLSearchParams({ ...(notebook ? { notebook } : {}), item: note.id, focus: '1' })}`

/** Making a note, or one of the kinds modules add, and opening it. */
export function useCreate(nav: Nav, caps: Capabilities | undefined) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { newKinds } = useModules()

  const openCreated = useCallback(
    (note: Item, notebook: string | null | undefined, still = false) => {
      keepNew(qc, note)
      navigate(addressOfNew(note, notebook), { state: still ? STILL : null })
    },
    [qc, navigate],
  )

  const create = useCallback(
    async (make: () => Promise<Item>, notebook: (note: Item) => string | null | undefined, what: string, still = false) => {
      try {
        const note = await make()
        openCreated(note, notebook(note), still)
      } catch (e) {
        toast.error(`Couldn’t create the ${what}`, { description: (e as Error).message })
      }
    },
    [openCreated],
  )
  const creators = useMemo(
    () => newKinds.map((kind) => ({ ...kind, run: () => create(kind.make, (n) => n.notebook_id, kind.noun) })),
    [create, newKinds],
  )
  const newReceipt = useCallback(() => create(api.newReceipt, (n) => n.notebook_id, 'receipt'), [create])

  /** Where a notebook is open, the new note goes in it, as the kind of note that notebook is for. */
  const receiptsNotebook = caps?.receipts_notebook
  const kind = creators.find((k) => nav.notebook && nav.notebook === notebookId(caps, k.notebook))
  const inReceipts = !!nav.notebook && nav.notebook === receiptsNotebook
  const newNote = useCallback(async () => {
    if (kind) return kind.run()
    if (inReceipts) return newReceipt()
    return create(
      () => api.createNote({ notebook_id: nav.notebook, tags: nav.tag ? [nav.tag] : [] }),
      () => nav.notebook,
      'note',
    )
  }, [nav.notebook, nav.tag, create, kind, inReceipts, newReceipt])
  /** What a new note is here, in a word. */
  const noteHere = kind ? capitalised(kind.noun) : inReceipts ? 'Receipt' : 'Note'

  /** A plain note, not one in whichever notebook happens to be open. */
  const plainNote = useCallback(
    () =>
      create(
        () => api.createNote({}),
        () => null,
        'note',
      ),
    [create],
  )

  /** The note a widget's button asked for. */
  const tappedNote = useCallback(() => create(() => noteBegun() ?? api.createNote({}), () => null, 'note', true), [create])

  return { creators, newNote, noteHere, inReceipts, plainNote, tappedNote }
}
