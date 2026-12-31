import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { settle } from './addresses'
import { api, type Draft, type DraftContent, type DraftFile } from './api'
import type { Lines } from './Recipients'
import { DRAFTS } from './sending'

const SAVE_MS = 1000

export interface Writing {
  account: string | null
  lines: Lines
  subject: string
  html: string
  nudge: string | null
}

const content = (w: Writing): DraftContent => ({
  account: w.account,
  to: settle(w.lines.to).people,
  cc: settle(w.lines.cc).people,
  bcc: settle(w.lines.bcc).people,
  subject: w.subject,
  html: w.html,
  nudge_at: w.nudge,
})
const blank = (c: DraftContent) => !c.to.length && !c.cc.length && !c.bcc.length && !c.subject.trim() && !c.html.replace(/<[^>]*>|&nbsp;|\s/g, '')

/** A new email being written, saved to the server a moment after each change, one save at a time and in order. */
export function useDraft(start: Writing, draft: Draft | null) {
  const qc = useQueryClient()
  const [writing, setWriting] = useState(start)
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'failed'>(draft ? 'saved' : 'idle')
  const [files, setFiles] = useState<DraftFile[]>(draft?.files ?? [])
  const latest = useRef(start)
  const id = useRef(draft?.id ?? null)
  const dirty = useRef(false)
  const finished = useRef(false)
  const fileCount = useRef(files.length)
  const chain = useRef<Promise<void>>(Promise.resolve())
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)

  /** Saves what hasn't been, and makes the draft if there is none yet and `make` asks for one. */
  const flush = useCallback(
    (make = false) => {
      clearTimeout(timer.current)
      const run = async () => {
        if (finished.current || (!dirty.current && !(make && !id.current))) return
        const c = content(latest.current)
        if (!id.current && !make && blank(c)) return
        dirty.current = false
        setState('saving')
        try {
          if (id.current) await api.saveDraft(id.current, c)
          else id.current = (await api.newDraft(c)).id
          setState(dirty.current ? 'saving' : 'saved')
        } catch (e) {
          dirty.current = true
          setState('failed')
          throw e
        }
      }
      const next = chain.current.then(run)
      chain.current = next.catch(() => undefined)
      return next
    },
    [],
  )

  const change = useCallback(
    (update: (w: Writing) => Writing) => {
      latest.current = update(latest.current)
      setWriting(latest.current)
      dirty.current = true
      clearTimeout(timer.current)
      timer.current = setTimeout(() => flush().catch(() => undefined), SAVE_MS)
    },
    [flush],
  )

  const changeFiles = useCallback((update: (f: DraftFile[]) => DraftFile[]) => {
    setFiles((f) => {
      const next = update(f)
      fileCount.current = next.length
      return next
    })
  }, [])

  // Closing it, leaving the page or the browser going away saves what was typed last. One left empty is dropped.
  useEffect(() => {
    const save = () => void flush().catch(() => undefined)
    window.addEventListener('pagehide', save)
    return () => {
      window.removeEventListener('pagehide', save)
      flush()
        .then(async () => {
          if (id.current && !finished.current && !fileCount.current && blank(content(latest.current))) await api.discardDraft(id.current)
        })
        .catch(() => undefined)
        .finally(() => qc.invalidateQueries({ queryKey: DRAFTS }))
    }
  }, [flush, qc])

  /** Its id on the server, once everything typed is saved. */
  const saved = useCallback(async () => {
    await flush(true)
    return id.current!
  }, [flush])

  /** Nothing more is saved: it has been sent or discarded. */
  const finish = useCallback(() => {
    clearTimeout(timer.current)
    finished.current = true
  }, [])

  /** A failed save is tried again with the next change, or now. */
  const retry = useCallback(() => flush().catch(() => undefined), [flush])

  /** Nothing in it: closing it leaves no draft behind. */
  const isBlank = useCallback(() => !fileCount.current && blank(content(latest.current)), [])

  return { isBlank, writing, change, state, files, changeFiles, saved, finish, retry, latest }
}
