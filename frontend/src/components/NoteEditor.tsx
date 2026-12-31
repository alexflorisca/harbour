import { markBeside } from '../lib/split'
import { EditorContent, getHTMLFromFragment, useEditor, type Editor } from '@tiptap/react'
import clsx from 'clsx'
import { useIsMutating, useQueryClient } from '@tanstack/react-query'
import type { Node as PMNode, Schema } from '@tiptap/pm/model'
import { useEffect, useRef, useState } from 'react'
import { tidyMarkdown } from '../lib/markdown'
import { openLink } from '../lib/openLink'
import { Toolbar } from './editor/Toolbar'
import LinkBubble, { tappedLink, type TappedLink } from './editor/LinkBubble'
import { extensions } from './editor/extensions'
import { insertImages, keepPictures } from './editor/pictures'
import { pasteInto } from './editor/paste'
import { useTickBoxes } from './editor/useTickBoxes'

interface Props {
  /** Only as tall as its text, for a note whose pages or recordings follow it. */
  compact?: boolean
  /** The note being edited, so it can't link to itself. */
  itemId: string
  content: string
  /** When `content` was saved, so a slow response or poll that read an older copy can be ignored. */
  updatedAt: string
  /** The `body_version` of `content`. */
  version: string
  /** Called with the version the editor's text is based on whenever it takes `content`. */
  onSynced: (version: string) => void
  onChange: (html: string) => void
  onUploadImage: (file: File) => Promise<string>
  /** Keeps a copy of a picture pasted from another site, returning the copy's address. */
  onKeepPicture?: (url: string) => Promise<string>
  onOpenItem: (id: string) => void
}

const ITEM_HREF = /[?&]item=([0-9a-f]{32})/
const SAVE_DELAY_MS = 700

/** The note as last typed, not yet turned into HTML. */
interface Typed {
  doc: PMNode
  schema: Schema
}

