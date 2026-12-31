import { UploadCloud } from 'lucide-react'
import { useRef, useState, type ReactNode } from 'react'

/** Accept files dropped anywhere in the app, except where a child (the note editor) handles the drop itself. */
export default function DropZone({ onFiles, children }: { onFiles: (files: File[]) => void; children: ReactNode }) {
  const [over, setOver] = useState(false)
  const depth = useRef(0)
  const hasFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes('Files')

  return (
    <div
      className="relative h-full"
      onDragEnter={(e) => {
        if (!hasFiles(e)) return
        depth.current++
        setOver(true)
      }}
      onDragLeave={(e) => {
        if (!hasFiles(e)) return
        depth.current = Math.max(0, depth.current - 1)
        if (depth.current === 0) setOver(false)
      }}
      onDragOver={(e) => hasFiles(e) && e.preventDefault()}
      onDrop={(e) => {
        depth.current = 0
        setOver(false)
        if (e.defaultPrevented || !hasFiles(e)) return
        e.preventDefault()
        onFiles(Array.from(e.dataTransfer.files))
      }}
    >
      {children}
      {over && (
        <div className="pointer-events-none fixed inset-3 z-50 flex items-center justify-center rounded-3xl border-2 border-dashed border-accent bg-accent-soft/80 backdrop-blur-sm animate-fade">
          <div className="animate-pop text-center">
            <UploadCloud size={40} className="mx-auto text-accent" />
            <p className="mt-3 text-lg font-semibold">Drop to add to Harbour</p>
            <p className="text-sm text-muted">PDFs, scans, photos, audio, documents, or an export from another notes app</p>
          </div>
        </div>
      )}
    </div>
  )
}
