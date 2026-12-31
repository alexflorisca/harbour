// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { Item } from '../../api'
import { TitleInput } from './Title'

afterEach(cleanup)

const note = (title: string) => ({ id: 'n1', kind: 'note', title }) as Item
const box = () => screen.getByLabelText<HTMLTextAreaElement>('Title')

it('shows a title that arrives while the cursor is waiting in the empty field', () => {
  const { rerender } = render(<TitleInput item={note('')} onSave={() => undefined} />)
  act(() => box().focus())
  rerender(<TitleInput item={note('Boat jobs')} onSave={() => undefined} />)
  expect(box().value).toBe('Boat jobs')
})

it('leaves a title being typed alone, and saves it once when the app is put away', () => {
  const onSave = vi.fn()
  const { rerender, unmount } = render(<TitleInput item={note('')} onSave={onSave} />)
  fireEvent.change(box(), { target: { value: 'Boat jobs' } })
  rerender(<TitleInput item={note('Named by itself')} onSave={onSave} />)
  expect(box().value).toBe('Boat jobs')
  act(() => void window.dispatchEvent(new Event('pagehide')))
  unmount()
  expect(onSave.mock.calls).toEqual([['Boat jobs']])
})
