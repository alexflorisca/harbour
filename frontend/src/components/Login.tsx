import { Capacitor } from '@capacitor/core'
import { useQuery } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useEffect, useEffectEvent, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, ApiError, googleSignInUrl, passing } from '../api'
import { desktop } from '../lib/desktop'
import { codeInSearch, comesBack, onCode } from '../lib/signInLink'
import { Harbour } from '../pages/home/Harbour'
import { Logo } from './Logo'

export default function Login({ onDone }: { onDone: () => void }) {
  const health = useQuery({ queryKey: ['health'], queryFn: api.health })
  const [useToken, setUseToken] = useState(false)
  const google = health.data?.sign_in === 'google'

  return (
    <div className="flex h-full flex-col items-center overflow-y-auto pb-6">
      <div className="relative h-[38%] min-h-56 w-full shrink-0 animate-fade">
        <Harbour now={new Date()} events={[]} />
      </div>
      <div className="relative -mt-6 w-[calc(100%-3rem)] max-w-80 space-y-4 rounded-2xl bg-panel p-6 shadow-card">
        <div className="flex items-center gap-2">
          <Logo />
          <span className="font-semibold">Harbour</span>
        </div>
        {health.isLoading ? (
          <Loader2 className="mx-auto animate-spin text-faint" />
        ) : google && !useToken ? (
          <>
            <GoogleSignIn onDone={onDone} />
            <button onClick={() => setUseToken(true)} className="w-full text-xs text-faint hover:text-ink">
              Use an access token instead
            </button>
          </>
        ) : (
          <TokenSignIn onDone={onDone} />
        )}
      </div>
    </div>
  )
}

// The phone app (Capacitor), the Windows and Linux app, and the Mac app (a web view whose user agent ends in RecallMac).
// All hand Google's page to the system browser, which doesn't share the app's cookies, so a sign-in started here couldn't finish there.
const inApp = () => !!desktop || Capacitor.isNativePlatform() || /\bRecallMac\b/.test(navigator.userAgent)

// The phone may close the app while the browser is in front, so what it waits with is kept until the server would forget it.
const WAITING = 'sign-in-waiting'
const WAITING_MS = 15 * 60_000

function waitingWith(): string | null {
  try {
    const { secret, since } = JSON.parse(localStorage.getItem(WAITING) ?? '{}')
    if (secret && Date.now() - since < WAITING_MS) return secret
  } catch {
    // Not something this wrote.
  }
  localStorage.removeItem(WAITING)
  return null
}

