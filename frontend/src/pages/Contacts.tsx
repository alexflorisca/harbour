import { LINK } from '../components/TextLinks'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { ChevronRight, Loader2, Plus, RefreshCw, Users } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'
import { api, type Contact, type ContactsStatus } from '../api'
import Avatar from '../components/Avatar'
import { Middle, OVER_BACKDROP, useBackdrop } from '../components/Backdrop'
import Loading from '../components/Loading'
import { row } from '../lib/rows'
import { useScrolledHairline } from '../lib/scrolled'
import { EmptyState } from '../components/EmptyState'
import { PlaceholderRows } from '../components/Placeholder'
import PageHeader, { HeaderButton } from '../components/PageHeader'
import { PersonForm } from '../components/PersonForm'
import { useAddHere } from '../lib/addHere'
import { openLink } from '../lib/openLink'
import { contactPage, EVERYONE, nameOf, phonesOf, roleOf } from '../lib/people'
import PhoneContactsOffer from '../components/PhoneContactsOffer'
import { phoneHref } from '../lib/phones'
import { showError } from '../lib/showError'
import { SaveToGoogle } from './contacts/SaveToGoogle'
import { Boats, BoatsAtSides, Waters } from './contacts/Boats'
import { boats, emailed, lately } from './contacts/near'
import { useWaiting } from './contacts/useWaiting'
import { Worth } from './contacts/Worth'
import { useGoogleConnect } from '../lib/useGoogleConnect'

/** How many of everyone are listed before "Show all". */
const FIRST = 100

export default function ContactsPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()
  const [all, setAll] = useState(false)
  const qc = useQueryClient()
  const status = useQuery({
    queryKey: ['contacts', 'status'],
    queryFn: api.contactsStatus,
    refetchInterval: (s) => (s.state.data && !s.state.data.synced_at ? 3000 : false),
  })
  const rows = useQuery({ queryKey: [...EVERYONE, ''], queryFn: () => api.contacts() })
  const sync = useMutation({
    mutationFn: api.contactsSync,
    onSuccess: () => {
      toast.success('Refreshing contacts')
      setTimeout(() => qc.invalidateQueries({ queryKey: ['contacts'] }), 3000)
    },
    onError: showError,
  })
  const [adding, setAdding] = useState(false)
  // What goes above the list arrives with it, so the list isn't pushed down as someone reaches for a name.
  const waiting = useWaiting()
  const [ready, setReady] = useState(false)
  if (!ready && !rows.isLoading && !status.isLoading && !waiting.isLoading) setReady(true)
  const floating = useAddHere('Contact', () => setAdding(true))
  const s = status.data
  const people = useMemo(() => rows.data ?? [], [rows.data])
  const near = useMemo(() => lately(people), [people])
  const afloat = useMemo(() => boats(near), [near])
  const rest = people.filter((p) => !near.includes(p))
  const shown = all ? rest : rest.slice(0, FIRST)
  const photos = people.some((p) => p.photo)
  const list = (label: string, contacts: Contact[], recent = false) => (
    <section className="animate-enter">
      {near.length > 0 && <h2 className="group-label mt-4 mb-1">{label}</h2>}
      <ul className="divide-y divide-line/60">
        {contacts.map((c) => (
          <Row key={c.id} contact={c} photos={photos} recent={recent} />
        ))}
      </ul>
    </section>
  )

  return (
    <main ref={ref} className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-panel')}>
      {wide && <Waters main={main} />}
      <PageHeader
        clear={wide}
        title="Contacts"
        icon={Users}
        hairline={hairline}
        actions={
          <>
            <HeaderButton
              icon={RefreshCw}
              busy={sync.isPending}
              aria-label="Refresh"
              title="Refresh from your email and Google Contacts"
              onClick={() => sync.mutate()}
            />
            {!floating && <HeaderButton icon={Plus} label="New contact" compact onClick={() => setAdding(true)} />}
          </>
        }
      />
      {wide && <Middle />}
      <div className={clsx('flex-1 overflow-y-auto', wide && 'on-middle of-lists relative')} onScroll={onScroll}>
        {wide && ready && afloat.length > 0 && <BoatsAtSides main={main} near={afloat} />}
        <div className="middle-page mx-auto max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-5 md:pb-8">
          {ready && s?.error && <p className="mb-3 rounded-xl bg-accent-soft px-3 py-2 text-sm">{s.error}</p>}
          <PhoneContactsOffer />
          {ready && s?.google && !s.saves && <SaveToGoogle waiting={s.only_here} />}
          {!ready ? (
            <PlaceholderRows rows={5} lines={1} />
          ) : !rows.data ? (
            <Loading query={rows} what="your contacts" rows={5} lines={1} />
          ) : !people.length ? (
            s && !s.google ? (
              <ConnectCard status={s} />
            ) : (
              <EmptyState scene="people" title="No contacts yet">
                Your Google contacts and the people you email show up here after the first refresh.
              </EmptyState>
            )
          ) : (
            <>
              <Worth people={people} />
              {!wide && afloat.length > 0 && <Boats near={afloat} />}
              {near.length > 0 && list('Lately', near, true)}
              {rest.length > 0 && list('Everyone else', shown)}
              {rest.length > shown.length && (
                <button {...row()} onClick={() => setAll(true)} className="btn-text mx-auto mt-3 block">
                  Show all {rest.length}
                </button>
              )}
              {s && !s.google && !s.saved && <Connect status={s} />}
            </>
          )}
        </div>
      </div>
      {adding && (
        <PersonForm
          onClose={() => setAdding(false)}
          onSaved={(p) => {
            setAdding(false)
            openLink(contactPage(p.id))
          }}
        />
      )}
    </main>
  )
}

