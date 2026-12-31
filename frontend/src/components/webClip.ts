// A clipped web page in a note: the article as it looked on the site, with its own layout, colours and pictures,
// shown apart from the note's styles. It's read-only; "Make editable" turns it into ordinary note text.
import { Node, type Editor } from '@tiptap/react'
import type { Node as PMNode } from '@tiptap/pm/model'
import type { NodeView } from '@tiptap/pm/view'
import DOMPurify from 'dompurify'
import { openLink } from '../lib/openLink'
import { linkPhones } from '../lib/phones'

/** Keeps a clip's layout but nothing that could run, load a style sheet, or reach outside its box. */
function cleanClip(html: string): string {
  return DOMPurify.sanitize(html, {
    FORBID_TAGS: ['style', 'link', 'meta', 'base', 'form', 'input', 'button', 'textarea', 'select', 'iframe', 'frame',
      'object', 'embed', 'svg', 'math', 'video', 'audio', 'script', 'template', 'dialog'],
    FORBID_ATTR: ['class', 'id', 'name', 'srcset', 'target'],
    ALLOW_DATA_ATTR: false,
    ADD_ATTR: ['data-file-id'],
  }).replace(/position\s*:\s*(fixed|absolute|sticky)/gi, 'position: static')
}

// Inside the clip's own shadow root: the page's styles stay in, the note's stay out.
const PAGE_CSS = `
/* Contained, so nothing in a saved page can be placed over the rest of Harbour (a fake sign-in box, say). */
:host { display: block; contain: layout paint; }
.page { color: #1f2328; background: #fff; font: 16px/1.6 Georgia, 'Times New Roman', serif; padding: 20px 22px;
  border-radius: 0 0 14px 14px; overflow-wrap: break-word; overflow-x: auto; }
.page * { max-width: 100%; box-sizing: border-box; }
.page img { height: auto; filter: var(--clip-picture, none); }
.page table { border-collapse: collapse; }
.page pre { overflow-x: auto; white-space: pre-wrap !important; }
.page a { color: #0b57d0; }
.page > :first-child { margin-top: 0; }
.page > :last-child { margin-bottom: 0; }
`

class WebClipView implements NodeView {
  dom: HTMLElement
  private page: HTMLElement
  private node: PMNode
  private editor: Editor
  private getPos: () => number | undefined

  constructor(node: PMNode, editor: Editor, getPos: () => number | undefined) {
    this.node = node
    this.editor = editor
    this.getPos = getPos
    this.dom = document.createElement('div')
    this.dom.className = 'web-clip'
    this.dom.contentEditable = 'false'
    const bar = document.createElement('div')
    bar.className = 'web-clip-bar'
    const label = document.createElement('span')
    label.textContent = 'Clipped page'
    const edit = document.createElement('button')
    edit.type = 'button'
    edit.textContent = 'Make editable'
    edit.title = 'Turn the page into note text you can change (its layout is simplified)'
    edit.addEventListener('mousedown', (e) => e.preventDefault())
    edit.addEventListener('click', () => this.makeEditable())
    bar.append(label, edit)
    const host = document.createElement('div')
    const root = host.attachShadow({ mode: 'open' })
    const style = document.createElement('style')
    style.textContent = PAGE_CSS
    this.page = document.createElement('div')
    this.page.className = 'page'
    root.append(style, this.page)
    // Links open as they do elsewhere in Harbour, rather than taking the note's window away.
    root.addEventListener('click', (e) => {
      const a = (e.target as HTMLElement).closest?.('a')
      const href = a?.getAttribute('href')
      if (!href) return
      e.preventDefault()
      openLink(href)
    })
    this.dom.append(bar, host)
    this.render()
  }

  private render() {
    this.page.innerHTML = cleanClip(String(this.node.attrs.html ?? ''))
    linkPhones(this.page, 'color:inherit;text-decoration:underline')
  }

  private makeEditable() {
    const pos = this.getPos()
    if (pos === undefined || !this.editor.isEditable) return
    const html = cleanClip(String(this.node.attrs.html ?? ''))
    this.editor.chain().focus().insertContentAt({ from: pos, to: pos + this.node.nodeSize }, html).run()
  }

  update(node: PMNode) {
    if (node.type !== this.node.type) return false
    const changed = node.attrs.html !== this.node.attrs.html
    this.node = node
    if (changed) this.render()
    return true
  }

  // Reading, selecting and copying the page's text is the browser's; the editor leaves it alone.
  stopEvent(event: Event) {
    return !(event.target as HTMLElement).closest?.('.web-clip-bar') && event.type !== 'dragstart'
  }

  ignoreMutation() {
    return true
  }
}

export const WebClip = Node.create({
  name: 'webClip',
  group: 'block',
  atom: true,
  selectable: true,
  draggable: false,

  addAttributes() {
    return {
      html: {
        default: '',
        parseHTML: (el: HTMLElement) => el.innerHTML,
        renderHTML: () => ({}),
      },
    }
  },

  parseHTML() {
    return [{ tag: 'div[data-clip]', priority: 1000 }]
  },

  renderHTML({ node }) {
    const div = document.createElement('div')
    div.setAttribute('data-clip', 'article')
    div.innerHTML = cleanClip(String(node.attrs.html ?? ''))
    return div
  },

  renderMarkdown: (node: { attrs?: { html?: string } }) => {
    const div = document.createElement('div')
    div.innerHTML = cleanClip(node.attrs?.html ?? '')
    return (div.innerText || div.textContent || '').trim()
  },

  addNodeView() {
    return ({ node, editor, getPos }) => new WebClipView(node, editor, getPos as () => number | undefined)
  },
})
