import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { showError } from '../../lib/showError'

const LABEL_IDEAS = ['Personal', 'Work', 'Family', 'Side project']

/** Your own name for an account, such as Work or Personal: the Email page can show each account's mail by it. */
export default function AccountLabel({
  id,
  email,
  label: saved,
  save,
  onChanged,
}: {
  id: string
  email: string
  label: string
  save: (label: string) => Promise<{ label: string }>
  onChanged: () => void
}) {
  const qc = useQueryClient()
  const [text, setText] = useState(saved)
  const saving = useMutation({
    mutationFn: save,
    onSuccess: (a) => {
      qc.invalidateQueries({ queryKey: ['mail'] })
      onChanged()
      setText(a.label)
    },
    onError: (e) => {
      showError(e)
      setText(saved)
    },
  })
  const commit = (label: string) => {
    if (label.trim() !== saved) saving.mutate(label.trim())
  }
  const list = `labels-${id}`
  return (
    <div className="pl-8">
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => commit(text)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
          if (e.key === 'Escape') setText(saved)
        }}
        maxLength={30}
        list={list}
        enterKeyHint="done"
        placeholder="Add a label, like Work or Personal"
        aria-label={`Label for ${email}`}
        className="field field-small max-w-64"
      />
      <datalist id={list}>
        {LABEL_IDEAS.map((l) => (
          <option key={l} value={l} />
        ))}
      </datalist>
    </div>
  )
}
