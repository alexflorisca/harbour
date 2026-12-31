import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'

export interface Shared {
  text: string
  subject: string
  files: { name: string; mime: string; data: string }[]
  /** Files too large to pass over from Android. */
  skipped: string[]
}

interface ShareTargetPlugin {
  addListener(event: 'shared', fn: (s: Shared) => void): Promise<PluginListenerHandle>
}

const ShareTarget = registerPlugin<ShareTargetPlugin>('ShareTarget')

/** Calls `fn` for each thing shared to Harbour from another Android app. Does nothing on the web or an older APK. */
export function onShared(fn: (s: Shared) => void): () => void {
  if (!Capacitor.isPluginAvailable('ShareTarget')) return () => {}
  const handle = ShareTarget.addListener('shared', fn)
  return () => {
    handle.then((h) => h.remove())
  }
}

export function sharedFiles(s: Shared): File[] {
  return s.files.map((f) => {
    const bin = atob(f.data)
    const bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    return new File([bytes], f.name, { type: f.mime })
  })
}

const URL_RE = /https?:\/\/[^\s<>"]+/

/** The link in shared text when the text is essentially just that link (apps often add a title before it). */
export function sharedLink(text: string): string | null {
  const m = text.match(URL_RE)
  if (!m) return null
  const rest = text.replace(m[0], '').trim()
  return rest.length <= 200 ? m[0] : null
}
