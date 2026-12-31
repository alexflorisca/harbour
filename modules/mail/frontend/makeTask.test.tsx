// @vitest-environment happy-dom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { toast, Toaster } from 'sonner'
import { afterEach, expect, it, vi } from 'vitest'
import { api as app, type Task } from '@/api'
import { later } from '@/testing/hooks'
import { api, type MadeTask } from './api'
import { makeTask } from './makeTask'

const made = (more: Partial<MadeTask> = {}): MadeTask => ({
  task: { id: 'main', text: 'Get the flat ready' } as Task,
  under: 0,
  private: false,
  ...more,
})

afterEach(() => {
  toast.dismiss()
  cleanup()
  vi.restoreAllMocks()
})

it('makes the task once however often it is tapped, and can take it back', async () => {
  const answer = later<MadeTask>()
  const make = vi.spyOn(api, 'makeTask').mockReturnValue(answer.promise)
  const remove = vi.spyOn(app, 'deleteTask').mockResolvedValue(undefined)
  render(<Toaster />)
  const qc = new QueryClient()
  act(() => {
    void makeTask(qc, 't1')
    void makeTask(qc, 't1')
  })
  await screen.findByText('Reading the email…')
  await act(async () => answer.resolve(made({ under: 3 })))
  await screen.findByText('Task created: Get the flat ready')
  screen.getByText('With 3 subtasks')
  expect(screen.queryByText('Reading the email…')).toBeNull()
  expect(make).toHaveBeenCalledTimes(1)

  fireEvent.click(screen.getByText('Undo'))
  expect(remove).toHaveBeenCalledWith('main')
})

it('says why when it could not, and can be tried again', async () => {
  const make = vi
    .spyOn(api, 'makeTask')
    .mockRejectedValueOnce(new Error('Gmail is not answering'))
    .mockResolvedValue(made({ private: true }))
  render(<Toaster />)
  const qc = new QueryClient()
  await act(() => makeTask(qc, 't1'))
  await screen.findByText('Gmail is not answering')
  await act(() => makeTask(qc, 't1'))
  await screen.findByText(/password or code in it/)
  expect(make).toHaveBeenCalledTimes(2)
})
