import { onlineManager, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { format } from 'date-fns'
import { api, type Contact } from '../api'
import { useModules } from '../modules'
import { loaded, says } from './search'

export const nameOf = (c: Pick<Contact, 'name' | 'emails'>) => c.name || c.emails[0]

/** What someone does and where: "Plumber, Harbour Heating". */
export const roleOf = (c: Pick<Contact, 'title' | 'org'>) => [c.title, c.org].filter(Boolean).join(', ')

export const phonesOf = (c: Pick<Contact, 'phones'>) => c.phones?.split(', ').filter(Boolean) ?? []

/** A birthday as kept ("1990-03-14" or "03-14") in words: "14 March". */
export const birthdayWords = (birthday: string) => format(new Date(`2000-${birthday.slice(-5)}T12:00:00`), 'd MMMM')

/** Added in Harbour, so they can be changed here. Everyone else comes from Google or from mail. */
export const isOwn = (c: Pick<Contact, 'id'>) => c.id.startsWith('own:')

/** Lists all of someone's email, when a module has it. */
export function usePersonMail() {
  return useModules().modules.find((m) => m.PersonMail)?.PersonMail
}

/** Everyone, as the Contacts page lists them, by what was searched for. */
export const EVERYONE = ['contacts', 'everyone']

/** Those whose birthday is known. */
export const BIRTHDAYS = ['contacts', 'birthdays']

export const personKey = (id: string) => ['contacts', 'person', id]

/** Everyone on this device whose details say every word of a search, or undefined when nobody has been kept here yet. */
export const keptPeople = (qc: QueryClient, q: string) =>
  qc.getQueryData<Contact[]>([...EVERYONE, ''])?.filter((c) => says(q, c.name, c.org, c.title, c.phones, ...c.emails))

/** Who a search finds: as the server finds them, or among those on this device when it can't be reached. */
export async function findPeople(qc: QueryClient, q: string): Promise<Contact[]> {
  if (onlineManager.isOnline()) {
    try {
      return await loaded(qc, [...EVERYONE, q], () => api.contacts(q))
    } catch (e) {
      const kept = keptPeople(qc, q)
      if (kept) return kept
      throw e
    }
  }
  const kept = keptPeople(qc, q)
  if (!kept) throw new Error('Your contacts aren’t on this device yet.')
  return kept
}

/** Someone in the lists already loaded: by their id, or by the address in "mail:" and an address. */
export function listed(qc: QueryClient, id: string): Contact | undefined {
  const people = qc.getQueriesData<Contact[]>({ queryKey: EVERYONE }).flatMap(([, found]) => found ?? [])
  const address = id.startsWith('mail:') ? id.slice(5).toLowerCase() : null
  return people.find((p) => p.id === id) ?? (address ? people.find((p) => p.emails.includes(address)) : undefined)
}

/** One person's details. Everyone is kept on the device, so they show at once and with no connection, and are asked for
 * again in case a number has changed. Ask puts who it found here itself, at times with a name that only its answer gives. */
export function usePerson(id: string) {
  const qc = useQueryClient()
  return useQuery({
    queryKey: personKey(id),
    queryFn: () => api.contact(id),
    initialData: () => listed(qc, id),
    initialDataUpdatedAt: 0,
    retry: false,
    staleTime: 5 * 60_000,
  })
}

/** What goes with someone: events, tasks and notes. */
export const usePersonRelated = (id: string) =>
  useQuery({ queryKey: [...personKey(id), 'related'], queryFn: () => api.personRelated(id), staleTime: 30_000 }).data

/** Where someone's contact opens. Search and Ask have the same address from the server (`_contacts` in records.py). */
export const contactPage = (id: string) => `/contacts?${new URLSearchParams({ contact: id })}`
