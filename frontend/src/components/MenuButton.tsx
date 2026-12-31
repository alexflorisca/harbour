import { Menu } from 'lucide-react'
import { useOpenDrawer } from '../lib/drawer'

export default function MenuButton() {
  const open = useOpenDrawer()
  return (
    <button onClick={open} aria-label="Open menu" className="press -ml-2 rounded-lg p-2 text-muted active:bg-raised md:hidden">
      <Menu className="size-5" />
    </button>
  )
}
