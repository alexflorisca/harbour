import { useQueryClient } from '@tanstack/react-query'
import { Copy, Download, ExternalLink, FolderInput, PencilLine, Trash2, UserPlus } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, driveContentUrl, type DriveCan } from '../../api'
import { IN_DRIVE_TOO, openGoogleFile } from '../../lib/driveLinks'
import { askText } from '../../lib/ask'
import { showError } from '../../lib/showError'
import type { MenuAction } from '../item/MoreMenu'
import { MoveSheet } from './MoveSheet'
import { refreshDrive } from './refresh'
import { ShareSheet } from './ShareSheet'

interface Target {
  id: string
  name: string
  is_folder: boolean
  /** A Google file, which has nothing to download as it is. */
  native?: boolean
  web_link?: string | null
  can: DriveCan
  /** Its item in Harbour, which goes to Harbour's trash with it. */
  item_id?: string | null
}

/** What can be done to a file or folder in Drive, as menu entries, with the sheets some of them open. */
export function useDriveMenu(target: Target | null | undefined, after: { copied?: (id: string) => void; trashed?: () => void } = {}) {
  const qc = useQueryClient()
  const [sheet, setSheet] = useState<'move' | 'share' | null>(null)
  if (!target) return { actions: [] as MenuAction[], sheets: null, rename: undefined }
  const { id, name, is_folder, can, item_id } = target

  const run = async (what: () => Promise<unknown>) => {
    try {
      await what()
      refreshDrive(qc)
      return true
    } catch (e) {
      showError(e)
      return false
    }
  }
  const rename = async () => {
    const called = await askText({ title: is_folder ? 'Rename folder' : 'Rename file', action: 'Rename', input: { value: name } })
    if (called && called !== name) await run(() => api.driveRename(id, called))
  }
  const copy = async () => {
    await run(async () => {
      const made = await api.driveCopy(id)
      toast.success(`Made “${made.name}”`, {
        action: { label: 'Open', onClick: () => void (openGoogleFile(made) || after.copied?.(made.id)) },
      })
    })
  }
  const setTrashed = (trashed: boolean) => {
    if (is_folder) return api.driveTrashFolder(id, trashed)
    return trashed ? api.trash(item_id!) : api.restore(item_id!)
  }
  const trash = async () => {
    if (!(await run(() => setTrashed(true)))) return
    after.trashed?.()
    toast('Moved to trash', { description: IN_DRIVE_TOO, action: { label: 'Undo', onClick: () => void run(() => setTrashed(false)) } })
  }

  const actions: MenuAction[] = [
    can.share && { icon: <UserPlus size={15} />, label: 'Share', onClick: () => setSheet('share') },
    can.rename && { icon: <PencilLine size={15} />, label: 'Rename', onClick: rename },
    can.move && { icon: <FolderInput size={15} />, label: 'Move', onClick: () => setSheet('move') },
    can.copy && !is_folder && { icon: <Copy size={15} />, label: 'Make a copy', onClick: copy },
    !is_folder &&
      !target.native && {
        icon: <Download size={15} />,
        label: 'Download',
        onClick: () => window.location.assign(driveContentUrl(id, true)),
      },
    target.web_link && {
      icon: <ExternalLink size={15} />,
      label: 'Open in Google Drive',
      onClick: () => window.open(target.web_link!, '_blank', 'noreferrer'),
    },
    can.trash && (is_folder || item_id) && { icon: <Trash2 size={15} />, label: 'Move to trash', onClick: trash },
  ]
  const sheets = (
    <>
      {sheet === 'move' && <MoveSheet ids={[id]} name={name} onClose={() => setSheet(null)} />}
      {sheet === 'share' && <ShareSheet id={id} name={name} onClose={() => setSheet(null)} />}
    </>
  )
  return { actions, sheets, rename }
}
