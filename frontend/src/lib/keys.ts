/** Shortcut names as this computer's keyboard shows them: ⌘ and ⌥ on a Mac or iPad, Ctrl and Alt elsewhere. */
export const MAC = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/.test(navigator.platform)
export const MOD = MAC ? '⌘' : 'Ctrl+'
export const ALT = MAC ? '⌥' : 'Alt+'

const NAMES: [string, string][] = [
  ['⇧⌘', 'Ctrl+Shift+'],
  ['⌘', 'Ctrl+'],
  ['⌥', 'Alt+'],
  ['⇧', 'Shift+'],
  ['⌫', 'Backspace'],
  ['↵', 'Enter'],
]

/** A shortcut written the Mac way ("⌘K", "⌥T adds…"), in this keyboard's words. */
export const keys = (s: string) => (MAC ? s : NAMES.reduce((out, [mac, name]) => out.replaceAll(mac, name), s))
