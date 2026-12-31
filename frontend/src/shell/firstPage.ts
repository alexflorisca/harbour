import type { QueryClient } from '@tanstack/react-query'
import { api, type Capabilities, type Item } from '../api'
import { alertTaps } from '../lib/notify'
import { questionIn, quickTaps } from '../lib/quickActions'
import { openAt } from './Router'
import { addressOfNew, keepNew } from './useCreate'
import { addressOf } from './useQuickActions'

/** How long the app stays undrawn for a new note, before showing Home while it waits. */
const NOTE_MS = 1500

/** Hears a tap on a widget or a notification that started the app. */
export const hearFirstTap = () => Promise.all([quickTaps.hearFirst(), alertTaps.hearFirst()])

let note: Promise<Item> | undefined
/** The note a tap asked for, when making it is taking so long that the app was drawn meanwhile. */
export function noteBegun(): Promise<Item> | undefined {
  const begun = note
  note = undefined
  return begun
}

/** Opens the app on what that tap asked for, without showing Home first. What can't be opened yet waits for the app itself. */
export async function openFirstPage(qc: QueryClient) {
  // Not signed in on this device.
  const caps = qc.getQueryData<Capabilities>(['capabilities'])
  if (!caps) return
  const alert = alertTaps.first()
  if (alert) {
    if (openAt(alert.url)) alertTaps.done()
    return
  }
  const tap = quickTaps.first()
  if (!tap) return
  if (tap.action === 'note') {
    note = api.createNote({})
    const made = await Promise.race([note.catch(() => null), new Promise<null>((r) => setTimeout(r, NOTE_MS, null))])
    if (!made) return
    note = undefined
    keepNew(qc, made)
    openAt(addressOfNew(made, null))
    return quickTaps.done()
  }
  const question = questionIn(tap.action)
  if (question) return void (openAt('/ask', { write: question }) && quickTaps.done())
  const to = addressOf(tap.action, caps)
  if (to && openAt(to)) quickTaps.done()
}
