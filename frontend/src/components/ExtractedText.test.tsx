// @vitest-environment happy-dom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'
import { page } from '../testing/hooks'
import ExtractedText from './ExtractedText'

afterEach(cleanup)
const show = (markdown: string, text = '', query = '') =>
  render(<ExtractedText markdown={markdown} text={text} query={query} />, { wrapper: page().wrapper })
const links = () => screen.queryAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])

it('makes a document’s phone numbers links, still marking what was searched for', () => {
  show('**Call** +44 20 7946 0123 today', '', '7946')
  expect(links()).toEqual([['+44 20 7946 0123', 'tel:+442079460123']])
  expect(document.querySelector('a mark')?.textContent).toBe('7946')
})

it('doesn’t let a document call a number other than the one it shows', () => {
  show('[+44 20 7946 0123](tel:+442079460999)')
  screen.getByText('+44 20 7946 0123')
  expect(document.querySelector('a[href^="tel:"]')).toBeNull()
})

it('makes links in plain text too', () => {
  show('', 'Desk +44 20 7946 0123', 'desk')
  expect(links()).toEqual([['+44 20 7946 0123', 'tel:+442079460123']])
  expect(document.querySelector('mark')?.textContent).toBe('Desk')
})
