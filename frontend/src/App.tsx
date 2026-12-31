import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { Toaster } from 'sonner'
import { api, ApiError } from './api'
import { check } from './api/client'
import { EmptyState } from './components/EmptyState'
import Login from './components/Login'
import { MentionList } from './components/MentionList'
import { AskHost } from './lib/ask'
import { useKnocking } from './lib/knocking'
import { useLostTouch } from './lib/reach'
import { useIsMobile } from './lib/useIsMobile'
import { pageOpened } from './offline/appShell'
import { forgetSaved } from './offline/saved'
import CapturePage from './pages/Capture'
import ClipPage from './pages/Clip'
import ConnectClaude from './pages/ConnectClaude'
import { Shell } from './shell/Shell'

export default function App() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false })
  const mobile = useIsMobile()
  const location = useLocation()
  const qc = useQueryClient()
  const lostTouch = useLostTouch() !== 'ok'
  useKnocking()

  useEffect(pageOpened, [location.pathname, location.search])

  // Asking again, as on coming back to the app, clears the last answer until the next one is here. Until then someone
  // signed out still is: the sign-in screen mustn't go from under them.
  const [wasSignedOut, setWasSignedOut] = useState(false)
  const signedOut = caps.error ? caps.error instanceof ApiError && caps.error.status === 401 : !caps.data && wasSignedOut
  if (signedOut !== wasSignedOut) setWasSignedOut(signedOut)
  // What was kept on the device goes when the sign-in does.
  useEffect(() => {
    if (signedOut) void forgetSaved(qc)
  }, [signedOut, qc])

  if (signedOut) {
    return <Login onDone={() => caps.refetch()} />
  }
  // On a device that has been signed in, the app opens on what it kept, without waiting for the server. Otherwise
  // nothing shows until the server says who is signed in, so the home screen never flashes up before the sign-in
  // screen, and an unreachable or refusing server doesn't leave an empty shell on screen.
  // One that doesn't answer at all is given a few seconds first (lib/reach.ts).
  if (!caps.data) {
    const refused = caps.isError && !(caps.error instanceof ApiError && caps.error.status === 0)
    const retry = () => void check().then(() => caps.refetch())
    return refused || lostTouch ? <Unreachable retry={retry} /> : null
  }

  return (
    <>
      {location.pathname === '/clip' ? (
        <ClipPage />
      ) : location.pathname === '/capture' ? (
        <CapturePage />
      ) : location.pathname === '/connect-claude' ? (
        <ConnectClaude />
      ) : (
        <Shell />
      )}
      <AskHost />
      <MentionList />
      <Toaster
        position={mobile ? 'bottom-center' : 'bottom-right'}
        closeButton={!mobile}
        toastOptions={{
          classNames: {
            toast: 'rounded-2xl! border-line! bg-panel! text-ink! shadow-lift! font-sans!',
            description: 'text-muted!',
            closeButton: 'border-line! bg-panel! text-muted! hover:text-ink!',
          },
        }}
      />
    </>
  )
}

function Unreachable({ retry }: { retry: () => void }) {
  return (
    <div className="flex h-full items-center justify-center">
      <EmptyState
        scene="mist"
        title="Can’t reach Harbour"
        className="py-10"
        action={
          <button onClick={retry} className="btn-primary">
            Try again
          </button>
        }
      >
        Check the connection, then try again. Everything you’ve saved is still there.
      </EmptyState>
    </div>
  )
}
