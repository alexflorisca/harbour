import { Loader2, X } from 'lucide-react'
import { useState } from 'react'
import { api } from '../../api'
import { ToolButton } from '../../components/item/parts'
import { useGoogleConnect } from '../../lib/useGoogleConnect'

const HIDDEN = 'save-people-to-google:not-now'

/** Asks for the permission to save people to Google Contacts, which connections made before Harbour could don't have. */
export function SaveToGoogle({ waiting }: { waiting: number }) {
  const connect = useGoogleConnect(() => api.googleConnect('/contacts'))
  const [hidden, setHidden] = useState(() => !!localStorage.getItem(HIDDEN))
  if (hidden) return null
  const already = waiting === 1 ? ' That includes the one you’ve already added.' : ` That includes the ${waiting} you’ve already added.`
  return (
    <section
      aria-label="Save to Google Contacts"
      className="mb-4 flex animate-enter flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl bg-accent-soft py-3 pr-2 pl-4 text-sm"
    >
      <p className="min-w-0 flex-1 basis-40">
        Reconnect Google once to save contacts you add here to Google Contacts too.{waiting > 0 && already}
      </p>
      <div className="flex shrink-0 items-center gap-3">
        <button onClick={() => connect.mutate()} className="btn-fix">
          {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : 'Reconnect'}
        </button>
        <ToolButton
          icon={<X size={15} />}
          label="Not now"
          onClick={() => {
            localStorage.setItem(HIDDEN, '1')
            setHidden(true)
          }}
        />
      </div>
    </section>
  )
}
