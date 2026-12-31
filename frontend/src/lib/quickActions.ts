import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'
import { tapsFrom } from './taps'

/** `go.<place>` comes from the widget's page buttons: `go.home`, `go.tasks`, or the name of a module such as `go.cooking`.
 * `open.<address>` comes from the Today widget (the task, event or note that was tapped) and from Quick add (the email or trip it
 * began). `ask.<question>` is a question typed there. */
export type QuickAction = 'task' | 'note' | 'speak' | 'record' | 'scan' | `go.${string}` | `open.${string}` | `ask.${string}`

interface QuickActionPlugin {
  addListener(event: string, fn: (e: { action: QuickAction }) => void): Promise<PluginListenerHandle>
  checkPermissions(): Promise<unknown>
  /** The page asked for is up, so the app can stop covering the last one. Older APKs don't have it. */
  shown(): Promise<void>
}

const QuickActionNative = registerPlugin<QuickActionPlugin>('QuickAction')
const available = () => Capacitor.isPluginAvailable('QuickAction')

/** Taps on an Android home screen widget. There are none on the web or an older APK. */
export const quickTaps = tapsFrom(QuickActionNative, 'action', available)

/** Says that the page a tap asked for is up. */
export function pageShown() {
  if (available()) void QuickActionNative.shown().catch(() => {})
}

/** The address in an `open.` action, or null for any but the few the widgets have: another app on the phone could
 * send one too. */
export function addressIn(action: QuickAction): string | null {
  const to = action.startsWith('open.') ? action.slice(5) : ''
  return /^\/((tasks\?task=|calendar\?event=|\?item=)[^#]+|mail\?compose=[0-9a-f]{32}|trips\/[0-9a-f]{32})$/.test(to) ? to : null
}

/** The question in an `ask.` action. It is written in Ask's box and not sent, as another app could send one too. */
export const questionIn = (action: QuickAction): string | null => (action.startsWith('ask.') && action.slice(4).trim().slice(0, 4000)) || null
