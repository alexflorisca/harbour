import { Action, ActionPanel, Icon, type LaunchProps, List } from '@raycast/api'
import { usePromise } from '@raycast/utils'
import { useRef, useState } from 'react'
import { api } from './lib/harbour'
import type { FoundRecord } from './lib/types'
import { dayLabel, snippet } from './lib/words'
import { Answer } from './parts/Answer'
import { Empty, ItemRow, kindIcon, OpenInHarbour } from './parts/pieces'

export default function Search({ fallbackText }: LaunchProps) {
  const [q, setQ] = useState(fallbackText ?? '')
  const [source, setSource] = useState('')
  const said = q.trim()
  const stopItems = useRef<AbortController>(null)
  const stopRecords = useRef<AbortController>(null)
  const found = usePromise((q: string, s: string) => api.find(q, s || undefined, stopItems.current?.signal), [said, source], {
    abortable: stopItems,
  })
  // Events, tasks and people have no place of their own to look in, so they come with a search of everything.
  const records = usePromise((q: string) => api.records(q, stopRecords.current?.signal), [said], {
    abortable: stopRecords,
    execute: !!said && !source,
    // The notes are still worth showing.
    onError: () => {},
  })
  const others = said && !source ? (records.data ?? []) : []
  const loading = found.isLoading || records.isLoading

  return (
    <List
      isLoading={loading}
      searchText={q}
      onSearchTextChange={setQ}
      throttle
      searchBarPlaceholder="Search everything"
      searchBarAccessory={
        <List.Dropdown tooltip="Where to Look" onChange={setSource} storeValue>
          <List.Dropdown.Item title="Everything" value="" />
          <List.Dropdown.Item title="Notes" value="local" icon={Icon.Document} />
          <List.Dropdown.Item title="Emails" value="gmail" icon={Icon.Envelope} />
          <List.Dropdown.Item title="Google Drive" value="drive" icon={Icon.HardDrive} />
        </List.Dropdown>
      }
    >
      <Empty
        error={found.error}
        loading={loading}
        icon={Icon.MagnifyingGlass}
        title="Nothing Found"
        description="Asking may find what a search doesn’t."
      >
        {said && <Action.Push title="Ask Harbour" icon={Icon.SpeechBubble} target={<Answer question={said} />} />}
      </Empty>
      <List.Section title="Events, Tasks and People">
        {others.map((r) => (
          <RecordRow key={r.kind + r.id} record={r} />
        ))}
      </List.Section>
      <List.Section
        title={said ? 'Notes, Emails and Files' : 'Changed Lately'}
        subtitle={found.data?.corrected ? `for “${found.data.corrected}”` : undefined}
      >
        {found.data?.items.map((item) => (
          <ItemRow
            key={item.id}
            item={item}
            // An email begins with who it's from and to, which the row says better.
            subtitle={(!item.email && snippet(item, found.data?.hit_markers)) || undefined}
            // Harbour puts what was opened from a search higher the next time.
            onOpen={said ? () => void api.opened(said, item.id).catch(() => {}) : undefined}
          />
        ))}
      </List.Section>
    </List>
  )
}

function RecordRow({ record: r }: { record: FoundRecord }) {
  return (
    <List.Item
      icon={kindIcon(r.kind)}
      title={r.title}
      accessories={r.date ? [{ text: dayLabel(r.date.slice(0, 10)) }] : []}
      actions={
        <ActionPanel>
          {r.link && <OpenInHarbour to={r.link} />}
          <Action.CopyToClipboard title="Copy" content={r.title} />
        </ActionPanel>
      }
    />
  )
}
