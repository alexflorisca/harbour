import { keepPreviousData, useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api } from '../api'
import { inBoxes } from '../lib/mentionBoxes'
import { placeList, type Place } from '../lib/mentionPlace'
import { choices, closeMentions, rememberPicked, settle, useEveryone, useTyping, type Choice, type Typing } from '../lib/mentions'
import { ItemGlyph, itemLabel } from '../lib/format'
import { phonesOf, roleOf } from '../lib/people'
import Avatar from './Avatar'

/** The people, notes and files to pick from while a name is typed after an @, in whichever box that is. */
export function MentionList() {
  const typing = useTyping()
  useEffect(inBoxes, [])
  return typing && <Offers typing={typing} />
}

function Offers({ typing }: { typing: Typing }) {
  const { words, things } = typing
  const people = useEveryone(!things)
  const found = useQuery({
    queryKey: ['mentionable', words.trim().toLowerCase(), things],
    queryFn: () => api.mentionable(words.trim(), things),
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    retry: false,
  })
  const offers = choices(typing, people ?? [], found.data ?? [])
  const [chosen, setChosen] = useState({ words, at: 0 })
  const at = chosen.words === words ? Math.min(chosen.at, offers.length - 1) : 0
  const choose = (next: number) => setChosen({ words, at: next })
  const move = (next: number) => {
    choose(next)
    box.current?.children[next]?.scrollIntoView({ block: 'nearest' })
  }
  const pick = (choice: Choice) => {
    settle()
    rememberPicked(choice.name)
    typing.put(choice)
  }

  const box = useRef<HTMLDivElement>(null)
  const [place, setPlace] = useState<Place | null>(null)
  useLayoutEffect(() => {
    const view = window.visualViewport
    const put = () => {
      const list = box.current
      const row = list?.querySelector('button')
      if (!list || !row) return
      const { scrollMarginTop, borderTopWidth } = getComputedStyle(list)
      const border = parseFloat(borderTopWidth) || 0
      const want = { height: list.scrollHeight + 2 * border, row: row.offsetHeight, edge: row.offsetTop + border }
      // The part of the page below a phone's status bar and above its keyboard.
      const top = Math.max(view?.offsetTop ?? 0, parseFloat(scrollMarginTop) || 0)
      const bottom = view ? view.offsetTop + view.height : window.innerHeight
      setPlace(placeList(typing.at, want, { top, bottom, width: window.innerWidth }))
    }
    put()
    view?.addEventListener('resize', put)
    return () => view?.removeEventListener('resize', put)
  }, [typing.at, offers.length])
  useLayoutEffect(() => {
    if (box.current) box.current.scrollTop = 0
  }, [words])

  // Before the box itself, where these keys would save, move the cursor or close what it's in.
  const key = useRef<(e: KeyboardEvent) => void>(undefined)
  useLayoutEffect(() => {
    key.current = (e) => {
      if (!offers.length || e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'ArrowDown') move((at + 1) % offers.length)
      else if (e.key === 'ArrowUp') move((at + offers.length - 1) % offers.length)
      else if ((e.key === 'Enter' || e.key === 'Tab') && !e.shiftKey) pick(offers[at])
      else if (e.key === 'Escape') settle()
      else return
      e.preventDefault()
      e.stopImmediatePropagation()
    }
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => key.current?.(e)
    const onScroll = (e: Event) => !box.current?.contains(e.target as Node) && closeMentions()
    window.addEventListener('keydown', onKey, true)
    window.addEventListener('scroll', onScroll, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [])

  if (!offers.length) return null
  return createPortal(
    <>
      <div
        ref={box}
        role="listbox"
        aria-label={things ? 'Notes, files and emails' : 'People, notes and files'}
        style={place ? { left: place.left, top: place.top, width: place.width, maxHeight: place.height } : { left: 0, top: -9999 }}
        // The scroll margin only says how tall the status bar is.
        className="fixed z-[80] scroll-mt-[env(safe-area-inset-top)] animate-pop overflow-y-auto overscroll-contain popover p-1"
      >
        {offers.map((o, i) => (
          <button
            key={o.to}
            type="button"
            role="option"
            aria-selected={i === at}
            tabIndex={-1}
            // Keeps the cursor, and a phone's keyboard, where they are.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => pick(o)}
            onMouseMove={() => i !== at && choose(i)}
            className={clsx('flex w-full items-center gap-2.5 rounded-lg px-2 py-1.5 text-left text-sm', i === at && 'bg-raised')}
          >
            <span className="grid size-6 shrink-0 place-items-center text-faint">
              {'person' in o ? <Avatar photo={o.person.photo} className="size-6" /> : <ItemGlyph item={o.thing} size={15} />}
            </span>
            <span className="min-w-0 flex-1 truncate">{o.name}</span>
            <span className="max-w-[45%] shrink-0 truncate text-xs text-faint">{beside(o)}</span>
          </button>
        ))}
      </div>
      <span role="status" className="sr-only">
        {offers[at].name}
      </span>
    </>,
    document.body,
  )
}

/** What tells it from another of the same name. A note is what most things are, so it doesn't say so. */
function beside(o: Choice) {
  if ('person' in o) return roleOf(o.person) || o.person.emails[0] || phonesOf(o.person)[0]
  const label = o.thing.label ?? itemLabel(o.thing)
  return label === 'Note' ? '' : label
}
