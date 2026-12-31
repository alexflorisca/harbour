import { FileText, Loader2 } from 'lucide-react'
import { useState } from 'react'
import type { Shared } from '../lib/share'
import Sheet from './Sheet'

/** Asks before saving what another app shared, since any app can send things to Harbour. */
export default function ShareConfirm({ share, onSave, onCancel }: { share: Shared; onSave: () => Promise<void>; onCancel: () => void }) {
  const [saving, setSaving] = useState(false)
  return (
    <Sheet label="Save to Harbour?" onClose={onCancel} swipeToClose={!saving}>
      <h2 className="section-title">Save to Harbour?</h2>
      {share.subject && <p className="mt-2 text-sm font-medium">{share.subject}</p>}
      {share.files.length > 0 ? (
        <ul className="mt-2 space-y-1">
          {share.files.map((f, i) => (
            <li key={i} className="flex items-center gap-2 text-sm text-muted">
              <FileText size={14} className="shrink-0 text-faint" />
              <span className="truncate">{f.name}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 line-clamp-6 text-sm whitespace-pre-wrap text-muted">{share.text}</p>
      )}
      <div className="mt-5 flex gap-2">
        <button onClick={onCancel} className="btn-outline flex-1">
          Cancel
        </button>
        <button
          disabled={saving}
          onClick={() => {
            setSaving(true)
            onSave().finally(() => setSaving(false))
          }}
          className="btn-primary flex flex-1"
        >
          {saving && <Loader2 size={14} className="animate-spin" />} Save
        </button>
      </div>
    </Sheet>
  )
}
