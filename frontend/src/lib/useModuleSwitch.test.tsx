// @vitest-environment happy-dom
import { act, renderHook } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { api, type Capabilities } from '../api'
import { page } from '../testing/hooks'
import { useModuleSwitch } from './useModuleSwitch'

const soon = () => new Promise((r) => setTimeout(r, 5))

it('keeps modules switched off quickly off, whatever the server has got to', async () => {
  const off: string[] = []
  const answers: (() => void)[] = []
  vi.spyOn(api, 'setModuleOn').mockImplementation(
    (name) =>
      new Promise((done) => {
        off.push(name)
        const now = [...off]
        answers.push(() => done({ modules_off: now } as never))
      }),
  )
  const { wrapper, qc } = page()
  qc.setQueryData(['capabilities'], { modules_off: [] })
  const shown = () => qc.getQueryData<Capabilities>(['capabilities'])!.modules_off
  const { result } = renderHook(() => useModuleSwitch(), { wrapper })

  await act(async () => {
    result.current.mutate({ name: 'plants', on: false })
    result.current.mutate({ name: 'habits', on: false })
    await soon()
  })
  expect(shown()).toEqual(['plants', 'habits'])
  await act(async () => (answers[0](), soon()))
  expect(shown()).toEqual(['plants', 'habits'])
  await act(async () => (answers[1](), soon()))
  expect(shown()).toEqual(['plants', 'habits'])
})
