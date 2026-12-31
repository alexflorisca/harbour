import { Extension } from '@tiptap/react'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, type EditorState, type Transaction } from '@tiptap/pm/state'
import { ReplaceStep } from '@tiptap/pm/transform'
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view'
import { isTyping, nameAtEnd, typed } from '../../lib/mentions'

const key = new PluginKey<DecorationSet>('mentions')

/** Whether a piece of text is a name picked after an @: a link that starts with one. */
const isMention = (node: PMNode) => !!node.text?.startsWith('@') && node.marks.some((m) => m.type.name === 'link')

function decorate(doc: PMNode) {
  const found: Decoration[] = []
  doc.descendants((node, pos) => {
    if (node.isText && isMention(node)) found.push(Decoration.inline(pos, pos + node.nodeSize, { class: 'mention' }))
  })
  return DecorationSet.create(doc, found)
}

/** Keeps each name one thing as the text around it changes: deleting any of it deletes all of it, and what is typed
 * right beside it is ordinary text. It looks at what changed, not at keys, as a phone's keyboard sends no backspace. */
function keepWhole(trs: readonly Transaction[], was: EditorState, now: EditorState) {
  const wrote = trs.filter((tr) => tr.docChanged)
  if (!wrote.length || wrote.some((tr) => tr.getMeta('history$') || tr.getMeta('preventUpdate'))) return null
  const steps = wrote.flatMap((tr) => tr.steps)
  if (!steps.every((s) => s instanceof ReplaceStep)) return null
  const deleted = steps.every((s) => !s.slice.size)
  const place = (pos: number, side: number) => wrote.reduce((at, tr) => tr.mapping.map(at, side), pos)
  const { tr } = now
  const { link } = now.schema.marks
  let changed = false
  key
    .getState(was)!
    .find()
    .forEach(({ from, to }) => {
      const [start, end] = [place(from, 1), place(to, -1)]
      if (deleted && end - start < to - from) {
        if (end > start) tr.delete(tr.mapping.map(start), tr.mapping.map(end))
        // What was deleted would otherwise lend its link to what is typed next.
        tr.removeStoredMark(link)
        changed = true
      } else if (!deleted && end - start === to - from) {
        const own = link.isInSet(was.doc.nodeAt(from)!.marks)!
        for (const [a, b] of [
          [place(from, -1), start],
          [end, place(to, 1)],
        ]) {
          if (b > a && now.doc.rangeHasMark(a, b, own) && now.doc.resolve(a).sameParent(now.doc.resolve(b))) {
            tr.removeMark(a, b, own).removeStoredMark(link)
            changed = true
          }
        }
      }
    })
  return changed ? tr : null
}

function read(view: EditorView) {
  const { selection, schema } = view.state
  const { $from, empty } = selection
  const written = empty && view.hasFocus() && $from.parent.isTextblock && !$from.parent.type.spec.code
  const marks = written ? $from.marks() : []
  const name =
    written && !marks.some((m) => m.type.spec.code || m.type.name === 'link')
      ? // Anything that isn't text, such as a line break, counts as a space.
        nameAtEnd($from.parent.textBetween(0, $from.parentOffset, undefined, '\n'), true)
      : null
  if (!name) return typed(view, null)
  const start = $from.pos - name.length
  const first = view.coordsAtPos(start)
  const { right, top, bottom } = view.coordsAtPos($from.pos)
  // A name that has run on to another line counts from the cursor.
  const left = first.bottom <= top ? right : first.left
  const followed = !!$from.parent.textBetween($from.parentOffset, $from.parent.content.size, undefined, ' ').trim()
  typed(view, {
    start,
    words: name.words,
    things: name.things,
    at: { left, right, top, bottom, followed },
    put: ({ name: words, to }) => {
      const link = schema.marks.link.create({ href: to })
      const plain = view.state.doc.resolve(start).marks()
      const end = view.state.selection.from
      const spaced = /^\s/.test(view.state.doc.textBetween(end, Math.min(end + 1, view.state.doc.content.size), '\n', '\n'))
      const tr = view.state.tr.replaceWith(start, end, [
        schema.text(`@${words}`, link.addToSet(plain)),
        ...(spaced ? [] : [schema.text(' ', plain)]),
      ])
      view.dispatch(tr.setStoredMarks(plain))
      view.focus()
    },
  })
}

/** Names in a note: @ (or [[ for a note, file or email) offers a list, and the one picked becomes a link. */
export const Mentions = Extension.create({
  name: 'mentions',
  addProseMirrorPlugins: () => [
    new Plugin<DecorationSet>({
      key,
      state: {
        init: (_, state) => decorate(state.doc),
        apply: (tr, was) => (tr.docChanged ? decorate(tr.doc) : was),
      },
      appendTransaction: keepWhole,
      view: () => ({
        update: (view, was) => {
          const wrote = was.doc !== view.state.doc
          // Moving the cursor away from a name closes its list; moving it to one doesn't open it.
          if (wrote || (isTyping(view) && !was.selection.eq(view.state.selection))) read(view)
        },
      }),
      props: {
        decorations: (state) => key.getState(state),
        handleDOMEvents: {
          blur: (view) => {
            typed(view, null)
            return false
          },
        },
      },
    }),
  ],
})
