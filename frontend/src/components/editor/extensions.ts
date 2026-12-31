import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import { TableKit } from '@tiptap/extension-table'
import TaskItem from '@tiptap/extension-task-item'
import TaskList from '@tiptap/extension-task-list'
import Youtube from '@tiptap/extension-youtube'
import { Markdown } from '@tiptap/markdown'
import StarterKit from '@tiptap/starter-kit'
import { youtubeVideo, youtubeWatchUrl } from '../../lib/youtube'
import type { QueryClient } from '@tanstack/react-query'
import { CodeBlock } from '../codeBlock'
import { WebClip } from '../webClip'
import { DriveNames } from './driveNames'
import { Mentions } from './mentions'
import { PhoneNumbers } from './phoneNumbers'

/**
 * A YouTube video, played in the note. It keeps the video's own page as its address, plays from YouTube's
 * no-cookie player, and copies out (and exports) as that address on a line of its own.
 */
const Video = Youtube.extend({
  renderMarkdown: (node: { attrs?: { src?: string; start?: number } }) => {
    const video = youtubeVideo(node.attrs?.src ?? '')
    return video ? youtubeWatchUrl({ id: video.id, start: node.attrs?.start || video.start }) : (node.attrs?.src ?? '')
  },
}).configure({
  addPasteHandler: false,
  nocookie: true,
  // YouTube's player won't play without knowing which site it's on.
  HTMLAttributes: { referrerpolicy: 'strict-origin-when-cross-origin', title: 'YouTube video' },
})

/** A checklist item that ⌘Enter (Ctrl+Enter) ticks or unticks, as in most note apps, without leaving the line. */
const ChecklistItem = TaskItem.extend({
  addKeyboardShortcuts() {
    return {
      ...this.parent?.(),
      'Mod-Enter': ({ editor }) => {
        const { $from } = editor.state.selection
        for (let d = $from.depth; d > 0; d--) {
          const node = $from.node(d)
          if (node.type.name !== this.name) continue
          editor.view.dispatch(editor.state.tr.setNodeMarkup($from.before(d), undefined, { ...node.attrs, checked: !node.attrs.checked }))
          return true
        }
        return false
      },
    }
  },
})

/** What a note can hold. `queryClient` looks up the names of Drive files it links to. */
export const extensions = (queryClient?: QueryClient) => [
  StarterKit.configure({ link: { openOnClick: false, autolink: true }, codeBlock: false }),
  CodeBlock,
  Placeholder.configure({ placeholder: 'Start writing, or paste an image…' }),
  TaskList,
  ChecklistItem.configure({ nested: true }),
  Image,
  Video,
  // Web pages clipped with their layout.
  WebClip,
  // Tables come in from imports, web pages, emails and agents; without this they'd be flattened to one line.
  TableKit.configure({ table: { resizable: false } }),
  Markdown,
  DriveNames.configure({ queryClient }),
  PhoneNumbers,
  Mentions,
]
