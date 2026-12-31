import { ActionPanel, Icon, List } from '@raycast/api'
import { useCachedPromise } from '@raycast/utils'
import { api } from './lib/harbour'
import { OpenInHarbour } from './parts/pieces'

/** Each page, with the module it goes with when that can be turned off. */
const PAGES: { title: string; to: string; icon: Icon; module?: string }[] = [
  { title: 'Home', to: '/home', icon: Icon.House },
  { title: 'Notes', to: '/', icon: Icon.Document },
  { title: 'Tasks', to: '/tasks', icon: Icon.CheckCircle },
  { title: 'Shopping List', to: '/shopping', icon: Icon.Cart },
  { title: 'Ask', to: '/ask', icon: Icon.SpeechBubble },
  {
    title: 'Calendar',
    to: '/calendar',
    icon: Icon.Calendar,
    module: 'calendar',
  },
  { title: 'Trips', to: '/trips', icon: Icon.Airplane, module: 'calendar' },
  { title: 'Email', to: '/email', icon: Icon.Envelope, module: 'mail' },
  {
    title: 'Who’s Waiting for a Reply',
    to: '/email/waiting',
    icon: Icon.Clock,
    module: 'mail',
  },
  { title: 'Contacts', to: '/contacts', icon: Icon.Person },
  { title: 'Notebooks', to: '/notebooks', icon: Icon.Book },
  { title: 'Habits', to: '/habits', icon: Icon.Repeat, module: 'habits' },
  { title: 'Journal', to: '/journal', icon: Icon.Pencil, module: 'journal' },
  { title: 'Meal Plan', to: '/meals', icon: Icon.Mug, module: 'cooking' },
  { title: 'Plants', to: '/plants', icon: Icon.Leaf, module: 'plants' },
  { title: 'Money', to: '/money', icon: Icon.BankNote, module: 'finance' },
  { title: 'Settings', to: '/settings', icon: Icon.Gear },
]

export default function OpenPage() {
  const { data } = useCachedPromise(api.about, [], { onError: () => {} })
  return (
    <List searchBarPlaceholder="Go to a page">
      {PAGES.filter((p) => !p.module || !data?.modules_off.includes(p.module)).map((p) => (
        <List.Item
          key={p.to}
          icon={p.icon}
          title={p.title}
          actions={
            <ActionPanel>
              <OpenInHarbour to={p.to} title="Open" />
            </ActionPanel>
          }
        />
      ))}
    </List>
  )
}
