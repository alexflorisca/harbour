import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { NavigationType, UNSAFE_LocationContext as LocationContext, useLocation, useNavigationType, type Location } from 'react-router-dom'
import ErrorBoundary from '../components/ErrorBoundary'
import { Places } from '../lib/keepPlace'
import { arrive, close, HOME, leave, motionFor, onMove, open, stop } from '../lib/pageMotion'
import { useIdle } from '../lib/useIdle'
import { useIsMobile } from '../lib/useIsMobile'
import { useLatest } from '../lib/useLatest'
import HomePage from '../pages/Home'
import { PageRoutes, type RouteProps } from './PageRoutes'

/**
 * The main area, with the motion between its pages. Home stays ready underneath and every other page is in a layer
 * over it, so a tap is answered at once: the layer moves straight away, and its page is built meanwhile. A page being
 * left for Home stays in the layer until it has settled away.
 */
export function Stage(props: RouteProps) {
  const location = useLocation()
  const how = useNavigationType()
  const phone = useIsMobile()
  const idle = useIdle()
  const atHome = location.pathname === HOME
  const [startedAt] = useState(atHome ? 'home' : 'page')

  const stage = useRef<HTMLDivElement>(null)
  const layer = useRef<HTMLDivElement>(null)
  const page = useRef<HTMLDivElement>(null)

  /** The last page in the layer, which stays there while it settles away. */
  const [kept, setKept] = useState(atHome ? null : location)
  if (!atHome && kept !== location) setKept(location)
  const front = atHome ? kept : location

  /** The page to come should rise into place, as the one before it has faded away. */
  const arriving = useRef(false)

  // Where each page was scrolled to, for coming back to it.
  const [places] = useState(() => new Places())
  const at = useRef(location.key)
  useLayoutEffect(() => {
    const el = page.current!
    // Scrolling doesn't bubble, but it can be heard on the way down.
    const onScroll = (e: Event) => places.note(e.target, el)
    el.addEventListener('scroll', onScroll, { capture: true, passive: true })
    const stop = onMove(() => {
      places.leave(at.current, el)
      return false
    })
    return () => {
      el.removeEventListener('scroll', onScroll, true)
      stop()
    }
  }, [places])
  useLayoutEffect(() => {
    if (at.current === location.key) return
    at.current = location.key
    if (how === NavigationType.Pop && page.current) places.back(location.key, page.current)
  }, [location.key, how, places])

  useLayoutEffect(
    () =>
      onMove(({ from, to, still }) => {
        if (!stage.current || !layer.current || !page.current) return false
        const { dataset } = stage.current
        const motion = motionFor(from, to, phone)
        // The same page showing something else.
        if (!motion) return false

        const settle = () => {
          dataset.stage = to.pathname === HOME ? 'home' : 'page'
          if (to.pathname === HOME) setKept(null)
        }
        stop(layer.current)
        if (still || matchMedia('(prefers-reduced-motion: reduce)').matches) {
          stop(page.current)
          arriving.current = false
          settle()
          return false
        }
        if (motion === 'across') {
          dataset.stage = 'page'
          leave(page.current)
          arriving.current = true
          return true
        }
        // Opening a page before the last one had quite settled away: that one is hidden until the new one is up.
        arriving.current = motion === 'open' && dataset.stage === 'moving'
        stop(page.current)
        if (arriving.current) leave(page.current).finish()
        dataset.stage = 'moving'
        const move = motion === 'open' ? open(layer.current, to) : close(layer.current, from)
        move.onfinish = settle
        return true
      }),
    [phone],
  )

  useLayoutEffect(() => {
    if (arriving.current && page.current) {
      arriving.current = false
      stop(page.current)
      arrive(page.current)
    }
    // A slow device can get here after the page has already settled away.
    if (atHome && stage.current?.dataset.stage === 'home') setKept(null)
  }, [location, atHome])

  // The pages are only built again for a new address, not each time the shell around them changes.
  const latest = useLatest(props)
  const { focused, onScanList, newLabel, addReceipt } = props
  const canScanList = !!onScanList
  const receipts = !!addReceipt
  const canScan = !!addReceipt?.onScan
  const shown = useMemo(
    () =>
      front && (
        <At location={front}>
          <ErrorBoundary resetKey={front.pathname + front.search}>
            <PageRoutes
              newNote={() => latest.current.newNote()}
              newLabel={newLabel}
              addReceipt={
                receipts
                  ? {
                      onFiles: (files) => latest.current.addReceipt?.onFiles(files),
                      onScan: canScan ? () => latest.current.addReceipt?.onScan?.() : undefined,
                    }
                  : undefined
              }
              onScanList={canScanList ? () => latest.current.onScanList?.() : undefined}
              leaveFocus={() => latest.current.leaveFocus()}
              focused={focused}
            />
          </ErrorBoundary>
        </At>
      ),
    [front, focused, canScanList, newLabel, receipts, canScan, latest],
  )
  const home = useMemo(
    () => (
      <At location={HOME_LOCATION}>
        <ErrorBoundary resetKey={HOME}>
          <HomePage />
        </ErrorBoundary>
      </At>
    ),
    [],
  )

  return (
    <div ref={stage} data-stage={startedAt} className="relative min-w-0 flex-1 overflow-hidden">
      <div data-home className="absolute inset-0 flex" inert={!atHome}>
        {(startedAt === 'home' || atHome || idle) && home}
      </div>
      <div ref={layer} data-layer className="absolute inset-0 overflow-hidden bg-bg">
        <div ref={page} className="flex h-full">
          {shown}
        </div>
      </div>
    </div>
  )
}

const HOME_LOCATION: Location = { pathname: HOME, search: '', hash: '', state: null, key: 'home', mask: undefined }

/** Tells what's inside that this is the address, whatever the real one is by now. */
function At({ location, children }: { location: Location; children: ReactNode }) {
  const value = useMemo(() => ({ location, navigationType: NavigationType.Pop }), [location])
  return <LocationContext.Provider value={value}>{children}</LocationContext.Provider>
}
