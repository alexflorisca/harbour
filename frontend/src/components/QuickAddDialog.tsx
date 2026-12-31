import { createPortal } from 'react-dom'
import { sheetHost } from '../lib/leaving'
import { Check } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { Task } from '../api'
import { whenLabel } from '../lib/tasks'
import { useGiveBack } from '../lib/giveBack'
import { useKeepFocus } from '../lib/keepFocus'
import { useEscape } from '../lib/useKeydown'
import QuickAdd from './QuickAdd'

const CLOSE_AFTER_MS = 1400

/** ⌥T from anywhere: add a task without leaving what you're doing. The task settles into the card, then the card
 * leaves on its own, unless you start typing the next one. */
export default function QuickAddDialog({ onClose }: { onClose: () => void }) {
  const [added, setAdded] = useState<Task | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => {
    return () => clearTimeout(timer.current)
  }, [])
  const [panel, setPanel] = useState<HTMLElement | null>(null)
  useEscape(onClose)
  useGiveBack(panel)
  useKeepFocus(panel)
  return createPortal(
    <div className="animate-fade fixed inset-0 z-[61] flex items-start justify-center p-4 pt-[18vh] scrim" onMouseDown={onClose}>
      <div
        ref={setPanel}
        role="dialog"
        aria-modal
        aria-label="New task"
        className="animate-pop w-full max-w-lg rounded-2xl bg-panel p-3 shadow-float"
        onMouseDown={(e) => e.stopPropagation()}
        onKeyDown={(e) => {
          if (e.key.length === 1) clearTimeout(timer.current)
        }}
      >
        <QuickAdd
          autoFocus
          onAdded={(t) => {
            setAdded(t)
            clearTimeout(timer.current)
            timer.current = setTimeout(onClose, CLOSE_AFTER_MS)
          }}
        />
        {added ? (
          <p key={added.id} role="status" className="mt-2 flex animate-enter items-center gap-2 px-1 text-sm">
            <span className="grid size-4.5 shrink-0 place-items-center rounded-full bg-accent text-white">
              <Check size={11} strokeWidth={3} className="animate-tick" />
            </span>
            <span className="min-w-0 truncate">{added.text}</span>
            {added.due && <span className="shrink-0 text-xs text-muted">{whenLabel(added)}</span>}
          </p>
        ) : (
          <p className="mt-2 px-1 text-2xs text-faint">
            Enter to add · Esc to close · “tomorrow”, “at 3pm”, “every monday” and “#list” are picked out
          </p>
        )}
      </div>
    </div>,
    sheetHost(),
  )
}
