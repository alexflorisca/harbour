import { Extension } from '@tiptap/react'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey } from '@tiptap/pm/state'
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view'
import { openLink } from '../../lib/openLink'
import { phoneParts } from '../../lib/phones'

const key = new PluginKey<DecorationSet>('phoneNumbers')

// A paragraph's words stay the same object until they're changed, so a key pressed only has its own read again.
const read = new WeakMap<PMNode, ReturnType<typeof phoneParts>>()

function partsOf(node: PMNode) {
  let parts = read.get(node)
  if (!parts) {
    const link = node.marks.find((m) => m.type.name === 'link')?.attrs.href as string | undefined
    // A link goes where it says, which may be to call a number.
    if (link) parts = /^tel:/i.test(link) ? [{ text: node.text!, href: link }] : [node.text!]
    else parts = phoneParts(node.text!)
    read.set(node, parts)
  }
  return parts
}

function decorate(doc: PMNode) {
  const found: Decoration[] = []
  doc.descendants((node, pos) => {
    if (node.type.spec.code) return false
    if (!node.isText || !node.text || node.marks.some((m) => m.type.spec.code)) return
    let from = pos
    for (const part of partsOf(node)) {
      const to = from + (typeof part === 'string' ? part : part.text).length
      if (typeof part !== 'string')
        found.push(Decoration.inline(from, to, { class: 'phone-number', 'data-href': part.href, title: 'Call' }))
      from = to
    }
  })
  return DecorationSet.create(doc, found)
}

/** The number a tap calls; null while the cursor is in it, when a tap only moves the cursor. */
function called(view: EditorView, event: MouseEvent): string | null {
  const number = (event.target as HTMLElement).closest?.('.phone-number')
  if (!number || event.button !== 0) return null
  const { from, to } = view.state.selection
  const at = view.posAtDOM(number, 0)
  if (view.hasFocus() && from <= at + number.textContent.length && to >= at) return null
  return number.getAttribute('data-href')
}

/** Phone numbers in a note, which a tap calls. Only how they look and act: nothing is added to the note. */
export const PhoneNumbers = Extension.create({
  name: 'phoneNumbers',
  addProseMirrorPlugins: () => [
    new Plugin<DecorationSet>({
      key,
      state: {
        init: (_, state) => decorate(state.doc),
        apply: (tr, was) => (tr.docChanged ? decorate(tr.doc) : was),
      },
      props: {
        decorations: (state) => key.getState(state),
        handleDOMEvents: {
          // Before the cursor lands in the number, which would bring up the keyboard.
          mousedown: (view, event) => {
            if (!called(view, event)) return false
            event.preventDefault()
            return true
          },
          click: (view, event) => {
            const href = called(view, event)
            if (!href) return false
            event.preventDefault()
            openLink(href)
            return true
          },
        },
      },
    }),
  ],
})
