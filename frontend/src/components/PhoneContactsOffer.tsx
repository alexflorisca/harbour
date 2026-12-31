import { Loader2, Smartphone, X } from 'lucide-react'
import { useState } from 'react'
import { usePhoneContactsSwitch, useShownPhones, useThisPhone } from '../lib/phoneContacts'
import { ToolButton } from './item/parts'

const HIDDEN = 'phone-contacts:not-now'

/** On the Contacts page in the Android app, until this phone's contacts are shown or it's closed. Settings has it after. */
export default function PhoneContactsOffer() {
  const phone = useThisPhone()
  const phones = useShownPhones()
  const { on } = usePhoneContactsSwitch()
  const [hidden, setHidden] = useState(() => !!localStorage.getItem(HIDDEN))
  if (hidden || !phone || !phones || phones.some((p) => p.device === phone.id)) return null
  return (
    <section aria-label="Contacts on this phone" className="mb-4 flex animate-enter gap-3 rounded-2xl bg-raised/60 p-4">
      <Smartphone size={18} className="mt-0.5 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        <h2 className="font-medium">Show this phone’s contacts too</h2>
        <p className="mt-0.5 text-sm text-muted">
          Harbour copies their names, numbers and email addresses to your server. Nothing on your phone changes.
        </p>
        <button onClick={() => on.mutate()} disabled={on.isPending} className="btn-primary mt-3 flex">
          {on.isPending && <Loader2 size={15} className="animate-spin" />} Show them
        </button>
      </div>
      <div className="-mt-1 -mr-1">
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
