import { useQuery } from '@tanstack/react-query'
import { useCallback, useState, type ReactNode } from 'react'
import { api, type CalendarChoice } from '../api'
import PopMenu, { PopMenuItem } from './PopMenu'

/**
 * Which Google account's calendar a new event goes to. `choose` asks in a small menu by the button that was tapped,
 * and with only one calendar goes straight on, without asking. Put `menu` beside that button.
 */
export function useWhichCalendar(): {
  connected: boolean
  calendars: CalendarChoice[]
  /** The one an event goes to unless another is chosen. */
  usual?: CalendarChoice
  choose: (button: HTMLElement, then: (account?: string) => void, current?: string) => void
  menu: ReactNode
} {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, staleTime: 60_000 }).data
  const [asking, setAsking] = useState<{ button: HTMLElement; then: (account?: string) => void; current?: string } | null>(null)
  const close = useCallback(() => setAsking(null), [])
  const calendars = caps?.calendars ?? []
  return {
    connected: !!caps?.calendar_connected,
    calendars,
    usual: calendars.find((c) => c.id === caps?.calendar_writer),
    choose: (button, then, current) => (calendars.length > 1 ? setAsking({ button, then, current }) : then()),
    menu: asking && (
      <PopMenu label="Add to which calendar?" heading anchor={asking.button} onClose={close}>
        {calendars.map((c) => (
          <PopMenuItem
            key={c.id}
            checked={asking.current === undefined ? undefined : c.id === asking.current}
            onClick={() => {
              close()
              asking.then(c.id)
            }}
          >
            <span className="block wrap-anywhere">{c.name}</span>
          </PopMenuItem>
        ))}
      </PopMenu>
    ),
  }
}
