import { Capacitor } from '@capacitor/core'
import { toast } from 'sonner'

/** Saves a file from Harbour's server to the computer's or phone's downloads. */
export function saveFile(url: string) {
  // The Android app does the saving itself (SaveFilesPlugin.java), which older versions of it can't.
  if (Capacitor.getPlatform() === 'android' && !Capacitor.isPluginAvailable('SaveFiles')) {
    toast.error('This version of the app can’t save files', { description: 'Install the latest Harbour app for Android.' })
    return
  }
  const a = document.createElement('a')
  a.href = `${url}?download=true`
  a.download = ''
  a.click()
}

/** What saving a picture shown in a note would save: a picture kept in Harbour, or the PDF that a page belongs to. */
export function savedFrom(src: string): { url: string; pdf: boolean } | null {
  const url = new URL(src, window.location.href)
  const file = url.pathname.match(/^(\/api\/files\/[0-9a-f]+)\/(content|pages\/\d+)$/)
  if (url.origin !== window.location.origin || !file) return null
  return { url: `${file[1]}/content`, pdf: file[2] !== 'content' }
}