export default function NoteEditor({
  compact,
  itemId,
  content,
  updatedAt,
  version,
  onSynced,
  onChange,
  onUploadImage,
  onKeepPicture,
  onOpenItem,
}: Props) {
  const qc = useQueryClient()
  const saving = useIsMutating({ mutationKey: ['save', itemId] }) > 0
  const newest = useRef(updatedAt)
  const openRef = useRef(onOpenItem)
  openRef.current = onOpenItem
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  const [tapped, setTapped] = useState<TappedLink | null>(null)
  const plainPaste = useRef(false)
  // The document as last typed. Turned into HTML only when it's saved: doing that on every keystroke costs a
  // long note several milliseconds each time.
  const pending = useRef<Typed | null>(null)
  const html = (p: Typed) => getHTMLFromFragment(p.doc.content, p.schema)
  const uploadRef = useRef(onUploadImage)
  uploadRef.current = onUploadImage
  const keepRef = useRef(onKeepPicture)
  keepRef.current = onKeepPicture
  const changeRef = useRef(onChange)
  changeRef.current = onChange
  const syncedRef = useRef(onSynced)
  syncedRef.current = onSynced

  const editor = useEditor({
    extensions: extensions(qc),
    content,
    editorProps: {
      attributes: {
        role: 'textbox',
        'aria-multiline': 'true',
        'aria-label': 'Note',
        class: 'prose prose-zinc dark:prose-invert max-w-none prose-p:my-2 prose-headings:tracking-tight',
      },
      handleClick: (_view, _pos, event) => {
        const link = (event.target as HTMLElement).closest('a')
        const href = link?.getAttribute('href') ?? ''
        const id = href.match(ITEM_HREF)?.[1]
        setTapped(null)
        // ⌘-click (Ctrl-click) a web link opens it in the browser; a plain click places the cursor to edit it, and
        // offers to open it.
        // In the desktop apps, window.open hands web links to the default browser.
        if (!id && (event.metaKey || event.ctrlKey) && /^(https?|mailto|tel):/i.test(href)) {
          event.preventDefault()
          openLink(href)
          return true
        }
        // Someone, or a file, picked after an @.
        if (!id && link?.textContent?.startsWith('@')) {
          event.preventDefault()
          openLink(href)
          return true
        }
        if (!id) {
          if (link && wrapper.current && /^(https?|mailto|tel):/i.test(href)) setTapped(tappedLink(link, href, event, wrapper.current))
          return false
        }
        event.preventDefault()
        // ⌘-click (Ctrl-click) opens the linked note side by side, on desktop.
        if (event.metaKey || event.ctrlKey) markBeside()
        openRef.current(id)
        return true
      },
      // Copying more than a line of text gives other apps Markdown as the plain text, so a checklist, list or table
      // pasted into a chat or a plain-text note keeps its shape. A few words within a line copy as they are.
      clipboardTextSerializer: (slice, view) => {
        const markdown = editorRef.current?.markdown
        const blocks = slice.content
        const { $from, $to } = view.state.selection
        if (!markdown || ($from.sameParent($to) && $from.parent.isTextblock)) return blocks.textBetween(0, blocks.size, '\n\n', '\n')
        return tidyMarkdown(markdown.serialize({ type: 'doc', content: blocks.toJSON() ?? [] }))
      },
      transformPasted: (slice) => {
        const srcs: string[] = []
        slice.content.descendants((node) => {
          if (node.type.name === 'image') srcs.push(node.attrs.src)
        })
        if (srcs.length && editorRef.current) {
          const editor = editorRef.current
          setTimeout(() => keepPictures(editor, srcs, keepRef.current))
        }
        return slice
      },
      // Shift-paste ("paste as plain text") keeps Markdown marks as they are.
      handleKeyDown: (_view, event) => {
        plainPaste.current = event.shiftKey && event.key.toLowerCase() === 'v' && (event.metaKey || event.ctrlKey)
        return false
      },
      handlePaste: (view, event) => {
        const wasPlain = () => {
          const plain = plainPaste.current
          plainPaste.current = false
          return plain
        }
        return (
          !!editorRef.current && pasteInto(editorRef.current, view, event, { wasPlain, upload: uploadRef.current, keep: keepRef.current })
        )
      },
      handleDrop: (view, event) => {
        const files = Array.from(event.dataTransfer?.files ?? []).filter((f) => f.type.startsWith('image/'))
        if (!files.length || !editorRef.current) return false
        event.preventDefault()
        event.stopPropagation()
        const pos = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos
        insertImages(editorRef.current, files, uploadRef.current, pos)
        return true
      },
    },
    onBlur: () => setTapped(null),
    onUpdate: ({ editor }) => {
      setTapped(null)
      pending.current = { doc: editor.state.doc, schema: editor.schema }
      clearTimeout(timer.current)
      timer.current = setTimeout(() => {
        if (pending.current !== null) changeRef.current(html(pending.current))
        pending.current = null
      }, SAVE_DELAY_MS)
    },
  })
  const editorRef = useRef<Editor | null>(null)
  editorRef.current = editor

  const wrapper = useRef<HTMLDivElement>(null)
  useTickBoxes(editor, wrapper)

  // The note can open from cache and then refetch, or change elsewhere (a checklist ticked on the Tasks page,
  // another device). Take the newer text, or the next keystroke would save the old one over it. Not while
  // typing or with edits unsaved, so the server's copy of our own save never moves the cursor.
  useEffect(() => {
    if (!editor || editor.isDestroyed || editor.isFocused || pending.current !== null || saving) return
    if (updatedAt < newest.current) return
    newest.current = updatedAt
    if (content !== editor.getHTML()) editor.commands.setContent(content, { emitUpdate: false })
    syncedRef.current(version)
  }, [editor, content, updatedAt, version, saving])

  // Flush unsaved edits when switching away from the note, and when the tab is hidden or closed, which is the
  // last moment a phone or a closing browser gives.
  useEffect(() => {
    const flush = () => {
      clearTimeout(timer.current)
      if (pending.current !== null) changeRef.current(html(pending.current))
      pending.current = null
    }
    const hidden = () => document.visibilityState === 'hidden' && flush()
    document.addEventListener('visibilitychange', hidden)
    window.addEventListener('pagehide', flush)
    return () => {
      document.removeEventListener('visibilitychange', hidden)
      window.removeEventListener('pagehide', flush)
      flush()
    }
  }, [])

  return (
    <div ref={wrapper} className={clsx('relative', compact && 'compact')}>
      {editor && <Toolbar editor={editor} />}
      <EditorContent editor={editor} />
      {tapped && <LinkBubble link={tapped} onDone={() => setTapped(null)} />}
    </div>
  )
}
