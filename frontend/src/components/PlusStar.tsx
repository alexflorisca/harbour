import { createLucideIcon } from 'lucide-react'

/** A + with a star: adding by saying what you want in plain words, for the AI to work out. */
export default createLucideIcon('plus-star', [
  ['path', { d: 'M3 14h14', key: 'across' }],
  ['path', { d: 'M10 7v14', key: 'down' }],
  ['path', { d: 'M19 .8c.5 2.6 1.6 3.7 4.2 4.2-2.6.5-3.7 1.6-4.2 4.2-.5-2.6-1.6-3.7-4.2-4.2 2.6-.5 3.7-1.6 4.2-4.2Z', fill: 'currentColor', stroke: 'none', key: 'star' }],
])
