import { useQuery } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, driveContentUrl, type DriveFile } from '../../api'
import { driveFileUrl, googleFileUrl, openGoogleFile } from '../../lib/driveLinks'
import { openInside } from '../../lib/openLink'
import MoreMenu from '../item/MoreMenu'
import { OpenPage } from '../PageSheet'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'
import { DrivePreview, shownAs } from './Preview'
import { DriveReconnect } from './Reconnect'
import { useDriveMenu } from './useDriveMenu'

/** A file in Drive, one's own or one someone shared, over whatever page its link was on. */
export function OpenDriveFile({ id, onClose }: { id: string; onClose: () => void }) {
  const navigate = useNavigate()
  const file = useQuery({ queryKey: ['drive-file', id], queryFn: () => api.driveFile(id), retry: false })
  const data = file.data
  const { actions, sheets } = useDriveMenu(data, {
    copied: (made) => void openInside(driveFileUrl(made)),
    trashed: onClose,
  })
  // A link doesn't always say that it leads to a folder.
  useEffect(() => {
    if (data?.is_folder) navigate(`/?view=drive&folder=${data.id}`, { replace: true })
  }, [data, navigate])
  if (data?.is_folder) return null

  return (
    <>
      <Sheet label={data?.name ?? 'File'} size="viewer" bare onClose={onClose}>
        <SheetHeader
          title={data?.name ?? (file.isError ? 'Can’t open this file' : 'Opening…')}
          detail={data?.owner && `From ${data.owner}`}
          actions={
            <>
              {data && <MoreMenu actions={actions} />}
              {data?.item_id && <OpenPage to={`/?item=${data.item_id}`} />}
            </>
          }
          onClose={onClose}
          className="border-b border-line px-5 pt-1 pb-3 md:pt-4"
        />
        <div className="min-h-48 flex-1 overflow-y-auto p-4">
          {file.isPending && <div className="h-[60vh] animate-pulse rounded-xl bg-raised" />}
          {file.isError && <CantOpen id={id} why={(file.error as Error).message} />}
          {data && <Body file={data} />}
        </div>
      </Sheet>
      {sheets}
    </>
  )
}

function Body({ file }: { file: DriveFile }) {
  return (
    <div className="space-y-4">
      {file.reconnect && <DriveReconnect account={file.account} />}
      {file.trashed && <p className="rounded-xl bg-raised px-4 py-2.5 text-sm text-muted">This file is in the trash.</p>}
      {shownAs(file) ? (
        <DrivePreview file={file} />
      ) : (
        <div className="py-10 text-center text-sm text-muted">
          {googleFileUrl(file) ? (
            <div className="flex justify-center">
              <OpenInGoogle file={file} />
            </div>
          ) : (
            <p>This kind of file can’t be shown here.</p>
          )}
          {!file.native && (
            <a href={driveContentUrl(file.id, true)} className="btn-outline mt-3">
              Download
            </a>
          )}
        </div>
      )}
    </div>
  )
}

const GOOGLE_APPS: Record<string, string> = {
  'application/vnd.google-apps.document': 'Google Docs',
  'application/vnd.google-apps.spreadsheet': 'Google Sheets',
  'application/vnd.google-apps.presentation': 'Google Slides',
}

/** Google's own files are read and written in Google's apps, so Harbour only leads there. */
export function OpenInGoogle({ file }: { file: { id: string; mime: string } }) {
  const app = GOOGLE_APPS[file.mime]
  if (!app) return null
  return (
    <button onClick={() => openGoogleFile(file)} className="btn-outline btn-small flex shrink-0">
      <ExternalLink size={13} /> Open in {app}
    </button>
  )
}

/** Someone may have shared a file with an account Harbour isn't connected to, so Google may still open it. */
function CantOpen({ id, why }: { id: string; why: string }) {
  return (
    <div className="py-10 text-center text-sm text-muted">
      <p>{why}</p>
      <button onClick={() => window.open(driveFileUrl(id), '_blank', 'noopener,noreferrer')} className="btn-outline mt-3">
        Try in Google Drive
      </button>
    </div>
  )
}
