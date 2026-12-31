import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { api } from '../api'
import { lookForThingsToDo } from '../lib/thingsToDo'
import type { Nav } from '../lib/nav'

const ARCHIVE = /\.(enex|zip|jex|bear2bk|textpack)$/i
const PICTURE = /\.(heic|heif|jpe?g|png|webp|pdf)$/i
const picturesOnly = (files: File[]) => files.every((f) => /^image\/|^application\/pdf$/.test(f.type) || PICTURE.test(f.name))

/**
 * Adding files, to the notebook and tag being looked at. With `looks`, one on its own is also checked for things to do.
 * Pictures and PDFs added `inReceipts` are tagged as receipts, which has the server lay each out as one.
 */
export function useUpload(nav: Nav, looks: boolean, inReceipts: boolean) {
  const qc = useQueryClient()
  const [uploading, setUploading] = useState(false)
  const retryUpload = useRef<(files: File[], scanned?: boolean) => Promise<boolean>>(async () => false)
  /** Resolves false on failure. The files stay in the error toast's Retry, since a recording or scan has no other copy. */
  const upload = useCallback(
    async (files: File[], scanned = false): Promise<boolean> => {
      if (!files.length) return true
      setUploading(true)
      const archives = files.filter((f) => ARCHIVE.test(f.name))
      const regular = files.filter((f) => !ARCHIVE.test(f.name))
      try {
        for (const a of archives) {
          await api.importArchive(a)
          toast.success(`Importing ${a.name}`, { description: 'Items will appear as they are processed.' })
        }
        if (regular.length) {
          const receipts = inReceipts && picturesOnly(regular)
          const tags = [...(nav.tag ? [nav.tag] : []), ...(receipts ? ['receipt'] : [])]
          const { ids } = await api.upload(regular, { notebook_id: nav.notebook, tags })
          // A single file opens on its own and shows its progress there; several get a note here instead.
          if (!ids.length) toast.success('Kept on this device', { description: 'It’s added once Harbour can be reached.' })
          else if (ids.length === 1 && ids[0]) {
            nav.go({ item: ids[0], focus: !receipts })
            if (looks && !receipts) void lookForThingsToDo(ids[0], scanned)
          } else toast.success(`Added ${regular.length} ${receipts ? 'receipts' : 'files'}`, {
              description: receipts ? 'Filling them in…' : 'Making them searchable…',
            })
        }
        qc.invalidateQueries({ queryKey: ['items'] })
        qc.invalidateQueries({ queryKey: ['stats'] })
        return true
      } catch (e) {
        toast.error('Couldn’t upload', {
          description: (e as Error).message,
          duration: Infinity,
          action: { label: 'Retry', onClick: () => void retryUpload.current(files, scanned) },
        })
        return false
      } finally {
        setUploading(false)
      }
    },
    [nav, qc, looks, inReceipts],
  )
  useEffect(() => {
    retryUpload.current = upload
  }, [upload])

  return { upload, uploading }
}
