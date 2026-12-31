/** Who to ring, and the emails, files and notes that go with a task. */
import { Action, ActionPanel, Icon, List } from '@raycast/api'
import { usePromise } from '@raycast/utils'
import { api, contactPage } from '../lib/harbour'
import type { Task } from '../lib/types'
import { Empty, ItemRow, OpenInHarbour } from './pieces'

export const Ring = ({ phone }: { phone: string }) => (
  <Action.Open title={`Call ${phone}`} icon={Icon.Phone} target={`tel:${phone.replace(/[^\d+]/g, '')}`} />
)

export function TaskNeedsView({ task }: { task: Task }) {
  const { data, error, isLoading } = usePromise(api.needs, [task.id])
  const mail = (title: string, icon: Icon, found: { title: string; from: string; at: string; link: string }[] = []) => (
    <List.Section title={title}>
      {found.map((e) => (
        <List.Item
          key={e.link + e.title}
          icon={icon}
          title={e.title}
          subtitle={e.from}
          accessories={[{ date: new Date(e.at) }]}
          actions={
            <ActionPanel>
              <OpenInHarbour to={e.link} title="Open Email" />
            </ActionPanel>
          }
        />
      ))}
    </List.Section>
  )
  return (
    <List isLoading={isLoading} navigationTitle={task.text}>
      <Empty
        error={error}
        loading={isLoading}
        icon={Icon.Link}
        title="Nothing Goes with This Yet"
        description="People, emails, files and notes it names show up here."
      />
      <List.Section title="People">
        {data?.people.map((p) => (
          <List.Item
            key={p.id}
            icon={Icon.Person}
            title={p.name}
            subtitle={p.phones.join(', ')}
            actions={
              <ActionPanel>
                {p.phones.map((phone) => (
                  <Ring key={phone} phone={phone} />
                ))}
                <OpenInHarbour to={contactPage(p.id)} />
              </ActionPanel>
            }
          />
        ))}
        {data?.organisations.map((o) => (
          <List.Item
            key={o.name + o.phone}
            icon={Icon.Building}
            title={o.name}
            subtitle={o.phone}
            actions={
              <ActionPanel>
                <Ring phone={o.phone} />
                <Action.CopyToClipboard title="Copy Number" content={o.phone} />
              </ActionPanel>
            }
          />
        ))}
      </List.Section>
      {mail('Emails', Icon.Envelope, data?.emails)}
      {mail('Files', Icon.Paperclip, data?.files)}
      <List.Section title="Notes">
        {data?.notes.map((n) => (
          <ItemRow key={n.id} item={n} />
        ))}
      </List.Section>
    </List>
  )
}
