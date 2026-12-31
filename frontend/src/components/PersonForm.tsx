import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, type Contact, type ContactsStatus } from '../api'
import { renamed } from '../lib/mentions'
import { personKey, phonesOf } from '../lib/people'
import { showError } from '../lib/showError'
import FormSheet, { Labelled } from './FormSheet'

const several = (text: string) =>
  text
    .split(',')
    .map((t) => t.trim())
    .filter(Boolean)

function whereKept(status: ContactsStatus, person?: Contact) {
  if (person?.in_google)
    return status.saves
      ? 'Also in your Google Contacts: saving or deleting here does the same there.'
      : 'Also in your Google Contacts. Changes stay in Harbour until you reconnect Google.'
  if (!status.saves) return 'Kept in Harbour only. Google Contacts isn’t changed.'
  return status.account ? `Also saved to Google Contacts, in ${status.account}.` : 'Also saved to Google Contacts.'
}

/** Adds someone, to Google Contacts too where that's allowed, or changes someone added before. */
export function PersonForm({
  person,
  onClose,
  onSaved,
  onDeleted,
}: {
  person?: Contact
  onClose: () => void
  onSaved: (p: Contact) => void
  onDeleted?: () => void
}) {
  const qc = useQueryClient()
  const status = useQuery({ queryKey: ['contacts', 'status'], queryFn: api.contactsStatus, staleTime: 60_000 }).data
  const before = {
    name: person?.name ?? '',
    phones: person ? phonesOf(person).join(', ') : '',
    emails: person?.emails.join(', ') ?? '',
    org: person?.org ?? '',
  }
  const [fields, setFields] = useState(before)
  const changed = Object.entries(before).some(([k, v]) => fields[k as keyof typeof before] !== v)
  const refresh = () => qc.invalidateQueries({ queryKey: ['contacts'] })

  const save = async () => {
    const now = { name: fields.name, org: fields.org, phones: several(fields.phones), emails: several(fields.emails) }
    try {
      const saved = await (person ? api.changePerson(person.id, now) : api.addPerson(now))
      qc.setQueryData(personKey(saved.id), saved)
      void refresh()
      void renamed(qc)
      onSaved(saved)
    } catch (e) {
      showError(e)
    }
  }
  const remove = async (p: Contact) => {
    try {
      await api.deletePerson(p.id)
      onDeleted?.()
      void refresh()
      toast(p.in_google ? `Deleted ${p.name}, from Google Contacts too` : `Deleted ${p.name}`, {
        action: {
          label: 'Undo',
          onClick: () => {
            const was = { name: p.name, org: p.org ?? '', phones: phonesOf(p), emails: p.emails }
            // Someone in Google Contacts is still there for now; anyone else is added again.
            api
              .restorePerson(p.id)
              .catch(() => api.addPerson(was))
              .then(refresh, showError)
          },
        },
      })
    } catch (e) {
      showError(e)
    }
  }
  const field = (key: keyof typeof before, label: string, more: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <Labelled label={label}>
      <input
        {...more}
        value={fields[key]}
        onChange={(e) => setFields({ ...fields, [key]: e.target.value })}
        maxLength={200}
        autoComplete="off"
        className="field"
      />
    </Labelled>
  )

  return (
    <FormSheet
      title={person ? 'Edit contact' : 'New contact'}
      action={person ? 'Save' : 'Add contact'}
      onSubmit={save}
      onClose={onClose}
      ready={!!fields.name.trim()}
      changed={changed}
      remove={person && { label: 'Delete', run: () => remove(person), danger: true }}
    >
      {field('name', 'Name', { autoFocus: !person, autoCapitalize: 'words' })}
      {field('phones', 'Phone', { inputMode: 'tel' })}
      {field('emails', 'Email', { type: 'email', multiple: true })}
      {field('org', 'Company')}
      {status && <p className="text-xs text-muted">{whereKept(status, person)}</p>}
    </FormSheet>
  )
}
