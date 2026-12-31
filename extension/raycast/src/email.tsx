import { Action, ActionPanel, Color, Icon, List } from '@raycast/api'
import { usePromise } from '@raycast/utils'
import { api, during, emailPage, newId } from './lib/harbour'
import type { Inbox, Thread } from './lib/types'
import { Empty, OpenInHarbour } from './parts/pieces'

const PLACES = [
  ['later', 'Reply Later'],
  ['important', 'Important'],
  ['new', 'New'],
  ['feed', 'Newsletters'],
  ['promo', 'Promotions'],
  ['paper', 'Receipts and Notices'],
] as const satisfies [keyof Inbox, string][]

/** Without a thread, as the page shows it the moment it's archived. */
const without = (inbox: Inbox, id: string): Inbox => ({
  ...inbox,
  ...Object.fromEntries(PLACES.map(([place]) => [place, inbox[place]?.filter((t) => t.id !== id)])),
})

export default function Email() {
  // Not kept on this computer between times: it is mail.
  const { data, error, isLoading, mutate, revalidate } = usePromise(api.inbox)

  const archive = (t: Thread) => {
    // Undo puts back this one and nothing archived since.
    const batch = newId()
    return during(
      'Archiving',
      'Archived',
      () =>
        mutate(api.archive([t.id], batch), {
          optimisticUpdate: (inbox) => (inbox ? without(inbox, t.id) : { granted: true, can_act: true }),
        }),
      async () => {
        await api.unarchive(batch)
        await revalidate()
      },
    )
  }

  return (
    <List isLoading={isLoading} searchBarPlaceholder="Find in your inbox">
      <Empty
        error={error}
        loading={isLoading}
        icon={Icon.Envelope}
        title={data && !data.granted ? 'Email Isn’t Connected' : 'Nothing in Your Inbox'}
        description={data?.error?.text ?? (data && !data.granted ? 'Connect it in Harbour’s Settings.' : undefined)}
      >
        <OpenInHarbour to={data?.granted ? '/email' : '/settings?tab=connections'} />
      </Empty>
      {PLACES.map(([place, title]) => (
        <List.Section key={place} title={title}>
          {data?.[place]?.map((t) => (
            <List.Item
              key={t.id}
              icon={{
                source: t.unread ? Icon.CircleFilled : Icon.Circle,
                tintColor: t.unread ? Color.Blue : Color.SecondaryText,
              }}
              title={t.sender}
              subtitle={t.offer ?? t.subject}
              keywords={t.subject.split(/\s+/)}
              accessories={[
                ...(t.starred ? [{ icon: { source: Icon.Star, tintColor: Color.Yellow } }] : []),
                ...(t.account ? [{ tag: t.account }] : []),
                ...(t.count > 1 ? [{ text: String(t.count) }] : []),
                { date: new Date(t.at) },
              ]}
              actions={
                <ActionPanel>
                  <OpenInHarbour to={emailPage(t.id)} />
                  {data.can_act && (
                    <Action
                      title="Archive"
                      icon={Icon.Tray}
                      shortcut={{ modifiers: ['cmd', 'shift'], key: 'a' }}
                      onAction={() => void archive(t)}
                    />
                  )}
                </ActionPanel>
              }
            />
          ))}
        </List.Section>
      ))}
    </List>
  )
}
