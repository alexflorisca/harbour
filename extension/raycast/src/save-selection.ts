import { getSelectedText, showHUD } from '@raycast/api'
import { api, Problem, say } from './lib/harbour'

export default async function SaveSelection() {
  try {
    const text = (await getSelectedText().catch(() => '')).trim()
    if (!text) throw new Problem('Select some text first.')
    await api.addNote({ markdown: text })
    await showHUD('Saved as a note')
  } catch (e) {
    await say(e, 'Couldn’t save it')
  }
}
