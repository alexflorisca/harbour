import type { QueryClient } from '@tanstack/react-query'
import { Extension } from '@tiptap/react'
import type { Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, type EditorState } from '@tiptap/pm/state'
import { Decoration, DecorationSet, type EditorView } from '@tiptap/pm/view'
import { openLink } from '../../lib/openLink'
import { driveLink, driveName, driveParts, type DriveLink } from '../../lib/driveLinks'

interface Found {
  from: number
  to: number
  link: DriveLink
}

interface Shown {
  links: Found[]
  /** Names by address, as they arrive. */
  names: Map<string, string>
  focused: boolean
}

const key = new PluginKey<Shown>('driveNames')

/** Every Drive address written out in the note. A link with words of its own keeps them. */
function linksIn(doc: PMNode): Found[] {
  const found: Found[] = []
  doc.descendants((node, pos) => {
    if (node.type.spec.code) return false
    if (!node.isText || !node.text?.includes('.google.com/') || node.marks.some((m) => m.type.spec.code)) return
    let from = pos
    for (const part of driveParts(node.text)) {
      const to = from + (typeof part === 'string' ? part : part.url).length
      if (typeof part !== 'string') {
        const href = node.marks.find((m) => m.type.name === 'link')?.attrs.href
        found.push({ from, to, link: driveLink(href ?? '') ?? part })
      }
      from = to
    }
  })
  return found
}

function decorate(state: EditorState) {
  const { links, names, focused } = key.getState(state)!
  const { from, to } = state.selection
  return DecorationSet.create(
    state.doc,
    links
      // With the cursor in it, the address itself shows, to be changed or deleted.
      .filter((l) => !focused || to < l.from || from > l.to)
      .map((l) =>
        Decoration.inline(l.from, l.to, {
          class: 'drive-name',
          'data-name': names.get(l.link.url) ?? l.link.kind,
          'data-href': l.link.url,
          title: 'Open the file',
        }),
      ),
  )
}

const nameAt = (event: Event) => (event.target as HTMLElement).closest?.('.drive-name')?.getAttribute('data-href')

/**
 * Drive addresses in a note, shown as the names of their files. Only how they look: the note keeps the address, and so
 * does a copy of it. Tapping the name opens the file.
 */
export const DriveNames = Extension.create<{ queryClient?: QueryClient }>({
  name: 'driveNames',
  addProseMirrorPlugins() {
    const { queryClient } = this.options
    const asked = new Set<string>()
    const ask = (view: EditorView) => {
      for (const { link } of key.getState(view.state)!.links) {
        if (!queryClient || asked.has(link.url)) continue
        asked.add(link.url)
        void driveName(queryClient, link).then((name) => {
          if (!view.isDestroyed) view.dispatch(view.state.tr.setMeta(key, { url: link.url, name }))
        })
      }
    }
    const focus = (focused: boolean) => (view: EditorView) => {
      view.dispatch(view.state.tr.setMeta(key, { focused }))
      return false
    }
    return [
      new Plugin<Shown>({
        key,
        state: {
          init: (_, state) => ({ links: linksIn(state.doc), names: new Map(), focused: false }),
          apply(tr, was) {
            const news = tr.getMeta(key)
            if (!news && !tr.docChanged) return was
            return {
              links: tr.docChanged ? linksIn(tr.doc) : was.links,
              names: news?.url ? new Map(was.names).set(news.url, news.name) : was.names,
              focused: news?.focused ?? was.focused,
            }
          },
        },
        view: (view) => {
          ask(view)
          return { update: ask }
        },
        props: {
          decorations: decorate,
          handleDOMEvents: {
            focus: focus(true),
            blur: focus(false),
            // Before the cursor lands in the link, which would turn it back into its address.
            mousedown: (_view, event) => {
              if (event.button !== 0 || !nameAt(event)) return false
              event.preventDefault()
              return true
            },
            click: (_view, event) => {
              const url = nameAt(event)
              if (!url) return false
              event.preventDefault()
              openLink(url)
              return true
            },
          },
        },
      }),
    ]
  },
})
