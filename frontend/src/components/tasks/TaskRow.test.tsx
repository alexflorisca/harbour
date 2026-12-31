// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { toast, Toaster } from 'sonner'
import { api, type Task } from '../../api'
import { setOpener } from '../../lib/openLink'
import { later, page } from '../../testing/hooks'
import { TaskRow } from './TaskRow'

const task = (id: string, more: Partial<Task> = {}) =>
  ({
    id,
    text: id,
    due: null,
    repeat: null,
    list: null,
    priority: 0,
    done: false,
    parent_id: null,
    item_id: null,
    item_title: null,
    ...more,
  }) as Task

afterEach(() => {
  // Notifications outlive the page they were shown on.
  toast.dismiss()
  cleanup()
  vi.restoreAllMocks()
})

// Where the shell was asked to open something over the page.
let asked = ''
beforeEach(() => {
  asked = ''
  setOpener((href) => {
    asked = href
    return true
  })
})
const at = () => asked

function show(t: Task, subtasks: Task[] = []) {
  render(
    <>
      <ul>
        <TaskRow task={t} subtasks={subtasks} />
      </ul>
      <Toaster />
    </>,
    { wrapper: page().wrapper },
  )
}

it('brings a deleted task back with its subtasks and what was set on it', async () => {
  vi.spyOn(api, 'deleteTask').mockResolvedValue(undefined as never)
  const add = vi.spyOn(api, 'addTask').mockImplementation(async (t) => task(`new ${t.text}`))
  show(task('Pack', { due: '2026-12-30', priority: 2, list: 'Lisbon', item_id: 'n1' }), [task('Socks', { parent_id: 'Pack' })])

  fireEvent.click(screen.getAllByLabelText('Delete task')[0])
  fireEvent.click(await screen.findByText('Undo'))
  await vi.waitFor(() => expect(add).toHaveBeenCalledTimes(2))
  expect(add.mock.calls[0][0]).toMatchObject({ text: 'Pack', due: '2026-12-30', priority: 2, list: 'Lisbon', item_id: 'n1' })
  expect(add.mock.calls[1][0]).toMatchObject({ text: 'Socks', parent_id: 'new Pack' })
})

it('says a task’s priority in words to a screen reader, where others see its ring', () => {
  show(task('Call', { priority: 1 }))
  screen.getByRole('button', { name: 'Mark done, priority 1' })
})

it('shows a Drive link by its file’s name, which opens the file while the words open the task', async () => {
  const url = 'https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit?usp=sharing'
  vi.spyOn(api, 'driveNames').mockResolvedValue({ '1AbCdEfGhIjKlMnOp': { name: 'School trip form', mime: 'x' } })
  show(task(`Sign ${url}`))
  const link = await screen.findByRole('link', { name: 'School trip form' })
  expect(link.getAttribute('href')).toBe(url)
  // Only the row's part is tested: the test browser would try to fetch the page.
  window.addEventListener('click', (e) => e.preventDefault(), { capture: true, once: true })
  fireEvent.click(link)
  expect(at()).toBe('')
  fireEvent.click(screen.getByText('Sign', { exact: false, selector: 'div' }))
  expect(at()).toBe(`/tasks?${new URLSearchParams({ task: `Sign ${url}` })}`)
})

it('calls a file nobody can open by its kind', async () => {
  vi.spyOn(api, 'driveNames').mockResolvedValue({ '1AbCdEfGhIjKlMnOp': null })
  show(task('https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOp/edit#gid=0'))
  await screen.findByRole('link', { name: 'Google Sheet' })
})

it('takes back a tick only once the tick itself is saved, and shows the task open at once', async () => {
  const saving = later<Task>()
  const tick = vi.spyOn(api, 'tickTask').mockReturnValue(saving.promise)
  const untick = vi.spyOn(api, 'untickTask').mockResolvedValue(task('Buy tea'))
  show(task('Buy tea', { due: '2026-12-30', repeat: '1w' }))

  fireEvent.click(screen.getByLabelText('Mark done'))
  // Gone at the tap, not once it's saved.
  expect(screen.queryByLabelText('Mark done')).toBeNull()
  await screen.findByText('Buy tea', { exact: false, selector: 'span' })
  fireEvent.click(screen.getByText('Undo'))
  await screen.findByLabelText('Mark done')
  expect(tick).toHaveBeenCalledWith('Buy tea', '2026-12-30')
  expect(untick).not.toHaveBeenCalled()
  saving.resolve(task('Buy tea', { due: '2027-01-06', repeat: '1w' }))
  await vi.waitFor(() => expect(untick).toHaveBeenCalledWith('Buy tea', '2026-12-30'))
})

it('offers no undo for a tick that wasn’t saved', async () => {
  const saving = later<Task>()
  vi.spyOn(api, 'tickTask').mockReturnValue(saving.promise)
  show(task('Buy milk'))
  fireEvent.click(screen.getByLabelText('Mark done'))
  await screen.findByText('Undo')
  saving.reject(new Error('Server says no'))
  await screen.findByText('Server says no')
  await vi.waitFor(() => expect(screen.queryByText('Undo')).toBeNull())
  screen.getByLabelText('Mark done')
})

it('calls a phone number in a task when it’s tapped, while the words around it open the task', () => {
  show(task('Ring Sam on +44 20 7946 0123'))
  const number = screen.getByRole('link', { name: '+44 20 7946 0123' })
  expect(number.getAttribute('href')).toBe('tel:+442079460123')
  fireEvent.click(number)
  expect(at()).toBe('')
  fireEvent.click(screen.getByText(/Ring Sam on/))
  expect(at()).toContain('?task=Ring+Sam')
})

it('keeps what isn’t set off a thing to buy, which can still be deleted', () => {
  render(<TaskRow task={task('milk', { list: 'Shopping' })} toBuy />, { wrapper: page().wrapper })
  expect(screen.queryByText('Add date')).toBeNull()
  expect(screen.queryByTitle('Add a subtask')).toBeNull()
  expect(screen.getByLabelText('Delete task')).toBeTruthy()
  cleanup()
  render(<TaskRow task={task('milk', { list: 'Shopping', due: '2099-01-05' })} toBuy />, { wrapper: page().wrapper })
  expect(screen.getByRole('button', { name: /Jan/ })).toBeTruthy()
})
