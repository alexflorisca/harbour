import { useState } from 'react'
import { type Plant } from './api'

/** A plant with no name, or a weak guess: the other likely plants as chips, and a field to type its name. */
export function NameFix({ plant: p, onSave }: { plant: Plant; onSave: (c: { name: string; scientific?: string }) => Promise<void> }) {
  const [name, setName] = useState('')
  const unnamed = p.name === 'New plant'
  return (
    <div className="space-y-2">
      <p className="text-sm text-muted">
        {unnamed ? 'Harbour couldn’t tell what this is. What do you call it?' : `Not sure this is a ${p.name}. Is it one of these?`}
      </p>
      {p.candidates.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {p.candidates.map((c) => (
            <button key={c.scientific} onClick={() => onSave({ name: c.name, scientific: c.scientific })} className="pill">
              {c.name}
            </button>
          ))}
        </div>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) onSave({ name: name.trim(), scientific: '' })
        }}
        className="flex items-center gap-2 rounded-xl bg-raised px-3 py-1.5"
      >
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          maxLength={120}
          enterKeyHint="done"
          placeholder={unnamed ? 'Peace lily' : 'Something else'}
          aria-label="Plant name"
          className="min-w-0 flex-1 bg-transparent text-sm placeholder:text-faint focus:outline-none"
        />
        <button type="submit" disabled={!name.trim()} className="text-xs font-medium text-accent disabled:opacity-40">
          Save
        </button>
      </form>
    </div>
  )
}

export function Rename({ plant: p, onSave }: { plant: Plant; onSave: (c: { name: string; scientific?: string }) => Promise<void> }) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(p.name)
  if (!editing)
    return (
      <button onClick={() => setEditing(true)} className="btn-text btn-small">
        Rename
      </button>
    )
  return (
    <form
      className="flex w-full animate-fade items-center gap-2 rounded-xl bg-raised px-3 py-1.5"
      onSubmit={(e) => {
        e.preventDefault()
        if (name.trim() && name.trim() !== p.name) void onSave({ name: name.trim(), scientific: '' })
        setEditing(false)
      }}
    >
      <input
        autoFocus
        value={name}
        onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && (e.preventDefault(), setEditing(false))}
        maxLength={120}
        aria-label="Plant name"
        className="min-w-0 flex-1 bg-transparent text-sm focus:outline-none"
      />
      <button type="submit" className="text-xs font-medium text-accent">
        Save
      </button>
    </form>
  )
}
