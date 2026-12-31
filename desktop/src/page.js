// Runs in Harbour's pages before their own code. The page speaks to the app only by opening harbour-app:// links,
// which the app catches (see `navigated` in main.rs), so nothing the server sends can reach the computer itself.
;(() => {
  // The app's own page looks after itself.
  if (location.protocol === 'tauri:' || location.hostname === 'tauri.localhost') return
  const send = (message) => (location.href = 'harbour-app://' + message)

  addEventListener('DOMContentLoaded', () => {
    // Anything but Harbour is a proxy saying the server is down, or the web view saying so on a page of its own. The
    // empty page a window starts with, and files the server sends, are neither.
    const empty = location.href === 'about:blank' && !document.body?.textContent.trim()
    if (!document.getElementById('root') && !empty && !location.pathname.startsWith('/api/')) send('unreachable')
  })
  if (!/^https?:$/.test(location.protocol)) return

  window.harbourDesktop = { version: __VERSION__, send }

  addEventListener('keydown', (e) => {
    if (__CAPTURE__ && e.key === 'Escape') send('close')
    if (!__LINUX__ || __CAPTURE__) return
    // Windows' web view has these already.
    const command = e.ctrlKey && !e.altKey && !e.shiftKey
    if (e.key === 'F5' || (command && e.key.toLowerCase() === 'r')) location.reload()
    else if (command && e.key.toLowerCase() === 'q') send('quit')
    else if (e.altKey && !e.ctrlKey && e.key === 'ArrowLeft') history.back()
    else if (e.altKey && !e.ctrlKey && e.key === 'ArrowRight') history.forward()
    else return
    e.preventDefault()
  })

  // On Linux the app hears of frames' addresses along with the page's own and can't tell them apart. Taking the page's
  // here means any other it hears of belongs to a frame, such as a video in a note.
  if (__LINUX__ && window.navigation) {
    navigation.addEventListener('navigate', (e) => {
      const to = new URL(e.destination.url)
      if (!/^https?:$/.test(to.protocol) || to.origin === location.origin) return
      e.preventDefault()
      send('open?url=' + encodeURIComponent(to.href))
    })
    // Not before the page has loaded, as opening any link stops one that hasn't.
    addEventListener('load', () => send('frames'))
  }
})()
