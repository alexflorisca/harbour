import { Action, ActionPanel, Color, Icon, List } from '@raycast/api'
import { useDay } from './lib/useDay'
import type { Thing } from './lib/types'
import { habitRows, isoDay, stillToCome, whenLabel } from './lib/words'
import { EventRow } from './parts/EventRow'
import { HabitRow } from './parts/HabitRow'
import { Empty, OpenInHarbour, PRIORITY } from './parts/pieces'

export default function Today() {
  const { today, events, things, habits, tick, setHabit, error, isLoading, calendarError } = useDay()
  const coming = stillToCome(events)
  const left = habitRows(habits, today).filter((r) => !r.done)
  return (
    <List isLoading={isLoading} searchBarPlaceholder="Find something in today">
      <Empty error={error} loading={isLoading} icon={Icon.Sun} title="Nothing Left Today" />
      <List.Section title="On Today" subtitle={calendarError ? 'Couldn’t reach the calendar' : undefined}>
        {coming.map((e) => (
          <EventRow key={(e.account_id ?? '') + e.id} event={e} day={today} />
        ))}
      </List.Section>
      <List.Section title="To Do">
        {things.map((t) => (
          <ThingRow key={t.key} thing={t} onTick={() => void tick(t)} />
        ))}
      </List.Section>
      <List.Section title="Habits">
        {left.map((r) => (
          <HabitRow key={r.habit.id + r.part} row={r} onSet={(done) => void setHabit(r.habit, r.part, done)} />
        ))}
      </List.Section>
    </List>
  )
}

function ThingRow({ thing: t, onTick }: { thing: Thing; onTick: () => void }) {
  const late = t.due < isoDay()
  return (
    <List.Item
      icon={{
        source: t.key.startsWith('r:') ? Icon.Bell : Icon.Circle,
        tintColor: PRIORITY[t.priority] ?? Color.SecondaryText,
      }}
      title={t.text}
      accessories={
        late || t.time
          ? [
              {
                text: {
                  value: late ? whenLabel(t) : t.time!,
                  color: late ? Color.Red : undefined,
                },
              },
            ]
          : []
      }
      actions={
        <ActionPanel>
          <Action title="Tick off" icon={Icon.CheckCircle} onAction={onTick} />
          <OpenInHarbour to={t.open} />
          <Action.CopyToClipboard title="Copy Text" content={t.text} />
        </ActionPanel>
      }
    />
  )
}
