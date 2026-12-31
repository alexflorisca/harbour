import { useKeepFocus } from '../../lib/keepFocus'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronLeft } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, type Capabilities } from '../../api'
import { onBackButton } from '../../lib/native'
import { colourClock } from '../../lib/clock'
import { useEscape, useKeydown } from '../../lib/useKeydown'
import { useLatest } from '../../lib/useLatest'
import { CONNECT, WELCOME } from './address'
import { Connect } from './Connect'
import { Daybreak } from './Daybreak'
import { Panels } from './Panels'
import { Parts } from './Parts'

const LEAVES_MS = 700
/** How long the last words stay, from when morning starts to come. */
const DONE_MS = 3200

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

const STEPS = 3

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
  const [done, setDone] = useState(false)
  const last = step === STEPS - 1
  const next = () => (done ? onLeave() : last ? setDone(true) : setStep(step + 1))
  const back = () => setStep(step - 1)

  // Each step is read out from its title, and Enter goes on from there.
  useEffect(() => title.current?.focus({ preventScroll: true }), [step, done])
  useEscape(onLeave, !leaving)
  useKeydown((e) => {
    if (e.key === 'Enter' && !e.repeat && e.target === title.current) next()
  }, !leaving)

  const leave = useLatest(onLeave)
  useEffect(() => {
    if (!done) return
    const timer = setTimeout(() => leave.current(), DONE_MS)
    return () => clearTimeout(timer)
  }, [done, leave])

  // The phone's clock is over the sky, which is dark until morning comes.
  const night = !done && !leaving
  useEffect(() => {
    if (!night) return
    colourClock(true)
    return () => colourClock(document.documentElement.classList.contains('dark'))
  }, [night])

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
    if (leaving || (step === 0 && !done)) return false
    if (done) onLeave()
    else back()
    return true
  })
  useEffect(() => {
    const stop = onBackButton(() => goBack.current())
    return () => void stop.then((remove) => remove())
  }, [goBack])

  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useKeepFocus(panel, !leaving)
  return createPortal(
    <div
      ref={setPanel}
      role="dialog"
      aria-modal
      aria-labelledby="welcome-title"
      inert={leaving}
      data-hour={done ? 'day' : step}
      onClick={done ? () => onLeave() : undefined}
      className={clsx(
        'daybreak fixed inset-0 z-50 overflow-x-hidden overflow-y-auto transition-opacity duration-700',
        leaving && 'pointer-events-none opacity-0',
      )}
    >
      <Daybreak />

      {done ? (
        <h1
          ref={title}
          id="welcome-title"
          tabIndex={-1}
          className="relative grid min-h-full animate-enter content-center px-6 text-center text-[2.75rem] leading-[1.15] font-semibold tracking-[-0.03em] outline-none [animation-delay:700ms] [animation-duration:1s] max-lg:pt-[24dvh] short:pt-0 lg:pb-[22dvh] lg:text-7xl lg:leading-[1.15]"
        >
          <span>All done.</span> <span className="text-accent">Enjoy.</span>
        </h1>
      ) : (
        <div className="relative mx-auto grid min-h-full max-w-lg grid-rows-[auto_1fr_auto] gap-x-12 px-5 lg:max-w-[90rem] lg:grid-cols-[minmax(0,1fr)_min(35rem,39vw)] lg:grid-rows-[auto_1fr] lg:pr-[calc(var(--wide)*0.165)] lg:pl-[calc(var(--wide)*0.07)]">
          <div
            key={`title-${step}`}
            className="px-1 pt-[calc(max(3.75rem,8dvh)+env(safe-area-inset-top))] pr-12 max-lg:min-h-[calc(var(--sea)+1.25rem)] max-lg:pb-4 lg:min-h-[calc(20dvh+16rem)] lg:pt-[20dvh] lg:pr-0 short:min-h-0"
          >
            <h1
              ref={title}
              id="welcome-title"
              tabIndex={-1}
              className={clsx(
                'animate-enter leading-[1.06] font-bold tracking-[-0.035em] text-white outline-none break-words',
                step === 0 ? 'text-[min(2.75rem,12.5vw)] lg:text-[min(5.25rem,5.6vw)] short:text-3xl lg:leading-[1.04]' : 'text-[min(2rem,9.5vw)] lg:text-[min(3.5rem,3.8vw)]',
              )}
            >
              {step === 0 ? (first ? `Welcome, ${first}` : 'Welcome to Harbour') : step === 1 ? 'What would you like in it?' : 'Bring in what you have'}
            </h1>
            <p
              className={clsx(
                'daybreak-second mt-3 animate-enter font-medium text-balance [animation-delay:100ms] lg:mt-5',
                step === 0 ? 'text-xl lg:text-[1.75rem]' : 'text-[1.0625rem] lg:text-xl',
              )}
            >
              {['Let’s get you started', 'Tap any you won’t use', 'It can all wait until later'][step]}
            </p>
          </div>

          <div key={step} className="pb-2 lg:row-span-2 lg:pt-[16dvh] lg:pb-10">
            {step === 0 && <Panels />}
            {step > 0 && (
              <div className="animate-enter rounded-3xl bg-panel p-4 shadow-float [animation-delay:200ms] lg:p-6">
                {step === 1 ? <Parts off={caps.modules_off} /> : <Connect caps={caps} onLeave={onLeave} />}
              </div>
            )}
          </div>

          <div className="daybreak-foot sticky bottom-0 pt-4 pb-[calc(1.25rem+env(safe-area-inset-bottom))] lg:static lg:pt-10">
            <button
              onClick={next}
              className="press tap daybreak-button w-full rounded-full bg-white py-3.5 text-base font-semibold shadow-lift lg:w-56"
            >
              {last ? 'Open Harbour' : 'Next'}
            </button>
            <p className="sr-only" aria-live="polite">
              Step {step + 1} of {STEPS}
            </p>
          </div>
        </div>
      )}

      {!done && (
        <div className="absolute inset-x-0 top-0 flex justify-between px-3 pt-[calc(0.75rem+env(safe-area-inset-top))] lg:px-5 lg:pt-5">
          {step > 0 ? (
            <button
              onClick={back}
              aria-label="Back"
              className="press tap grid size-9 animate-fade place-items-center rounded-full text-white/80 hover:text-white"
            >
              <ChevronLeft size={22} />
            </button>
          ) : (
            <span />
          )}
          {!last && (
            <button onClick={() => onLeave()} className="press tap rounded-full px-4 py-2 text-sm font-medium text-white/80 hover:text-white">
              Skip
            </button>
          )}
        </div>
      )}
    </div>,
    document.body,
  )
}