/** Someone in the list: when they last emailed under Lately, and what they do and how to reach them otherwise. */
function Row({ contact: c, photos, recent }: { contact: Contact; photos: boolean; recent: boolean }) {
  const name = nameOf(c)
  const role = roleOf(c)
  const phones = phonesOf(c)
  const reach = [...(recent ? [] : c.emails.filter((e) => e !== name)), ...phones]
  return (
    <li className="relative flex items-center gap-3 py-3 hover:bg-raised/50 has-[[data-row]:focus-visible]:bg-accent-soft md:-mx-2 md:px-2">
      {photos && <Avatar photo={c.photo} />}
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">
          {/* The whole row opens them, with their addresses and numbers above it. */}
          <Link {...row()} to={contactPage(c.id)} className="row-own after:absolute after:inset-0">
            {name}
          </Link>
        </p>
        {role && !recent && <p className="truncate text-sm text-muted">{role}</p>}
        {(recent || reach.length > 0) && (
          <p className="truncate text-xs text-muted">
            {recent && c.last_at && emailed(c.last_at)}
            {reach.map((v, i) => (
              <span key={v}>
                {(i > 0 || recent) && ' · '}
                <a
                  href={v.includes('@') ? `mailto:${v}` : phoneHref(v)}
                  className={`relative z-[1] hover:underline ${v.includes('@') ? 'hover:text-ink' : LINK}`}
                >
                  {v}
                </a>
              </span>
            ))}
          </p>
        )}
      </div>
      <ChevronRight size={16} className="shrink-0 text-faint" />
    </li>
  )
}

/** Before anyone is listed: what connecting Google brings. */
function ConnectCard({ status }: { status: ContactsStatus }) {
  return (
    <EmptyState scene="people" title="Bring in your Google contacts" action={<ConnectButton status={status} />}>
      Google Contacts adds names, companies and photos. Contacts you add here are saved there too, and nobody already there is changed.
    </EmptyState>
  )
}

/** The same, under the people already listed. */
function Connect({ status }: { status: ContactsStatus }) {
  return (
    <div className="mt-8 flex flex-col items-center gap-4 px-6 text-center">
      <p className="max-w-xs text-sm text-pretty text-muted">
        Google Contacts adds names, companies and photos, and contacts you add here are saved there too.
      </p>
      <ConnectButton status={status} />
    </div>
  )
}

function ConnectButton({ status }: { status: ContactsStatus }) {
  const connect = useGoogleConnect(() => api.googleConnect('/contacts'))
  return status.can_connect ? (
    <button onClick={() => connect.mutate()} className="btn-primary">
      {connect.isPending && <Loader2 size={15} className="animate-spin" />} Connect Google
    </button>
  ) : (
    <Link to="/settings?tab=connections" className="btn-primary">
      Set up Google
    </Link>
  )
}
