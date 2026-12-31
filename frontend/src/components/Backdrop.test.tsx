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

it('shows on a small laptop with the sidebar out, even at the largest text', () => {
  document.documentElement.style.fontSize = '22px'
  expect(at(1440 - 15 * 22)).not.toBe('strip')
  document.documentElement.style.fontSize = ''
})

it('draws behind the page only where both sides have room', () => {
  expect(at(72 * 16)).toBe(`${13 * 16} ${59 * 16} 720`)
  cleanup()
  // The Mac app's window as it first opens: 1280 pixels, less the open sidebar.
  expect(at(1280 - 240)).toBe('152 888 720')
  cleanup()
  // The middle gives way a little, and then there's no room.
  expect(at(43 * 16 + 160)).toBe(`80 ${80 + 43 * 16} 720`)
  cleanup()
  expect(at(43 * 16 + 159)).toBe('strip')
  cleanup()
  expect(at(1600, 400)).toBe('strip')
})

const event = (time: string) => ({ id: time, start: `2026-05-04T${time}:00`, end: `2026-05-04T${time}:00` }) as CalendarEvent

it.each([80, 120, 152, 208, 420])('keeps boats out of the middle and off each other, with %i pixels at the sides', (side) => {
  const v: View = { w: side * 2 + 736, h: 900, side, right: side + 736, horizon: 720 }
  const boats = moored(['06:00', '13:55', '14:00', '20:00', '20:05', '20:10', '21:45'].map(event), v)
  // The morning is on the left and the rest of the day on the right.
  for (const b of boats) expect(b.x < side).toBe(b.event.id < '14:00')
  expect(boats.length).toBeGreaterThanOrEqual(4)
  for (const { x } of boats) expect(x < side ? [x >= 22, x <= side - 22] : [x >= v.right + 22, x <= v.w - 22]).toEqual([true, true])
  for (const a of boats) for (const b of boats) if (a !== b && a.y === b.y) expect(Math.abs(a.x - b.x)).toBeGreaterThanOrEqual(48)
})
