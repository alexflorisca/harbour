// A note's code block: coloured by language (picked, or worked out from the code), and tidied to two-space
// indents when the cursor leaves a block that was just written or pasted.
import CodeBlockLowlight from '@tiptap/extension-code-block-lowlight'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, TextSelection } from '@tiptap/pm/state'
import type { EditorView, NodeView } from '@tiptap/pm/view'
import { LANGUAGES, detectLanguage, formatCode, languageName, lowlight, nextIndent } from '../lib/code'

interface Watch {
  /** Where the code block holding the cursor starts, if it's in one. */
  pos: number | null
  /** Its text when the cursor went in, so only a block that changed is tidied. */
  text: string
  /** A block the cursor has just left, with its text when the cursor went in. */
  left: { pos: number; text: string } | null
}

const watchKey = new PluginKey<Watch>('codeBlockWatch')

function blockAt(doc: PMNode, pos: number | null): PMNode | null {
  if (pos == null) return null
  const node = doc.nodeAt(pos)
  return node?.type.name === 'codeBlock' ? node : null
}

/** Works out the block's language if it wasn't picked, and lays it out with two-space indents. */
export async function tidyCodeBlock(view: EditorView, pos: number, { force = false } = {}) {
  const node = blockAt(view.state.doc, pos)
  if (!node) return
  const text = node.textContent
  const picked = !node.attrs.detected && node.attrs.language
  const language = picked ? node.attrs.language : detectLanguage(text)
  const formatted = text.trim() ? await formatCode(text, language) : text
  if (view.isDestroyed) return
  // The note may have changed while Prettier ran; leave the block alone unless it's just as it was.
  const { state } = view
  let at = pos
  if (blockAt(state.doc, at)?.textContent !== text) {
    at = -1
    state.doc.descendants((n, p) => {
      if (at < 0 && n.type.name === 'codeBlock' && n.textContent === text) at = p
      return at < 0
    })
    if (at < 0) return
  }
  const current = state.doc.nodeAt(at)!
  const tr = state.tr
  if (!picked && current.attrs.language !== language) tr.setNodeMarkup(at, undefined, { ...current.attrs, language, detected: true })
  if (formatted !== text && (force || formatted.trim())) {
    const { from } = state.selection
    const inside = from > at && from < at + current.nodeSize
    tr.replaceWith(at + 1, at + 1 + current.content.size, formatted ? state.schema.text(formatted) : [])
    // A cursor in the block stays on the same line, as near the same place as the new layout allows.
    if (inside) tr.setSelection(TextSelection.near(tr.doc.resolve(Math.min(from, at + 1 + formatted.length))))
  }
  if (tr.docChanged) view.dispatch(tr)
}

/** Its header: the language picker (Auto shows what it worked out) and a Format button. */
class CodeBlockView implements NodeView {
  dom: HTMLElement
  contentDOM: HTMLElement
  private select: HTMLSelectElement
  private auto: HTMLOptionElement
  private node: PMNode
  private guess: { text: string; language: string | null } | null = null
  private timer = 0

  private getPos: () => number | undefined

  constructor(node: PMNode, view: EditorView, getPos: () => number | undefined) {
    this.node = node
    this.getPos = getPos
    this.dom = document.createElement('div')
    this.dom.className = 'code-block'
    const header = document.createElement('div')
    header.className = 'code-block-header'
    header.contentEditable = 'false'
    this.select = document.createElement('select')
    this.select.setAttribute('aria-label', 'Language')
    this.auto = new Option('Auto', '')
    this.select.add(this.auto)
    for (const [value, label] of Object.entries(LANGUAGES).sort((a, b) => a[1].localeCompare(b[1]))) this.select.add(new Option(label, value))
    this.select.addEventListener('change', () => {
      const pos = this.getPos()
      if (pos == null) return
      const language = this.select.value || detectLanguage(this.node.textContent)
      view.dispatch(view.state.tr.setNodeMarkup(pos, undefined, { ...this.node.attrs, language, detected: !this.select.value }))
    })
    const format = document.createElement('button')
    format.type = 'button'
    format.textContent = 'Format'
    format.title = 'Lay out with two-space indents'
    format.addEventListener('click', () => {
      const pos = this.getPos()
      if (pos != null) void tidyCodeBlock(view, pos, { force: true })
    })
    header.append(this.select, format)
    const pre = document.createElement('pre')
    this.contentDOM = document.createElement('code')
    pre.append(this.contentDOM)
    this.dom.append(header, pre)
    this.render()
  }

