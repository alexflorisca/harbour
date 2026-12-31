// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api, ApiError } from '../api'
import App from '../App'
import { page, pass } from '../testing/hooks'

// The phone app, where Google signs in in the browser and gives a code to type here.
vi.mock('@capacitor/core', async (actual) => {
  const real = await actual<typeof import('@capacitor/core')>()
  return { ...real, Capacitor: { ...real.Capacitor, isNativePlatform: () => true } }
})

let status: { ready: boolean; error: string | null }

beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  status = { ready: false, error: null }
  vi.spyOn(api, 'health').mockResolvedValue({ ok: true, sign_in: 'google' } as Awaited<ReturnType<typeof api.health>>)
  vi.spyOn(api, 'capabilities').mockImplementation(async () => {
    // As long as a real answer takes, so the app is drawn while it waits.
    await new Promise((r) => setTimeout(r, 50))
    throw new ApiError(401, 'sign in')
  })
  vi.spyOn(api, 'startPhoneSignIn').mockResolvedValue({ url: '#google', poll: 'secret' })
  vi.spyOn(api, 'phoneSignInStatus').mockImplementation(async () => status)
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.restoreAllMocks()
})

const open = async () => {
  const { qc, wrapper } = page()
  render(<App />, { wrapper })
  await pass(100)
  return qc
}
const start = async () => {
  fireEvent.click(screen.getByText('Sign in with Google'))
  await pass(100)
}

test('coming back from the browser, the app asks who is signed in and still wants the code', async () => {
  const qc = await open()
  await start()
  status.ready = true
  // What coming back to the front does.
  void qc.refetchQueries({ queryKey: ['capabilities'] })
  await pass(3000)
  expect(screen.getByPlaceholderText('ABCD-1234')).toBeTruthy()
})

test('what is typed stays while the app asks again who is signed in', async () => {
  const qc = await open()
  await start()
  status.ready = true
  await pass(3000)
  fireEvent.change(screen.getByPlaceholderText('ABCD-1234'), { target: { value: 'abcd' } })
  void qc.refetchQueries({ queryKey: ['capabilities'] })
  await pass(3000)
  expect((screen.getByPlaceholderText('ABCD-1234') as HTMLInputElement).value).toBe('ABCD')
})

test('an app the phone closed meanwhile opens asking for the code, and signing in ends that', async () => {
  await open()
  await start()
  cleanup()
  status.ready = true
  await open()
  await pass(3000)
  const entered = vi.spyOn(api, 'enterSignInCode').mockResolvedValue({ ok: true } as never)
  fireEvent.change(screen.getByPlaceholderText('ABCD-1234'), { target: { value: 'abcd-1234' } })
  fireEvent.click(screen.getByText('Sign in'))
  await pass(100)
  expect(entered).toHaveBeenCalledWith('secret', 'ABCD-1234')
  cleanup()
  await open()
  expect(screen.getByText('Sign in with Google')).toBeTruthy()
})

test('a sign-in left unfinished can be started again, and is forgotten once it would have run out', async () => {
  await open()
  await start()
  fireEvent.click(screen.getByText('Start again'))
  expect(screen.getByText('Sign in with Google')).toBeTruthy()
  await start()
  cleanup()
  vi.setSystemTime(Date.now() + 16 * 60_000)
  await open()
  expect(screen.getByText('Sign in with Google')).toBeTruthy()
})
