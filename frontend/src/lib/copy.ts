import { toast } from 'sonner'

/** Puts text on the clipboard, or says that it couldn't. Browsers keep the clipboard from a page opened over plain http, as
 * Harbour is at an address in the home, so there it goes by way of a selection. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    if (copySelected(text)) return true
    toast.error('Couldn’t copy')
    return false
  }
}

function copySelected(text: string): boolean {
  const before = document.activeElement as HTMLElement | null
  const box = document.createElement('textarea')
  box.value = text
  box.readOnly = true
  box.style.cssText = 'position:fixed;top:0;opacity:0'
  // A sheet that is open keeps the focus inside itself.
  ;(before?.closest('[role="dialog"]') ?? document.body).append(box)
  box.select()
  try {
    return document.execCommand('copy')
  } catch {
    return false
  } finally {
    box.remove()
    before?.focus({ preventScroll: true })
  }
}
