import clsx from 'clsx'
import { Check, Monitor, Moon, Palette, Sun, Type } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import Tabs from '../../components/Tabs'
import { applyTextSize, getTextSize, TEXT_SIZES } from '../../lib/textSize'
import { applyPalette, applyTheme, crossFade, getPalette, getTheme, PALETTES, type Theme } from '../../lib/theme'
import { Card } from './parts'

const MODES: { id: Theme; label: string; icon: ReactNode }[] = [
  { id: 'light', label: 'Light', icon: <Sun size={15} /> },
  { id: 'dark', label: 'Dark', icon: <Moon size={15} /> },
  { id: 'system', label: 'Match device', icon: <Monitor size={15} /> },
]

export function ThemePicker() {
  const [mode, setMode] = useState(getTheme)
  const [palette, setPalette] = useState(getPalette)
  useEffect(() => {
    const sync = () => setMode(getTheme())
    window.addEventListener('themechange', sync)
    return () => window.removeEventListener('themechange', sync)
  }, [])
  return (
    <Card icon={<Palette size={18} />} title="Theme" description="Light or dark, and the colours used across the app, on this device only.">
      <Tabs
        label="Light or dark"
        current={mode}
        tabs={MODES.map((m) => ({ key: m.id, label: m.label, icon: m.icon, go: () => crossFade(() => applyTheme(m.id)) }))}
      />
      <div role="radiogroup" aria-label="Colours" className="grid grid-cols-3 gap-2 sm:grid-cols-5">
        {PALETTES.map((p) => (
          <button
            key={p.id}
            role="radio"
            aria-checked={palette === p.id}
            onClick={() => {
              crossFade(() => applyPalette(p.id))
              setPalette(p.id)
            }}
            className={clsx(
              'flex flex-col items-center gap-2 rounded-xl border px-2 py-3 text-sm',
              palette === p.id ? 'border-accent bg-accent-soft font-medium text-accent' : 'border-line text-muted hover:text-ink',
            )}
          >
            <span className="grid size-8 place-items-center rounded-full text-white" style={{ background: p.swatch }}>
              {palette === p.id && <Check size={16} className="animate-tick" />}
            </span>
            {p.label}
          </button>
        ))}
      </div>
    </Card>
  )
}

export function Appearance() {
  const [size, setSize] = useState(getTextSize)
  return (
    <Card icon={<Type size={18} />} title="Text size" description="Makes text, menus and icons bigger across the app, on this device only.">
      <div role="radiogroup" aria-label="Text size" className="flex flex-wrap gap-2">
        {TEXT_SIZES.map((s) => (
          <button
            key={s.id}
            role="radio"
            aria-checked={size === s.id}
            onClick={() => {
              applyTextSize(s.id)
              setSize(s.id)
            }}
            className={clsx(
              'rounded-lg border px-3 py-2',
              size === s.id ? 'border-accent bg-accent-soft text-accent' : 'border-line text-muted hover:text-ink',
            )}
            style={{ fontSize: `${s.scale * 0.875}rem` }}
          >
            {s.label}
          </button>
        ))}
      </div>
    </Card>
  )
}
