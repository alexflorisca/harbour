# Loading

What a page or popup shows until its data arrives. Give `Loading` the query and what's missing, in words that finish “Couldn't load …”: `<Loading query={habits} what="your habits" />`. It shows nothing once there is data, even if the latest refresh failed.

- **On its way:** placeholder rows (`rows`, `lines`), the shape of what's coming.
- **No connection, and nothing kept on the device:** “This opens once you're back online.”
- **It couldn't be loaded:** “Couldn't load your habits.” in `muted`, centred, with a **Try again** `btn-soft` under it. The server's reason is added only when it's one a person can act on (a refusal, not a fault).

A failure never looks like an empty page, so an `EmptyState` waits for `query.data`. Something that has been deleted isn't a failure: say it's gone, with no Try again. Lists that don't come from one query use `CouldntLoad` on its own.
