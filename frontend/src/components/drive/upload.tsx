import { useQueryClient } from '@tanstack/react-query'
import { Upload } from 'lucide-react'
import { useRef } from 'react'
import { toast } from 'sonner'
import { api, type DriveFolder } from '../../api'
import { useAddHere } from '../../lib/addHere'
import { plural } from '../../lib/format'
import { ToolButton } from '../item/parts'
import { refreshDrive } from './refresh'

/** Puts files from this device into a Drive folder. */
export function useDriveUpload(folder: DriveFolder | undefined) {
  const qc = useQueryClient()
  return (files: File[]) => {
    if (!folder || !files.length) return
    const what = files.length === 1 ? files[0].name : plural(files.length, 'file')
    const sending = api.driveUpload(files, folder.folder.id)
    toast.promise(sending, {
      loading: `Uploading ${what}`,
      success: `Added ${what} to ${folder.folder.name}`,
      error: (e: Error) => e.message,
    })
    void sending.then(
      () => refreshDrive(qc),
      () => refreshDrive(qc),
    )
  }
}

/** Uploads to the Drive folder being looked at: from the floating + where there is one, else from this button. */
export function DriveUpload({ folder }: { folder: DriveFolder }) {
  const picker = useRef<HTMLInputElement>(null)
  const upload = useDriveUpload(folder)
  const pick = () => picker.current?.click()
  const floating = useAddHere('Upload', pick)
  return (
    <>
      {!floating && <ToolButton icon={<Upload size={15} />} label="Upload to this folder" onClick={pick} />}
      <input
        ref={picker}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          upload(Array.from(e.target.files ?? []))
          e.target.value = ''
        }}
      />
    </>
  )
}
