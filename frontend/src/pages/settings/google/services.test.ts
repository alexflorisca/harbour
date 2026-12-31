import { expect, test } from 'vitest'
import { withoutTheWay } from './services'

test('a problem shown in Settings doesn’t send anyone to Settings', () => {
  expect(withoutTheWay('Google refused the saved connection for robin@work.example. Reconnect it in Settings.')).toBe(
    'Google refused the saved connection for robin@work.example.',
  )
  expect(withoutTheWay('Reconnect robin@work.example in Settings.')).toBe('Google needs you to sign in again.')
  expect(withoutTheWay('Google signed Harbour out. Reconnect to carry on.')).toBe('Google signed Harbour out. Reconnect to carry on.')
})
