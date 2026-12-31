import { Action, ActionPanel, Form, Icon, type LaunchProps, popToRoot, showHUD, showToast, Toast, Keyboard } from '@raycast/api'
import { useCachedPromise } from '@raycast/utils'
import { useState } from 'react'
import { api, itemPage, openPage, say } from './lib/harbour'

interface Values {
  title: string
  body: string
  notebook: string
  tags: string[]
}

export default function NewNote({ draftValues }: LaunchProps<{ draftValues: Values }>) {
  const { data: notebooks } = useCachedPromise(api.notebooks)
  const { data: tags } = useCachedPromise(api.tags)
  const [saving, setSaving] = useState(false)

  const save = async (v: Values, andOpen: boolean) => {
    if (saving) return
    if (!v.title.trim() && !v.body.trim()) {
      await showToast({
        style: Toast.Style.Failure,
        title: 'Write something first',
      })
      return
    }
    setSaving(true)
    try {
      const note = await api.addNote({
        title: v.title.trim(),
        markdown: v.body,
        notebook_id: v.notebook || undefined,
        tags: v.tags,
      })
      if (andOpen) await openPage(itemPage(note.id))
      await showHUD('Note saved')
      await popToRoot({ clearSearchBar: true })
    } catch (e) {
      await say(e, 'Couldn’t save the note')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Form
      isLoading={saving}
      enableDrafts
      actions={
        <ActionPanel>
          <Action.SubmitForm title="Save Note" icon={Icon.CheckCircle} onSubmit={(v: Values) => save(v, false)} />
          <Action.SubmitForm
            title="Save and Open"
            icon={Icon.Globe}
            shortcut={Keyboard.Shortcut.Common.Open}
            onSubmit={(v: Values) => save(v, true)}
          />
        </ActionPanel>
      }
    >
      <Form.TextField id="title" title="Title" placeholder="Left empty, Harbour names it" defaultValue={draftValues?.title} />
      <Form.TextArea id="body" title="Note" enableMarkdown defaultValue={draftValues?.body} autoFocus />
      <Form.Dropdown id="notebook" title="Notebook" storeValue>
        <Form.Dropdown.Item value="" title="None" />
        {notebooks?.map((n) => (
          <Form.Dropdown.Item key={n.id} value={n.id} title={n.name} />
        ))}
      </Form.Dropdown>
      <Form.TagPicker id="tags" title="Tags" defaultValue={draftValues?.tags}>
        {tags?.map((t) => (
          <Form.TagPicker.Item key={t.id} value={t.name} title={t.name} />
        ))}
      </Form.TagPicker>
    </Form>
  )
}
