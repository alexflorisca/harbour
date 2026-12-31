import clsx from 'clsx'
import { UserRound } from 'lucide-react'
import { useState } from 'react'

/**
 * Someone's contact photo. Without one it is a plain outline of a person, never their initial, which says nothing
 * about who they are. A list where nobody has a photo leaves these out.
 */
export default function Avatar({ photo, className = 'size-9' }: { photo?: string | null; className?: string }) {
  const [failed, setFailed] = useState<string | null>(null)
  if (photo && photo !== failed)
    return (
      <img
        src={photo}
        alt=""
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setFailed(photo)}
        className={clsx('shrink-0 rounded-full object-cover', className)}
      />
    )
  return (
    <span aria-hidden className={clsx('grid shrink-0 place-items-center rounded-full bg-raised text-faint', className)}>
      <UserRound className="size-1/2" strokeWidth={1.75} />
    </span>
  )
}
