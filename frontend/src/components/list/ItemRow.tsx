import { useQueryClient, type QueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { AlertCircle, Check, Hash, Pin, Sparkles } from 'lucide-react'
import { memo, useRef, useState } from 'react'
import { api, driveThumbUrl, fileThumbUrl, type ListItem } from '../../api'
import { Highlight, ItemGlyph, smartDate, Snippet } from '../../lib/format'
import { Swipe } from '../Swipe'
import { row } from '../../lib/rows'

const DRIVE_THUMB = /^(image\/|video\/|application\/pdf|application\/vnd\.google-apps\.(document|presentation|spreadsheet))/

function thumbFor(item: ListItem): string | null {
  if (item.drive) return DRIVE_THUMB.test(item.drive.mime) ? driveThumbUrl(item.drive.id) : null
  if (!item.file) return null
  if (item.file.mime.startsWith('image/') || (item.file.mime === 'application/pdf' && item.status === 'ready'))
    return fileThumbUrl(item.file.id)
  return null
}

function noTextLabel(item: ListItem): string {
  const mime = item.drive?.mime ?? ''
  if (mime.startsWith('video/')) return 'Video'
  if (mime.startsWith('audio/')) return 'Audio'
  if (mime.startsWith('image/')) return 'Image'
  return 'No text'
}

export function prefetchItem(qc: QueryClient, id: string) {
  qc.prefetchQuery({ queryKey: ['item', id], queryFn: () => api.get(id) })
}

export interface ItemProps {
  item: ListItem
  /** The search the list shows, whose words are marked in the title. */
  query?: string
  active: boolean
  /** Whether it is ticked, when the list is in selection mode. */
  selected?: boolean
  onClick: (e: React.MouseEvent, id: string) => void
  /** What the whole list shares, such as the notebook being looked at, so it isn't repeated on every item. */
  shared?: Shared
}

export interface Shared {
  notebook?: boolean
  tags?: string[]
}

/** Whether an item's icon says anything: its own emoji, or that it's an email or a Drive file. Nearly everything is a note. */
const telling = (item: ListItem) => !!item.icon || !!item.email || !!item.drive

/** A receipt's preview opens with its shop, day and total, which its title and date already say. */
export function withoutHeading({ title, tags, preview }: Pick<ListItem, 'title' | 'tags' | 'preview'>) {
  const [first, ...rest] = preview.split('\n')
  const shop = first.split(' · ')[0]
  return tags.includes('receipt') && rest.length && shop && title.startsWith(shop) ? rest.join('\n').trimStart() : preview
}

/** What an item shows whether it's a row or a tile. Resting on it fetches the item, so it opens at once. */
export function useItemCard(item: ListItem, onClick: ItemProps['onClick']) {
  const qc = useQueryClient()
  const hover = useRef<ReturnType<typeof setTimeout>>(undefined)
  const [thumbFailed, setThumbFailed] = useState(false)
  return {
    thumb: thumbFailed ? null : thumbFor(item),
    onThumbError: () => setThumbFailed(true),
    body: item.snippet || item.summary || withoutHeading(item),
    button: {
      onClick: (e: React.MouseEvent) => onClick(e, item.id),
      onPointerEnter: () => {
        hover.current = setTimeout(() => prefetchItem(qc, item.id), 60)
      },
      onPointerLeave: () => clearTimeout(hover.current),
    },
  }
}

// Memoised with a stable onClick, so typing in the search box doesn't re-render every row.
export const Row = memo(function Row({
  item,
  active,
  selected,
  onClick,
  onTrash,
  query,
  shared,
}: ItemProps & {
  /** Offered by swiping the row left on a touch screen. */
  onTrash?: (id: string) => void
}) {
  const { thumb, onThumbError, body, button } = useItemCard(item, onClick)
  const tags = item.tags.filter((t) => !shared?.tags?.includes(t))
  return (
    // Rows out of sight on a phone aren't laid out until they're near, so a long list opens quickly.
    <Swipe
      dataRow={item.id}
      wrapperClassName="max-md:[contain-intrinsic-size:auto_5rem] max-md:[content-visibility:auto]"
      snooze={onTrash && [{ label: 'Trash', onClick: () => onTrash(item.id) }]}
    >
      <button
        {...button}
        className={clsx(
          'group flex w-full gap-3 rounded-xl border p-3 text-left transition active:bg-panel max-md:rounded-none max-md:border-0 max-md:px-2 max-md:py-3.5',
          active || selected ? 'border-accent/35 bg-panel shadow-card' : 'border-transparent hover:bg-panel/70',
        )}
      >
        {selected !== undefined && (
          <span
            className={clsx(
              'mt-0.5 grid size-4.5 shrink-0 place-items-center rounded border transition',
              selected ? 'border-accent bg-accent text-white' : 'border-faint',
            )}
          >
            {selected && <Check size={11} strokeWidth={3} />}
          </span>
        )}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            {telling(item) && <ItemGlyph item={item} size={13} className="shrink-0 text-faint" />}
            <span className="truncate text-[0.9375rem] font-medium md:text-sm">
              {item.title ? <Highlight text={item.title} query={query} /> : 'Untitled'}
            </span>
            {item.pinned && <Pin size={11} className="shrink-0 -rotate-12 fill-accent text-accent" />}
            {item.match === 'meaning' && <Sparkles size={11} className="shrink-0 text-accent" aria-label="Related in meaning" />}
          </div>
          <p className="mt-1 line-clamp-2 text-sm leading-snug text-muted md:text-[0.8125rem]">
            {item.status === 'processing' ? (
              <span className="flex items-center gap-1.5 text-faint">
                <span aria-hidden className="grid size-3 shrink-0 place-items-center">
                  <span className="size-1.5 rounded-full bg-accent" />
                </span>
                Reading…
              </span>
            ) : item.status === 'failed' ? (
              <span className="flex items-center gap-1.5 text-danger">
                <AlertCircle size={12} /> Couldn’t read
              </span>
            ) : body ? (
              <Snippet text={body} />
            ) : (
              <span className="text-faint">{noTextLabel(item)}</span>
            )}
          </p>
          <div className="mt-2 flex items-center gap-2 text-xs text-faint md:text-2xs">
            <span>{smartDate(item.updated_at)}</span>
            {item.notebook_name && !shared?.notebook && <span className="-ml-1 truncate">· {item.notebook_name}</span>}
            {item.drive && <span className="-ml-1 shrink-0">· Drive</span>}
            {item.email && (
              <span className="-ml-1 truncate">· {item.email.from || 'Email'}</span>
            )}
            {tags.slice(0, 2).map((t) => (
              <span key={t} className="flex items-center rounded bg-raised px-1 text-muted">
                <Hash size={9} />
                {t}
              </span>
            ))}
          </div>
        </div>
        {thumb && (
          <img
            src={thumb}
            alt=""
            loading="lazy"
            onError={onThumbError}
            className="size-14 shrink-0 rounded-lg border border-line bg-white object-cover object-top"
          />
        )}
      </button>
    </Swipe>
  )
})

/**
 * An item as an icon: a picture of it (its thumbnail, or the start of its text), then its title and date. As a `photo`,
 * for things known by how they look (recipes), the picture is the card and only the title sits under it.
 */
export const Tile = memo(function Tile({
  item,
  active,
  selected,
  onClick,
  query,
  shared,
  photo,
  stepped,
}: ItemProps & { photo?: boolean; /** Moved through with the arrows, before one is opened. */ stepped?: boolean }) {
  const { thumb, onThumbError, body, button } = useItemCard(item, onClick)
  return (
    <li data-item-row={item.id}>
      <button
        {...button}
        {...(stepped && row({}, item.id))}
        className={clsx(
          'row-card group flex w-full flex-col overflow-hidden border text-left transition',
          photo ? 'rounded-2xl bg-bg md:bg-panel' : 'rounded-xl bg-panel',
          active || selected
            ? 'border-accent/35 shadow-card'
            : photo
              ? 'border-transparent shadow-card hover:shadow-lift'
              : 'border-line/70 hover:border-line hover:shadow-card',
        )}
      >
        <div className={clsx('relative aspect-[4/3] w-full overflow-hidden bg-bg', !photo && 'border-b border-line/60')}>
          {thumb ? (
            <img
              src={thumb}
              alt=""
              loading="lazy"
              onError={onThumbError}
              className={clsx('size-full bg-white object-cover', !photo && 'object-top')}
            />
          ) : item.status === 'processing' ? (
            <span className="grid size-full place-items-center text-xs text-faint">Reading…</span>
          ) : body ? (
            <p className="line-clamp-6 px-3 pt-2.5 text-[0.6875rem] leading-snug text-muted">
              <Snippet text={body} />
            </p>
          ) : (
            <span className="grid size-full place-items-center">
              <ItemGlyph item={item} size={32} className="text-faint" />
            </span>
          )}
          {selected !== undefined && (
            <span
              className={clsx(
                'absolute top-2 left-2 grid size-5 place-items-center rounded border shadow-sm transition',
                selected ? 'border-accent bg-accent text-white' : 'border-faint bg-panel',
              )}
            >
              {selected && <Check size={12} strokeWidth={3} />}
            </span>
          )}
          {item.pinned && <Pin size={12} className="absolute top-2 right-2 -rotate-12 fill-accent text-accent" />}
        </div>
        <div className={clsx('min-w-0 pt-2 pb-2.5', photo ? 'px-3' : 'px-2.5')}>
          <div className="flex items-center gap-1.5">
            {telling(item) && <ItemGlyph item={item} size={12} className="shrink-0 text-faint" />}
            <span className={clsx('text-sm font-medium', photo ? 'line-clamp-2 min-h-10 leading-5' : 'truncate')}>
              {item.title ? <Highlight text={item.title} query={query} /> : 'Untitled'}
            </span>
            {item.match === 'meaning' && <Sparkles size={11} className="shrink-0 text-accent" aria-label="Related in meaning" />}
          </div>
          {(!photo || item.status === 'failed') && (
            <div className="mt-1 flex items-center gap-1 text-2xs text-faint">
              {item.status === 'failed' ? (
                <span className="flex items-center gap-1 text-danger">
                  <AlertCircle size={10} /> Couldn’t read
                </span>
              ) : (
                <span className="shrink-0">{smartDate(item.updated_at)}</span>
              )}
              {item.notebook_name && !shared?.notebook && <span className="truncate">· {item.notebook_name}</span>}
            </div>
          )}
        </div>
      </button>
    </li>
  )
})
