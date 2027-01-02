import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError, passing, type Item, type ListResult } from '../../api'
import { clearDraft, getDraft, keepDraft, sameHtml } from '../../lib/drafts'
import { renamed } from '../../lib/mentions'
import { useNav } from '../../lib/nav'
import { onNoteReplaced, onNoteSaved } from '../../offline/outbox'

// Module-level so a save still queued from before the note was reopened isn't mistaken for another device's.
/** The body version each note's editor last built on. */
const bases = new Map<string, string>()
/** Editors whose save was refused, mapped to the conflict copy their later saves go to. */
const conflicted = new Map<number, string>()
let editorSeq = 0

/** A number for each editor opened, so its saves can be told from another's. */
export const newEditor = () => ++editorSeq

/** Says which version of the note its editor now builds on. */
export const noteSynced = (id: string, version: string) => void bases.set(id, version)

// Text kept while offline and sent later gives the note a new version.
onNoteSaved(noteSynced)

type BodySave = { body_html: string; editor: number }
type BodyResult = { item: Item } | { conflict: Item; copy: Item } | { copied: true }

/**
 * Saves typed text unless the note changed elsewhere since the editor loaded it. Then the text becomes a new
 * note, so neither version is lost, and later saves from that editor update the new note.
 */
async function sendBody(id: string, { body_html, editor }: BodySave): Promise<BodyResult> {
  const copyId = conflicted.get(editor)
  if (copyId) {
    await api.update(copyId, { body_html })
    return { copied: true }
  }
  try {
    const item = await api.update(id, { body_html, base_version: bases.get(id) || undefined })
    bases.set(id, item.body_version)
    return { item }
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 409)) throw e
    const current = await api.get(id)
    const copy = await api.createNote({
      title: `${current.title || 'Untitled'} (conflict copy)`,
      body_html,
      notebook_id: current.notebook_id,
    })
    conflicted.set(editor, copy.id)
    bases.set(id, current.body_version)
    return { conflict: current, copy }
  }
}

type Changes = Parameters<typeof api.update>[1]

