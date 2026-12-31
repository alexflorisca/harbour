// @vitest-environment happy-dom
import { expect, test } from 'vitest'
import { letter, opens, writeTo } from './links'

test('an email kept by Harbour opens in Harbour, and other Gmail pages stay in Gmail', () => {
  expect(opens('https://mail.google.com/mail/?authuser=me%40example.com#all/18f0a1b2c3d4e5f6')).toEqual({ mail: '18f0a1b2c3d4e5f6' })
  // Gmail's own address bar names a conversation in a way only Gmail can read.
  expect(opens('https://mail.google.com/mail/u/0/#inbox/FMfcgzQXJQKlmnopqrstuvwxyz')).toBeNull()
  expect(opens('https://mail.google.com/mail/u/0/#settings/filters')).toBeNull()
  expect(opens('https://mail.google.com.evil.example/mail/#all/18f0a1b2c3d4e5f6')).toBeNull()
})

test('an email from any other mailbox opens by its address in Harbour', () => {
  const id = `m${'0a1'.repeat(9)}`
  expect(opens(`/email?mail=${id}`)).toEqual({ mail: id })
  expect(opens(`${window.location.origin}/email?mail=${id}`)).toEqual({ mail: id })
  expect(opens(`https://evil.example/email?mail=${id}`)).toBeNull()
  expect(opens('/email?mail=else')).toBeNull()
})

test('an address to write to brings what the link says to write', () => {
  const href = 'mailto:sam%40example.com,ann@example.com?Subject=Tea%20%26%20cake&cc=b+c@example.com&body=Hi%0D%0Athere'
  expect(opens(href)).toEqual({ letter: href })
  expect(letter(href)).toEqual({
    to: 'sam@example.com,ann@example.com',
    cc: 'b+c@example.com',
    bcc: '',
    subject: 'Tea & cake',
    body: 'Hi\r\nthere',
  })
  expect(letter('mailto:100%@example.com').to).toBe('100%@example.com')
})

test('only an address to write to is written to, whatever the page address says', () => {
  expect(writeTo('mailto:sam@example.com')).toBe('mailto:sam@example.com')
  expect(writeTo('https://evil.example/?mailto:sam@example.com')).toBeNull()
  expect(writeTo('javascript:alert(1)//mailto:')).toBeNull()
  expect(writeTo(null)).toBeNull()
})
