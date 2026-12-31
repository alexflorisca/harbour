import { useState } from 'react'
import { mac } from './meetings'
import { canNotify } from './notify'

/** A notification from the browser itself, for a page open in Chrome, Safari or Firefox. The Mac and Android apps
 * show their own. */
const canBrowserNotify = !mac && !canNotify && typeof Notification !== 'undefined'

export const browserNotifies = () => canBrowserNotify && Notification.permission === 'granted'

const unasked = () => canBrowserNotify && Notification.permission === 'default'

/** Asks the browser to allow notifications, once: after a no it's only changed in the browser's own settings. */
export async function askToNotify() {
  if (unasked()) await Notification.requestPermission().catch(() => undefined)
}

/** Whether the browser is still to be asked, and what asks it. Has to run on a press. */
export function useAskToNotify(): [boolean, () => Promise<void>] {
  const [open, setOpen] = useState(unasked)
  return [
    open,
    async () => {
      await askToNotify()
      setOpen(unasked())
    },
  ]
}
