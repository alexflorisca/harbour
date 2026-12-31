import type { ReactNode } from 'react'
import { BrowserRouter } from 'react-router-dom'
import { Overlays } from '../shell/Overlays'
import { useOpenLinks } from '../shell/useOpenLinks'

function Shown() {
  useOpenLinks()
  return <Overlays />
}

/** A page at the browser's own address, with what opens over it, as the app's shell has them. */
export function Harbour({ children }: { children: ReactNode }) {
  return (
    <BrowserRouter>
      {children}
      <Shown />
    </BrowserRouter>
  )
}
