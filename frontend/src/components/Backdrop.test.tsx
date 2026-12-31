// @vitest-environment happy-dom
import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { CalendarEvent } from '../api'
import { moored } from '../pages/home/Harbour'
import { Backdrop, useBackdrop, type View } from './Backdrop'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

function Page() {
  const { ref, main, wide } = useBackdrop()
  return <main ref={ref}>{wide ? <Backdrop main={main}>{(v) => <i>{`${v.side} ${v.right} ${v.horizon}`}</i>}</Backdrop> : 'strip'}</main>
}

const at = (width: number, height = 900) => {
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(width)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(height)
  return render(<Page />).container.textContent
}

it('stands at the sides where both have room, and across the top where not', () => {
  expect(at(72 * 16)).toBe(`${13 * 16} ${59 * 16} 720`)
  cleanup()
  // The Mac app's window as it first opens: 1280 pixels, less the open sidebar.
  expect(at(1280 - 240)).toBe('152 888 720')
  cleanup()
  // The middle gives way a little, and then the picture moves up.
  expect(at(43 * 16 + 280)).toBe(`140 ${140 + 43 * 16} 720`)
  cleanup()
  const w = 43 * 16 + 279
  expect(at(w)).toBe(`${w * 0.46} ${w * 0.54} 176`)
})

it.each([16, 22])('is there at every width from a tablet up, with text at %i pixels', (text) => {
  document.documentElement.style.fontSize = `${text}px`
  for (let w = 480; w <= 3840; w += 40) {
    expect(at(w)).not.toBe('strip')
    cleanup()
  }
  document.documentElement.style.fontSize = ''
})

it('leaves phones as they are, also on their side', () => {
  expect(at(900, 400)).toBe('strip')
  cleanup()
  vi.spyOn(window, 'innerWidth', 'get').mockReturnValue(600)
  expect(at(600)).toBe('strip')
})

it('marks the page with where the picture stands, for the middle to follow', () => {
  at(1200)
  expect(document.querySelector('main')?.dataset.backdrop).toBe('sides')
  cleanup()
  at(700)
  expect(document.querySelector('main')?.dataset.backdrop).toBe('top')
  cleanup()
  at(400)
  expect(document.querySelector('main')?.dataset.backdrop).toBeUndefined()
})

const event = (time: string) => ({ id: time, start: `2026-05-04T${time}:00`, end: `2026-05-04T${time}:00` }) as CalendarEvent

it.each([80, 120, 152, 208, 420])('keeps boats out of the middle and off each other, with %i pixels at the sides', (side) => {
  const v: View = { w: side * 2 + 736, h: 900, side, right: side + 736, horizon: 720, grow: 1 }
  const boats = moored(['06:00', '13:55', '14:00', '20:00', '20:05', '20:10', '21:45'].map(event), v)
  // The morning is on the left and the rest of the day on the right.
  for (const b of boats) expect(b.x < side).toBe(b.event.id < '14:00')
  expect(boats.length).toBeGreaterThanOrEqual(4)
  for (const { x } of boats) expect(x < side ? [x >= 22, x <= side - 22] : [x >= v.right + 22, x <= v.w - 22]).toEqual([true, true])
  for (const a of boats) for (const b of boats) if (a !== b && a.y === b.y) expect(Math.abs(a.x - b.x)).toBeGreaterThanOrEqual(48)
})

it('keeps boats in one row across a band, clear of each other', () => {
  const v: View = { w: 712, h: 900, side: 327, right: 385, horizon: 236, grow: 0.85, top: true }
  const boats = moored(['06:00', '13:55', '14:00', '20:00', '20:05', '20:10', '21:45'].map(event), v)
  expect(boats.length).toBeGreaterThanOrEqual(4)
  for (const b of boats) expect([b.y, b.x >= 22, b.x <= v.w - 22]).toEqual([236, true, true])
  boats.slice(1).forEach((b, i) => expect(b.x - boats[i].x).toBeGreaterThanOrEqual(48))
})