  private render() {
    const { detected } = this.node.attrs
    const language = languageName(this.node.attrs.language)
    const known = language && LANGUAGES[language] ? language : null
    this.select.value = detected || !known ? '' : known
    this.contentDOM.className = known ? `language-${known}` : ''
    if (!this.select.value) this.labelAuto(detected ? known : null)
  }

  // Auto names the language it sees, worked out after a pause in typing so each key press stays quick.
  private labelAuto(known: string | null) {
    const text = this.node.textContent
    if (known) this.guess = { text, language: known }
    const show = () => {
      const name = this.guess?.language ? LANGUAGES[this.guess.language] : null
      this.auto.text = name ? `Auto · ${name}` : 'Auto'
    }
    if (this.guess?.text === text) return show()
    clearTimeout(this.timer)
    this.timer = window.setTimeout(() => {
      this.guess = { text, language: detectLanguage(text) }
      show()
    }, 400)
  }

  update(node: PMNode) {
    if (node.type !== this.node.type) return false
    this.node = node
    this.render()
    return true
  }

  stopEvent(event: Event) {
    return !this.contentDOM.contains(event.target as Node)
  }

  ignoreMutation(mutation: MutationRecord | { type: 'selection'; target: Node }) {
    return !this.contentDOM.contains(mutation.target)
  }

  destroy() {
    clearTimeout(this.timer)
  }
}

export const CodeBlock = CodeBlockLowlight.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      language: {
        default: null,
        // Fences and pasted pages name languages many ways (`ts`, `language-py`); keep the one the highlighter knows.
        parseHTML: (element: HTMLElement) => {
          const classes = [...(element.firstElementChild?.classList ?? []), ...element.classList]
          const named = classes.find((c) => c.startsWith('language-'))?.slice('language-'.length)
          return languageName(named) ?? named ?? null
        },
        rendered: false,
      },
      // Set when the language was worked out rather than picked, so it's worked out again if the code changes.
      detected: {
        default: false,
        parseHTML: (element: HTMLElement) => element.getAttribute('data-detected') === 'true',
        renderHTML: (attrs: { detected?: boolean }) => (attrs.detected ? { 'data-detected': 'true' } : {}),
      },
    }
  },

  addNodeView() {
    return ({ node, view, getPos }) => new CodeBlockView(node, view, getPos)
  },

  addKeyboardShortcuts() {
    return {
      ...this.parent?.(),
      // A new line starts at the same indent as the one before, one step in after an opening bracket.
      Enter: ({ editor }) => {
        const { $from, empty } = editor.state.selection
        if (!empty || $from.parent.type !== this.type) return false
        const before = $from.parent.textBetween(0, $from.parentOffset)
        const line = before.slice(before.lastIndexOf('\n') + 1)
        // An empty line gets the usual Enter, so three Enters at the end still leave the block.
        if (!line.trim()) return false
        return editor.commands.insertContent('\n' + nextIndent(line))
      },
    }
  },

  addProseMirrorPlugins() {
    return [
      ...(this.parent?.() ?? []),
      new Plugin<Watch>({
        key: watchKey,
        state: {
          init: () => ({ pos: null, text: '', left: null }),
          apply(tr, prev, _old, state) {
            const mapped = prev.pos == null ? null : tr.mapping.mapResult(prev.pos).deleted ? null : tr.mapping.map(prev.pos)
            const { $from } = state.selection
            const blurred = tr.getMeta(watchKey) === 'blur'
            const pos = !blurred && $from.parent.type.name === 'codeBlock' ? $from.before() : null
            if (pos === mapped) return prev.pos === mapped && !prev.left ? prev : { ...prev, pos, left: null }
            const left = mapped != null && blockAt(state.doc, mapped) ? { pos: mapped, text: prev.text } : null
            return { pos, text: blockAt(state.doc, pos)?.textContent ?? '', left }
          },
        },
        props: {
          handleDOMEvents: {
            blur: (view) => {
              if (watchKey.getState(view.state)?.pos != null) view.dispatch(view.state.tr.setMeta(watchKey, 'blur'))
              return false
            },
          },
        },
        view: () => ({
          update: (view, prevState) => {
            const watch = watchKey.getState(view.state)
            const left = watch?.left
            if (!left || watchKey.getState(prevState)?.left === left) return
            const node = blockAt(view.state.doc, left.pos)
            if (node && node.textContent !== left.text) setTimeout(() => void tidyCodeBlock(view, left.pos))
          },
        }),
      }),
    ]
  },
}).configure({ lowlight, enableTabIndentation: true, tabSize: 2, defaultLanguage: null })
