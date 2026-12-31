import { Link } from 'react-router-dom'

/** For a page that needs an AI, when none is set up. */
export function ChooseAi() {
  return (
    <Link to="/settings?tab=connections" className="btn-primary">
      Choose an AI
    </Link>
  )
}
