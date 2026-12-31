import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { Clock, Hourglass, Mail, MailX, Pencil, RefreshCw } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import ClaudeNotice from '@/components/ClaudeNotice'
import { Depth } from '@/components/Sheet'
import { Middle, OVER_BACKDROP, useBackdrop } from '@/components/Backdrop'
import HeaderPicker from '@/components/HeaderPicker'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import Loading from '@/components/Loading'
import { useAddHere } from '@/lib/addHere'
import { plural, smartDate } from '@/lib/format'
import { useScrolledHairline } from '@/lib/scrolled'
import { showError } from '@/lib/showError'
import { neighbour } from '@/lib/rows'
import { letterFor } from '@/lib/shortcuts'
import { dialogOpen, useKeydown } from '@/lib/useKeydown'
import { ACCOUNT_KEY, accountName, api, chosenAccount, onlyAccount } from './api'
import { useReadAhead } from './ahead'
import { useArrivals } from './arrivals'
import { KEY, useHideArchiving } from './archive'
import { ClearSheet } from './ClearSheet'
import Compose from './Compose'
import { AwaySheet } from './AwaySheet'
import { Connect, Reconnect } from './Connect'
import { envelopes, isClear, waitingNudges } from './days'
import Drafts from './Drafts'
import { FindBar, Results, type Looking } from './Find'
import { LetterboxBehind } from './Letterbox'
import { LeftSheet } from './LeftSheet'
import { Overview } from './Overview'
import { Places } from './Places'
import Reader from './Reader'

/**
 * Email, sorted the way you read it (after HEY): people who matter first, then anyone new to sort once, with
 * newsletters, promotions and receipts folded away below. A summary says what came in, and one button clears everything that's
 * been read, answered or is only for the record.
 */
