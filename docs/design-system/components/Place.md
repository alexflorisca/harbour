# Place

Places are Home's ways on to the rest of the app (`pages/home/Places.tsx`), together with no headings and always in this order: Tasks, Email, Calendar, Notes, Plants, Cooking, Money and Habits. What the sidebar hides or keeps under More is left out here too. A module's link says its place with `home` (`home: false` for no button, as Contacts, Shopping and Journal have); one that doesn't say goes last.

A 60px `panel` tile with a 20px radius and `shadow-card`, a 25px `accent` icon at 1.75px stroke, and a 13px `muted` label below. Four across at every width. Scrolling to the end always brings the last row clear of the phone's add button. `shadow-lift` and an `ink` label on hover. No counts or badges: Home says where to go, not how much is waiting there.
