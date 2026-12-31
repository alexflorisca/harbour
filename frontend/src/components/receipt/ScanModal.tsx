import { FileText } from 'lucide-react'
import { type FileRef } from '../../api'
import { PdfView } from '../item/Attachments'
import SheetHeader from '../SheetHeader'
import Sheet from '../Sheet'

/** The scanned receipt in a dialog over the page. Esc, the X or a click outside closes it. */
export function ScanModal({ scan, searchable, onClose }: { scan: FileRef; searchable?: FileRef; onClose: () => void }) {
  const shown = searchable ?? scan
  return (
    <Sheet label="The scanned receipt" onClose={onClose} size="viewer" bare>
      <SheetHeader title={scan.filename} onClose={onClose} className="px-5 pt-1 pb-3 md:pt-4" />
      <div className="min-h-0 overflow-auto px-3 pb-3">
        {scan.mime.startsWith('image/') ? (
          <img src={scan.url} alt="The scanned receipt" className="mx-auto max-h-[calc(100vh-8rem)] rounded-xl" />
        ) : shown.mime === 'application/pdf' ? (
          <PdfView fileId={shown.id} url={shown.url} name={scan.filename} query="" frameClass="h-[calc(100vh-8rem)]" />
        ) : (
          <a
            href={shown.url}
            target="_blank"
            rel="noreferrer"
            className="flex items-center gap-2 rounded-xl border border-line p-3 text-sm hover:bg-raised"
          >
            <FileText size={16} /> {scan.filename}
          </a>
        )}
      </div>
    </Sheet>
  )
}
