import { useState } from 'react'
import { foldersLeftOpen, keepFolders } from '../../lib/sidebarFolders'

// Opened or closed by hand, by name, kept while the app is open: the phone's drawer remounts the sidebar every time it
// opens, so this lives outside the component. Settings says whether it's also there the next time the app opens.
const openNow = foldersLeftOpen

/** Which of the sidebar's folders are open. */
export function useFolders(initially: Record<string, boolean>) {
  const [open, setOpen] = useState<Record<string, boolean>>(() => ({ ...initially, ...openNow }))
  const isOpen = (name: string, untouched = false) => open[name] ?? untouched
  const toggle = (name: string, untouched = false) => {
    openNow[name] = !isOpen(name, untouched)
    keepFolders()
    setOpen((o) => ({ ...o, [name]: openNow[name] }))
  }
  return { isOpen, toggle }
}
