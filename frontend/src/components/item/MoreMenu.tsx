import { Ellipsis } from 'lucide-react'
import { useCallback, useRef, useState, type ReactNode } from 'react'
import PopMenu, { PopMenuItem } from '../PopMenu'
import { ToolButton } from './parts'

/** An action in the menu, or something falsy where one doesn't apply. `apart` draws a line above it, to start a new group. */
export type MenuAction =
  false | null | undefined | '' | { icon: ReactNode; label: string; danger?: boolean; apart?: boolean; onClick: () => void }

/** The item's less used actions, behind one button. */
export default function MoreMenu({
  actions,
  icon = <Ellipsis size={15} />,
  label = 'More',
}: {
  actions: MenuAction[]
  icon?: ReactNode
  label?: string
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const box = useRef<HTMLDivElement>(null)
  const close = useCallback(() => setAnchor(null), [])
  const shown = actions.filter((a) => !!a)
  return (
    <div ref={box}>
      <ToolButton icon={icon} label={label} onClick={() => setAnchor(box.current?.querySelector('button') ?? null)} />
      {anchor && (
        <PopMenu label={label} anchor={anchor} onClose={close}>
          {shown.map((a, i) => (
            <div key={i} role="none">
              {a.apart && i > 0 && <hr className="mx-2.5 my-1 border-line" />}
              <PopMenuItem
                icon={a.icon}
                danger={a.danger}
                onClick={() => {
                  close()
                  a.onClick()
                }}
              >
                {a.label}
              </PopMenuItem>
            </div>
          ))}
        </PopMenu>
      )}
    </div>
  )
}
