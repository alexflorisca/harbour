import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronLeft } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Capabilities } from '../../api'
import { onBackButton } from '../../lib/native'
import { useKeydown } from '../../lib/useKeydown'
import { useLatest } from '../../lib/useLatest'
import { Harbour } from '../../pages/home/Harbour'
import { CONNECT, WELCOME } from './address'
import { Connect } from './Connect'
import { Parts } from './Parts'
import { Purpose } from './Purpose'

const LEAVES_MS = 500

/** The first time a library is opened: what Harbour is for, what to have in it, and what to connect. It can be skipped
 * at any step, and doesn't come back on any device. Settings has a way to see it again. */
export default function Welcome() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data
  // Kept here too, in case the server can't be told.
  const [seen, setSeen] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const asked = params.get(WELCOME)
  if (!caps || (!leaving && asked === null && (seen || caps.welcomed !== false))) return null

  const leave = (to?: string) => {
    setSeen(true)
    setLeaving(true)
    setTimeout(() => setLeaving(false), LEAVES_MS)
    qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, welcomed: true })
    if (!caps.welcomed) api.markWelcomed().catch(() => {})
    if (to) navigate(to)
    else if (asked !== null) setParams({}, { replace: true })
  }
  return <Steps caps={caps} from={asked === CONNECT ? 2 : 0} leaving={leaving} onLeave={leave} />
}

/** The hour in the picture at each step: the sun crosses it as the steps go by. */
const HOURS = [7.5, 13, 18.5]

function at(hour: number) {
  const time = new Date()
  time.setHours(Math.floor(hour), (hour % 1) * 60, 0, 0)
  return time
}

function Steps({
  caps,
  from,
  leaving,
  onLeave,
}: {
  caps: Capabilities
  from: number
  leaving: boolean
  onLeave: (to?: string) => void
}) {
  const [step, setStep] = useState(from)
  const title = useRef<HTMLHeadingElement>(null)
  const first = caps.account?.name.split(' ')[0]
  const last = step === HOURS.length - 1
  const next = () => (last ? onLeave() : setStep(step + 1))
  const back = () => setStep(step - 1)

  // Each step is read out from its title, and Enter goes on from there.
  useEffect(() => title.current?.focus({ preventScroll: true }), [step])
  useKeydown((e) => {
    if (e.key === 'Escape') onLeave()
    else if (e.key === 'Enter' && !e.repeat && e.target === title.current) next()
  }, !leaving)

  // Nothing behind can be reached until it's gone.
  useEffect(() => {
    const app = document.getElementById('root')
    if (!app || leaving) return
    app.inert = true
    return () => {
      app.inert = false
    }
  }, [leaving])

  const goBack = useLatest(() => {
    if (leaving || step === 0) return false
    back()
    return true
  })
  useEffect(() => {
    const stop = onBackButton(() => goBack.current())
    return () => void stop.then((remove) => remove())
  }, [goBack])

  return createPortal(
    <div
      role="dialog"
      aria-modal
      aria-labelledby="welcome-title"
      inert={leaving}
      className={clsx(
        'fixed inset-0 z-50 flex flex-col bg-bg transition-opacity duration-500',
        leaving && 'pointer-events-none opacity-0',
      )}
    >
      <div className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto">
        {/* Like Home's, which appears in its place at the end, but leaving room for the words. */}
        <div className="relative h-[calc(min(17.5rem,26dvh)+env(safe-area-inset-top))] md:h-[min(17.5rem,30dvh)] short:h-10">
          <div className="absolute inset-0 short:hidden">
            <Harbour now={at(HOURS[step])} events={[]} glides />
          </div>
        </div>
        <div key={step} className="mx-auto max-w-md px-6 pt-4 pb-6">
          <h1
            ref={title}
            id="welcome-title"
            tabIndex={-1}
            className={clsx(
              'animate-enter leading-tight font-bold tracking-[-0.025em] outline-none',
              step === 0 ? 'text-[2.5rem] md:text-4xl' : 'text-[1.75rem]',
            )}
          >
            {step === 0 ? (first ? `Welcome, ${first}` : 'Welcome to Harbour') : step === 1 ? 'What would you like in it?' : 'Bring in what you have'}
          </h1>
          {step === 0 && <Purpose />}
          {step === 1 && <Parts off={caps.modules_off} />}
          {last && <Connect caps={caps} onLeave={onLeave} />}
        </div>
      </div>

      <div className="mx-auto w-full max-w-md px-6 pt-3 pb-[calc(1.5rem+env(safe-area-inset-bottom))] md:pb-8 short:pb-4">
        <button onClick={next} className="btn-primary w-full py-3 text-[0.9375rem]">
          {last ? 'Open Harbour' : 'Next'}
        </button>
        <p className="sr-only" aria-live="polite">
          Step {step + 1} of {HOURS.length}
        </p>
      </div>

      <div className="absolute inset-x-0 top-0 flex justify-between px-3 pt-[calc(0.75rem+env(safe-area-inset-top))] md:px-5 md:pt-5">
        {step > 0 ? (
          <button onClick={back} aria-label="Back" className="press tap grid size-9 animate-fade place-items-center rounded-full text-muted hover:text-ink">
            <ChevronLeft size={22} />
          </button>
        ) : (
          <span />
        )}
        {!last && (
          <button onClick={() => onLeave()} className="btn-text">
            Skip
          </button>
        )}
      </div>
    </div>,
    document.body,
  )
}
