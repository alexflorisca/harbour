import type { CapacitorConfig } from '@capacitor/cli'

// The app loads the UI from your Harbour server instead of bundling it, so the login cookie and
// API stay same-origin and the app updates whenever the server does.
//
// HARBOUR_SERVER_URL is only the address a fresh install starts on: people can change it in
// Settings (or from the page shown when the server can't be reached), so the app keeps working
// when the server moves. Leave it unset and the app asks for an address on first launch.
const url = process.env.HARBOUR_SERVER_URL?.replace(/\/+$/, '') || undefined
if (url && !url.startsWith('https://')) {
  throw new Error('HARBOUR_SERVER_URL must be an https address, e.g. https://recall.tail1234.ts.net')
}

const config: CapacitorConfig = {
  appId: 'app.harbour.android',
  appName: 'Harbour',
  // Only the welcome and "can't reach the server" pages ship in the app.
  webDir: 'native-shell',
  server: { ...(url ? { url } : {}), errorPath: 'offline.html' },
}

export default config
