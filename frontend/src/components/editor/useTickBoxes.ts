import type { Editor } from '@tiptap/react'
import { useEffect, type RefObject } from 'react'

/** TipTap focuses the editor when a box is ticked, which on a phone jumps to the caret (often the top) and opens the
 *  keyboard. Catching the change first sets the box without focusing. */
export function useTickBoxes(editor: Editor | null, wrapper: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const dom = wrapper.current
    if (!editor || !dom) return
    const onChange = (e: Event) => {
      const box = e.target
      if (!(box instanceof HTMLInputElement) || box.type !== 'checkbox') return
      const li = box.closest('li[data-checked]')
      if (!li) return
      e.stopPropagation()
      const { state } = editor.view
      const $pos = state.doc.resolve(editor.view.posAtDOM(li, 0))
      for (let d = $pos.depth; d > 0; d--) {
        const node = $pos.node(d)
        if (node.type.name !== 'taskItem') continue
        editor.view.dispatch(state.tr.setNodeMarkup($pos.before(d), undefined, { ...node.attrs, checked: box.checked }))
        return
      }
    }
    dom.addEventListener('change', onChange, true)
    return () => dom.removeEventListener('change', onChange, true)
  }, [editor, wrapper])
}
