import clsx from 'clsx'
import { ImagePlus, Loader2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'
import { api, type Notebook } from '../../api'
import SheetHeader from '../../components/SheetHeader'
import Sheet from '../../components/Sheet'
import { showError } from '../../lib/showError'
import { Cover } from './Cover'
import { DRAWINGS } from './drawings'

/** Another drawing for the front of a notebook, or a photo of your own. */
export function CoverPicker({ notebook: nb, onClose, onChanged }: { notebook: Notebook; onClose: () => void; onChanged: () => void }) {
  const [saving, setSaving] = useState<string | null>(null)
  const upload = useRef<HTMLInputElement>(null)

  const change = async (what: string, save: () => Promise<void>) => {
    setSaving(what)
    try {
      await save()
      toast.success('Cover changed')
      onChanged()
      onClose()
    } catch (e) {
      showError(e)
    } finally {
      setSaving(null)
    }
  }

  return (
    <Sheet label={`Cover for ${nb.name}`} onClose={onClose} size="lg" bare swipeToClose={!saving}>
      <SheetHeader title={`Cover for ${nb.name}`} onClose={onClose} className="px-5 pt-1 pb-3 md:pt-5" />
      <div className="min-h-40 flex-1 overflow-y-auto px-5 pt-1 pb-3">
        <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">
          {Object.keys(DRAWINGS).map((name) => {
            const current = !nb.cover && nb.drawing?.length === 1 && nb.drawing[0] === name
            return (
              <li key={name}>
                <button
                  onClick={() => change(name, () => api.chooseNotebookDrawing(nb.id, name))}
                  disabled={!!saving}
                  aria-label={name}
                  aria-pressed={current}
                  className={clsx(
                    'press relative block aspect-[16/10] w-full overflow-hidden rounded-xl',
                    current && 'ring-2 ring-accent ring-offset-2 ring-offset-panel',
                  )}
                >
                  <Cover name={nb.name} drawing={[name]} />
                </button>
              </li>
            )
          })}
        </ul>
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-5 py-3">
        <input
          ref={upload}
          type="file"
          accept="image/*,.heic,.heif"
          hidden
          onChange={(e) => {
            const file = e.target.files?.[0]
            if (file) change('upload', () => api.uploadNotebookPhoto(nb.id, file))
            e.target.value = ''
          }}
        />
        <button
          onClick={() => upload.current?.click()}
          disabled={!!saving}
          className="press inline-flex items-center gap-1.5 rounded-full bg-raised px-4 py-2 text-sm font-medium text-ink hover:bg-line/60"
        >
          {saving === 'upload' ? <Loader2 size={15} className="animate-spin" /> : <ImagePlus size={15} />} Use a photo
        </button>
        {nb.cover && (
          <button onClick={() => change('none', () => api.removeNotebookPhoto(nb.id))} disabled={!!saving} className="btn-text">
            Remove photo
          </button>
        )}
      </div>
    </Sheet>
  )
}
