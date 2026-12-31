import { Action, ActionPanel, Form, Icon, type LaunchProps, popToRoot, showHUD } from '@raycast/api'
import { useState } from 'react'
import { api, say } from './lib/harbour'
import { isoDay } from './lib/words'

// No drafts: what is begun here isn't left lying on this computer.
export default function Journal({ fallbackText }: LaunchProps) {
  const [saving, setSaving] = useState(false)
  const save = async (v: { text: string; day: Date | null }) => {
    if (!v.text.trim() || saving) return
    setSaving(true)
    try {
      await api.addEntry(isoDay(v.day ?? new Date()), v.text.trim())
      await showHUD('Written in your journal')
      await popToRoot({ clearSearchBar: true })
    } catch (e) {
      await say(e, 'Couldn’t save it')
    } finally {
      setSaving(false)
    }
  }
  return (
    <Form
      isLoading={saving}
      actions={
        <ActionPanel>
          <Action.SubmitForm title="Save" icon={Icon.CheckCircle} onSubmit={save} />
        </ActionPanel>
      }
    >
      <Form.TextArea id="text" title="Entry" defaultValue={fallbackText} />
      <Form.DatePicker id="day" title="Day" type={Form.DatePicker.Type.Date} defaultValue={new Date()} />
    </Form>
  )
}
