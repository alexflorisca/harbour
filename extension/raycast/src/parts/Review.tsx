/** Checking what was found in something typed, before any of it is saved. */
import {
  Action,
  ActionPanel,
  closeMainWindow,
  Color,
  Form,
  Icon,
  List,
  PopToRootType,
  showHUD,
  showToast,
  Toast,
  useNavigation,
  Keyboard,
} from '@raycast/api'
import { useState } from 'react'
import { api, openPage, say } from '../lib/harbour'
import type { Action as Asked, Plan, Saved } from '../lib/types'
import { actionLine, isoDay, kindLabel, kindOf, plural, savedAs } from '../lib/words'

const ICONS: Record<string, Icon> = {
  task: Icon.Circle,
  note: Icon.Document,
  event: Icon.Calendar,
  email: Icon.Envelope,
  journal: Icon.Book,
  contact: Icon.Person,
  task_done: Icon.CheckCircle,
  task_move: Icon.Calendar,
}

/** "Saved: 2 tasks, event. Added to “Films”". */
export function savedLine(made: Saved): string {
  const parts = [
    made.tasks.length && plural(made.tasks.length, 'task'),
    made.notes.length && plural(made.notes.length, 'note'),
    ...new Set(made.others.map((o) => o.label.toLowerCase())),
  ].filter(Boolean)
  const into = [...new Set(made.added.map((n) => `“${n.title || 'Untitled'}”`))].join(' and ')
  return [parts.length && `Saved: ${parts.join(', ')}`, into && `Added to ${into}`].filter(Boolean).join('. ')
}

export function Review({ plan, said }: { plan: Plan; said: string }) {
  const [actions, setActions] = useState(() => plan.actions.map((a, n) => ({ a, n, keep: true })))
  const [saving, setSaving] = useState(false)
  const kept = actions.filter((x) => x.keep)
  const put = (n: number, change: Partial<{ a: Asked; keep: boolean }>) =>
    setActions((all) => all.map((x) => (x.n === n ? { ...x, ...change } : x)))

  const save = async () => {
    if (saving || !kept.length) return
    setSaving(true)
    const toast = await showToast({
      style: Toast.Style.Animated,
      title: 'Saving',
    })
    try {
      const made = await api.save(kept.map((x) => x.a))
      if (made.failed.length) {
        // Only what wasn't saved stays, so saving again can't add the rest twice.
        setActions(kept.filter((x) => made.failed.includes(x.a.text.trim())))
        toast.style = Toast.Style.Failure
        toast.title = `Couldn’t save ${plural(made.failed.length, 'item')}`
        toast.message = 'Still here, to try again.'
        return
      }
      const opens = made.others.flatMap((o) => o.open ?? [])
      // An email is written here and sent there.
      if (opens.length === 1) await openPage(opens[0])
      await showHUD(savedLine(made) || 'Saved', {
        popToRootType: PopToRootType.Immediate,
      })
      await closeMainWindow({ clearRootSearch: true })
    } catch (e) {
      await say(e, 'Couldn’t save')
    } finally {
      setSaving(false)
    }
  }

  return (
    <List isLoading={saving} navigationTitle="Check Before Saving" searchBarPlaceholder={said}>
      <List.Section title={plan.by_rules ?? 'Nothing is saved until you press return'}>
        {actions.map(({ a, n, keep }) => (
          <List.Item
            key={n}
            icon={
              keep
                ? {
                    source: ICONS[kindOf(a)] ?? Icon.Plus,
                    tintColor: Color.Blue,
                  }
                : { source: Icon.Minus, tintColor: Color.SecondaryText }
            }
            title={a.text}
            subtitle={keep ? actionLine(a) : 'Left out'}
            accessories={[{ tag: kindLabel(a) }]}
            actions={
              <ActionPanel>
                <Action
                  title={kept.length > 1 ? `Save ${kept.length} Items` : 'Save'}
                  icon={Icon.CheckCircle}
                  onAction={() => void save()}
                />
                <Action.Push
                  title="Edit"
                  icon={Icon.Pencil}
                  shortcut={Keyboard.Shortcut.Common.Edit}
                  target={<EditAction action={a} onSaved={(a) => put(n, { a })} />}
                />
                <Action
                  title={keep ? 'Leave out' : 'Put Back'}
                  icon={keep ? Icon.Minus : Icon.Plus}
                  shortcut={{ modifiers: ['cmd'], key: 'd' }}
                  onAction={() => put(n, { keep: !keep })}
                />
                {plan.kinds?.some((k) => k.kind === kindOf(a)) && (
                  <ActionPanel.Submenu title="Save as" icon={Icon.Switch} shortcut={Keyboard.Shortcut.Common.Save}>
                    {plan.kinds
                      .filter((k) => k.kind !== kindOf(a))
                      .map((k) => (
                        <Action
                          key={k.kind}
                          title={k.label}
                          icon={ICONS[k.kind] ?? Icon.Plus}
                          onAction={() => put(n, { a: savedAs(k.kind, k.label, a.text) })}
                        />
                      ))}
                  </ActionPanel.Submenu>
                )}
                {a.type === 'note' && (
                  <ActionPanel.Submenu title="Add to Note" icon={Icon.Document} shortcut={Keyboard.Shortcut.Common.New}>
                    <Action title="New Note" icon={Icon.Plus} onAction={() => put(n, { a: { ...a, into: null, detail: undefined } })} />
                    {[...new Map([...(a.options ?? []), ...(plan.notes ?? [])].map((x) => [x.id, x])).values()].map((note) => (
                      <Action key={note.id} title={note.title || 'Untitled'} onAction={() => put(n, { a: { ...a, into: note } })} />
                    ))}
                  </ActionPanel.Submenu>
                )}
              </ActionPanel>
            }
          />
        ))}
      </List.Section>
    </List>
  )
}

function EditAction({ action, onSaved }: { action: Asked; onSaved: (a: Asked) => void }) {
  const { pop } = useNavigation()
  const task = action.type === 'task'
  return (
    <Form
      navigationTitle={`Edit ${kindLabel(action)}`}
      actions={
        <ActionPanel>
          <Action.SubmitForm
            title="Done"
            onSubmit={(v: { text: string; due?: Date | null; list?: string }) => {
              if (!v.text.trim()) return
              const when = v.due
                ? {
                    due: isoDay(v.due),
                    time: Action.PickDate.isFullDay(v.due) ? null : v.due.toTimeString().slice(0, 5),
                  }
                : { due: null, time: null }
              onSaved({
                ...action,
                text: v.text.trim(),
                ...(task ? { ...when, list: v.list?.trim().replace(/^#/, '') || null } : {}),
              })
              pop()
            }}
          />
        </ActionPanel>
      }
    >
      {task ? (
        <Form.TextField id="text" title="Task" defaultValue={action.text} />
      ) : (
        <Form.TextArea id="text" title={kindLabel(action)} defaultValue={action.text} />
      )}
      {task && (
        <Form.DatePicker id="due" title="When" defaultValue={action.due ? new Date(`${action.due}T${action.time ?? '00:00'}:00`) : null} />
      )}
      {task && <Form.TextField id="list" title="List" defaultValue={action.list ?? ''} />}
      {!task && action.detail && <Form.Description text={action.detail} />}
    </Form>
  )
}
