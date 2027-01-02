import clsx from 'clsx'
import { format, isToday, isYesterday, startOfToday } from 'date-fns'
import { Check, Pin } from 'lucide-react'
import { memo } from 'react'
import type { ReceiptSlip as Slip } from '../../api'
import { Highlight, Snippet } from '../../lib/format'
import { row } from '../../lib/rows'
import { saysYear } from '../../lib/year'
import { when } from '../receipt/draft'
import { Swipe } from '../Swipe'
import { useItemCard, type ItemProps } from './ItemRow'

function dayOf(iso: string): string {
  const d = when(iso)
  if (!d) return ''
  if (isToday(d)) return 'Today'
  if (isYesterday(d)) return 'Yesterday'
  return format(d, saysYear(d) ? 'd MMM yyyy' : 'd MMM')
}

/** The receipt's name: its shop, unless it was given a name of its own. */
export const nameOf = (title: string, { shop, total }: Slip) => {
  const auto = [shop || 'Receipt', total].filter(Boolean).join(' · ')
  return title === auto ? shop || 'Receipt' : title || shop || 'Receipt'
}

/** What there's still time for: taking it back, and its warranty. */
export function stillTo({ return_by, warranty_until }: Slip): string[] {
  const from = startOfToday()
  return [
    ['Return by', return_by],
    ['Warranty until', warranty_until],
  ].flatMap(([label, iso]) => {
    const d = when(iso)
    return d && d >= from ? [`${label} ${dayOf(iso).replace('Today', 'today')}`] : []
  })
}

/**
 * A receipt in a list, drawn as one: a slip of paper torn off at the foot, with what was bought and the total. `small` is
 * for the icon view, where the day goes under the name.
 */
export default memo(function ReceiptSlip({
  item,
  receipt,
  active,
  selected,
  onClick,
  onTrash,
  query,
  small,
  stepped,
}: Omit<ItemProps, 'shared'> & {
  receipt: Slip
  /** Offered by swiping it left on a touch screen. */
  onTrash?: (id: string) => void
  small?: boolean
  /** Moved through with the arrows, before one is opened. */
  stepped?: boolean
}) {
  const { button } = useItemCard(item, onClick)
  const name = nameOf(item.title, receipt)
  const day = dayOf(receipt.day)
  const dates = stillTo(receipt)
  const slip = (
    <button
      {...button}
      {...(stepped && row({}, item.id))}
      data-picked={active || selected || undefined}
      className="receipt-slip block w-full px-3.5 pt-3 pb-2 text-left"
    >
      <span className={clsx('flex gap-x-2.5', small ? 'flex-col' : 'items-baseline')}>
        <span className="flex min-w-0 flex-1 items-center gap-1.5">
          {selected !== undefined && (
            <span
              className={clsx(
                'grid size-4.5 shrink-0 place-items-center rounded border transition',
                selected ? 'border-accent bg-accent text-white' : 'border-faint',
              )}
            >
              {selected && <Check size={11} strokeWidth={3} />}
            </span>
          )}
          <span className="truncate text-[0.9375rem] font-medium md:text-sm">
            <Highlight text={name} query={query} />
          </span>
          {item.pinned && <Pin size={11} className="shrink-0 -rotate-12 fill-accent text-accent" />}
        </span>
        {day && <span className="shrink-0 text-xs text-faint md:text-2xs">{day}</span>}
      </span>
      {receipt.shop && !name.includes(receipt.shop) && (
        <span className="block truncate text-[0.8125rem] text-muted md:text-xs">{receipt.shop}</span>
      )}

      {/* In a search, the words it was found by, which can be further down than the first few things bought. */}
      {item.snippet ? (
        <span className="mt-1.5 line-clamp-2 text-sm leading-snug text-muted md:text-[0.8125rem]">
          <Snippet text={item.snippet} />
        </span>
      ) : (
        receipt.lines.length > 0 && (
          <span className="mt-1.5 block space-y-0.5 text-sm text-muted md:text-[0.8125rem]">
            {receipt.lines.map((line, i) => (
              <span key={i} className="flex items-baseline gap-1.5">
                <span className="truncate">{line.what}</span>
                {line.price && (
                  <>
                    <span aria-hidden className="receipt-dots min-w-2 flex-1" />
                    <span className="shrink-0 tabular-nums">{line.price}</span>
                  </>
                )}
              </span>
            ))}
            {receipt.more > 0 && <span className="block text-xs text-faint">and {receipt.more} more</span>}
          </span>
        )
      )}

      <span className="receipt-rule mt-2 flex items-baseline justify-between gap-2 pt-1.5 text-[0.9375rem] font-semibold md:text-sm">
        <span>Total</span>
        <span className="tabular-nums">{receipt.total || '–'}</span>
      </span>
      {dates.map((text) => (
        <span key={text} className="mt-0.5 block text-xs text-accent md:text-2xs">
          {text}
        </span>
      ))}
    </button>
  )
  if (small) return <li data-item-row={item.id}>{slip}</li>
  return (
    <Swipe
      dataRow={item.id}
      wrapperClassName="rounded-none! max-md:[contain-intrinsic-size:auto_8rem] max-md:[content-visibility:auto]"
      snooze={onTrash && [{ label: 'Trash', onClick: () => onTrash(item.id) }]}
    >
      {slip}
    </Swipe>
  )
})
