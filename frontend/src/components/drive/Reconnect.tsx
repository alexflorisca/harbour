import { Loader2 } from 'lucide-react'
import { api } from '../../api'
import { useGoogleConnect } from '../../lib/useGoogleConnect'

/** Asks for the permission to change files, which connections made before Harbour could do that don't have. */
export function DriveReconnect({ account }: { account?: string }) {
  const connect = useGoogleConnect(() => api.googleSignInAgain(account, '/?view=drive'))
  return (
    <div className="flex animate-enter flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl bg-accent-soft px-4 py-3 text-sm">
      <p className="min-w-0 flex-1 basis-44">Reconnect Google once to add, rename, move and share files here. Until then Harbour only reads them.</p>
      <button onClick={() => connect.mutate()} className="btn-fix shrink-0">
        {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : 'Reconnect'}
      </button>
    </div>
  )
}
