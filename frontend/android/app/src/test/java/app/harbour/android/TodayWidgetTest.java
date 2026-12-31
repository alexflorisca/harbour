package app.harbour.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

/** Run with `./gradlew test`. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = android.app.Application.class, qualifiers = "w411dp-h891dp-xxhdpi")
public class TodayWidgetTest {

    private static final ZonedDateTime NOW = ZonedDateTime.of(2026, 3, 5, 12, 20, 0, 0, ZoneId.of("Europe/London"));
    private static final String TODAY = "2026-03-05";

    private final Context context = RuntimeEnvironment.getApplication();

    private static JSONObject thing(String key, String text, String due) throws JSONException {
        return new JSONObject().put("key", key).put("text", text).put("due", due).put("time", JSONObject.NULL)
            .put("priority", 0).put("open", "/tasks");
    }

    private static JSONObject event(String title, String start, String end) throws JSONException {
        return new JSONObject().put("title", title).put("start", start).put("end", end).put("place", "").put("open", "/calendar");
    }

    private static JSONArray list(Object... of) {
        JSONArray list = new JSONArray();
        for (Object o : of) list.put(o);
        return list;
    }

    private static JSONObject day(JSONArray things) throws JSONException {
        return new JSONObject().put("count", things.length()).put("things", things);
    }

    private static JSONObject answer(JSONArray events, JSONArray today, JSONArray tomorrow) throws JSONException {
        return new JSONObject().put("calendar", true).put("calendar_error", false).put("events", events)
            .put("days", new JSONObject().put(TODAY, day(today)).put("2026-03-06", day(tomorrow)));
    }

    private void keep(JSONObject answer) throws JSONException {
        Today.keep(context, answer.toString(), NOW.toInstant().toEpochMilli());
    }

    private static JSONArray events() throws JSONException {
        return list(
            event("Review", "2026-03-05T11:45:00Z", "2026-03-05T12:45:00Z"),
            event("Lunch", "2026-03-05T14:00:00+01:00", "2026-03-05T15:00:00+01:00"),
            event("Breakfast", "2026-03-06T08:00:00Z", "2026-03-06T09:00:00Z"));
    }

    private static JSONArray things() throws JSONException {
        return list(thing("t:1", "Book the train", TODAY), thing("t:2", "Renew the insurance", "2026-03-03"),
            thing("t:3", "Water the plants", TODAY), thing("t:4", "Call the garage", TODAY));
    }

    @Test
    public void aTickHoldsWithNoConnectionAndCanBeTakenBack() throws JSONException {
        keep(answer(list(), things(), list()));
        Today.tap(context, "t:2", "2026-03-03", NOW);
        assertTrue(Today.at(context, NOW).things.get(1).ticked);
        assertTrue(Today.waiting(context).getBoolean("done"));
        // Still unsent after its minute: it goes from the list all the same.
        assertEquals(3, Today.at(context, NOW.plusMinutes(2)).things.size());

        // Sent, and answered without it: it keeps its place until its minute is up.
        Today.sent(context);
        JSONArray rest = things();
        rest.remove(1);
        keep(answer(list(), rest, list()));
        assertTrue(Today.at(context, NOW.plusSeconds(30)).things.get(1).ticked);

        Today.tap(context, "t:2", "2026-03-03", NOW.plusSeconds(30));
        Today.Day after = Today.at(context, NOW.plusMinutes(5));
        assertEquals("t:2", after.things.get(1).key);
        assertFalse(after.things.get(1).ticked);
        assertEquals(4, after.count);
        assertFalse(Today.waiting(context).getBoolean("done"));
    }

    @Test
    public void aRepeatingTaskTickedTodayIsBackTomorrow() throws JSONException {
        keep(answer(list(), list(thing("t:9", "Stretch", TODAY)), list()));
        Today.tap(context, "t:9", TODAY, NOW);
        Today.sent(context);
        keep(answer(list(), list(), list(thing("t:9", "Stretch", "2026-03-06"))));
        Today.Day tomorrow = Today.at(context, NOW.plusDays(1));
        assertEquals(1, tomorrow.things.size());
        assertFalse(tomorrow.things.get(0).ticked);
    }

    @Test
    public void eventsMoveOnAsTheDayDoes() throws JSONException {
        keep(answer(events(), list(), list()));
        Today.Day day = Today.at(context, NOW);
        assertEquals("Now, until 12:45", TodayWidget.when(context, day.events.get(0), NOW));
        assertEquals("13:00 to 14:00", TodayWidget.when(context, day.events.get(1), NOW));
        assertEquals("redrawn when the first ends", NOW.withMinute(45).toInstant().toEpochMilli(), day.until);
        assertEquals("Lunch", Today.at(context, NOW.withMinute(45)).events.get(0).title);
        ZonedDateTime evening = NOW.withHour(18);
        assertEquals("Tomorrow, 08:00 to 09:00", TodayWidget.when(context, Today.at(context, evening).events.get(0), evening));
        assertNull("too old to be about today", Today.at(context, NOW.plusDays(2)));
    }

    @Test
    public void aCalendarThatCannotBeReachedKeepsTheEventsFromBefore() throws JSONException {
        keep(answer(events(), list(), list()));
        keep(answer(list(), list(), list()).put("calendar_error", true));
        assertEquals(2, Today.at(context, NOW).events.size());
    }

    @Test
    public void nothingIsCutOffAtAnySizeOrTextSize() throws JSONException {
        keep(answer(events(), things(), list()));
        float density = context.getResources().getDisplayMetrics().density;
        for (float text : new float[] { 0.85f, 1, 1.3f, 2 }) {
            RuntimeEnvironment.setFontScale(text);
            for (int height = 76; height <= 420; height += 8) {
                // Three hours on there's a line to say how old it is.
                for (ZonedDateTime now : new ZonedDateTime[] { NOW, NOW.plusHours(3) }) {
                    ViewGroup widget = (ViewGroup) TodayWidget.views(context, Today.at(context, now), now, height)
                        .apply(context, new FrameLayout(context));
                    widget.measure(
                        View.MeasureSpec.makeMeasureSpec(Math.round(300 * density), View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(Math.round(height * density), View.MeasureSpec.EXACTLY));
                    int used = widget.getPaddingTop() + widget.getPaddingBottom();
                    for (int i = 0; i < widget.getChildCount(); i++) {
                        View child = widget.getChildAt(i);
                        if (child.getVisibility() == View.VISIBLE) used += child.getMeasuredHeight();
                    }
                    assertTrue(height + "dp at text size " + text, used <= Math.round(height * density));
                }
            }
        }
    }
}
