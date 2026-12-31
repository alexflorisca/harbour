import { TextSelection } from '@tiptap/pm/state'
import type { EditorView } from '@tiptap/pm/view'
import { youtubeVideo, youtubeWatchUrl, type YoutubeVideo } from '../../lib/youtube'
import type { Editor } from '@tiptap/react'
import { looksLikeMarkdown } from '../../lib/markdown'
import { tidyCodeBlock } from '../codeBlock'
import { insertImages, keepPictures } from './pictures'

/**
 * Puts the video in place of the empty line the caret is on, then carries on writing on the line after it. False
 * on a line with text, over a selection, or where a video can't go (the first line of a list item), so the address
 * is pasted as a link.
 */
function embedVideo(view: EditorView, video: YoutubeVideo): boolean {
  const { state } = view
  const { selection, schema } = state
  const { $from } = selection
  const type = schema.nodes.youtube
  if (!type || !selection.empty || !$from.parent.isTextblock || $from.parent.content.size || $from.depth < 1) return false
  if (!$from.node(-1).canReplaceWith($from.index(-1), $from.index(-1) + 1, type)) return false
  const node = type.create({ src: youtubeWatchUrl({ id: video.id, start: 0 }), start: video.start })
  const tr = state.tr.replaceWith($from.before(), $from.after(), node)
  const after = $from.before() + node.nodeSize
  if (!tr.doc.resolve(after).nodeAfter?.isTextblock) tr.insert(after, schema.nodes.paragraph.create())
  view.dispatch(tr.setSelection(TextSelection.create(tr.doc, after + 1)).scrollIntoView())
  return true
}

interface PasteOptions {
  /** Whether this is a Shift-paste, which keeps Markdown marks as they are. */
  wasPlain: () => boolean
  upload: (file: File) => Promise<string>
  keep?: (url: string) => Promise<string>
}

/** Pastes what needs more than the editor does by itself: pictures, videos, Markdown and code. False leaves it to it. */
export function pasteInto(editor: Editor, view: EditorView, event: ClipboardEvent, { wasPlain, upload, keep }: PasteOptions): boolean {
  const data = event.clipboardData
  if (!data) return false
  const files = Array.from(data.files).filter((f) => f.type.startsWith('image/'))
  if (files.length) {
    insertImages(editor, files, upload)
    return true
  }
  // Markdown copied as plain text (from a chatbot, a README, Obsidian) is pasted formatted. Anything that
  // comes with its own HTML, or goes into a code block, is pasted as it is.
  const text = data.getData('text/plain')
  const plain = wasPlain()
  const { $from } = view.state.selection
  // Code pasted into an empty code block is laid out straight away, as it would be on leaving the block.
  if ($from.parent.type.name === 'codeBlock' && !$from.parent.textContent) {
    const pos = $from.before()
    setTimeout(() => void tidyCodeBlock(view, pos))
    return false
  }
  if (plain || $from.parent.type.spec.code) return false
  // A YouTube address pasted on an empty line becomes the video, playable in the note. Pasted into a line of
  // text it stays a link.
  const video = youtubeVideo(text)
  if (video && embedVideo(view, video)) return true
  if (data.types.includes('text/html')) return false
  if (!looksLikeMarkdown(text) || !editor.markdown) return false
  const doc = editor.markdown.parse(text)
  // One line of text joins the paragraph it's pasted into instead of starting a new one.
  const only = doc.content?.length === 1 && doc.content[0].type === 'paragraph' ? doc.content[0].content : null
  const inserted = editor.commands.insertContent(only ?? doc.content ?? [])
  keepPictures(
    editor,
    [...text.matchAll(/!\[[^\]]*\]\(<?([^)\s>]+)/g)].map((m) => m[1]),
    keep,
  )
  return inserted
}
