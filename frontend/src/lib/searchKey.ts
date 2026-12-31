/**
 * The search key on a phone's keyboard puts the keyboard away, so what was found while typing can be seen.
 * A search that does something of its own with Enter says so with `preventDefault`.
 */
export function searchKeyHidesKeyboard() {
  document.addEventListener('keydown', (e) => {
    const box = e.target
    if (e.key !== 'Enter' || e.defaultPrevented || !(box instanceof HTMLInputElement) || box.enterKeyHint !== 'search') return
    if (matchMedia('(pointer: coarse)').matches) box.blur()
  })
}
