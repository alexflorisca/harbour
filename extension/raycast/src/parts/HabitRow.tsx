import { Action, ActionPanel, Color, Icon, List } from '@raycast/api'
import type { habitRows } from '../lib/words'
import { monday } from '../lib/words'
import { OpenInHarbour } from './pieces'

export function HabitRow({
  row: { habit, part, done },
  onSet,
}: {
  row: ReturnType<typeof habitRows>[number]
  onSet: (done: boolean) => void
}) {
  const week = habit.days.filter((d) => d >= monday()).length
  return (
    <List.Item
      icon={done ? { source: Icon.CheckCircle, tintColor: Color.Green } : Icon.Circle}
      title={habit.name}
      subtitle={part ? part[0].toUpperCase() + part.slice(1) : habit.cue}
      accessories={[{ text: `${week} of ${habit.per_week} this week` }]}
      actions={
        <ActionPanel>
          <Action
            title={done ? 'Take Back the Tick' : 'Tick off'}
            icon={done ? Icon.Circle : Icon.CheckCircle}
            onAction={() => onSet(!done)}
          />
          <OpenInHarbour to="/habits" />
        </ActionPanel>
      }
    />
  )
}
