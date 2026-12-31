import clsx from 'clsx'
import { Link } from 'react-router-dom'
import { type CalendarEvent } from '@/api'
import { eventPage } from '@/lib/events'
import { row } from '@/lib/rows'

/** An event, which opens over the page it's on. */
export default function EventLink({
  event,
  className,
  children,
  ...rest
}: {
  event: CalendarEvent
  className: string
} & Omit<React.ComponentProps<typeof Link>, 'to'>) {
  return (
    <Link {...row()} data-event to={eventPage(event)} className={clsx('press block transition', className)} {...rest}>
      {children}
    </Link>
  )
}
