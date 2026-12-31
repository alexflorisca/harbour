import clsx from 'clsx'
import { format } from 'date-fns'
import { useState, type ReactNode } from 'react'
import DatePicker from '../DatePicker'
import { when } from './draft'

/** A field that reads as the text it holds, with a soft background on hover and while typing. */
export const FIELD =
  '-mx-1 min-h-6 rounded-lg bg-transparent px-1 outline-none transition-colors placeholder:text-faint hover:bg-raised/70 focus:bg-raised'

/** Enter leaves a one-line field, which saves it. */
export function enterLeaves(e: React.KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) {
  if (e.key === 'Enter') e.currentTarget.blur()
}

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-6">
      <h2 className="group-label mb-2">{title}</h2>
      {children}
    </section>
  )
}

export function Chip({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <label className="flex cursor-text items-center gap-1.5 rounded-full bg-raised px-3 py-1.5">
      <span className="text-faint">{icon}</span>
      <span className="text-muted">{label}</span>
      {children}
    </label>
  )
}

/** The purchase date, written as the layout writes it, picked from a calendar when clicked. */
export function DateText({ iso, onChange }: { iso: string; onChange: (iso: string) => void }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const d = when(iso)
  return (
    <>
      <button onClick={(e) => setAnchor(anchor ? null : e.currentTarget)} className={clsx(FIELD, !d && 'text-faint')}>
        {d ? format(d, 'd MMM yyyy') : 'Add the date'}
      </button>
      {anchor && <DatePicker anchor={anchor} value={d ? iso : ''} onPick={onChange} onClose={() => setAnchor(null)} />}
    </>
  )
}
