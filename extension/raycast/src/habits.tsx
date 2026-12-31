import { Icon, List } from '@raycast/api'
import { useHabits } from './lib/useDay'
import { habitRows, isoDay } from './lib/words'
import { HabitRow } from './parts/HabitRow'
import { Empty, OpenInHarbour } from './parts/pieces'

export default function Habits() {
  const today = isoDay()
  const { habits, setHabit, error, isLoading } = useHabits(today)
  const rows = habitRows(habits, today)
  const section = (title: string, done: boolean) => (
    <List.Section title={title}>
      {rows
        .filter((r) => r.done === done)
        .map((r) => (
          <HabitRow key={r.habit.id + r.part} row={r} onSet={(to) => void setHabit(r.habit, r.part, to)} />
        ))}
    </List.Section>
  )
  return (
    <List isLoading={isLoading}>
      <Empty error={error} loading={isLoading} icon={Icon.Repeat} title="No Habits Yet" description="Add one in Harbour.">
        <OpenInHarbour to="/habits" />
      </Empty>
      {section('For Today', false)}
      {section('Done', true)}
    </List>
  )
}
