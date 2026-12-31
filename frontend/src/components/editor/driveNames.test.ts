// @vitest-environment happy-dom
import { QueryClient } from '@tanstack/react-query'
import { Editor } from '@tiptap/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../api'
import { extensions } from './extensions'

const URL = 'https://docs.google.com/document/d/1AbCdEfGhIjKlMnOp/edit'
let editor: Editor | undefined
afterEach(() => {
  editor?.destroy()
  vi.restoreAllMocks()
})

function open(content: string) {
  vi.spyOn(api, 'driveNames').mockResolvedValue({ '1AbCdEfGhIjKlMnOp': { name: 'Budget 2027', mime: 'x' } })
  editor = new Editor({ extensions: extensions(new QueryClient()), content })
  return editor
}
const shown = () => [...editor!.view.dom.querySelectorAll('.drive-name')].map((e) => e.getAttribute('data-name'))

it('shows a Drive address by its file’s name and keeps the address in the note', async () => {
  const e = open(`<p>See <a href="${URL}">${URL}</a> first</p>`)
  const before = e.getHTML()
  expect(shown()).toEqual(['Google Doc'])
  await vi.waitFor(() => expect(shown()).toEqual(['Budget 2027']))
  expect(e.getHTML()).toBe(before)
  expect(before).toContain(`>${URL}</a>`)
})

it('opens the file when its name is tapped', () => {
  open(`<p>${URL}</p>`)
  const opened = vi.spyOn(window, 'open').mockReturnValue(null)
  editor!.view.dom.querySelector('.drive-name')!.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
  expect(opened).toHaveBeenCalledWith(URL, '_blank', 'noopener,noreferrer')
})

it('leaves a link with its own words, and addresses in code, as they are', () => {
  open(`<p><a href="${URL}">the budget</a></p><p><code>${URL}</code></p>`)
  expect(shown()).toEqual([])
})
