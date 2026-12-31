import { useState } from 'react'
import { type HabitFields } from './api'
import { chosenTimes, guessTime, saysWhen, TIME_LABEL, TIMES, toggleTime, type Time } from './times'
import FormSheet from '@/components/FormSheet'
import Stepper from '@/components/Stepper'
import Tabs from '@/components/Tabs'
import { showError } from '@/lib/showError'

export function HabitForm({
  initial,
  onSave,
  onCancel,
}: {
  initial?: HabitFields
  onSave: (fields: HabitFields) => Promise<void>
  onCancel: () => void
}) {
  const [name, setName] = useState(initial?.name ?? '')
  const [cue, setCue] = useState(initial?.cue ?? '')
  const [perWeek, setPerWeek] = useState(initial?.per_week ?? 7)
  const [chosen, setChosen] = useState<Time[]>(chosenTimes(initial?.time ?? ''))
  // Follows what's typed until one is picked. Several mean it's done, and ticked, at each.
  const times = chosen.length ? chosen : [guessTime(cue, name)]
  const everyDay = perWeek === 7

  const submit = async () => {
    try {
      await onSave({
        name: name.trim(),
        cue: cue.trim(),
        per_week: perWeek,
        time: chosen.join(','),
      })
    } catch (e) {
      showError(e)
    }
  }

  return (
    <FormSheet
      title={initial ? 'Edit habit' : 'New habit'}
      action={initial ? 'Save' : 'Add habit'}
      onSubmit={submit}
      onClose={onCancel}
      ready={!!name.trim()}
      changed={
        name !== (initial?.name ?? '') ||
        cue !== (initial?.cue ?? '') ||
        perWeek !== (initial?.per_week ?? 7) ||
        chosen.join() !== chosenTimes(initial?.time ?? '').join()
      }
    >
      <input
        autoFocus
        value={name}
        onChange={(e) => setName(e.target.value)}
        maxLength={120}
        enterKeyHint="done"
        placeholder="Stretch for two minutes"
        aria-label="Habit"
        className="field"
      />
      <label className="field flex items-center gap-2 focus-within:ring-2 focus-within:ring-accent/40">
        {!saysWhen(cue) && <span className="text-muted">After</span>}
        <input
          value={cue}
          onChange={(e) => setCue(e.target.value)}
          maxLength={120}
          enterKeyHint="done"
          placeholder="my morning coffee"
          aria-label="When"
          className="min-w-0 flex-1 bg-transparent placeholder:text-faint focus:outline-none"
        />
      </label>

      <div className="flex flex-wrap items-center gap-2 pt-1 text-sm">
        <div role="group" aria-label="Times of day" className="flex flex-wrap gap-1.5">
          {TIMES.map((t) => (
            <button key={t} type="button" aria-pressed={times.includes(t)} onClick={() => setChosen(toggleTime(times, t))} className="pill">
              {TIME_LABEL[t]}
            </button>
          ))}
        </div>
        <Tabs
          label="How often"
          current={everyDay ? 'every' : 'some'}
          tabs={[
            { key: 'every', label: 'Every day', go: () => setPerWeek(7) },
            { key: 'some', label: 'Some days', go: () => setPerWeek(3) },
          ]}
        />
        {!everyDay && (
          <span className="flex animate-fade items-center gap-1.5 text-sm text-muted">
            <Stepper of="days" least={perWeek <= 1} most={perWeek >= 6} onStep={(by) => setPerWeek(perWeek + by)}>
              <span className="w-4 text-center font-medium text-ink tabular-nums">{perWeek}</span>
            </Stepper>
            days a week
          </span>
        )}
      </div>
    </FormSheet>
  )
}
