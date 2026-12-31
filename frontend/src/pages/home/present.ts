import { addDays, format, parseISO } from 'date-fns'
import type { Task } from '../../api'
import { contactPage, nameOf } from '../../lib/people'
import type { Birthday } from '../contacts/birthdays'

/** Days before a birthday that a present is best thought of, leaving time for the post. */
const BEFORE = 2
/** A present planned longer ago than this was for another birthday. */
const RECENT = 60 * 24 * 3600_000
const PRESENT = /\b(presents?|gifts?|cards?|flowers|cake|birthday)\b/i

/** What a birthday is called: "Priya Shah’s birthday", as there may be two Priyas. */
export const birthdayOf = (b: Birthday) => `${nameOf(b.person)}’s birthday`

/** The task "Buy a gift" adds. It names the person, so it opens with their details. */
export const presentFor = (b: Birthday, now: Date) => ({
  text: `Buy a gift for @${nameOf(b.person)}`,
  due: format(addDays(now, Math.max(b.days - BEFORE, 0)), 'yyyy-MM-dd'),
})

/** Whether there is a task for this birthday already, done or not, whoever wrote it. */
export const isPlanned = (b: Birthday, tasks: Task[], now: Date) =>
  tasks.some(
    (t) =>
      PRESENT.test(t.text) &&
      (t.text.includes(`@${nameOf(b.person)}`) || t.mentions?.some((m) => m.to === contactPage(b.person.id))) &&
      now.getTime() - parseISO(t.created_at).getTime() < RECENT,
  )
