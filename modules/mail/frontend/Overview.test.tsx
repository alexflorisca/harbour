// @vitest-environment happy-dom
import { cleanup, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, expect, it } from 'vitest'
import type { Inbox, Thread } from './api'
import { Overview } from './Overview'

afterEach(cleanup)

const show = (texts: string[], rest: string, inbox: Partial<Inbox> = { important: [{} as Thread] }, by: 'claude' | 'harbour' = 'claude') =>
  render(
    <MemoryRouter>
      <Overview
        v={{
          granted: true,
          can_act: true,
          ...inbox,
          summary: { points: texts.map((text, i) => ({ text, thread_id: `t${i}` })), rest, by },
        }}
        onClear={() => {}}
      />
    </MemoryRouter>,
  )

it('says one or two things as sentences, each opening its email', () => {
  show(['Sam asks about Friday', 'Can Ola visit?'], 'Also newsletters')
  expect(screen.getByRole('paragraph').textContent).toBe('Sam asks about Friday. Can Ola visit? Also newsletters.')
  expect(screen.getByRole('link', { name: 'Can Ola visit?' }).getAttribute('href')).toBe('/?open=t1')
})

it('lists three or more', () => {
  show(['One', 'Two', 'Three'], 'Also newsletters')
  expect(screen.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['One', 'Two', 'Three'])
  screen.getByText('Also newsletters.')
})

it('says so when everything is read, and says nothing before any mail has been read in', () => {
  show([], '')
  screen.getByText('You’re up to date.')
  cleanup()
  expect(show([], '', {}).container.innerHTML).toBe('')
})

it('says only that a clear inbox is clear, over an empty letterbox', () => {
  const { container } = show([], '', { refreshed_at: 'now' })
  expect(screen.getByRole('paragraph').textContent).toBe('Inbox clear. Nothing from the last month.')
  expect(container.querySelector('[data-letters]')?.getAttribute('data-letters')).toBe('0')
})

it('keeps letters in the box while older read mail is left', () => {
  const { container } = show([], '', {
    refreshed_at: 'now',
    dealt_with: { threads: 0, important: 0, new: 0, feed: 0, promo: 0, paper: 0, older: 7 },
  })
  expect(screen.getByRole('paragraph').textContent).toBe('Nothing from the last month.')
  expect(container.querySelector('[data-letters]')?.getAttribute('data-letters')).toBe('3')
  screen.getByRole('button', { name: 'Archive older read mail' })
})

it('doesn’t call the inbox clear while mail is still being read in', () => {
  show([], '', { refreshed_at: 'now', pending: 4 })
  screen.getByText('Reading in 4 more emails…')
  expect(screen.queryByText(/Inbox clear/)).toBeNull()
})

it('says only who wrote when the AI hasn’t read it, since the list has their subjects', () => {
  const threads = [
    { id: 't0', sender: 'Sam Okafor', at: '2026-12-22T10:00:00' },
    { id: 't1', sender: 'Mum', at: '2026-12-22T09:00:00' },
  ] as Thread[]
  show(['Sam Okafor: Friday viewing', 'Mum: Lunch'], 'Also newsletters', { important: threads }, 'harbour')
  expect(screen.getByRole('paragraph').textContent).toBe('Sam Okafor and Mum wrote. Also newsletters.')
})
