# Choose

Picks one of a few: an account, an order, a category, how often. A button says what is chosen now and opens the app's own menu of the choices (`PopMenu`), with a tick on the current one. Use it everywhere instead of the browser's `<select>`, whose list looks different on every device. The one exception is the language of a code block, inside the editor.

- As it comes it looks like a `field`, with a small chevron, for forms and Settings. `field field-small` where it sits in a row.
- Give it `className` and `children` for a look of its own: an icon (Sort), a chip (a task's Repeat), a word in a sentence. Then pass `heading` if the button doesn't make plain what is being chosen.
- Beside a page's title it's a `HeaderPicker`.
- For two to four choices worth seeing at once use a segmented control (`Tabs`) instead.

The menu opens below, or above where there's no room, starts on the current choice, and scrolls when long. Arrow keys and first letters move through it. Esc and Android's Back close only the menu.
