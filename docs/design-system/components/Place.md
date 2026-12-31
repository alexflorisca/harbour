# Place

Places are Home's ways on to the rest of the app (`pages/home/Places.tsx`): two rows under small headings, always in this order. **Daily** has Tasks, Email, Calendar and Notes; **Life** has Plants, Cooking, Money and Habits. What the sidebar hides or keeps under More is left out here too. A module's link says its row and place with `home` (`home: false` for no button, as Journal and Shopping have); one that doesn't say goes at the end of Life. A row with nothing in it has no heading.

A 60px `panel` tile with a 20px radius and `shadow-card`, a 25px `accent` icon at 1.75px stroke, and a 13px `muted` label below. Four across at every width. The headings are 14px `muted`, like the line above the most important tasks. Scrolling to the end always brings the last row clear of the phone's add button. `shadow-lift` and an `ink` label on hover. No counts or badges: Home says where to go, not how much is waiting there.
