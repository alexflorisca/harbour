import { Loader2 } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api as core } from '@/api'
import { EmptyState } from '@/components/EmptyState'
import { useGoogleConnect } from '@/lib/useGoogleConnect'

export function Connect() {
  const connect = useGoogleConnect(() => core.googleConnect('/email'))
  return (
    <EmptyState
      scene="letter"
      title="Your inbox, sorted"
      action={
        <div className="flex flex-col items-center gap-3">
          <button onClick={() => connect.mutate()} className="btn-primary">
            {connect.isPending && <Loader2 size={15} className="animate-spin" />} Connect Google
          </button>
          <Link to="/settings?tab=connections" className="text-sm text-muted hover:text-ink hover:underline">
            Use Outlook instead
          </Link>
        </div>
      }
    >
      People who matter first, newsletters and receipts out of the way, and a summary of what came in.
    </EmptyState>
  )
}

export function Reconnect() {
  const connect = useGoogleConnect(() => core.googleConnect('/email'))
  return (
    <div className="flex animate-enter flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl bg-accent-soft px-4 py-3 text-sm">
      <p className="min-w-0 flex-1 basis-44">Reconnect Google once to archive, mark read and reply from here. Until then this page only reads.</p>
      <button onClick={() => connect.mutate()} className="btn-fix shrink-0">
        {connect.isPending ? <Loader2 size={13} className="animate-spin" /> : 'Reconnect'}
      </button>
    </div>
  )
}
