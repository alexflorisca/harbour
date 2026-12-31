import { useQuery } from '@tanstack/react-query'
import SheetHeader from '@/components/SheetHeader'
import { Landmark, Search, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import Choose from '@/components/Choose'
import { PlaceholderRows } from '@/components/Placeholder'
import { api, type Bank } from './api'
import { Sheet } from './shared'
import { showError } from '@/lib/showError'
import { row } from '@/lib/rows'

const COUNTRIES: [string, string][] = [
  ['GB', 'United Kingdom'],
  ['IE', 'Ireland'],
  ['FR', 'France'],
  ['DE', 'Germany'],
  ['ES', 'Spain'],
  ['IT', 'Italy'],
  ['NL', 'Netherlands'],
  ['RO', 'Romania'],
]

/** Picks a bank, then sends the browser to it to approve read-only access. */
export default function ConnectBank({ onClose }: { onClose: () => void }) {
  const [country, setCountry] = useState('GB')
  const [q, setQ] = useState('')
  const [going, setGoing] = useState<string | null>(null)
  const banks = useQuery({ queryKey: ['finance', 'banks', country], queryFn: () => api.banks(country), staleTime: 3_600_000 })
  const shown = (banks.data ?? []).filter((b) => b.name.toLowerCase().includes(q.trim().toLowerCase()))

  const go = async (b: Bank) => {
    setGoing(b.name)
    try {
      const { url } = await api.connect(b.name, b.country, b.max_seconds)
      window.location.href = url
    } catch (e) {
      showError(e)
      setGoing(null)
    }
  }

  return (
    <Sheet label="Connect a bank" onClose={onClose}>
      <SheetHeader title="Connect a bank" onClose={onClose} />
      <p className="mt-1 flex gap-1.5 text-xs text-muted">
        <ShieldCheck size={14} className="mt-px shrink-0" />
        You’ll approve read-only access on your bank’s own site. Harbour never sees your login and can’t move money. Banks ask you to
        reconnect every few months.
      </p>
      <div className="mt-4 flex gap-2">
        <label className="flex flex-1 items-center gap-2 rounded-xl bg-raised px-3 py-2 text-sm">
          <Search size={15} className="text-faint" />
          <input
            autoFocus
            data-list-search
            value={q}
            onChange={(e) => setQ(e.target.value)}
            enterKeyHint="search"
            placeholder="Find your bank"
            className="min-w-0 flex-1 bg-transparent placeholder:text-faint focus:outline-none"
          />
        </label>
        <Choose
          label="Country"
          value={country}
          options={COUNTRIES.map(([value, label]) => ({ value, label }))}
          onChange={setCountry}
          className="field flex w-auto shrink-0 items-center gap-2 text-left"
        />
      </div>
      <div className="-mx-2 mt-3 min-h-40 overflow-y-auto">
        {banks.isLoading && <PlaceholderRows lines={1} />}
        {banks.isError && <p className="px-2 py-6 text-center text-sm text-muted">{(banks.error as Error).message}</p>}
        <ul>
          {shown.map((b) => (
            <li key={b.name}>
              <button
                {...row()}
                onClick={() => go(b)}
                disabled={going !== null}
                className="flex w-full items-center gap-3 rounded-xl px-2 py-2 text-left text-sm hover:bg-raised disabled:opacity-60"
              >
                {b.logo ? (
                  <img src={b.logo} alt="" className="size-8 rounded-lg bg-white object-contain p-0.5" />
                ) : (
                  <span className="grid size-8 place-items-center rounded-lg bg-raised text-faint">
                    <Landmark size={15} />
                  </span>
                )}
                <span className="flex-1 truncate">{b.name}</span>
                {going === b.name && <span className="text-xs text-muted">Opening…</span>}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Sheet>
  )
}
