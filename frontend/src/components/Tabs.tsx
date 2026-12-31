import clsx from 'clsx'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { alongLine } from '../lib/rows'

/**
 * Where each set of tabs last left its thumb. Tabs that switch pages (Tidy up, Recipes and Meal plan) are a new
 * control on every page, so without this the thumb would appear in place instead of sliding over from the old tab.
 */
const lastThumb = new Map<string, { x: number; w: number; at: number }>()
/** Only a switch made just now slides; coming back to a page later shows its tab in place. */
const CARRY_MS = 1500

/**
 * A segmented control: equal segments on a filled track, with the selected one marked by a raised thumb that
 * slides between segments.
 */
export default function Tabs<K extends string>({
  tabs,
  current,
  label,
  large,
}: {
  tabs: { key: K; label: string; icon?: ReactNode; go: () => void }[]
  current: K
  label?: string
  /** Taller, in the text size around it, for tapping while cooking. */
  large?: boolean
}) {
  const track = useRef<HTMLDivElement>(null)
  const [thumb, setThumb] = useState<{ x: number; w: number; moved: boolean } | null>(null)
  const set = tabs.map((t) => t.key).join()
  const mounted = useRef(false)

  useLayoutEffect(() => {
    const el = track.current
    if (!el) return
    let frame = 0
    const measure = () => {
      const on = el.querySelector<HTMLElement>('[aria-selected="true"]')
      if (!on) return setThumb(null)
      const next = { x: on.offsetLeft, w: on.offsetWidth }
      // On a narrow screen the tabs scroll sideways; one opened by a link may be out of sight, so bring it in.
      // Set directly rather than with scrollIntoView, which would scroll the page too.
      if (next.x < el.scrollLeft || next.x + next.w > el.scrollLeft + el.clientWidth) el.scrollLeft = next.x - (el.clientWidth - next.w) / 2
      lastThumb.set(set, { ...next, at: 0 })
      // The first placement jumps; only later moves slide.
      setThumb((t) => ({ ...next, moved: t !== null }))
    }
    const from = lastThumb.get(set)
    if (!mounted.current && from && Date.now() - from.at < CARRY_MS) {
      // Freshly mounted after another page's tabs: start where they were, then slide on the next frame.
      setThumb({ x: from.x, w: from.w, moved: false })
      frame = requestAnimationFrame(() => (frame = requestAnimationFrame(measure)))
    } else {
      measure()
    }
    mounted.current = true
    // The observer's first call comes straight away; only later size changes need a new measure.
    let first = true
    const ro = new ResizeObserver(() => {
      if (first) return void (first = false)
      measure()
    })
    ro.observe(el)
    return () => {
      cancelAnimationFrame(frame)
      ro.disconnect()
      // Stamped as the tabs go, so the next page's tabs know the switch is fresh.
      const left = lastThumb.get(set)
      if (left) left.at = Date.now()
    }
  }, [current, set])

  return (
    <div
      ref={track}
      role="tablist"
      onKeyDown={(e) => alongLine(e, (tab) => tab.click())}
      aria-label={label}
      className="fade-ends relative isolate flex gap-0.5 overflow-x-auto rounded-xl bg-raised p-1 [scrollbar-width:none]"
    >
      {/* While it slides the thumb may get its own compositing layer; the explicit z-order keeps labels above it. */}
      {thumb && (
        <span
          aria-hidden
          className={clsx(
            'absolute top-1 bottom-1 left-0 z-0 rounded-lg bg-panel shadow-card',
            thumb.moved && 'transition-[translate,width] duration-500 ease-sheet',
          )}
          style={{ translate: `${thumb.x}px`, width: thumb.w }}
        />
      )}
      {tabs.map((t) => (
        <button
          key={t.key}
          type="button"
          role="tab"
          aria-selected={current === t.key}
          onClick={() => {
            if (current === t.key) return
            t.go()
          }}
          className={clsx(
            'relative z-10 flex flex-1 shrink-0 items-center justify-center gap-1.5 rounded-lg px-2.5 whitespace-nowrap transition sm:px-3',
            large ? 'py-2.5 text-[0.85em]' : 'py-1.5 text-[0.8125rem] sm:text-sm',
            current === t.key ? 'font-medium text-ink' : 'text-muted hover:text-ink',
          )}
        >
          {t.icon && <span className="hidden sm:block">{t.icon}</span>}
          {t.label}
        </button>
      ))}
    </div>
  )
}
