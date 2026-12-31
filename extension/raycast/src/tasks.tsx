import { Action, Icon, List, Keyboard } from '@raycast/api'
import { useState } from 'react'
import { api, during } from './lib/harbour'
import { useTasks } from './lib/useTasks'
import { Empty, TaskRow, taskSections } from './parts/pieces'

export default function Tasks() {
  const { tasks, lists, error, isLoading, changes } = useTasks()
  const [list, setList] = useState('')
  const [typed, setTyped] = useState('')
  const toBuy = lists.find((l) => l.shopping)?.name
  // What there is to buy has its own command, as it has its own page.
  const shown = (tasks ?? []).filter((t) => (list ? t.list?.toLowerCase() === list.toLowerCase() : !toBuy || t.list !== toBuy))

  const add = typed.trim() && (
    <Action
      title={`Add “${typed.trim()}”`}
      icon={Icon.Plus}
      shortcut={Keyboard.Shortcut.Common.New}
      onAction={async () => {
        const text = typed.trim()
        // Its own #list or day, when it has one, wins over the list being looked at.
        const added = await during('Adding', 'Added', async () => {
          const t = await api.addTask({ text, quick: true })
          if (list && !t.list) await api.changeTask(t.id, { list })
        })
        if (added) {
          setTyped('')
          changes.reload()
        }
      }}
    />
  )

  return (
    <List
      isLoading={isLoading}
      searchText={typed}
      onSearchTextChange={setTyped}
      filtering
      searchBarPlaceholder="Find a task, or type a new one"
      searchBarAccessory={
        <List.Dropdown tooltip="List" onChange={setList} storeValue>
          <List.Dropdown.Item title="All Tasks" value="" />
          <List.Dropdown.Section title="Lists">
            {lists
              .filter((l) => !l.shopping)
              .map((l) => (
                <List.Dropdown.Item key={l.name} title={l.name} value={l.name} />
              ))}
          </List.Dropdown.Section>
        </List.Dropdown>
      }
    >
      <Empty
        error={error}
        loading={isLoading && !tasks}
        title={typed.trim() ? 'No Task Like That' : 'Nothing to Do'}
        description={typed.trim() ? 'Press return to add it.' : 'Type one to add it.'}
      >
        {add}
      </Empty>
      {taskSections(shown, (t) => (
        <TaskRow key={t.id} task={t} lists={lists} changes={changes}>
          {add}
        </TaskRow>
      ))}
    </List>
  )
}
