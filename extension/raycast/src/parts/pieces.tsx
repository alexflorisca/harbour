/** Actions and list rows that several commands share. */
import { Action, ActionPanel, Color, Icon, List, openExtensionPreferences, Keyboard } from '@raycast/api'
import type { ReactNode } from 'react'
import { api, during, itemPage, openPage, Problem, say, taskPage } from '../lib/harbour'
import type { Item, Task, TaskList } from '../lib/types'
import { byWhen, dayLabel, daysFrom, isoDay, repeatLabel, shorten, whenLabel } from '../lib/words'
import { NoteText, RelatedItems } from './Reading'
import { TaskNeedsView } from './TaskNeedsView'
import { EditTask } from './EditTask'

export const PRIORITY: Record<number, Color> = {
  1: Color.Red,
  2: Color.Orange,
  3: Color.Blue,
}

export function OpenInHarbour({ to, title = 'Open in Harbour', onOpen }: { to: string; title?: string; onOpen?: () => void }) {
  return (
    <Action
      title={title}
      icon={Icon.Globe}
      shortcut={Keyboard.Shortcut.Common.Open}
      onAction={() => {
        onOpen?.()
        void openPage(to).catch((e) => say(e))
      }}
    />
  )
}

/** Shown in place of a list that couldn't be loaded, or that has nothing in it. */
export function Empty({
  error,
  loading,
  title,
  description,
  icon,
  children,
}: {
  error?: Error
  loading: boolean
  title: string
  description?: string
  icon?: Icon
  children?: ReactNode
}) {
  if (error)
    return (
      <List.EmptyView
        icon={Icon.WifiDisabled}
        title="Couldn’t Load This"
        description={error.message}
        actions={
          error instanceof Problem && error.setup ? (
            <ActionPanel>
              <Action title="Open Extension Settings" icon={Icon.Gear} onAction={openExtensionPreferences} />
            </ActionPanel>
          ) : undefined
        }
      />
    )
  if (loading) return <List.EmptyView icon={Icon.CircleProgress} title="Loading…" />
  return (
    <List.EmptyView
      icon={icon ?? Icon.CheckCircle}
      title={title}
      description={description}
      actions={children ? <ActionPanel>{children}</ActionPanel> : undefined}
    />
  )
}

const KIND_ICON: Record<string, Icon> = {
  note: Icon.Document,
  document: Icon.BlankDocument,
  audio: Icon.Microphone,
  event: Icon.Calendar,
  task: Icon.Circle,
  contact: Icon.Person,
  reminder: Icon.Bell,
  transaction: Icon.BankNote,
  plant: Icon.Leaf,
  habit: Icon.Repeat,
  trip: Icon.Airplane,
}
export const kindIcon = (kind: string, source = '') =>
  source === 'gmail' ? Icon.Envelope : source === 'drive' ? Icon.HardDrive : (KIND_ICON[kind] ?? Icon.Dot)

/** What can be done with a note, file or email anywhere it's listed. */
export function ItemActions({ item, onOpen }: { item: Item; onOpen?: () => void }) {
  return (
    <>
      <OpenInHarbour to={itemPage(item.id)} onOpen={onOpen} />
      <Action.Push title="Read Here" icon={Icon.Eye} target={<NoteText id={item.id} title={item.title} />} onPush={onOpen} />
      <Action.Push
        title="Show Related"
        icon={Icon.Link}
        shortcut={{ modifiers: ['cmd'], key: 'l' }}
        target={<RelatedItems id={item.id} title={item.title} />}
      />
      <Action title="Copy Text" icon={Icon.Clipboard} shortcut={Keyboard.Shortcut.Common.Copy} onAction={() => void copyText(item.id)} />
    </>
  )
}

async function copyText(id: string) {
  const { Clipboard, showHUD } = await import('@raycast/api')
  try {
    await Clipboard.copy((await api.read(id)).markdown)
    await showHUD('Copied')
  } catch (e) {
    await say(e, 'Couldn’t copy it')
  }
}

export function ItemRow({ item, subtitle, onOpen }: { item: Item; subtitle?: string; onOpen?: () => void }) {
  return (
    <List.Item
      id={item.id}
      icon={item.icon || kindIcon(item.kind, item.source)}
      title={item.title || 'Untitled'}
      subtitle={shorten(subtitle ?? item.email?.from ?? item.preview, 90)}
      accessories={[...(item.notebook_name ? [{ tag: item.notebook_name }] : []), { date: new Date(item.updated_at) }]}
      actions={
        <ActionPanel>
          <ItemActions item={item} onOpen={onOpen} />
        </ActionPanel>
      }
    />
  )
}

/** Changes tasks and shows it at once: `change` is given how the list is to look meanwhile. */
export interface TaskChanges {
  /** Runs `work`, with the list as `as` makes it until the server has answered. */
  change: (work: () => Promise<unknown>, as: (tasks: Task[]) => Task[]) => Promise<unknown>
  reload: () => void
}

