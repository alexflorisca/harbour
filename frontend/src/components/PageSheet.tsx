import { Maximize2 } from 'lucide-react'
import type { ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { ToolButton } from './item/parts'
import Sheet from './Sheet'
import SheetHeader from './SheetHeader'

/** For something that also has a page of its own: leaves what is beneath and goes there. */
export function OpenPage({ to }: { to: string }) {
  const navigate = useNavigate()
  return <ToolButton icon={<Maximize2 size={15} />} label="Open the page" onClick={() => navigate(to)} />
}

/** A page's content over another page: a trip, a place. `to` is the page, for whoever wants to go there. */
export default function PageSheet({
  title,
  detail,
  to,
  actions,
  onClose,
  children,
}: {
  title: string
  detail?: string
  to: string
  actions?: ReactNode
  onClose: () => void
  children: ReactNode
}) {
  return (
    <Sheet label={title} onClose={onClose} size="page">
      <SheetHeader
        title={title}
        detail={detail}
        actions={
          <>
            {actions}
            <OpenPage to={to} />
          </>
        }
        onClose={onClose}
      />
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto overscroll-contain px-5">{children}</div>
    </Sheet>
  )
}
