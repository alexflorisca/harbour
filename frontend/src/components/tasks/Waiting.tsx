import { addDays, format } from 'date-fns'
import { CalendarDays, Hourglass, Undo2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import type { Task } from '../../api'
import { daysUntil } from '../../lib/tasks'
import { openLink } from '../../lib/openLink'
import DatePicker from '../DatePicker'
import PopMenu, { PopMenuItem } from '../PopMenu'
import { Waits, WAITS, WAITS_ICON, type Change } from './choices'
import { keepsStill, TaskQuestion } from './TaskQuestion'

interface Props {
  task: Task
  onChange: Change
}

const iso = (d: Date) => format(d, 'yyyy-MM-dd')
/** People take a few days to answer. */
const USUAL_DAYS = 3

const WAITS_FOR = [
  { label: 'Tomorrow', days: 1 },
  { label: 'In 3 days', days: USUAL_DAYS },
  { label: 'In a week', days: 7 },
]

/** "tomorrow", "on Sunday" or "on 4 January". */
export function backOn(until: string): string {
  const days = daysUntil(until)
  return days === 1 ? 'tomorrow' : `on ${format(new Date(`${until}T12:00`), days < 7 ? 'EEEE' : 'd MMMM')}`
}

/** Sets a task aside, or brings it back, and says so with a way to undo it. */
function useWait({ task, onChange }: Props) {
  const who = task.waiting?.who || task.asks?.who
  return (until: string | null) => {
    const was = task.waiting?.until ?? null
    onChange({ waiting_until: until })
    toast(until ? `Comes back ${backOn(until)}${who ? `, or when ${who} replies` : ''}` : 'Back on your list', {
      id: 'task-waiting',
      action: { label: 'Undo', onClick: () => onChange({ waiting_until: was }) },
    })
  }
}

/** When a task that waits on someone comes back if they don't reply, opened by calling `open` with what to show it by. */
function useWaitMenu(props: Props) {
  const { task } = props
  const wait = useWait(props)
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [picking, setPicking] = useState(false)
  const close = () => {
    setAnchor(null)
    setPicking(false)
  }
  const then = (until: string | null) => {
    close()
    wait(until)
  }
  const menu =
    anchor &&
    (picking ? (
      <DatePicker
        anchor={anchor}
        value={task.waiting?.until ?? ''}
        onClose={close}
        onPick={(day) => (day && daysUntil(day) > 0 ? then(day) : toast.error('Pick a day after today.'))}
      />
    ) : (
      <PopMenu label="If nobody replies, bring it back" heading anchor={anchor} width="w-64" onClose={close}>
        {WAITS_FOR.map(({ label, days }) => (
          <PopMenuItem
            key={label}
            icon={<Hourglass size={15} />}
            end={<span className="shrink-0 text-xs text-faint">{format(addDays(new Date(), days), 'EEE d MMM')}</span>}
            onClick={() => then(iso(addDays(new Date(), days)))}
          >
            {label}
          </PopMenuItem>
        ))}
        <PopMenuItem icon={<CalendarDays size={15} />} onClick={() => setPicking(true)}>
          Pick a day
        </PopMenuItem>
        {task.waiting && (
          <PopMenuItem icon={<Undo2 size={15} />} onClick={() => then(null)}>
            Bring it back now
          </PopMenuItem>
        )}
      </PopMenu>
    ))
  return { menu, open: setAnchor }
}

/** Who a task is waiting on and when it comes back, or a way to say it's waiting. */
export function WaitChoice({ shown, ...props }: Props & { shown?: boolean }) {
  const { menu, open } = useWaitMenu(props)
  const { waiting } = props.task
  return (
    <>
      <button
        onMouseDown={keepsStill}
        onClick={(e) => open(e.currentTarget)}
        title={waiting || shown ? undefined : 'Waiting for someone'}
        className={waiting || shown ? 'flex items-center gap-1 hover:text-ink' : `items-center gap-1 hover:text-ink ${WAITS}`}
      >
        <Hourglass className={waiting || shown ? 'size-[11px] shrink-0' : WAITS_ICON} />
        {waiting ? (
          `Waiting${waiting.who ? ` for ${waiting.who}` : ''}, back ${backOn(waiting.until)}`
        ) : shown ? (
          'Waiting for someone'
        ) : (
          <Waits>Waiting for someone</Waits>
        )}
      </button>
      {menu}
    </>
  )
}

/** What an email, or the lack of one, makes a task ask. Nothing happens to the task until one of the answers is tapped. */
export function TaskAsks({ onTick, ...props }: Props & { onTick: () => void }) {
  const { menu, open } = useWaitMenu(props)
  const wait = useWait(props)
  const { asks } = props.task
  if (!asks) return null
  const { kind, who, link, subject } = asks
  const answered = () => props.onChange({ waiting_until: null })
  const email = link && (
    <button onClick={() => openLink(link)} className="text-left text-ink underline decoration-line underline-offset-2 hover:decoration-ink">
      {subject || 'the email'}
    </button>
  )
  const [says, choices] = {
    looks_done: [
      <>Looks done: {email || 'an email says so'}</>,
      [
        { label: 'Tick it off', onClick: onTick },
        { label: 'Not yet', onClick: answered },
      ],
    ] as const,
    replied: [
      <>
        {who || 'Someone'} replied{email && <>: {email}</>}
      </>,
      [{ label: 'Got it', onClick: answered }],
    ] as const,
    no_reply: [
      who ? `No reply from ${who} yet.` : 'Still waiting?',
      [
        { label: 'Wait longer', onClick: open },
        { label: 'Stop waiting', onClick: answered },
      ],
    ] as const,
    wait: [
      `You emailed ${who || 'someone'}. Wait for their reply?`,
      [
        { label: 'Wait', onClick: () => wait(iso(addDays(new Date(), USUAL_DAYS))) },
        { label: 'No', onClick: answered },
      ],
    ] as const,
  }[kind]
  return (
    <>
      <TaskQuestion choices={[...choices]}>{says}</TaskQuestion>
      {menu}
    </>
  )
}
