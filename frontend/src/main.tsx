import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { toast } from 'sonner'
import { ApiError } from './api'
import App from './App'
import ErrorBoundary from './components/ErrorBoundary'
import { onChange } from './lib/changes'
import { keepCaretInSight, keepSizeWhileTyping } from './lib/ios'
import { watchReach } from './lib/reach'
import { searchKeyHidesKeyboard } from './lib/searchKey'
import '@fontsource-variable/inter'
import '@fontsource-variable/noto-emoji'
import './index.css'
import { applyTextSize, getTextSize } from './lib/textSize'
import { applyPalette, applyTheme, firstPageDrawn, getPalette, getTheme } from './lib/theme'
import { hearFirstTap, openFirstPage } from './shell/firstPage'
import { Router, startAtHome } from './shell/Router'
import { keepAppOnDevice } from './offline/appShell'
import { downloadNowAndThen } from './offline/download'
import { startSending } from './offline/outbox'
import { keepSaved, restore, saveNow } from './offline/saved'

applyTheme(getTheme())
applyPalette(getPalette())
applyTextSize(getTextSize())
keepSizeWhileTyping()
keepCaretInSight()
searchKeyHidesKeyboard()

// When the session ends while the app is open (signed out elsewhere, or it expired), any refused request sends
// the app back to the sign-in screen by checking again who is signed in.
const signedOut = (error: Error) => {
  if (error instanceof ApiError && error.status === 401) queryClient.refetchQueries({ queryKey: ['capabilities'] })
}

const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError: (error, query) => query.queryKey[0] !== 'capabilities' && signedOut(error) }),
  mutationCache: new MutationCache({
    onError: (error, _vars, _context, mutation) => {
      signedOut(error)
      // A change that fails without saying so looks saved. Mutations with their own onError say it themselves.
      if (!mutation.options.onError && !(error instanceof ApiError && error.status === 401)) {
        toast.error('That didn’t save', { description: error.message })
      }
    },
  }),
  // Changes run with no connection too: those that can wait are kept to send later, and the rest say they failed.
  defaultOptions: { mutations: { networkMode: 'always' }, queries: { staleTime: 5_000, refetchOnWindowFocus: true, retry: 1 } },
})

watchReach()
keepAppOnDevice(() => queryClient.isMutating() > 0)

// A page clipped in another window (the clipper's pop-up or the Chrome extension) shows in this one's lists at once.
onChange(() => queryClient.invalidateQueries())

const show = () => {
  const root = createRoot(document.getElementById('root')!)
  flushSync(() =>
    root.render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <Router>
            <ErrorBoundary>
              <App />
            </ErrorBoundary>
          </Router>
        </QueryClientProvider>
      </StrictMode>,
    ),
  )
  // The app opens as it was left, all at once: fading in from an empty screen looks like a flash.
  for (const a of document.getAnimations()) if (Number.isFinite(a.effect?.getComputedTiming().endTime)) a.finish()
  firstPageDrawn()
  // Once that has been painted, the picture of the version before can go (offline/opening.js).
  requestAnimationFrame(() => requestAnimationFrame(() => window.dispatchEvent(new Event('drawn'))))
}

// Reading what was kept takes a few hundredths of a second. If the device is slow to answer, open without it.
await Promise.all([Promise.race([restore(queryClient), new Promise((r) => setTimeout(r, 1500))]), hearFirstTap()])
keepSaved(queryClient)
void startSending(queryClient, saveNow)
await openFirstPage(queryClient)
startAtHome()
show()
downloadNowAndThen(queryClient)
