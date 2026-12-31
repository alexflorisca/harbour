import { Action, ActionPanel, Icon, List, Keyboard } from '@raycast/api'
import { getAvatarIcon, useCachedPromise, usePromise } from '@raycast/utils'
import { useState } from 'react'
import { api, contactPage, eventPage, taskPage, writePage } from './lib/harbour'
import type { Contact } from './lib/types'
import { dayLabel, whenLabel } from './lib/words'
import { Empty, ItemRow, OpenInHarbour } from './parts/pieces'
import { Ring } from './parts/TaskNeedsView'

/** More than anyone looks through; typing finds the rest. */
const MOST = 200

const phonesOf = (c: Contact) =>
  (c.phones ?? '')
    .split(',')
    .map((p) => p.trim())
    .filter(Boolean)

export default function Contacts() {
  const { data, error, isLoading } = useCachedPromise(api.contacts, [], {
    keepPreviousData: true,
  })
  const [typed, setTyped] = useState('')
  const words = typed.toLowerCase().split(/\s+/).filter(Boolean)
  const found = (data ?? []).filter((c) => {
    const said = [c.name, c.org, c.phones, ...c.emails].join(' ').toLowerCase()
    return words.every((w) => said.includes(w))
  })
  return (
    <List isLoading={isLoading} onSearchTextChange={setTyped} searchBarPlaceholder="Find someone">
      <Empty error={data ? undefined : error} loading={isLoading} icon={Icon.Person} title="Nobody by That Name" />
      {found.slice(0, MOST).map((c) => (
        <List.Item
          key={c.id}
          icon={getAvatarIcon(c.name)}
          title={c.name}
          subtitle={c.org ?? ''}
          accessories={[{ text: phonesOf(c)[0] ?? c.emails[0] ?? '' }]}
          actions={
            <ActionPanel>
              <Action.Push title="Show What Goes with Them" icon={Icon.Link} target={<Related contact={c} />} />
              <Reach contact={c} />
            </ActionPanel>
          }
        />
      ))}
    </List>
  )
}

function Reach({ contact: c }: { contact: Contact }) {
  return (
    <>
      {phonesOf(c).map((p) => (
        <Ring key={p} phone={p} />
      ))}
      {c.emails.map((e) => (
        <OpenInHarbour key={e} title={`Write to ${e}`} to={writePage(e)} />
      ))}
      {phonesOf(c)[0] && <Action.CopyToClipboard title="Copy Number" content={phonesOf(c)[0]} shortcut={Keyboard.Shortcut.Common.Copy} />}
      {c.emails[0] && (
        <Action.CopyToClipboard title="Copy Email Address" content={c.emails[0]} shortcut={{ modifiers: ['cmd', 'shift'], key: 'e' }} />
      )}
      <OpenInHarbour to={contactPage(c.id)} />
    </>
  )
}

function Related({ contact }: { contact: Contact }) {
  const { data, error, isLoading } = usePromise(api.personRelated, [contact.id])
  return (
    <List isLoading={isLoading} navigationTitle={contact.name}>
      <Empty error={error} loading={isLoading} icon={Icon.Person} title="Nothing with Them Yet">
        <Reach contact={contact} />
      </Empty>
      <List.Section title="Coming Up">
        {data?.events.map((e) => (
          <List.Item
            key={(e.account_id ?? '') + e.id}
            icon={Icon.Calendar}
            title={e.title}
            accessories={[{ text: dayLabel(e.start.slice(0, 10)) }]}
            actions={
              <ActionPanel>
                <OpenInHarbour to={eventPage(e)} />
              </ActionPanel>
            }
          />
        ))}
      </List.Section>
      <List.Section title="Tasks">
        {data?.tasks.map((t) => (
          <List.Item
            key={t.id}
            icon={Icon.Circle}
            title={t.text}
            accessories={[{ text: whenLabel(t) }]}
            actions={
              <ActionPanel>
                <OpenInHarbour to={taskPage(t.id)} />
              </ActionPanel>
            }
          />
        ))}
      </List.Section>
      <List.Section title="Notes">
        {data?.notes.map((n) => (
          <ItemRow key={n.id} item={n} />
        ))}
      </List.Section>
    </List>
  )
}
