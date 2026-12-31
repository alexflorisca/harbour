/** The Windows and Linux app (`desktop/`), which puts this on the pages it shows. Messages: "server" asks for another
 * server address; "saved" and "close" hide its quick note window. */
interface DesktopApp {
  version: string
  send: (message: 'server' | 'saved' | 'close') => void
}

export const desktop: DesktopApp | null =
  (typeof window !== 'undefined' && (window as unknown as { harbourDesktop?: DesktopApp }).harbourDesktop) || null
