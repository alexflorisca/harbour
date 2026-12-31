import type { LucideIcon } from 'lucide-react'

/** One thing the + can add. */
export interface Add {
  icon: LucideIcon
  label: string
  run: () => void
  /** The one that stands out. */
  strong?: boolean
  /** The keyboard's way to it, written the Mac way. */
  keys?: string
}

/** Everything the + can add, in the order every menu shows it. */
export interface Adds {
  /** What's added most: a note, a task, a journal entry, and speaking any of them. */
  main: Add[]
  /** The rest: a recipe, a meeting. */
  more: Add[]
  /** Files chosen or photographed, whatever they are. */
  onFiles: (files: File[]) => void
  /** Opens the phone's document scanner. Absent where there is none, and the camera takes a photo instead. */
  onScan?: () => void
}
