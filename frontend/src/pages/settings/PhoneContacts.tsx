import { Smartphone } from 'lucide-react'
import { ago } from '../../lib/format'
import { usePhoneContactsSwitch, useShownPhones, useThisPhone } from '../../lib/phoneContacts'
import { Card } from './parts'

const BUTTON = 'btn-outline btn-small shrink-0'

/** The phones whose contacts are shown on the Contacts page. Only there on such a phone, or once there is one. */
export function PhoneContacts() {
  const phone = useThisPhone()
  const phones = useShownPhones()
  const { on, off } = usePhoneContactsSwitch()
  if (!phones || (!phone && !phones.length)) return null
  const shown = phones.some((p) => p.device === phone?.id)
  return (
    <Card
      icon={<Smartphone size={18} />}
      title="Phone contacts"
      description="People on your phone, shown beside everyone else you know. Harbour keeps a copy on your server and never changes your phone’s own contacts."
    >
      <ul className="space-y-3 text-sm">
        {phones.map((p) => {
          const blocked = p.device === phone?.id && !phone.allowed
          return (
            <li key={p.device} className="flex flex-wrap items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{p.name}</p>
                <p className="text-muted">
                  {p.count} {p.count === 1 ? 'person' : 'people'},{' '}
                  {blocked ? 'no longer kept up to date: Harbour isn’t allowed to read them' : `last changed ${ago(p.at)}`}
                </p>
              </div>
              {blocked && (
                <button type="button" onClick={() => on.mutate()} disabled={on.isPending} className={BUTTON}>
                  Allow
                </button>
              )}
              <button type="button" onClick={() => off.mutate(p.device)} disabled={off.isPending} className={BUTTON}>
                Stop showing
              </button>
            </li>
          )
        })}
        {phone && !shown && (
          <li className="flex items-center gap-3">
            <p className="min-w-0 flex-1 truncate font-medium">{phone.name}</p>
            <button type="button" onClick={() => on.mutate()} disabled={on.isPending} className={BUTTON}>
              {on.isPending ? 'Reading…' : 'Show its contacts'}
            </button>
          </li>
        )}
      </ul>
    </Card>
  )
}
