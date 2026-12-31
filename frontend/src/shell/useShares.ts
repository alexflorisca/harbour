import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../api'
import { textToHtml } from '../lib/html'
import type { Nav } from '../lib/nav'
import { onShared, sharedFiles, sharedLink, type Shared } from '../lib/share'
import { useLatest } from '../lib/useLatest'

/** What another app on the phone shared to Harbour, held until it's saved or put aside. */
export function useShares(nav: Nav, upload: (files: File[]) => Promise<boolean>) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [pendingShare, setPendingShare] = useState<Shared | null>(null)
  const receiveShare = (s: Shared) => {
    if (s.skipped.length) toast.error('Couldn’t share', { description: s.skipped.join(', ') })
    const link = !s.files.length && sharedLink(s.text)
    // The clip page shows the page and asks before saving; text and files get the same question here.
    if (link) navigate(`/clip?${new URLSearchParams({ url: link, title: s.subject })}`)
    else if (s.files.length || s.text.trim()) setPendingShare(s)
  }
  const saveShare = async (s: Shared) => {
    try {
      const files = sharedFiles(s)
      if (files.length) {
        if (!(await upload(files))) return
      } else {
        const note = await api.createNote({ title: s.subject, body_html: textToHtml(s.text.trim()) })
        qc.invalidateQueries({ queryKey: ['items'] })
        nav.go({ item: note.id, focus: true })
      }
      setPendingShare(null)
    } catch (e) {
      toast.error('Couldn’t save what was shared', { description: (e as Error).message })
    }
  }
  const latest = useLatest(receiveShare)
  useEffect(() => onShared((s) => latest.current(s)), [latest])

  return { pendingShare, saveShare, cancelShare: () => setPendingShare(null) }
}
