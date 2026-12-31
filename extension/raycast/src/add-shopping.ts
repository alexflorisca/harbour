import { type LaunchProps, showHUD } from '@raycast/api'
import { api, say } from './lib/harbour'
import { addToBuy } from './lib/shopping'

export default async function AddShopping({ arguments: given, fallbackText }: LaunchProps<{ arguments: Arguments.AddShopping }>) {
  try {
    const line = await addToBuy(given.things || fallbackText || '', await api.lists())
    if (line) await showHUD(line)
  } catch (e) {
    await say(e, 'Couldn’t add it')
  }
}
