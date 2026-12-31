import { useQueryClient } from '@tanstack/react-query'
import { PackageOpen, Settings as SettingsIcon } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../api'
import { EmptyState } from '../components/EmptyState'
import PageHeader from '../components/PageHeader'

const BACK = '/settings?tab=import'

/** Where Evernote sends the person back once they've agreed, or not, to Harbour reading their account. Starts the
 * import and shows it with the others. */
export default function EvernoteReturn() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const started = useRef(false)
  const code = params.get('code')
  const state = params.get('state')
  const [problem, setProblem] = useState(code && state ? '' : 'Nothing was brought in. You can connect it again whenever you like.')

  useEffect(() => {
    if (started.current || !code || !state) return
    // A code works once.
    started.current = true
    api
      .finishEvernote(state, code)
      .then(() => {
        qc.invalidateQueries({ queryKey: ['imports'] })
        toast.success('Evernote connected', { description: 'Your notes are coming in. You can carry on meanwhile.' })
        navigate(BACK, { replace: true })
      })
      .catch((e: Error) => setProblem(e.message))
  }, [code, state, navigate, qc])

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader title="Settings" icon={SettingsIcon} ground="bg" />
      <div className="mx-auto w-full max-w-xl px-4 pt-10">
        <EmptyState
          icon={<PackageOpen size={22} />}
          title={problem ? 'Evernote didn’t connect' : 'Connecting Evernote…'}
          action={
            problem && (
              <button onClick={() => navigate(BACK, { replace: true })} className="btn-primary">
                Back to Import
              </button>
            )
          }
        >
          {problem || 'Finishing signing in.'}
        </EmptyState>
      </div>
    </main>
  )
}
