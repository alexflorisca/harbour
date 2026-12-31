import { useQuery } from '@tanstack/react-query'
import { CalendarPlus } from 'lucide-react'
import { api } from '../../api'
import { Card, CodeCopy } from './parts'

/** The address that shows Harbour's dates in another calendar app. */
export function CalendarFeed() {
  const feed = useQuery({ queryKey: ['calendar-feed'], queryFn: api.calendarFeed })
  return (
    <Card
      icon={<CalendarPlus size={18} />}
      title="Harbour in your calendar"
      description="Your tasks and reminders with a date, in the calendar app you already use."
    >
      <p className="text-sm text-muted">Subscribe to this address in Apple Calendar, Google Calendar or Outlook:</p>
      {feed.data && <CodeCopy text={feed.data.url} block />}
      {feed.isError && <p className="text-sm text-muted">Couldn’t get the address.</p>}
    </Card>
  )
}
