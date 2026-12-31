// @vitest-environment happy-dom
import { Editor } from '@tiptap/react'
import { afterEach, expect, it } from 'vitest'
import { extensions } from './extensions'

let editor: Editor | undefined
afterEach(() => editor?.destroy())

const SAM = '<a target="_blank" rel="noopener noreferrer nofollow" href="/contacts?contact=1">@Sam Reed</a>'
const open = (content: string) => (editor = new Editor({ extensions: extensions(), content }))
const type = (words: string) => editor!.view.dispatch(editor!.state.tr.insertText(words))

/** Deletes the character before the cursor, as the page's text changing under the editor does. */
function backspace(at = editor!.state.selection.from) {
  const { state, view } = editor!
  const marks = state.doc.resolve(at - 1).marksAcross(state.doc.resolve(at))
  view.dispatch(state.tr.delete(at - 1, at).ensureMarks(marks ?? []))
}

it('deletes a whole name at once, and what is typed next is ordinary text', () => {
  const e = open(`<p>With ${SAM}</p>`)
  e.commands.setTextSelection(15)
  backspace()
  expect(e.getHTML()).toBe('<p>With </p>')
  type('Lee')
  expect(e.getHTML()).toBe('<p>With Lee</p>')
})

it('does so from inside the name, and leaves the rest and other names alone', () => {
  const e = open(`<p>With ${SAM} and ${SAM} on <a href="https://example.com">the site</a></p>`)
  e.commands.setTextSelection(10)
  backspace()
  expect(e.getText()).toBe('With  and @Sam Reed on the site')
  e.commands.setTextSelection(e.state.doc.content.size - 1)
  backspace()
  expect(e.getText()).toBe('With  and @Sam Reed on the sit')
})

it('puts the whole name back with one undo', () => {
  const e = open(`<p>With ${SAM}</p>`)
  const before = e.getHTML()
  e.commands.setTextSelection(15)
  backspace()
  e.commands.undo()
  expect(e.getHTML()).toBe(before)
})

it('types ordinary text right beside a name', () => {
  const e = open(`<p>${SAM}</p>`)
  e.commands.setTextSelection(10)
  type(', then')
  e.commands.setTextSelection(1)
  type('Hi ')
  expect(e.getHTML()).toBe(`<p>Hi ${SAM}, then</p>`)
})