export default function MailPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const { ref, main, wide } = useBackdrop()
  const qc = useQueryClient()
  const [params, setParams] = useSearchParams()
  const open = params.get('open')
  const setOpen = (id: string | null) =>
    setParams((p) => (id ? p.set('open', id) : p.delete('open'), p), {
      replace: !id,
    })
  // The email being written: "new", or a draft's id. Each one opened gets a composer of its own.
  const composing = params.get('compose')
  const compose = (what: string | null) =>
    setParams((p) => (what ? p.set('compose', what) : p.delete('compose'), p), {
      replace: !what,
    })
  // Looking beyond the inbox: a search of all of Gmail, or one of its places.
  const where = params.get('in')
  const looking = where !== null ? { q: params.get('q') ?? '', in: where } : null
  const look = (l: Looking | null) =>
    setParams(
      (p) => {
        if (l) p.set('in', l.in)
        else p.delete('in')
        if (l?.q) p.set('q', l.q)
        else p.delete('q')
        return p
      },
      { replace: !!looking },
    )
  const browsing = !!looking && (!!looking.q || looking.in !== 'all')
  const [clearing, setClearing] = useState(false)
  const [showLeft, setShowLeft] = useState(false)
  const [showAway, setShowAway] = useState(false)
  const hideArchiving = useHideArchiving()
  const inbox = useQuery({
    queryKey: KEY,
    queryFn: api.inbox,
    select: hideArchiving,
    // While mail is still being read in, look again every few seconds.
    refetchInterval: (q) => (q.state.data?.refreshing || q.state.data?.pending ? 3000 : 10_000),
  })
  useArrivals(inbox.data?.version)
  useReadAhead(inbox.data)
  // With several Google accounts: all of them together, or one at a time. Remembered on this device.
  const [accountId, setAccountIdState] = useState<string | null>(chosenAccount)
  const setAccountId = (id: string | null) => {
    setAccountIdState(id)
    if (id) localStorage.setItem(ACCOUNT_KEY, id)
    else localStorage.removeItem(ACCOUNT_KEY)
  }
  const accounts = inbox.data?.accounts ?? []
  const shownAccount = accounts.some((a) => a.id === accountId) ? accountId : null
  const v = useMemo(() => inbox.data && onlyAccount(inbox.data, shownAccount), [inbox.data, shownAccount])
  const refresh = useMutation({
    mutationFn: api.refresh,
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
    onError: showError,
  })
  const d = inbox.data
  // Every account's, so a conversation opened by a link still finds its place when another account is shown.
  const all = d
    ? [...(d.later ?? []), ...(d.away ?? []), ...(d.important ?? []), ...(d.new ?? []), ...(d.feed ?? []), ...(d.promo ?? []), ...(d.paper ?? [])]
    : []
  // Found elsewhere, the conversation may not be in the inbox, so the inbox's sorting tools stay out of it.
  const opened = browsing ? null : (all.find((t) => t.id === open) ?? null)

  const away = v ? (v.away?.length ?? 0) + waitingNudges(v).length : 0

  const floating = useAddHere('Email', v?.granted && v.can_act ? () => compose('new') : null)

  // C writes a new email, as in Gmail.
  useKeydown((e) => {
    if (e.repeat || dialogOpen() || !letterFor(e, 'mail', 'c')) return
    e.preventDefault()
    if (v?.can_act && !composing) compose('new')
  })

  return (
    <main ref={ref} className={clsx('flex min-w-0 flex-1 flex-col', wide ? OVER_BACKDROP : 'bg-bg')}>
      {wide && <LetterboxBehind main={main} v={v?.granted && (isClear(v) || envelopes(v)) ? v : undefined} />}
      <PageHeader
        clear={wide}
        title="Email"
        icon={Mail}
        ground="bg"
        hairline={hairline}
        beside={
          accounts.length > 1 && (
            <HeaderPicker
              label="Which account"
              current={shownAccount ?? 'all'}
              options={[{ key: 'all', label: 'All' }, ...accounts.map((a) => ({ key: a.id, label: accountName(a) }))]}
              onPick={(id) => setAccountId(id === 'all' ? null : id)}
            />
          )
        }
        actions={
          v?.granted && (
            <>
              <HeaderButton
                icon={RefreshCw}
                onClick={() => refresh.mutate()}
                busy={v.refreshing || refresh.isPending}
                aria-label="Check for new mail"
                title={v.refreshed_at ? `Checked ${smartDate(v.refreshed_at)}` : 'Check for new mail'}
              />
              {v.can_act && !floating && (
                <HeaderButton icon={Pencil} label="New email" compact primary title="New email (C)" onClick={() => compose('new')} />
              )}
            </>
          )
        }
      >
        {looking && v?.granted && <FindBar looking={looking} account={shownAccount} onChange={look} onClose={() => look(null)} />}
      </PageHeader>
      {wide && <Middle />}
      <div className={clsx('min-h-0 flex-1 overflow-y-auto', wide && 'on-middle relative')} onScroll={onScroll}>
        <div className="middle-page mx-auto w-full max-w-2xl px-4 pt-2 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-8">
          <Loading query={inbox} what="your email" />
          {v && !v.granted && <Connect />}
          {v?.granted && (
            <div className="space-y-3 pb-2">
              {!v.can_act && <Reconnect />}
              <ClaudeNotice />
              {v.error && <p className="rounded-2xl bg-raised px-4 py-3 text-sm text-muted">{v.error.text}</p>}
              {looking && browsing ? (
                <Results looking={looking} account={shownAccount} onOpen={setOpen} />
              ) : (
                <>
                  <Overview v={v} behind={wide} onClear={() => setClearing(true)} />
                  {v.can_act && <Drafts onOpen={compose} writing={composing} />}
                  <Places v={v} onOpen={setOpen} />
                  {away > 0 && (
                    <button
                      onClick={() => setShowAway(true)}
                      className="btn-text btn-small mx-auto flex"
                    >
                      <Clock size={13} /> {plural(away, 'email')} coming back later
                    </button>
                  )}
                  <Link
                    to="/email/waiting"
                    className="btn-text btn-small mx-auto flex w-fit"
                  >
                    <Hourglass size={13} /> Who is waiting for a reply
                  </Link>
                  {!!v.left?.lists && (
                    <button
                      onClick={() => setShowLeft(true)}
                      className="btn-text btn-small mx-auto flex"
                    >
                      <MailX size={13} /> Unsubscribed from {plural(v.left.lists, 'sender')}
                      {v.left.kept > 0 && `, ${v.left.kept} later ${v.left.kept === 1 ? 'email' : 'emails'} kept out`}
                    </button>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
      {showAway && v && (
        <AwaySheet
          v={v}
          onOpen={(id) => {
            setShowAway(false)
            setOpen(id)
          }}
          onClose={() => setShowAway(false)}
        />
      )}
      {/* Under whatever is opened from it, also after a reload. */}
      {open && v && (
        <Depth key={open} value={0}>
          <Reader
            id={open}
            thread={opened}
            canAct={v.can_act}
            onStep={(by) => {
              const next = neighbour(open, by)
              // Back goes to the list, however many were read on the way.
              if (next) setParams((p) => (p.set('open', next), p), { replace: true })
            }}
            onClose={() => setOpen(null)}
          />
        </Depth>
      )}
      {composing && v?.can_act && (
        <Compose
          key={composing}
          draftId={composing === 'new' ? null : composing}
          account={shownAccount}
          onClose={() => compose(null)}
        />
      )}
      {clearing && v && <ClearSheet v={v} account={shownAccount} onClose={() => setClearing(false)} />}
      {showLeft && <LeftSheet onClose={() => setShowLeft(false)} />}
    </main>
  )
}
