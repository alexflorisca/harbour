import { App } from '@capacitor/app'
import { Capacitor } from '@capacitor/core'

/**
 * Routes Android's back button through the app, so it can close an open drawer or sheet first.
 * `handle` returns true when it dealt with the press.
 */
export async function onBackButton(handle: () => boolean): Promise<() => void> {
  if (!Capacitor.isNativePlatform()) return () => {}
  const listener = await App.addListener('backButton', ({ canGoBack }) => {
    if (handle()) return
    if (canGoBack) window.history.back()
    else App.exitApp()
  })
  return () => listener.remove()
}