export async function tickOff(task: Task, { change, reload }: TaskChanges) {
  await during(
    `Ticking off “${shorten(task.text, 40)}”`,
    task.repeat ? 'Done, until the next time' : 'Done',
    () =>
      change(
        () => api.changeTask(task.id, { done: true, due_was: task.due }),
        (all) => all.filter((t) => t.id !== task.id),
      ),
    async () => {
      await api.untick(task.id, task.due)
      reload()
    },
  )
}

export function TaskActions({
  task,
  lists,
  changes,
  children,
}: {
  task: Task
  lists: TaskList[]
  changes: TaskChanges
  children?: ReactNode
}) {
  const set = (what: string, fields: Partial<Task>) =>
    during('Saving', what, () =>
      changes.change(
        () => api.changeTask(task.id, fields),
        (all) => all.map((t) => (t.id === task.id ? { ...t, ...fields } : t)),
      ),
    )
  const nextWeek = daysFrom((8 - new Date().getDay()) % 7 || 7)
  const days: [string, string][] = [
    ['Today', isoDay()],
    ['Tomorrow', daysFrom(1)],
    ['Next Monday', nextWeek],
  ]
  return (
    <>
      <ActionPanel.Section>
        <Action title="Tick off" icon={Icon.CheckCircle} onAction={() => void tickOff(task, changes)} />
        <Action.Push title="Show What Helps" icon={Icon.Link} target={<TaskNeedsView task={task} />} />
        <OpenInHarbour to={taskPage(task.id)} />
      </ActionPanel.Section>
      <ActionPanel.Section title="Change">
        <Action.Push
          title="Edit"
          icon={Icon.Pencil}
          shortcut={Keyboard.Shortcut.Common.Edit}
          target={<EditTask task={task} onSaved={changes.reload} />}
        />
        <ActionPanel.Submenu title="Move to Another Day" icon={Icon.Calendar} shortcut={{ modifiers: ['cmd'], key: 'd' }}>
          {days.map(([title, due]) => (
            <Action key={title} title={title} onAction={() => void set(`Moved to ${dayLabel(due)}`, { due })} />
          ))}
          <Action.PickDate
            title="Pick a Day"
            type={Action.PickDate.Type.Date}
            onChange={(d) => void (d && set(`Moved to ${dayLabel(isoDay(d))}`, { due: isoDay(d) }))}
          />
          {task.due && !task.repeat && <Action title="No Date" onAction={() => void set('Date taken off', { due: null, time: null })} />}
        </ActionPanel.Submenu>
        <ActionPanel.Submenu title="Set Priority" icon={Icon.Flag} shortcut={{ modifiers: ['cmd', 'shift'], key: 'p' }}>
          {[1, 2, 3].map((n) => (
            <Action
              key={n}
              title={`Priority ${n}`}
              icon={{ source: Icon.Flag, tintColor: PRIORITY[n] }}
              onAction={() => void set(`Priority ${n}`, { priority: n })}
            />
          ))}
          <Action title="None" onAction={() => void set('No priority', { priority: 0 })} />
        </ActionPanel.Submenu>
        {/* A list someone shared keeps its tasks. */}
        {!task.shared_by && (
          <ActionPanel.Submenu title="Move to List" icon={Icon.List} shortcut={{ modifiers: ['cmd'], key: 'l' }}>
            {lists.map((l) => (
              <Action key={l.name} title={l.name} onAction={() => void set(`Moved to ${l.name}`, { list: l.name })} />
            ))}
            {task.list && <Action title="No List" onAction={() => void set('Taken off its list', { list: null })} />}
          </ActionPanel.Submenu>
        )}
        <Action.CopyToClipboard title="Copy Text" content={task.text} shortcut={Keyboard.Shortcut.Common.Copy} />
      </ActionPanel.Section>
      {children}
    </>
  )
}

export function TaskRow({ task, lists, changes, children }: { task: Task; lists: TaskList[]; changes: TaskChanges; children?: ReactNode }) {
  const late = !!task.due && task.due < isoDay()
  return (
    <List.Item
      id={task.id}
      icon={{
        source: Icon.Circle,
        tintColor: PRIORITY[task.priority] ?? Color.SecondaryText,
      }}
      title={task.text}
      keywords={[...task.text.split(/\s+/), ...(task.list ? [task.list] : [])]}
      accessories={[
        ...(task.repeat ? [{ icon: Icon.Repeat, tooltip: repeatLabel(task.repeat) }] : []),
        ...(task.list ? [{ tag: task.list }] : []),
        ...(task.due
          ? [
              {
                text: {
                  value: whenLabel(task),
                  color: late ? Color.Red : undefined,
                },
              },
            ]
          : []),
      ]}
      actions={
        <ActionPanel>
          <TaskActions task={task} lists={lists} changes={changes}>
            {children}
          </TaskActions>
        </ActionPanel>
      }
    />
  )
}

export const taskSections = (tasks: Task[], row: (t: Task) => ReactNode) =>
  byWhen(tasks).map((g) => (
    <List.Section key={g.title} title={g.title} subtitle={String(g.tasks.length)}>
      {g.tasks.map(row)}
    </List.Section>
  ))
