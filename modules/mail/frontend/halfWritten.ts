import type { Lines } from './Recipients'

/** An answer left before it was sent. */
export interface HalfWritten {
  /** The message it answers. */
  id: string
  kind: 'reply' | 'forward'
  text: string
  lines: Lines
  files: File[]
  nudge: string | null
}

/** Answers left half written, by conversation: closing an email never loses what was typed, and opening it again shows
 * it as it was. Kept until Harbour is closed or reloaded. */
export const halfWritten = new Map<string, HalfWritten>()
