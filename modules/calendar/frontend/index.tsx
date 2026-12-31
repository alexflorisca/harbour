import { CalendarDays } from 'lucide-react'
import { defineModule } from '@/module'
import CalendarPage from './Calendar'
import EventSheet from './EventSheet'
import Invitation from './Invitation'
import NewEvent from './NewEvent'
import { Fresh } from './Fresh'
import { download, restored } from './offline'
import { search } from './search'
import type { Trip } from './api'
import Trips from './Trips'
import { opens } from './opens'
import { OpenTrip } from './TripPage'
import { homeLine, tripPage } from './tripWords'

declare module '@/api' {
  interface Brief {
    /** The trip under way, or the one starting tomorrow. */
    trip?: Trip | null
  }
}

const calendar = defineModule({
  name: 'calendar',
  offline: { keep: [['calendar']], download, restored },
  Invitation,
  NewEvent,
  search,
  opens,
  over: { event: { View: EventSheet }, journey: { View: OpenTrip, page: (id) => tripPage({ id }) } },
  Overlay: Fresh,
  shortcuts: {
    title: 'Calendar',
    keys: [
      ['T', 'Today'],
      ['U', 'Upcoming'],
      ['D', 'Day'],
      ['W', 'Week'],
      ['M', 'Month'],
      ['← →', 'Between the views'],
      ['⇧← ⇧→', 'Earlier and later'],
    ],
  },
  pages: [
    { path: '/calendar', element: <CalendarPage /> },
    { path: '/trips', element: <Trips />, name: 'Trips' },
  ],
  homeLine: ({ trip, date }) => (trip ? homeLine(trip, date) : null),
  links: [{ icon: CalendarDays, label: 'Calendar', key: 'c', to: '/calendar', alsoOn: ['/trips'], position: 5, home: { row: 'Daily', position: 20 }, group: 'Daily', rail: true, palette: true }],
})

export default calendar
