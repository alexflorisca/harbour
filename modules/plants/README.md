# Plants

The plants at home, one card per kind, with a drawing of it; tapping one opens how to care for it, and one due a check can be marked
watered on its card. Each plant has a repeating task on the Plants list ("Check and water: Peace lily") at the gap its care
suggests, so watering shows in Tasks and on Home. Watered today on the card ticks it and starts the gap again.

## Where names and care come from

- **Pl@ntNet** ([my.plantnet.org](https://my.plantnet.org/)) names a plant from a photo. Free for personal use,
  500 identifications a day. A weak guess offers the other likely plants as chips.
- **Perenual** ([perenual.com](https://perenual.com/docs/api)) gives watering, light, care level and whether it
  harms pets. Free for personal use with a daily limit. Some species need a paid plan; for those Claude or the plain routine
  is used instead.

Paste both keys on the Plants page (the key button, top right). Without them, Claude names plants and writes their
care when Harbour has Claude set up; otherwise plants are named by hand and get a plain weekly check.

The in-app camera stays open: snap each plant, then Done. Every photo becomes its own plant; a kind already
there (or snapped twice) is left out. The photo is shown while the name is in doubt; after that the card has its drawing.

## The drawings

Each card has a drawing of the plant's kind in Harbour's colours, never a stock photo. `backend/looks.py` says what a
kind looks like in a few words (a peace lily is `stalks lance spathe white`): how it grows, its leaves, their markings and
its flower. Some 180 kinds are listed there, so the drawing is right at once and without an AI. The AI then describes each
plant once, which covers kinds that aren't listed and varieties of those that are. It's sent the plant's name, not its photo.

`frontend/drawing` draws any combination of those words. A new word goes in both `looks.py` and `look.ts` (a test
compares them).
