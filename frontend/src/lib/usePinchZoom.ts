import { useEffect } from 'react'
import { listenThroughFrames } from './frames'

const MAX = 5
/** What a double tap zooms to. */
const DOUBLE_TAP = 2.5
// Let go this close to full size and it goes back to it.
const SNAP = 1.1
const TAP_MS = 250
const DOUBLE_TAP_MS = 300
const TAP_SLOP = 12
const GLIDE_MS = 240

/**
 * Pinch to zoom what's in a scroll container, up to five times, and double tap to zoom in and back out. Zoomed in,
 * one finger moves around by the container's own scrolling. Touch only. The Android app's web view has no zoom of
 * its own, and a browser's would zoom the whole app.
 *
 * `content` must be the only child of a plain element inside `scroller`, which is given the zoomed size to scroll
 * over. The content keeps its width, so nothing in it is laid out again. Turning `enabled` off returns to full size.
 */
export function usePinchZoom(scroller: HTMLElement | null, content: HTMLElement | null, enabled: boolean) {
  useEffect(() => {
    const sizer = content?.parentElement
    if (!scroller || !content || !sizer || !enabled) return
    let zoom = 1
    let frame = 0
    let pinch: { apart: number; zoom: number; x: number; y: number; at: Point; screenX: number; screenY: number } | null = null
    let down: { x: number; y: number; t: number } | null = null
    let tapped: { x: number; y: number; t: number } | null = null

    const size = () => {
      if (zoom === 1) return
      sizer.style.width = `${content.offsetWidth * zoom}px`
      sizer.style.height = `${content.offsetHeight * zoom}px`
    }
    const reset = () => {
      zoom = 1
      content.style.width = content.style.transform = content.style.transformOrigin = ''
      sizer.style.width = sizer.style.height = ''
      scroller.removeAttribute('data-zoomed')
    }
    /** Zooms so that `at`, a point of the content at full size, shows at `x`, `y` on the page. */
    const apply = (next: number, at: Point, x: number, y: number) => {
      if (zoom === 1 && next !== 1) {
        // Held at its width, which would otherwise follow the sizer's.
        content.style.width = `${content.offsetWidth}px`
        content.style.transformOrigin = '0 0'
        scroller.setAttribute('data-zoomed', '')
      }
      zoom = next
      if (zoom === 1) reset()
      else {
        content.style.transform = `scale(${zoom})`
        size()
      }
      const box = content.getBoundingClientRect()
      scroller.scrollLeft += box.left + at.x * zoom - x
      scroller.scrollTop += box.top + at.y * zoom - y
    }
    const pointAt = (x: number, y: number): Point => {
      const box = content.getBoundingClientRect()
      return { x: (x - box.left) / zoom, y: (y - box.top) / zoom }
    }
    const glide = (to: number, x: number, y: number) => {
      cancelAnimationFrame(frame)
      const from = zoom
      const at = pointAt(x, y)
      const began = performance.now()
      const step = (now: number) => {
        const t = Math.min(1, Math.max(0, (now - began) / GLIDE_MS))
        apply(t === 1 ? to : from + (to - from) * (1 - (1 - t) ** 3), at, x, y)
        if (t < 1) frame = requestAnimationFrame(step)
      }
      frame = requestAnimationFrame(step)
    }

    /** Where a touch is on the page. In a frame, it's counted from the frame, at the frame's own scale. */
    const onPage = (t: Touch) => {
      const holder = (t.target as Node).ownerDocument?.defaultView?.frameElement as HTMLElement | null | undefined
      if (!holder) return { x: t.clientX, y: t.clientY }
      const box = holder.getBoundingClientRect()
      const scale = box.width / (holder.offsetWidth || 1)
      return { x: box.left + t.clientX * scale, y: box.top + t.clientY * scale }
    }
    // Distances are measured on the screen, since positions in a frame move as it is zoomed.
    const apart = (a: Touch, b: Touch) => Math.hypot(a.screenX - b.screenX, a.screenY - b.screenY)

    const touchstart = (e: TouchEvent) => {
      cancelAnimationFrame(frame)
      if (e.touches.length === 1) {
        const t = e.touches[0]
        down = { x: t.screenX, y: t.screenY, t: e.timeStamp }
        return
      }
      down = tapped = pinch = null
      if (e.touches.length !== 2) return
      // Keeps a browser from zooming the whole app as well.
      if (e.cancelable) e.preventDefault()
      const [a, b] = [e.touches[0], e.touches[1]]
      const [pa, pb] = [onPage(a), onPage(b)]
      const x = (pa.x + pb.x) / 2
      const y = (pa.y + pb.y) / 2
      pinch = {
        apart: Math.max(1, apart(a, b)), zoom, x, y, at: pointAt(x, y),
        screenX: (a.screenX + b.screenX) / 2, screenY: (a.screenY + b.screenY) / 2,
      }
    }
    const touchmove = (e: TouchEvent) => {
      if (!pinch || e.touches.length !== 2) return
      if (e.cancelable) e.preventDefault()
      const [a, b] = [e.touches[0], e.touches[1]]
      const next = Math.min(MAX, Math.max(1, (pinch.zoom * apart(a, b)) / pinch.apart))
      const x = pinch.x + (a.screenX + b.screenX) / 2 - pinch.screenX
      const y = pinch.y + (a.screenY + b.screenY) / 2 - pinch.screenY
      apply(next, pinch.at, x, y)
    }
    const touchend = (e: TouchEvent) => {
      if (pinch) {
        const { x, y } = pinch
        pinch = null
        if (zoom > 1 && zoom < SNAP) glide(1, x, y)
        return
      }
      const t = e.changedTouches[0]
      const tap = down && e.timeStamp - down.t < TAP_MS && Math.hypot(t.screenX - down.x, t.screenY - down.y) < TAP_SLOP
      down = null
      // Two quick taps on a link or button are taps on it.
      if (!tap || (t.target as Element).closest?.('a, button, input, textarea, select, label')) {
        tapped = null
        return
      }
      if (tapped && e.timeStamp - tapped.t < DOUBLE_TAP_MS && Math.hypot(t.screenX - tapped.x, t.screenY - tapped.y) < TAP_SLOP * 3) {
        tapped = null
        // Without this the browser would select the word under the finger.
        if (e.cancelable) e.preventDefault()
        const { x, y } = onPage(t)
        glide(zoom > 1 ? 1 : DOUBLE_TAP, x, y)
      } else tapped = { x: t.screenX, y: t.screenY, t: e.timeStamp }
    }
    const touchcancel = () => {
      pinch = down = tapped = null
    }

    const stop = listenThroughFrames(scroller, { touchstart, touchmove, touchend, touchcancel })
    // Pictures still arriving, or a message unfolded, make the content taller.
    const watch = new ResizeObserver(size)
    watch.observe(content)
    return () => {
      stop()
      watch.disconnect()
      cancelAnimationFrame(frame)
      reset()
    }
  }, [scroller, content, enabled])
}

type Point = { x: number; y: number }
