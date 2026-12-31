import { App } from '@capacitor/app'
import { Capacitor } from '@capacitor/core'
import { desktop } from './desktop'

/**
 * Signing in with Google happens in the system browser, which then opens a link that brings the app back with a code
 * (RETURN_LINKS in backend/app/core/google.py). Anyone can make such a link, so the code only counts together with the
 * secret this app was given when it started the sign-in.
 */

/** The first phone app that opens these links. */
const FIRST = [1, 1]

/** The kind of app this is, if the browser can bring it back: older phone apps are left to ask for the code. */
export async function comesBack(): Promise<'phone' | 'computer' | undefined> {
  if (!Capacitor.isNativePlatform()) return desktop || /\bRecallMac\b/.test(navigator.userAgent) ? 'computer' : undefined
  const [major, minor = 0] = (await App.getInfo()).version.split('.').map(Number)
  return major > FIRST[0] || (major === FIRST[0] && minor >= FIRST[1]) ? 'phone' : undefined
}

const LAST = 'sign-in-link'

export function codeIn(link: string): string | null {
  const code = /^harbour:\/\/signed-in\/?\?code=([\w-]+)$/.exec(link)?.[1] ?? null
  // The phone names the link that opened the app each time it's asked, and a code only works once.
  if (!code || sessionStorage.getItem(LAST) === code) return null
  sessionStorage.setItem(LAST, code)
  return code
}

/** The code the computer apps' link put in this page's address, as a search. */
export const codeInSearch = (search: string) => /^sign-in:([\w-]+)$/.exec(new URLSearchParams(search).get('q') ?? '')?.[1] ?? null

/** Calls `got` with the code a link brings to the phone app: the one that opened it, or one while it is open. */
export function onCode(got: (code: string) => void): () => void {
  if (!Capacitor.isNativePlatform()) return () => {}
  let stopped = false
  const take = (link?: string) => {
    const code = !stopped && link && codeIn(link)
    if (code) got(code)
  }
  const listener = App.addListener('appUrlOpen', ({ url }) => take(url))
  void App.getLaunchUrl().then((launch) => take(launch?.url))
  return () => {
    stopped = true
    void listener.then((l) => l.remove())
  }
}
