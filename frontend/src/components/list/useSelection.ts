import { useEffect, useRef, useState } from 'react'
import { useKeydown } from '../../lib/useKeydown'

/** Which rows of a list are ticked. A list that changes to show something else starts with none. */
export function useSelection(listKey: string) {
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [selecting, setSelecting] = useState(false)
  // Where a Shift-click selects from: the row clicked last.
  const anchor = useRef<string | null>(null)
  const clear = () => {
    setSelected(new Set())
    setSelecting(false)
  }
  useEffect(clear, [listKey])

  const choosing = selecting || selected.size > 0
  useKeydown((e) => {
    if (e.key === 'Escape') clear()
  }, choosing)

  /** Changes the selection if the click was meant to. False when it should open the row instead. */
  const click = (e: React.MouseEvent, id: string, ids: string[]) => {
    if (e.shiftKey && anchor.current) {
      const [from, to] = [ids.indexOf(anchor.current), ids.indexOf(id)].sort((x, y) => x - y)
      if (from >= 0) {
        setSelected((s) => new Set([...s, ...ids.slice(from, to + 1)]))
        return true
      }
    }
    anchor.current = id
    if (!e.metaKey && !e.ctrlKey && !choosing) return false
    setSelected((s) => {
      const next = new Set(s)
      if (!next.delete(id)) next.add(id)
      return next
    })
    return true
  }

  return { selected, selecting, choosing, clear, click, start: () => setSelecting(true) }
}
