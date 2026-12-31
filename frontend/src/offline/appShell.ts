import { recordingNow } from '../lib/recording'

/** How often an app left open looks for a new version. */
const CHECK_MS = 5 * 60_000
/** Long enough away that nobody is part-way through something, such as signing in or picking a file. */
const AWAY_MS = 3 * 60_000
/** A tap this soon before leaving may be what opened the camera, a file picker or a sign-in page. */
const SENT_AWAY_MS = 3000
/** Time for the next page to finish moving in, and for the last one to send what was typed on it. */
const SETTLE_MS = 400

let ready = false
let isBusy = () => false

/** Whether something is being typed or recorded, a dialog is open, or a message with a button (Undo) is showing. */
const midway = () =>
  recordingNow() ||
  isBusy() ||
  !!document.activeElement?.closest('input, textarea, select, [contenteditable="true"]') ||
  !!document.querySelector('[role="dialog"], [data-sonner-toast]')

const showNew = () => {
  if (!ready || midway()) return
  // An address with a # wouldn't load again by being replaced with itself.
  if (window.location.hash) return window.location.reload()
  // Keeps this page's picture up until the new version is drawn, where the browser can (opening.js). It can't for a
  // reload, so the page is replaced with itself, and what the history holds for it is handed over.
  sessionStorage.setItem('renewing', JSON.stringify(window.history.state))
  const style = document.createElement('style')
  style.textContent = '@view-transition { navigation: auto }'
  document.head.append(style)
  window.location.replace(window.location.href)
}

/**
 * Has the browser keep the app itself on the device (sw.js), so it opens at once on the version that's here while a
 * newer one is fetched. The new one shows as soon as it's here if the app hasn't been touched since it was opened or
 * come back to, and otherwise at the next page: never in the middle of something.
 */
export function keepAppOnDevice(busy: () => boolean) {
  if (!import.meta.env.PROD || !('serviceWorker' in navigator)) return
  isBusy = busy
  const { serviceWorker } = navigator
  // Asked from here rather than from the worker, whose own checks the browser may put off.
  const look = () => void serviceWorker.getRegistration().then((r) => r?.update().catch(() => {}))
  serviceWorker.register('/sw.js').then(look, () => {
    /* not allowed here, such as in a private window: the app loads from the server as before */
  })

  let touched = 0
  for (const kind of ['pointerdown', 'touchstart', 'wheel', 'keydown'])
    window.addEventListener(kind, () => (touched = Date.now()), { capture: true, passive: true })

  const mine = document.querySelector<HTMLMetaElement>('meta[name="build"]')?.content
  const compare = () => {
    const answer = new MessageChannel()
    answer.port1.onmessage = (e) => {
      ready = e.data !== mine
      if (!touched) showNew()
    }
    serviceWorker.controller?.postMessage('build', [answer.port2])
  }
  serviceWorker.addEventListener('controllerchange', compare)
  // It may have changed while the app was starting.
  compare()

  let left = Date.now()
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') return void (left = Date.now())
    if (!ready) look()
    if (Date.now() - left < AWAY_MS && left - touched < SENT_AWAY_MS) return
    touched = 0
    showNew()
  })
  setInterval(() => document.visibilityState === 'visible' && !ready && look(), CHECK_MS)
}

/** Called when another page opens: the moment to change versions for someone who has been busy since it arrived. */
export function pageOpened() {
  if (!ready) return
  const wait = setTimeout(showNew, SETTLE_MS)
  return () => clearTimeout(wait)
}
