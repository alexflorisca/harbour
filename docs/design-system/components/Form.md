# Form

Making something and changing it open the same popup, over the page: a contact, a trip, a habit, a goal, an account, a set of keys. Use `FormSheet` (`components/FormSheet.tsx`); never open a form in the middle of a page, where it pushes everything down.

`<FormSheet title action onSubmit onClose ready changed remove>`

- The title says what is happening: “New trip”, “Edit trip”.
- At the bottom right, Cancel (`btn-text`) and then the action (`btn-primary`): “Add trip” for something new, “Save” for a change. The action is faded until `ready`. There is no X, since Cancel is there.
- `remove` puts Delete or Remove at the bottom left. In red only when it can't be undone.
- `changed` stops a slide down from losing what was typed.
- The question sheet (`ask()`) looks the same when it asks for something to be typed, such as a notebook's name.

Two things are written in differently, on purpose: a new event, which is a sentence and chips, and a new task, which is one line.

## Fields

Every box to type or choose in is `field` (`index.css`): `raised`, no border, `radius-lg`, 15px text on phones and 14px on desktop, `faint` placeholder, and a soft `accent` ring while it has the focus. `field-small` is for one inside a row. Dates use `DateField` with the same class.

A field's name is above it in 12px `muted` (`Labelled`). Leave the name out only when the placeholder says it all and it is the first thing asked (“Where to?”). The placeholder is an example, never the only place the meaning is given.

A note's title, a receipt's lines and an event's title have no box: they are the page itself, written in where they show.
