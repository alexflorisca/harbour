import clsx from 'clsx'
import { useLayoutEffect, useRef, useState, type ReactNode } from 'react'

/** The middle of the page in rem, as `middle-ground` in index.css has it: it gives up a little of its own edge to leave
 * the sides `SIDES` pixels between them. */
const MIDDLE = 46
const LEAST_MIDDLE = 43
const SIDES = 288
/** The least room at each side that a picture needs, and its least height, in pixels. An ordinary laptop window has them
 * with the sidebar out, at every text size: only the middle grows with the text. */
const LEAST_SIDE = 80
const LEAST_HEIGHT = 480

/** The page as the picture sees it, in pixels: `side` is the room either side of the middle, `right` where the right side
 * starts, and `horizon` how far down the water begins. */
export interface View {
  w: number
  h: number
  side: number
  right: number
  horizon: number
}

/** How big the page is, or null where the sides are too narrow for a picture. */
function measure(main: HTMLElement) {
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
  const { offsetWidth: w, offsetHeight: h } = main
  const middle = Math.min(MIDDLE * rem, Math.max(LEAST_MIDDLE * rem, w - SIDES))
  const side = (w - middle) / 2
  return side >= LEAST_SIDE && h >= LEAST_HEIGHT ? { w, h, side, right: w - side } : null
}

/** Calls `onSize` at once and each time the page changes size. */
function watch(main: HTMLElement | null, onSize: (main: HTMLElement) => void) {
  if (!main) return
  onSize(main)
  if (typeof ResizeObserver === 'undefined') return
  const seen = new ResizeObserver(() => onSize(main))
  seen.observe(main)
  return () => seen.disconnect()
}

function useView(main: HTMLElement | null, horizon: number): View | null {
  const [size, setSize] = useState<ReturnType<typeof measure>>(null)
  useLayoutEffect(() => watch(main, (el) => setSize(measure(el))), [main])
  return size && { ...size, horizon: Math.round(size.h * horizon) }
}

/**
 * Whether a page has room for its picture behind it: `ref` goes on its `main`. It's the page's own width that counts, as
 * the sidebar or a page beside it may take some of the window. Where there's no room, the page has its strip instead.
 */
export function useBackdrop() {
  const [main, ref] = useState<HTMLElement | null>(null)
  const [wide, setWide] = useState(false)
  useLayoutEffect(() => watch(main, (el) => setWide(!!measure(el))), [main])
  return { ref, main, wide }
}

/** What a page's `main` needs for a picture behind it. */
export const OVER_BACKDROP = 'relative overflow-clip bg-bg'

const HORIZON = 0.8

/**
 * A harbour that fills the page behind everything, on a wide window. It's the first thing in `main`. The middle stands on
 * a ground of its own (`Middle`), so a picture keeps to the sides. `behind` stands behind the water and `children` in
 * front; both get the sizes to draw to. How strong it is, is one value in index.css (`--backdrop`).
 */
export function Backdrop({
  main,
  horizon = HORIZON,
  hills,
  sun,
  night,
  behind,
  water,
  children,
}: {
  main: HTMLElement | null
  /** How far down the page the water begins, from 0 to 1. */
  horizon?: number
  /** Any number: which line of hills stands at the horizon. None without it. */
  hills?: number
  /** Where the sun is, and with it the light on the water. */
  sun?: (v: View) => { x: number; y?: number; size?: number }
  night?: boolean
  behind?: (v: View) => ReactNode
  /** In place of the still water. */
  water?: (v: View) => ReactNode
  children?: (v: View) => ReactNode
}) {
  const v = useView(main, horizon)
  if (!v) return null
  const at = sun?.(v)
  const size = Math.min(at?.size ?? 68, v.side * 0.55)
  return (
    <div
      className={clsx('harbour backdrop pointer-events-none absolute inset-0 animate-fade overflow-hidden', night && 'backdrop-night')}
      aria-hidden
    >
      {/* Goes a little under the water, which may have waves. */}
      <div className="backdrop-sky absolute inset-x-0 top-0" style={{ height: v.horizon + (water ? 14 : 0) }} />
      {at && (
        <div
          className="harbour-sun absolute rounded-full opacity-60"
          style={{ width: size, height: size, left: at.x - size / 2, top: (at.y ?? v.horizon - 74) - size / 2 }}
        />
      )}
      {behind?.(v)}
      {hills !== undefined && (
        <Drawing>
          <path className="backdrop-hills" d={hillside(v, hills)} />
        </Drawing>
      )}
      {water ? water(v) : <div className="backdrop-sea absolute inset-x-0 bottom-0" style={{ top: v.horizon }} />}
      <div className="absolute inset-0 opacity-70">
        {at && <Glints x={at.x} y={v.horizon} />}
        {children?.(v)}
      </div>
    </div>
  )
}

