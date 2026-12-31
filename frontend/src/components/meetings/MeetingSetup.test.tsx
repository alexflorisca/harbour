// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api, type Item } from '../../api'
import { page } from '../../testing/hooks'
import { MeetingSetup } from './MeetingSetup'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it('goes on in the same note when a recording has to be sent again', async () => {
  const make = vi.spyOn(api, 'newMeeting').mockResolvedValue({ id: 'n1' } as Item)
  const send = vi
    .spyOn(api, 'meetingRecording')
    .mockRejectedValueOnce(new Error('No connection'))
    .mockResolvedValue({ id: 'n1' } as Item)
  const onClose = vi.fn()
  const { container } = render(<MeetingSetup event={null} now={false} onClose={onClose} onStarted={vi.fn()} />, { wrapper: page().wrapper })
  const file = container.ownerDocument.querySelector<HTMLInputElement>('input[type=file]')!
  const pick = () => fireEvent.change(file, { target: { files: [new File(['x'], 'call.m4a')] } })

  pick()
  await screen.findByText('No connection')
  pick()
  await waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(send).toHaveBeenCalledTimes(2)
  expect(make).toHaveBeenCalledOnce()
})
