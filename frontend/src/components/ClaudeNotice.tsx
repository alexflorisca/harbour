import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { Sparkles } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api } from '../api'

/** Says so when Harbour is set to use Claude Code but it isn't signed in, so AI features are running without Claude. */
export default function ClaudeNotice({ className }: { className?: string }) {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, refetchInterval: 60_000 })
  const cc = caps.data?.claude_code
  if (!cc?.enabled || cc.signed_in) return null
  return (
    <div className={clsx('flex animate-enter items-start gap-3 rounded-2xl bg-accent-soft px-4 py-3 text-sm', className)}>
      <Sparkles size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden />
      <p className="min-w-0 flex-1">
        {cc.installed === false ? 'Claude Code isn’t installed on the computer Harbour runs on.' : 'Claude isn’t signed in on the computer Harbour runs on.'}{' '}
        <span className="text-muted">
          Summaries, titles and tags use Harbour’s own simpler versions until you run <code className="rounded bg-panel px-1">claude</code> in Terminal there and sign in.
        </span>{' '}
        <Link
          to="/settings?tab=connections"
          className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
        >
          Settings
        </Link>
      </p>
    </div>
  )
}