/** Saves an item's fields and its text, whatever happens to the connection. `loaded` is once the item is shown. */
export function useSaving(id: string, loaded: boolean) {
  const qc = useQueryClient()
  const nav = useNav()
  // Bumped when the body changes other than by typing, so the editor remounts with it.
  const [editorVersion, setEditorVersion] = useState(0)

  const refresh = () => {
    for (const key of ['items', 'stats', 'notebooks', 'tags']) qc.invalidateQueries({ queryKey: [key] })
  }

  const queued = {
    mutationKey: ['save', id],
    // One at a time per item, so quick edits (two tags added in a row) can't overwrite each other.
    scope: { id: `item-${id}` },
    // A save that fails because the server or connection is briefly down is tried again, so the text isn't lost.
    retry: (failures: number, e: Error) => failures < 5 && passing(e),
    retryDelay: (failures: number) => Math.min(1000 * 2 ** failures, 15_000),
  }

  const showSaved = (item: Item) => {
    // With more edits queued, this response is already out of date: keep showing the edits until the last lands.
    if (qc.isMutating({ mutationKey: ['save', id] }) <= 1) qc.setQueryData(['item', id], item)
  }

  /**
   * Typing saves every pause; refetching every list and count each time would rerun searches. This patches the
   * note's row (its date and preview text) and lets the lists refresh next time they're used.
   */
  const textSaved = ({ updated_at, preview, receipt }: Item) => {
    // Not every ['items', ...] query holds a ListResult (Home's 'edited' is a bare array), so skip the others.
    qc.setQueriesData<ListResult>({ queryKey: ['items'] }, (old) =>
      Array.isArray(old?.items)
        ? { ...old, items: old.items.map((r) => (r.id === id ? { ...r, updated_at, preview: preview ?? r.preview, receipt } : r)) }
        : old,
    )
    qc.invalidateQueries({ queryKey: ['items'], refetchType: 'none' })
  }

  const update = useMutation({
    mutationFn: (changes: Changes) => api.update(id, changes),
    ...queued,
    onSuccess: (item, changes) => {
      showSaved(item)
      if (Object.keys(changes).every((k) => k === 'body_html')) textSaved(item)
      else refresh()
      if ('title' in changes) void renamed(qc, id)
    },
    onError: (e, changes) => {
      // Refetching after a failed text save would put the server's older copy over what was typed.
      if (!('body_html' in changes)) qc.invalidateQueries({ queryKey: ['item', id] })
      toast.error('Not saved', { description: (e as Error).message })
    },
  })
  /** Shows a change at once, so the next quick edit builds on it even while this one is still queued. */
  const save = (changes: Changes) => {
    const { body_html: _body, ...shown } = changes
    qc.setQueryData<Item>(['item', id], (old) => old && { ...old, ...shown })
    update.mutate(changes)
  }

  const bodyUpdate = useMutation({
    mutationFn: (save: BodySave) => sendBody(id, save),
    ...queued,
    onSuccess: (result, sent) => {
      clearDraft(id, sent.body_html)
      if ('copied' in result) return
      if ('conflict' in result) {
        qc.setQueryData(['item', id], result.conflict)
        setEditorVersion((v) => v + 1)
        refresh()
        toast.warning('This note was changed elsewhere', {
          description: 'It now shows the newer version. Your edits were saved as a separate note.',
          action: { label: 'Open', onClick: () => nav.go({ item: result.copy.id }) },
          duration: 20_000,
        })
        return
      }
      showSaved(result.item)
      textSaved(result.item)
    },
    onError: (e) => toast.error('Not saved', { description: (e as Error).message }),
  })

  // Text kept while offline turned out to conflict: show the note as it is elsewhere, and send anything this editor
  // still has to the copy.
  const typedIn = useRef<number>(undefined)
  useEffect(
    () =>
      onNoteReplaced((current, copyId) => {
        if (current.id !== id) return
        if (typedIn.current) conflicted.set(typedIn.current, copyId)
        qc.setQueryData(['item', id], current)
        setEditorVersion((v) => v + 1)
      }),
    [id, qc],
  )

  /** Keeps typed text in the cache as well, so leaving the note and coming back before the save lands shows it. */
  const saveBody = (body_html: string, editor: number) => {
    typedIn.current = editor
    qc.setQueryData<Item>(['item', id], (old) => old && { ...old, body_html })
    keepDraft(id, body_html, bases.get(id))
    bodyUpdate.mutate({ body_html, editor })
  }

  // Text whose save never reached the server is put back and sent again: when the note opens, and when the
  // connection returns. Sent against the version it was typed on, so if the note changed elsewhere since, it
  // becomes a conflict copy rather than overwriting that.
  const resend = useRef<() => void>(() => {})
  resend.current = () => {
    const draft = getDraft(id)
    const current = qc.getQueryData<Item>(['item', id])
    if (!draft || !current || qc.isMutating({ mutationKey: ['save', id] })) return
    // The cached note is given text as it's typed (saveBody), so the same text there only means the server has it
    // once the version has moved on from the one it was typed on.
    const shown = sameHtml(draft.html, current.body_html)
    if (shown && draft.version && current.body_version !== draft.version) return clearDraft(id)
    if (draft.version) bases.set(id, draft.version)
    bodyUpdate.mutate({ body_html: draft.html, editor: newEditor() })
    if (shown) return
    qc.setQueryData<Item>(['item', id], { ...current, body_html: draft.html })
    setEditorVersion((v) => v + 1)
    toast.info('Put back text that hadn’t saved', { description: 'It’s being saved now.' })
  }
  useEffect(() => {
    if (loaded) resend.current()
  }, [loaded, id])
  useEffect(() => {
    const online = () => resend.current()
    window.addEventListener('online', online)
    return () => window.removeEventListener('online', online)
  }, [])

  return { save, saveBody, refresh, editorVersion, remountEditor: () => setEditorVersion((v) => v + 1) }
}