function GoogleSignIn({ onDone }: { onDone: () => void }) {
  const native = inApp()
  const [secret, setSecretHere] = useState(() => (native ? waitingWith() : null))
  const [ready, setReady] = useState(false)
  const [code, setCode] = useState('')
  const [error, setError] = useState('')

  const setSecret = (secret: string | null) => {
    setSecretHere(secret)
    if (secret) localStorage.setItem(WAITING, JSON.stringify({ secret, since: Date.now() }))
    else localStorage.removeItem(WAITING)
  }
  const startAgain = () => {
    setSecret(null)
    setReady(false)
    setError('')
  }

  // Google won't sign in inside the app's web view, so the system browser does it while the app waits here.
  useEffect(() => {
    if (!secret || ready) return
    const timer = setInterval(async () => {
      try {
        const status = await api.phoneSignInStatus(secret)
        if (status.error) {
          clearInterval(timer)
          setSecret(null)
          setError(status.error)
        } else if (status.ready) {
          clearInterval(timer)
          setReady(true)
        }
      } catch (e) {
        // The app is often in the background while the browser signs in: a dropped request is just asked again.
        if (passing(e)) return
        clearInterval(timer)
        setSecret(null)
        setError(e instanceof ApiError && e.status === 404 ? 'That sign-in took too long. Try again.' : (e as Error).message)
      }
    }, 2000)
    return () => clearInterval(timer)
  }, [secret, ready])

  const start = async () => {
    setError('')
    if (!native) {
      window.location.href = googleSignInUrl(window.location.pathname + window.location.search)
      return
    }
    try {
      const { url, poll } = await api.startPhoneSignIn(await comesBack())
      setSecret(poll)
      setReady(false)
      setCode('')
      // Outside the app's own address, so it opens in the system browser.
      window.location.href = url
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const submit = async (code: string) => {
    if (!secret) return
    try {
      await api.enterSignInCode(secret, code)
      localStorage.removeItem(WAITING)
      onDone()
    } catch {
      setError('That code isn’t right. Check it against your browser.')
      // After a few wrong codes the sign-in ends; the next check says so.
      try {
        await api.phoneSignInStatus(secret)
      } catch {
        setSecret(null)
        setReady(false)
        setError('Too many wrong codes. Start again.')
      }
    }
  }

  // The browser brings the code back by itself where it can.
  const { search } = useLocation()
  const navigate = useNavigate()
  const arrived = useEffectEvent((code: string) => void submit(code))
  useEffect(() => onCode((code) => arrived(code)), [])
  const brought = native ? codeInSearch(search) : null
  useEffect(() => {
    if (!brought) return
    // Out of the address first, or Harbour would open on a search for it.
    navigate('/', { replace: true })
    arrived(brought)
  }, [brought, navigate])

  if (secret && ready) {
    return (
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault()
          submit(code)
        }}
      >
        <p className="text-sm text-muted">Type the code your browser is showing.</p>
        <input
          autoFocus
          aria-label="Code"
          value={code}
          onChange={(e) => {
            setCode(e.target.value.toUpperCase())
            setError('')
          }}
          placeholder="ABCD-1234"
          autoCapitalize="characters"
          autoComplete="one-time-code"
          className="field text-center font-mono text-lg tracking-widest"
        />
        {error && <p className="text-xs text-danger">{error}</p>}
        <button className="btn-primary w-full">Sign in</button>
        <StartAgain onClick={startAgain} />
      </form>
    )
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-muted">Sign in with the Google account you were invited with.</p>
      <button
        onClick={start}
        disabled={!!secret}
        className="press flex w-full items-center justify-center gap-2 rounded-full border border-line bg-bg py-2.5 text-sm font-medium hover:bg-raised"
      >
        {secret ? <Loader2 size={16} className="animate-spin" /> : <GoogleMark />}
        {secret ? 'Finish signing in in your browser…' : 'Sign in with Google'}
      </button>
      {secret && <StartAgain onClick={startAgain} />}
      {error && <p className="text-xs text-danger">{error}</p>}
      <p className="text-xs text-faint">
        Google will ask to let Harbour read your Drive, Gmail, calendar and contacts. Untick anything you’d rather keep out. Harbour then
        reads them in the background, so they come up in search: usually within an hour, and you can use it straight away.
      </p>
    </div>
  )
}

const StartAgain = ({ onClick }: { onClick: () => void }) => (
  <button type="button" onClick={onClick} className="w-full text-xs text-faint hover:text-ink">
    Start again
  </button>
)

function TokenSignIn({ onDone }: { onDone: () => void }) {
  const [token, setToken] = useState('')
  const [error, setError] = useState('')
  return (
    <form
      className="space-y-4"
      onSubmit={async (e) => {
        e.preventDefault()
        try {
          await api.login(token)
          onDone()
        } catch (err) {
          setError(err instanceof ApiError && err.status === 429 ? 'Too many wrong tries. Wait a few minutes.' : 'That token isn’t right.')
        }
      }}
    >
      <input
        type="password"
        autoFocus
        aria-label="Access token"
        value={token}
        onChange={(e) => {
          setToken(e.target.value)
          setError('')
        }}
        placeholder="Access token"
        className="field"
      />
      {error && <p className="text-xs text-danger">{error}</p>}
      <button className="btn-primary w-full">Unlock</button>
    </form>
  )
}

function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" className="size-4" aria-hidden>
      <path
        fill="#FFC107"
        d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"
      />
      <path
        fill="#FF3D00"
        d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"
      />
      <path
        fill="#4CAF50"
        d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"
      />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  )
}
