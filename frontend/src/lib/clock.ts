import { Capacitor, SystemBars, SystemBarsStyle } from '@capacitor/core'
import { useEffect } from 'react'

/** The phone's own clock and icons sit over the page, so they follow the app's theme rather than the phone's. */
export function colourClock(dark: boolean) {
  if (Capacitor.isNativePlatform() && Capacitor.isPluginAvailable('SystemBars'))
    void SystemBars.setStyle({ style: dark ? SystemBarsStyle.Dark : SystemBarsStyle.Light }).catch(() => {})
}

/** Keeps the phone's clock readable while something black fills the screen, whatever the theme. */
export function useClockOnBlack() {
  useEffect(() => {
    colourClock(true)
    return () => colourClock(document.documentElement.classList.contains('dark'))
  }, [])
}
