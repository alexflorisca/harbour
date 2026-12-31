import type { PluginListenerHandle } from '@capacitor/core'

interface Tapped<E> {
  addListener(event: string, fn: (e: E) => void): Promise<PluginListenerHandle>
  /** Every plugin has this. Its answer comes after any tap that was waiting to be heard. */
  checkPermissions(): Promise<unknown>
}

/** Taps outside the app that open something in it. One can be what starts the app, so they are heard before it is drawn,
 * and kept until it can act on them. */
export function tapsFrom<E>(plugin: Tapped<E>, event: string, available: () => boolean) {
  let listening = false
  let act: ((tap: E) => void) | null = null
  const waiting: E[] = []
  const listen = () => {
    if (listening) return
    listening = true
    void plugin.addListener(event, (tap) => (act ? act(tap) : waiting.push(tap)))
  }
  return {
    /** Resolves once a tap that started the app has been heard, or there turns out to be none. Never holds the app up for long. */
    async hearFirst(): Promise<void> {
      if (!available()) return
      listen()
      await Promise.race([plugin.checkPermissions().catch(() => {}), new Promise((r) => setTimeout(r, 300))])
    },
    /** The tap that started the app, if there was one. It stays waiting until `done` is called. */
    first: (): E | undefined => waiting[0],
    done: () => void waiting.shift(),
    /** Calls `fn` for each tap. */
    on(fn: (tap: E) => void): () => void {
      if (!available()) return () => {}
      act = fn
      listen()
      waiting.splice(0).forEach(fn)
      return () => {
        act = null
      }
    },
  }
}
