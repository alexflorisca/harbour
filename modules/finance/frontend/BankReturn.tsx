import { useQueryClient } from '@tanstack/react-query'
import { Smartphone, Wallet } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { EmptyState } from '@/components/EmptyState'
import PageHeader from '@/components/PageHeader'
import { api } from './api'
import { BANKS } from './banks'

const EVERY = 3_000
// Past this, Harbour keeps checking on its own every hour.
const GIVE_UP = 10 * 60_000

/**
 * Where a bank that signs in on its own page (Monzo) sends the browser back. Finishes signing in, then waits for
 * the approval in the bank's app, and brings in the history the moment it comes.
 */
export default function BankReturn() {
  const { provider = '' } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const started = useRef(false)
  const guide = BANKS[provider]
  const name = provider.charAt(0).toUpperCase() + provider.slice(1)
  const code = params.get('code')
  const st = params.get('state')
  const [state, setState] = useState<'signing-in' | 'waiting' | 'slow' | 'failed'>(code && st ? 'signing-in' : 'failed')
  const [problem, setProblem] = useState(code && st ? '' : params.get('error_description') || `${name} didn’t connect.`)

  useEffect(() => {
    if (started.current) return
    started.current = true
    if (!code || !st) return
    let timer: ReturnType<typeof setTimeout>
    const done = (added: number) => {
      qc.invalidateQueries({ queryKey: ['finance'] })
      toast.success(added ? `${name} connected, with ${added} transactions` : `${name} connected`)
      navigate('/money?tab=accounts', { replace: true })
    }
    const since = Date.now()
    const poll = (id: string) => {
      timer = setTimeout(async () => {
        try {
          const got = await api.syncLink(id)
          if (!got.waiting) return done(got.added)
        } catch (e) {
          setProblem((e as Error).message)
          setState('failed')
          return
        }
        if (Date.now() - since > GIVE_UP) setState('slow')
        else poll(id)
      }, EVERY)
    }
    api
      .finishBank(provider, st, code)
      .then((got) => {
        // Clears the one-time code from the address bar.
        window.history.replaceState(null, '', window.location.pathname)
        if (!got.waiting) return done(got.added)
        setState('waiting')
        poll(got.id)
      })
      .catch((e: Error) => {
        setProblem(e.message)
        setState('failed')
      })
    return () => clearTimeout(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader title="Money" icon={Wallet} ground="bg" />
      <div className="mx-auto w-full max-w-xl px-4 pt-10">
        <EmptyState
          icon={state === 'failed' ? <Wallet size={22} /> : <Smartphone size={22} />}
          title={
            state === 'signing-in'
              ? `Connecting ${name}…`
              : state === 'failed'
                ? `${name} didn’t connect`
                : `Approve Harbour in ${guide?.approveIn ?? `the ${name} app`}`
          }
          action={
            (state === 'failed' || state === 'slow') && (
              <button onClick={() => navigate('/money?tab=accounts', { replace: true })} className="btn-primary">
                Back to Money
              </button>
            )
          }
        >
          {state === 'signing-in' && 'Finishing signing in.'}
          {state === 'waiting' &&
            `${name} has sent a notification to your phone. Approve it, and Harbour brings in your history straight away. Keep this page open.`}
          {state === 'slow' && 'Still waiting. Once you approve it, Harbour notices on its own within the hour, though only the last 90 days come in then.'}
          {state === 'failed' && problem}
        </EmptyState>
      </div>
    </main>
  )
}
