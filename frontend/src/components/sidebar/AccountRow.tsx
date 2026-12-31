import { LogOut } from 'lucide-react'
import { toast } from 'sonner'
import { api, type Account } from '../../api'
import { forgetRecent } from '../../lib/recent'
import { allSent } from '../../offline/outbox'
import { forgetSaved } from '../../offline/saved'

/** Who is signed in, and signing out. */
export function AccountRow({ account }: { account: Account }) {
  const signOut = async () => {
    // Signing out clears the device, so what was changed offline has to be sent first.
    if (!(await allSent())) {
      toast.error('Some changes are still to be sent', { description: 'Sign out once Harbour can be reached.' })
      return
    }
    await api.signOut()
    forgetRecent()
    await forgetSaved(undefined, true)
    window.location.href = '/'
  }
  return (
    <div className="mt-1 flex items-center gap-2.5 border-t border-line px-3 pt-2 text-sm">
      {account.picture ? (
        <img src={account.picture} alt="" referrerPolicy="no-referrer" className="size-6 shrink-0 rounded-full" />
      ) : (
        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-raised text-xs text-muted">
          {(account.name || account.email).charAt(0).toUpperCase()}
        </span>
      )}
      <span className="min-w-0 flex-1 truncate text-muted" title={account.email}>
        {account.name || account.email}
      </span>
      <button
        onClick={signOut}
        title="Sign out"
        aria-label="Sign out"
        className="tap rounded-lg p-1 text-faint hover:bg-raised hover:text-ink"
      >
        <LogOut size={14} />
      </button>
    </div>
  )
}
