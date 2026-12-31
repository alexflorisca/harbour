import { type LaunchProps, showHUD } from '@raycast/api'
import { api, say } from './lib/harbour'
import { whenLabel } from './lib/words'

export default async function AddTask({ arguments: given, fallbackText }: LaunchProps<{ arguments: Arguments.AddTask }>) {
  const text = (given.text || fallbackText || '').trim()
  if (!text) return
  try {
    const t = await api.addTask({ text, quick: true })
    await showHUD(['Added: ' + t.text, whenLabel(t), t.list && `#${t.list}`].filter(Boolean).join(' · '))
  } catch (e) {
    await say(e, 'Couldn’t add the task')
  }
}
