import { useQueryClient } from '@tanstack/react-query'
import { addDays, parseISO } from 'date-fns'
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { toast } from 'sonner'
import DateField from '@/components/DateField'
import FormSheet from '@/components/FormSheet'
import { showError } from '@/lib/showError'
import { api, type Trip } from './api'
import { iso } from './dates'
import { tripPage } from './tripWords'

/** A trip being added, or its name and days changed, in a sheet. */
export default function TripForm({ trip, onClose }: { trip?: Trip; onClose: () => void }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [title, setTitle] = useState(trip?.title ?? '')
  const [first, setFirst] = useState(trip?.first ?? iso(new Date()))
  const [last, setLast] = useState(trip?.last ?? iso(addDays(new Date(), 2)))
  const changed = trip ? title !== trip.title || first !== trip.first || last !== trip.last : !!title.trim()

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['calendar'] })
    void qc.invalidateQueries({ queryKey: ['brief'] })
  }
  /** Runs a change, and says whether it went through. */
  const run = async <T,>(change: () => Promise<T>): Promise<T | null> => {
    try {
      const done = await change()
      refresh()
      return done ?? ({} as T)
    } catch (e) {
      showError(e)
      return null
    }
  }

  const save = async () => {
    const to = { title: title.trim(), first, last }
    const saved = await run(() => (trip ? api.editTrip(trip.id, to) : api.addTrip(to)))
    if (!saved) return
    onClose()
    if (!trip) navigate(tripPage(saved))
  }

  const remove = async () => {
    if (!trip || !(await run(() => api.removeTrip(trip.id)))) return
    onClose()
    navigate('/trips', { replace: true })
    toast(`Removed ${trip.title}. Its bookings and notes are still there.`, {
      action: {
        label: 'Undo',
        onClick: () => void run(() => api.editTrip(trip.id, { removed: false })),
      },
    })
  }

  // Moving the start past the end takes the end with it, keeping the trip as long as it was.
  const start = (day: string) => {
    if (day > last) setLast(iso(addDays(parseISO(day), Math.round((Date.parse(last) - Date.parse(first)) / 86_400_000))))
    setFirst(day)
  }

  return (
    <FormSheet
      title={trip ? 'Edit trip' : 'New trip'}
      action={trip ? 'Save' : 'Add trip'}
      onSubmit={save}
      onClose={onClose}
      ready={!!title.trim() && changed}
      changed={changed}
      remove={trip && { label: 'Remove trip', run: remove }}
    >
      <input
        autoFocus={!trip}
        value={title}
        onChange={(e) => setTitle(e.target.value)}
        maxLength={100}
        enterKeyHint="done"
        placeholder="Where to?"
        aria-label="Name"
        className="field"
      />
      <div className="grid grid-cols-2 gap-3">
        <DayField label="From" value={first} onPick={start} />
        <DayField label="Until" value={last} onPick={(d) => setLast(d < first ? first : d)} />
      </div>
    </FormSheet>
  )
}

function DayField({ label, value, onPick }: { label: string; value: string; onPick: (day: string) => void }) {
  return (
    <div>
      <span className="text-xs text-muted">{label}</span>
      <DateField label={label} value={value} onPick={onPick} className="field mt-1 flex items-center" />
    </div>
  )
}
