// Whether the sidebar's folders stay as they were left when Harbour is next opened, chosen per device.

const KEEP = 'sidebar-keep-open'
const OPEN = 'sidebar-open'

export const foldersKept = () => localStorage.getItem(KEEP) !== 'no'

function saved(): Record<string, boolean> {
  try {
    return (foldersKept() && JSON.parse(localStorage.getItem(OPEN) ?? '{}')) || {}
  } catch {
    return {}
  }
}

/** The folders opened (true) or closed (false) by hand, by name. */
export const foldersLeftOpen = saved()

/** Remembers how the folders are now, if that's wanted. */
export function keepFolders() {
  if (foldersKept()) localStorage.setItem(OPEN, JSON.stringify(foldersLeftOpen))
}

export function setFoldersKept(keep: boolean) {
  if (keep) localStorage.removeItem(KEEP)
  else {
    localStorage.setItem(KEEP, 'no')
    localStorage.removeItem(OPEN)
  }
  keepFolders()
}
