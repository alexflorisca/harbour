import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router-dom'

/** The way back at the top of a page that belongs to another: "← Trips". */
export default function BackLink({ to, children }: { to: string; children: string }) {
  return (
    <Link to={to} className="press inline-flex items-center gap-1.5 py-1 text-sm text-muted hover:text-ink">
      <ArrowLeft size={14} /> {children}
    </Link>
  )
}
