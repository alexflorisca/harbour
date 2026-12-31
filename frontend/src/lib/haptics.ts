import { Capacitor } from '@capacitor/core'
import { Haptics, ImpactStyle } from '@capacitor/haptics'

// An older APK without the plugin, and the web, simply stay silent.
const available = Capacitor.isPluginAvailable('Haptics')

// Haptics are kept for adding things only: opening the add sheet or a new event, and saving one.
// Everything else (ticks, toggles, swipes, steppers) stays silent.

/** A light tap for something just added, like a saved event. */
export function tap() {
  if (available) void Haptics.impact({ style: ImpactStyle.Light }).catch(() => {})
}

/** A firmer press, for opening something big like the add sheet. */
export function press() {
  if (available) void Haptics.impact({ style: ImpactStyle.Medium }).catch(() => {})
}
