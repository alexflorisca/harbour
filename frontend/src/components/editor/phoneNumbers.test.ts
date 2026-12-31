// @vitest-environment happy-dom
import { Editor } from '@tiptap/react'
import { afterEach, expect, it, vi } from 'vitest'
import { extensions } from './extensions'

let editor: Editor | undefined
afterEach(() => {
  editor?.destroy()
  vi.restoreAllMocks()
})

const open = (content: string) => (editor = new Editor({ extensions: extensions(), content }))
const numbers = () => [...editor!.view.dom.querySelectorAll('.phone-number')]
const tap = (el: Element) => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))

it('calls a number in a note when it’s tapped, and leaves the note as it was written', () => {
  const note = '<p>Plumber: +44 20 7946 0123, after 9</p>'
  open(note)
  const opened = vi.spyOn(window, 'open').mockReturnValue(null)
  tap(numbers()[0])
  expect(opened).toHaveBeenCalledWith('tel:+442079460123', '_self')
  expect(editor!.getHTML()).toBe(note)
})

it('only moves the cursor when the number is being edited', () => {
  const e = open('<p>+44 20 7946 0123</p>')
  const opened = vi.spyOn(window, 'open').mockReturnValue(null)
  vi.spyOn(e.view, 'hasFocus').mockReturnValue(true)
  e.commands.setTextSelection(6)
  tap(numbers()[0])
  expect(opened).not.toHaveBeenCalled()
})

it('finds a number as it’s typed, and not in code or in the words of a link', () => {
  const e = open('<p>Ring </p><p><code>+44 20 7946 0123</code></p><p><a href="https://example.com">+44 20 7946 0999</a></p>')
  expect(numbers()).toEqual([])
  e.commands.insertContentAt(6, '+44 20 7946 0123')
  expect(numbers().map((n) => n.textContent)).toEqual(['+44 20 7946 0123'])
})
