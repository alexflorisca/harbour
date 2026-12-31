import { Selection, type NodeSelection } from '@tiptap/pm/state'
import type { Editor } from '@tiptap/react'
import { toast } from 'sonner'

/** A picture on another site, as opposed to one already stored in Harbour or pasted as data. */
function isRemote(src: unknown): src is string {
  if (typeof src !== 'string' || !/^https?:\/\//i.test(src)) return false
  try {
    return new URL(src).origin !== window.location.origin
  } catch {
    return false
  }
}

/** Uploads pictures and puts them in the note, at `pos` or where the cursor is. */
export function insertImages(editor: Editor, files: File[], upload: (file: File) => Promise<string>, pos?: number) {
  for (const file of files) {
    upload(file)
      .then((src) => {
        const chain = editor.chain().focus()
        ;(pos !== undefined
          ? chain.insertContentAt(pos, { type: 'image', attrs: { src, alt: file.name } })
          : chain.setImage({ src, alt: file.name })
        )
          // The picture is left selected, so the next key typed would replace it: carry on writing after it.
          .command(({ tr }) => {
            if ((tr.selection as NodeSelection).node?.type.name !== 'image') return true
            const after = tr.selection.to
            // With nothing after the picture yet, give it a line to continue on.
            if (!Selection.findFrom(tr.doc.resolve(after), 1, true)) tr.insert(after, editor.schema.nodes.paragraph.create())
            const next = Selection.findFrom(tr.doc.resolve(after), 1, true)
            if (next) tr.setSelection(next)
            return true
          })
          .run()
      })
      .catch((e) => toast.error('The image didn’t upload', { description: (e as Error).message }))
  }
}

/** A picture pasted from a web page is copied into the note, then shown from the copy: the note then works offline,
 *  outlasts the site, and doesn't tell the site each time it's opened. If the copy fails the picture stays linked. */
export function keepPictures(editor: Editor, srcs: string[], keep: ((url: string) => Promise<string>) | undefined) {
  if (!keep) return
  for (const src of new Set(srcs.filter(isRemote))) {
    keep(src)
      .then((copy) => {
        if (editor.isDestroyed) return
        const { state } = editor.view
        const tr = state.tr
        state.doc.descendants((node, pos) => {
          if (node.type.name === 'image' && node.attrs.src === src) tr.setNodeMarkup(pos, undefined, { ...node.attrs, src: copy })
        })
        if (tr.docChanged) editor.view.dispatch(tr.setMeta('addToHistory', false))
      })
      .catch(() => {})
  }
}
