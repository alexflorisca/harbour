import { Color, Icon, launchCommand, LaunchType, MenuBarExtra, open, openCommandPreferences } from '@raycast/api'
import { eventPage, itemPage, openPage } from './lib/harbour'
import { useDay } from './lib/useDay'
import { eventTimes, shorten, stillToCome, untilLabel } from './lib/words'

/** Up to this long before it starts, the next event is named in the menu bar. */
const SOON_HOURS = 3
const MOST_TASKS = 10

export default function NextUp() {
  const { events, things, count, tick, error, isLoading } = useDay()
  const now = new Date()
  const coming = stillToCome(events, now)
  const next = coming.find((e) => !e.all_day && new Date(e.start).getTime() - now.getTime() < SOON_HOURS * 3_600_000)
  const go = (name: string) => void launchCommand({ name, type: LaunchType.UserInitiated })

  return (
    <MenuBarExtra
      icon={{ source: 'menu.svg', tintColor: Color.PrimaryText }}
      title={next && `${shorten(next.title, 24)} ${untilLabel(next.start, now)}`}
      tooltip="Harbour"
      isLoading={isLoading}
    >
      {error && <MenuBarExtra.Item title={error.message} onAction={openCommandPreferences} />}
      <MenuBarExtra.Section title="On Today">
        {coming.map((e) => (
          <MenuBarExtra.Item
            key={(e.account_id ?? '') + e.id}
            icon={e.call_url ? Icon.Video : Icon.Calendar}
            title={shorten(e.title, 40)}
            subtitle={eventTimes(e)}
            tooltip={e.call_url ? 'Join the call' : undefined}
            onAction={() => void (e.call_url ? open(e.call_url) : openPage(e.item_id ? itemPage(e.item_id) : eventPage(e)))}
          />
        ))}
      </MenuBarExtra.Section>
      <MenuBarExtra.Section title={count > MOST_TASKS ? `To Do (${MOST_TASKS} of ${count})` : 'To Do'}>
        {things.slice(0, MOST_TASKS).map((t) => (
          <MenuBarExtra.Item
            key={t.key}
            icon={Icon.Circle}
            title={shorten(t.text, 50)}
            subtitle={t.time ?? ''}
            tooltip="Tick off"
            onAction={() => void tick(t)}
          />
        ))}
      </MenuBarExtra.Section>
      <MenuBarExtra.Section>
        <MenuBarExtra.Item icon={Icon.Plus} title="Quick Add" onAction={() => go('quick-add')} />
        <MenuBarExtra.Item icon={Icon.MagnifyingGlass} title="Search Harbour" onAction={() => go('search')} />
        <MenuBarExtra.Item icon={Icon.Globe} title="Open Harbour" onAction={() => void openPage('/home')} />
      </MenuBarExtra.Section>
    </MenuBarExtra>
  )
}
