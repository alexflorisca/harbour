import { useQuery } from '@tanstack/react-query'
import { CloudAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, type BackupProblem } from '../api'
import { ago } from '../lib/format'

const WHAT = { drive: 'Backups to Google Drive', computer: 'Harbour’s daily copies of your library' }
const WHY = { drive: '/settings?tab=connections#drive', computer: '/settings?tab=data' }

export function backupLine({ where, last }: BackupProblem): string {
  return last ? `${WHAT[where]} have stopped. The last was ${ago(last)}.` : `${WHAT[where]} aren’t working yet.`
}

/** One line on Home when backups that are on have stopped, since they run where nobody would see. */
export default function BackupNotice() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, refetchInterval: 60_000 })
  const problem = caps.data?.backup_problems?.[0]
  if (!problem) return null
  return (
    <p className="flex animate-enter items-start gap-2 text-sm text-muted">
      <CloudAlert size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden />
      <span>
        {backupLine(problem)}{' '}
        <Link
          to={WHY[problem.where]}
          className="font-medium text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
        >
          See why
        </Link>
      </span>
    </p>
  )
}
