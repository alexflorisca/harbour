import clsx from 'clsx'
import { format, formatDistanceToNowStrict, isThisYear, isToday, isYesterday } from 'date-fns'
import { FileText, HardDrive, Mail, NotebookPen } from 'lucide-react'
import type { ReactNode } from 'react'
import type { Kind } from '../api'
import { DriveText } from '../components/DriveText'
import { PhoneLinks } from '../components/TextLinks'
import { useDriveNames } from './driveLinks'

const HIT_START = ''
const HIT_END = ''

/** Render a search snippet, turning the server's hit markers into <mark> without trusting any HTML. */
export function Snippet({ text }: { text: string }) {
  const parts: ReactNode[] = []
  // A hit inside a web address would cut the address in two, and it couldn't be shown by its file's name.
  let rest = text.replace(/https?:\/\/\S+/g, (url) => url.replaceAll(HIT_START, '').replaceAll(HIT_END, ''))
  let key = 0
  while (rest.length) {
    const start = rest.indexOf(HIT_START)
    if (start === -1) {
      parts.push(<DriveText key={key++} text={rest} />)
      break
    }
    parts.push(<DriveText key={key++} text={rest.slice(0, start)} />)
    const end = rest.indexOf(HIT_END, start)
    const hit = rest.slice(start + 1, end === -1 ? undefined : end)
    parts.push(<mark key={key++}>{hit}</mark>)
    rest = end === -1 ? '' : rest.slice(end + 1)
  }
  return <>{parts}</>
}

/** The words of a search worth highlighting: no filters (tag:, in:, #tag), exclusions or quotes. */
// Kept in step with STOPWORDS in backend/app/items.py, which leaves these out of keyword matching.
const STOPWORDS = new Set(
  'a an and are as at be by can could did do does for from had has have how i in is it its me much my many of on or our should that the their there these this to us was we were what when where which who whom why will with would you your'.split(
    ' ',
  ),
)

function searchWords(query: string): string[] {
  const words = query
    .split(/\s+/)
    .filter((t) => t && !t.includes(':') && !t.startsWith('-') && !t.startsWith('#'))
    .map((t) => t.replace(/[^\p{L}\p{N}'@.-]/gu, ''))
    .filter((w) => w.length > 1)
  const content = words.filter((w) => !STOPWORDS.has(w.toLowerCase()))
  return content.length ? content : words
}

/** Matches search words at the start of a word ("insur" in "insurance", not "car" in "Oscar"); null if none. */
export function hitRegex(query: string): RegExp | null {
  const words = searchWords(query).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  return words.length ? new RegExp(`(?<![\\p{L}\\p{N}])(${words.join('|')})`, 'giu') : null
}

/** The words with those `re`, from `hitRegex`, finds highlighted. */
export const marked = (words: string, re: RegExp | null): ReactNode =>
  re ? words.split(re).map((part, i) => (i % 2 === 1 ? <mark key={i}>{part}</mark> : part)) : words

/** Highlight occurrences of the search words inside a longer text. `phones` makes its phone numbers links to call them. */
export function Highlight({ text, query, phones }: { text: string; query?: string; phones?: boolean }) {
  const { named } = useDriveNames([text])
  const re = hitRegex(query ?? '')
  const shown = named(text)
  const mark = (words: string) => marked(words, re)
  return phones ? <PhoneLinks text={shown} show={mark} /> : <>{mark(shown)}</>
}

export function smartDate(iso: string): string {
  const d = new Date(iso)
  if (isToday(d)) return format(d, 'HH:mm')
  if (isYesterday(d)) return 'Yesterday'
  if (isThisYear(d)) return format(d, 'd MMM')
  return format(d, 'd MMM yyyy')
}

export function longDate(iso: string): string {
  return format(new Date(iso), "d MMMM yyyy 'at' HH:mm")
}

/** A date and time for a sentence, said the way a person would: "today at 09:12", "3 March at 18:40". */
export function friendlyDate(iso: string): string {
  const d = new Date(iso)
  const time = format(d, 'HH:mm')
  if (isToday(d)) return `today at ${time}`
  if (isYesterday(d)) return `yesterday at ${time}`
  if (isThisYear(d)) return `${format(d, 'd MMMM')} at ${time}`
  return longDate(iso)
}

export function ago(iso: string): string {
  if (Date.now() - new Date(iso).getTime() < 60_000) return 'just now'
  return formatDistanceToNowStrict(new Date(iso), { addSuffix: true })
}

export function bytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`
  return `${(n / 1024 ** 2).toFixed(1)} MB`
}

const kindIcon: Record<Kind, typeof FileText> = {
  // Everything you add is a note, whatever it started as.
  note: NotebookPen,
  document: NotebookPen,
  audio: NotebookPen,
}

const kindLabel: Record<Kind, string> = {
  note: 'Note',
  document: 'Note',
  audio: 'Note',
}

/** What an item is from the reader's side, so emails and Drive files look different from notes everywhere. */
interface ItemLike {
  kind?: string | null
  source?: string | null
  email?: unknown
  drive?: unknown
}

function origin(item: ItemLike): 'email' | 'drive' | null {
  if (item.email || item.source === 'gmail') return 'email'
  if (item.drive || item.source === 'drive') return 'drive'
  return null
}

export function itemIcon(item: ItemLike): typeof FileText {
  const from = origin(item)
  if (from === 'email') return Mail
  if (from === 'drive') return HardDrive
  return kindIcon[item.kind as Kind] ?? FileText
}

/** An emoji drawn as a line icon in the surrounding text colour (see `emoji-line` in index.css). */
export function Emoji({ emoji, className }: { emoji: string; className?: string }) {
  return <span className={clsx('emoji-line', className)}>{emoji.replace(/\uFE0F/g, '')}</span>
}

/** The item's own emoji when it has one, otherwise the icon for what it is. Sized to sit where the icon would. */
export function ItemGlyph({ item, size, className }: { item: ItemLike & { icon?: string }; size: number; className?: string }) {
  if (item.icon) {
    return (
      <span
        aria-hidden
        className={clsx('inline-grid shrink-0 place-items-center leading-none', className)}
        style={{ width: size, height: size, fontSize: size * 0.95 }}
      >
        <Emoji emoji={item.icon} />
      </span>
    )
  }
  const Icon = itemIcon(item)
  return <Icon size={size} className={className} />
}

export function itemLabel(item: ItemLike): string {
  const from = origin(item)
  if (from === 'email') return 'Email'
  if (from === 'drive') return 'Google Drive'
  return kindLabel[item.kind as Kind] ?? 'Item'
}

/** "1 item", "3 items". */
export function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`
}
