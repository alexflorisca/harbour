import { Capacitor, registerPlugin } from '@capacitor/core'
import { desktop } from './desktop'

interface ServerAddressPlugin {
  get(): Promise<{ url: string | null }>
  /** Opens the app's address box; the app restarts on the new address if it changes. */
  change(): Promise<void>
}

const ServerAddress = registerPlugin<ServerAddressPlugin>('ServerAddress')

/** True in the apps that can be pointed at a different Harbour server from here: Android, Windows and Linux. */
export const canChangeServer = !!desktop || Capacitor.isPluginAvailable('ServerAddress')

export const getServerAddress = async () => (desktop ? window.location.origin : (await ServerAddress.get()).url)
export const changeServerAddress = async () => (desktop ? desktop.send('server') : ServerAddress.change())
