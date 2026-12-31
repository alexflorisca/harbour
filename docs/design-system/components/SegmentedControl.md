
# SegmentedControl

A segmented control switches between views of one page: Settings tabs, Recipes and the meal plan.

Track is `raised` with `radius-xl` and a 4px inset. Segments are `radius-lg`; the selected one is `panel` with `shadow-card`, `ink` and medium weight, the rest `muted`. The thumb is one element that slides between segments (500ms, sheet curve) rather than each segment lighting up. Segments share the width equally. Build it with `Tabs` (`frontend/src/components/Tabs.tsx`). On phones drop their icons and use 13px labels so four fit in 343px.

Pass `large` for tabs tapped at arm's length (cook mode): the same control, taller, in the text size around it.

Where the segments don't fit they scroll, and the end with more beyond it fades out (`fade-ends`, for any row that scrolls sideways).
