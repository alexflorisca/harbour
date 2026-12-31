/** The event or trip an address in Harbour leads to, to open over the page the link is on. */
export function opens(href: string): Record<string, string> | null {
  const u = new URL(href, window.location.origin)
  if (u.origin !== window.location.origin) return null
  const event = u.pathname === '/calendar' && u.searchParams.get('event')
  const account = u.searchParams.get('account')
  if (event) return { event, ...(account ? { account } : {}) }
  const trip = u.pathname === '/trips' && u.searchParams.get('trip')
  // `trip` is the trip's own page.
  return trip ? { journey: trip } : null
}
