import clsx from 'clsx'
import { Columns2, Moon, PanelLeftClose, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toggleBeside, useSplit } from '../../lib/split'
import { applyTheme, crossFade } from '../../lib/theme'
import HistoryButtons from '../HistoryButtons'
import { Logo } from '../Logo'

function useDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  useEffect(() => {
    const sync = () => setDark(document.documentElement.classList.contains('dark'))
    window.addEventListener('themechange', sync)
    return () => window.removeEventListener('themechange', sync)
  }, [])
  return dark
}

/** The app's name, with back and forward, the theme, the side page, and shrinking the sidebar. */
export function Header({ onCollapse }: { onCollapse?: () => void }) {
  const dark = useDark()
  const split = useSplit()
  return (
    <div className="flex items-center gap-2 px-4 pt-4 pb-3 md:gap-0 md:pr-1">
      <Logo />
      <span className="min-w-0 truncate text-[0.9375rem] md:ml-2 font-semibold tracking-tight">Harbour</span>
      <HistoryButtons />
      <button
        title="Toggle theme"
        className="press rounded-lg p-2.5 text-faint hover:bg-raised hover:text-ink md:p-1"
        onClick={() => {
          crossFade(() => applyTheme(dark ? 'light' : 'dark'))
        }}
      >
        {dark ? <Sun key="sun" size={17} className="animate-tick" /> : <Moon key="moon" size={17} className="animate-tick" />}
      </button>
      <button
        onClick={toggleBeside}
        title={split.url ? 'Close the side page' : 'Side by side: open a second page beside this one (or Shift-click a place)'}
        aria-label={split.url ? 'Close the side page' : 'Open side by side'}
        aria-pressed={!!split.url}
        className={clsx('press hidden rounded-lg p-1 hover:bg-raised hover:text-ink md:block', split.url ? 'text-accent' : 'text-faint')}
      >
        <Columns2 size={17} />
      </button>
      {onCollapse && (
        <button
          onClick={onCollapse}
          title="Shrink the sidebar to icons"
          aria-label="Shrink the sidebar to icons"
          className="tap press rounded-lg p-1 text-faint hover:bg-raised hover:text-ink"
        >
          <PanelLeftClose size={17} />
        </button>
      )}
    </div>
  )
}
