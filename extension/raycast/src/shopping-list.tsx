import { Action, ActionPanel, Icon, List, Keyboard } from '@raycast/api'
import { useState } from 'react'
import { during } from './lib/harbour'
import { addToBuy, shoppingList } from './lib/shopping'
import { useTasks } from './lib/useTasks'
import { byAisle } from './lib/words'
import { Empty, OpenInHarbour, tickOff } from './parts/pieces'

export default function ShoppingList() {
  const { tasks, lists, error, isLoading, changes } = useTasks()
  const [typed, setTyped] = useState('')
  const name = shoppingList(lists)
  const toBuy = (tasks ?? []).filter((t) => t.list?.toLowerCase() === name.toLowerCase())
  const add = typed.trim() && (
    <Action
      title={`Add “${typed.trim()}”`}
      icon={Icon.Plus}
      shortcut={Keyboard.Shortcut.Common.New}
      onAction={async () => {
        if (await during('Adding', 'Added', () => addToBuy(typed, lists))) {
          setTyped('')
          changes.reload()
        }
      }}
    />
  )

  return (
    <List isLoading={isLoading} searchText={typed} onSearchTextChange={setTyped} filtering searchBarPlaceholder="Type something to buy">
      <Empty
        error={error}
        loading={isLoading && !tasks}
        icon={Icon.Cart}
        title={typed.trim() ? 'Not on the List' : 'Nothing to Buy'}
        description={typed.trim() ? 'Press return to add it.' : 'Type something to add it.'}
      >
        {add}
      </Empty>
      {byAisle(toBuy).map((aisle) => (
        <List.Section key={aisle.title} title={aisle.title}>
          {aisle.tasks.map((t) => (
            <List.Item
              key={t.id}
              icon={Icon.Circle}
              title={t.text}
              actions={
                <ActionPanel>
                  <Action title="Got It" icon={Icon.CheckCircle} onAction={() => void tickOff(t, changes)} />
                  {add}
                  <OpenInHarbour to="/shopping" />
                </ActionPanel>
              }
            />
          ))}
        </List.Section>
      ))}
    </List>
  )
}