/** A line of low hills across the page. */
function hillside({ w, horizon }: View, seed: number) {
  const y = horizon + 1
  const line = Array.from({ length: 49 }, (_, i) => {
    const u = i / 48
    const height = 0.5 + 0.32 * Math.sin(u * 7.2 + seed) + 0.18 * Math.sin(u * 13 + seed * 2.3)
    return `L${(w * u).toFixed(1)} ${(y - 70 * height).toFixed(1)}`
  })
  return `M0 ${y}${line.join('')}L${w} ${y}Z`
}

/** Room to draw in, as big as the page. */
export function Drawing({ children }: { children: ReactNode }) {
  return <svg className="absolute inset-0 size-full overflow-visible">{children}</svg>
}

/** The sun or moon on the water: a few short lines beneath it. */
export function Glints({ x, y }: { x: number; y: number }) {
  return [48, 28, 62, 36].map((width, i) => (
    <div
      key={i}
      className="harbour-glint absolute h-[3px] rounded-full"
      style={{ width, left: x - width / 2 + [0, 11, -6, 7][i], top: y + 17 * (i + 1), opacity: 0.5 - i * 0.1 }}
    />
  ))
}

/** How far below the horizon the top of a quay is. */
export const QUAY = 42

/** A quay out from one edge of the page, for a subject to stand on. */
export function Quay({ v, on }: { v: View; on: 'left' | 'right' }) {
  const y = v.horizon + QUAY
  const short = Math.min(40, v.side * 0.12)
  const [from, to] = on === 'left' ? [0, v.side - short] : [v.right + short, v.w]
  const posts = []
  for (let along = 45; along < to - from; along += 225) posts.push(on === 'left' ? to - along - 14 : from + along)
  return (
    <>
      {posts.map((x) => (
        <path key={x} className="harbour-near" d={`M${x} ${y}h14v69h-14Z`} />
      ))}
      <path className="harbour-tower" d={`M${from} ${y}H${to}v10.5H${from}Z`} />
    </>
  )
}

/** The ground the middle of the page stands on, straight before what scrolls: that goes over it, and starts where it does. */
export function Middle({ home }: { home?: boolean }) {
  return (
    <div className={clsx('relative shrink-0', home ? 'h-6' : 'h-1')} aria-hidden>
      <div className="middle-ground absolute top-full left-1/2 h-dvh -translate-x-1/2 rounded-t-3xl" />
    </div>
  )
}

/**
 * Boats at the sides of the page that can be tapped, first inside what scrolls: they stay where they are while the rest
 * moves, and a wheel over them still scrolls the page. Sizes are the whole page's, as in `Backdrop`.
 */
export function Afloat({ main, children, ...rest }: { main: HTMLElement | null; children: (v: View) => ReactNode; 'aria-label'?: string }) {
  const v = useView(main, HORIZON)
  const ref = useRef<HTMLElement>(null)
  const [down, setDown] = useState(0)
  useLayoutEffect(() => setDown(ref.current?.parentElement?.offsetTop ?? 0), [v?.w, v?.h])
  if (!v) return null
  return (
    <nav ref={ref} className="harbour sticky top-0 z-[1] h-0 animate-fade" {...rest}>
      <div className="absolute inset-x-0" style={{ top: -down }}>
        {children(v)}
      </div>
    </nav>
  )
}
