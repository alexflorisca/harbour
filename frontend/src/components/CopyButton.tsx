import clsx from 'clsx'
import { Check, Copy } from 'lucide-react'
import { useEffect, useState } from 'react'
import { copyText } from '../lib/copy'

/** Copies something shown beside it, such as a phone number, and ticks once it has. */
export default function CopyButton({
  text,
  className,
  inSearch,
}: {
  text: string
  className?: string
  /** In the search, where the keys stay with the box. */ inSearch?: boolean
}) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(t)
  }, [copied])
  return (
    <button
      type="button"
      tabIndex={inSearch ? -1 : undefined}
      onMouseDown={inSearch ? (e) => e.preventDefault() : undefined}
      onClick={() => void copyText(text).then(setCopied)}
      aria-label={copied ? `Copied ${text}` : `Copy ${text}`}
      title={copied ? 'Copied' : 'Copy'}
      className={clsx('press tap relative shrink-0 rounded-lg text-faint hover:bg-raised hover:text-ink', className)}
    >
      {copied ? <Check size={14} strokeWidth={2.5} className="animate-tick text-accent" /> : <Copy size={14} />}
    </button>
  )
}
