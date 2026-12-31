/** The app mark, in the palette's accent. The same drawing as public/favicon.svg, which stays violet for the browser tab. */
export function Logo({ className = '' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={`size-7 shrink-0 ${className}`} aria-hidden="true">
      <rect width="32" height="32" rx="8" className="fill-accent" />
      <path
        d="M10.5 9.5v13M21.5 9.5v13M10.5 16.5c1.83-1.6 3.67-1.6 5.5 0s3.67 1.6 5.5 0"
        fill="none"
        stroke="#fff"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
