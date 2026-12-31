/**
 * Runs before anything is painted, so the app opens in its own colours. The rest of the app loads after the first
 * paint, too late for that. vite.config.ts puts it at the top of the page, in a file of its own.
 */
{
  const html = document.documentElement
  // The same as applyTheme and applyPalette in lib/theme.ts, which run once the app has loaded.
  const theme = localStorage.getItem('theme')
  html.classList.toggle('dark', theme === 'dark' || (theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches))
  const palette = localStorage.getItem('palette')
  if (palette) html.dataset.palette = palette

  // Changing to a new version by itself (appShell.ts), a picture of the old one stays up until the new one is drawn.
  const renewing = sessionStorage.getItem('renewing')
  if (renewing) {
    sessionStorage.removeItem('renewing')
    history.replaceState(JSON.parse(renewing), '')
    const style = document.createElement('style')
    style.textContent = `@view-transition { navigation: auto }
      @keyframes stay { to { opacity: 1 } }
      ::view-transition-old(root) { animation: stay 1.5s; mix-blend-mode: normal }
      ::view-transition-new(root) { animation: none; opacity: 0 }`
    document.head.append(style)
    const drawn = new Promise((resolve) => addEventListener('drawn', resolve, { once: true }))
    addEventListener('pagereveal', ({ viewTransition }) => {
      if (!viewTransition) return void style.remove()
      viewTransition.ready.catch(() => {})
      viewTransition.finished.finally(() => style.remove())
      void drawn.then(() => viewTransition.skipTransition())
    })
  }
}
