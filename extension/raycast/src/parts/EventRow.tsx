import { Action, ActionPanel, Icon, List } from '@raycast/api'
import { eventPage, itemPage } from '../lib/harbour'
import type { CalendarEvent } from '../lib/types'
import { eventTimes } from '../lib/words'
import { OpenInHarbour } from './pieces'

export function EventRow({ event, day }: { event: CalendarEvent; day: string }) {
  const place = event.location?.split('\n')[0] ?? ''
  const isLink = /^https?:\/\//.test(place)
  return (
    <List.Item
      id={`${day}:${event.account_id ?? ''}:${event.id}`}
      icon={event.call_url ? Icon.Video : Icon.Calendar}
      title={event.title || 'Untitled'}
      subtitle={isLink ? '' : place}
      keywords={[...place.split(/\s+/), ...(event.attendees ?? []).flatMap((a) => a.split(/\s+/))]}
      accessories={[
        ...(event.attendees?.length
          ? [
              {
                icon: Icon.TwoPeople,
                text: String(event.attendees.length),
                tooltip: event.attendees.join(', '),
              },
            ]
          : []),
        { text: eventTimes(event) },
      ]}
      actions={
        <ActionPanel>
          {/* A booking read from an email opens the email it came from. */}
          <OpenInHarbour to={event.item_id ? itemPage(event.item_id) : eventPage(event)} />
          {event.call_url && (
            <Action.OpenInBrowser title="Join Call" icon={Icon.Video} url={event.call_url} shortcut={{ modifiers: ['cmd'], key: 'j' }} />
          )}
          {place && !isLink && (
            <Action.OpenInBrowser title="Show on Map" icon={Icon.Map} url={`https://maps.apple.com/?q=${encodeURIComponent(place)}`} />
          )}
          <Action.CopyToClipboard title="Copy Title" content={event.title} />
        </ActionPanel>
      }
    />
  )
}
