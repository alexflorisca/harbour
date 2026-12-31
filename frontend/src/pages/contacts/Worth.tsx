import { Fragment } from 'react'
import type { Contact } from '../../api'
import { openLink } from '../../lib/openLink'
import { contactPage } from '../../lib/people'
import { birthdays, called } from './birthdays'
import { useWaiting } from './useWaiting'
import { waiters } from './waiters'

/** Something worth knowing about someone today: a birthday this week, or a reply they're waiting for. Usually nothing. */
export function Worth({ people }: { people: Contact[] }) {
  const waiting = useWaiting()
  const soon = birthdays(people)
  const { first, more } = waiters(waiting.data ?? [], people)
  if (!soon.length && !first.length) return null
  return (
    <p className="mb-3 animate-enter text-lg text-muted">
      {soon.map(({ person, when }) => (
        <Fragment key={person.id}>
          It’s <Name name={`${called(person)}’s`} href={contactPage(person.id)} /> birthday {when}.{' '}
        </Fragment>
      ))}
      {first.length > 0 && (
        <>
          {first.map((w, i) => (
            <Fragment key={w.link}>
              {i > 0 && (i === first.length - 1 && !more ? ' and ' : ', ')}
              <Name name={w.name} href={w.link} />
            </Fragment>
          ))}
          {more > 0 && ` and ${more} others`} {first.length + more > 1 ? 'are' : 'is'} waiting for a reply.
        </>
      )}
    </p>
  )
}

function Name({ name, href }: { name: string; href: string }) {
  return (
    <button onClick={() => openLink(href)} className="font-medium text-ink hover:underline">
      {name}
    </button>
  )
}
