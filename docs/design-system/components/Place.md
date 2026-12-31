# Place

Places are Home's ways on to the rest of the app (`pages/home/Places.tsx`), together with no headings. Until people choose their own they are Tasks, Email, Calendar, Notes, Plants, Cooking, Money and Habits, without what the sidebar hides or keeps under More. A module's link says its usual place with `home` (`home: false` to only be offered, as Contacts, Shopping and Journal are); one that doesn't say goes last.

They are chosen on Home itself, never in Settings. “Edit buttons”, `muted` text under them, turns the tiles into things to arrange: a small round minus at a tile's corner takes it off, and dragging it (or the arrow keys on it) moves it. The ones not on Home are faded below, and a tap adds one at the end. “Done” stands where “Edit buttons” was, with “Reset” beside it once anything was changed. Each change is saved as it is made.

A 60px `panel` tile with a 20px radius and `shadow-card`, a 25px `accent` icon at 1.75px stroke, and a 13px `muted` label below. Four across at every width. Scrolling to the end always brings the last row clear of the phone's add button. `shadow-lift` and an `ink` label on hover. No counts or badges: Home says where to go, not how much is waiting there.
