import { Icon, List } from '@raycast/api'
import { useCachedPromise } from '@raycast/utils'
import { api } from './lib/harbour'
import { dayHeading, isoDay, stillToCome } from './lib/words'
import { EventRow } from './parts/EventRow'
import { Empty, OpenInHarbour } from './parts/pieces'

export default function Calendar() {
  const today = isoDay()
  const { data, error, isLoading } = useCachedPromise(api.days, [today, 28], {
    keepPreviousData: true,
  })
  const days = (data?.days ?? []).map(({ day, events }) => ({ day, events: day === today ? stillToCome(events) : events }))
  return (
    <List isLoading={isLoading} searchBarPlaceholder="Find an event, a place or a person">
      <Empty
        error={data ? undefined : error}
        loading={isLoading}
        icon={Icon.Calendar}
        title={data?.error ? 'Couldn’t Reach the Calendar' : 'Nothing in the Next Four Weeks'}
        description={
          data?.error ?? (data && !data.connected ? 'Connect Google Calendar in Harbour’s Settings to see your events.' : undefined)
        }
      >
        <OpenInHarbour to="/calendar" />
      </Empty>
      {days.map(({ day, events }) => (
        <List.Section key={day} title={dayHeading(day)}>
          {events.map((e) => (
            <EventRow key={(e.account_id ?? '') + e.id} event={e} day={day} />
          ))}
        </List.Section>
      ))}
    </List>
  )
}
