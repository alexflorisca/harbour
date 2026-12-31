import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import FormSheet from '@/components/FormSheet'
import { api } from './api'

/** Where names and care come from: a key for each, pasted once. */
export function Sources({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient()
  const keys = useQuery({ queryKey: ['plants', 'keys'], queryFn: api.keys })
  const [plantnet, setPlantnet] = useState('')
  const [perenual, setPerenual] = useState('')

  const save = async () => {
    try {
      const got = await api.setKeys({
        ...(plantnet && { plantnet }),
        ...(perenual && { perenual }),
      })
      qc.setQueryData(['plants', 'keys'], got)
      setPlantnet('')
      setPerenual('')
      toast('Saved')
      onDone()
    } catch (e) {
      toast.error('Not saved', { description: (e as Error).message })
    }
  }

  return (
    <FormSheet
      title="Names and care"
      action="Save"
      onSubmit={save}
      onClose={onDone}
      ready={!!(plantnet.trim() || perenual.trim())}
      changed={!!(plantnet || perenual)}
    >
      <p className="text-sm text-muted">
        Harbour names plants with Pl@ntNet and looks up their care in Perenual. Both are free for personal use. Without them, your chosen AI
        does both when it’s set up, or you name plants yourself.
      </p>
      <KeyField
        label="Pl@ntNet key"
        hint="Names plants from photos"
        href="https://my.plantnet.org/"
        set={!!keys.data?.plantnet}
        value={plantnet}
        onChange={setPlantnet}
      />
      <KeyField
        label="Perenual key"
        hint="Care and watering"
        href="https://perenual.com/docs/api"
        set={!!keys.data?.perenual}
        value={perenual}
        onChange={setPerenual}
      />
    </FormSheet>
  )
}

function KeyField({
  label,
  hint,
  href,
  set,
  value,
  onChange,
}: {
  label: string
  hint: string
  href: string
  set: boolean
  value: string
  onChange: (v: string) => void
}) {
  return (
    <label className="block">
      <span className="flex items-baseline justify-between text-xs">
        <span className="font-medium text-ink">
          {label} <span className="font-normal text-muted">· {hint}</span>
        </span>
        <a
          href={href}
          target="_blank"
          rel="noreferrer"
          className="tap text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
        >
          Get a key
        </a>
      </span>
      <input
        value={value}
        onChange={(e) => onChange(e.target.value)}
        type="password"
        autoComplete="off"
        aria-label="Key"
        placeholder={set ? 'Saved. Paste a new one to change it' : 'Paste the key'}
        className="field mt-1"
      />
    </label>
  )
}
