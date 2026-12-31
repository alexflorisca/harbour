package app.harbour.android;

import android.content.Context;
import android.content.SharedPreferences;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Today as the Today widget shows it, kept on the phone so the widget is right with no connection: the server's last
 * answer (glance.py), what has been ticked here since, and the ticks still to be sent.
 */
final class Today {

    /** How long something ticked stays in its place, crossed out, for a second tap to bring it back. */
    static final long TICKED_FOR = 60_000;
    /** An answer older than this is shown with its time. */
    static final long OLD = 2 * 60 * 60_000;

    static final class Event {
        final String title;
        final String place;
        final String open;
        final ZonedDateTime start;
        final ZonedDateTime end;

        Event(JSONObject json, ZoneId zone) throws JSONException {
            title = json.getString("title");
            place = json.optString("place");
            open = json.getString("open");
            start = OffsetDateTime.parse(json.getString("start")).atZoneSameInstant(zone);
            end = OffsetDateTime.parse(json.getString("end")).atZoneSameInstant(zone);
        }
    }

    /** A task or a reminder. */
    static final class Thing {
        final String key;
        final String text;
        final String open;
        /** The day it was for, and its time or null. */
        final String due;
        final String time;
        final int priority;
        final boolean ticked;

        Thing(JSONObject json, boolean ticked) throws JSONException {
            key = json.getString("key");
            text = json.getString("text");
            open = json.getString("open");
            due = json.getString("due");
            time = json.isNull("time") ? null : json.optString("time");
            priority = json.optInt("priority");
            this.ticked = ticked;
        }
    }

    /** What there is to show. */
    static final class Day {
        final List<Event> events = new ArrayList<>();
        final List<Thing> things = new ArrayList<>();
        /** How many things there are in all: the server sends only the first of a long list. */
        int count;
        /** The calendar couldn't be asked, and there is nothing from before to show instead. */
        boolean noCalendar;
        /** When Harbour gave this, if that was a while ago; otherwise 0. */
        long from;
        /** When something here next changes by itself. */
        long until;
    }

    private Today() {}

    // ---------- kept on the phone ----------

    private static SharedPreferences saved(Context context) {
        return context.getSharedPreferences("today", Context.MODE_PRIVATE);
    }

    private static JSONArray list(SharedPreferences saved, String name) throws JSONException {
        return new JSONArray(saved.getString(name, "[]"));
    }

    /** Keeps an answer from the server. When it couldn't reach the calendar, the events from before stay. */
    static synchronized void keep(Context context, String body, long now) throws JSONException {
        SharedPreferences saved = saved(context);
        JSONObject json = new JSONObject(body);
        json.getJSONObject("days");
        String before = saved.getString("answer", null);
        if (json.optBoolean("calendar_error") && before != null) {
            json.put("events", new JSONObject(before).getJSONArray("events"));
        }
        SharedPreferences.Editor edit = saved.edit().putString("answer", json.toString()).putLong("at", now);
        if (list(saved, "waiting").length() == 0) {
            // The answer knows about every tick by now, so only the ones still on show are needed.
            JSONArray showing = new JSONArray();
            JSONArray ticked = list(saved, "ticked");
            for (int i = 0; i < ticked.length(); i++) {
                if (ticked.getJSONObject(i).getLong("until") > now) showing.put(ticked.get(i));
            }
            edit.putString("ticked", showing.toString());
        }
        edit.apply();
    }

    /** Leaves nothing of someone's day on the phone once they have signed out. */
    static synchronized void forget(Context context) {
        saved(context).edit().clear().apply();
    }

    // ---------- ticking ----------

    /** Ticks a thing off, or brings back one just ticked. It shows at once and is sent when there's a connection. */
    static synchronized void tap(Context context, String key, String due, ZonedDateTime now) throws JSONException {
        SharedPreferences saved = saved(context);
        String body = saved.getString("answer", null);
        if (body == null) return;
        JSONObject answer = new JSONObject(body);
        JSONObject day = answer.getJSONObject("days").optJSONObject(now.toLocalDate().toString());
        if (day == null) return;
        JSONArray things = day.getJSONArray("things");
        JSONArray ticked = list(saved, "ticked");
        int at = find(things, key, due);
        int was = find(ticked, key, due);
        if (was >= 0) {
            JSONObject thing = ticked.getJSONObject(was);
            ticked.remove(was);
            if (at < 0) {
                // Gone from an answer that came after the tick: it goes back where it was.
                day.put("things", insert(things, thing, thing.getInt("place")));
                day.put("count", day.getInt("count") + 1);
            }
        } else if (at >= 0) {
            ticked.put(new JSONObject(things.getJSONObject(at).toString())
                .put("place", at).put("until", millis(now) + TICKED_FOR));
        } else {
            return;
        }
        JSONArray waiting = list(saved, "waiting");
        waiting.put(new JSONObject().put("key", key).put("due", due).put("done", was < 0));
        saved.edit().putString("answer", answer.toString()).putString("ticked", ticked.toString())
            .putString("waiting", waiting.toString()).apply();
    }

    /** The next tick to send, or null. */
    static synchronized JSONObject waiting(Context context) throws JSONException {
        return list(saved(context), "waiting").optJSONObject(0);
    }

    /** The first tick waiting has been dealt with. */
    static synchronized void sent(Context context) throws JSONException {
        JSONArray waiting = list(saved(context), "waiting");
        waiting.remove(0);
        saved(context).edit().putString("waiting", waiting.toString()).apply();
    }

    private static int find(JSONArray things, String key, String due) throws JSONException {
        for (int i = 0; i < things.length(); i++) {
            JSONObject t = things.getJSONObject(i);
            // With its date, as a repeating task keeps its key when it moves on to the next one.
            if (t.getString("key").equals(key) && t.getString("due").equals(due)) return i;
        }
        return -1;
    }

    private static JSONArray insert(JSONArray things, JSONObject thing, int place) throws JSONException {
        JSONArray out = new JSONArray();
        for (int i = 0; i < things.length(); i++) {
            if (i == place) out.put(thing);
            out.put(things.get(i));
        }
        if (place >= things.length()) out.put(thing);
        return out;
    }

    // ---------- showing ----------

    /** What to show now, or null when nothing kept is about today. */
    static synchronized Day at(Context context, ZonedDateTime now) throws JSONException {
        SharedPreferences saved = saved(context);
        String body = saved.getString("answer", null);
        if (body == null) return null;
        JSONObject answer = new JSONObject(body);
        LocalDate today = now.toLocalDate();
        JSONObject kept = answer.getJSONObject("days").optJSONObject(today.toString());
        if (kept == null) return null;

        Day day = new Day();
        long ms = millis(now);
        long at = saved.getLong("at", 0);
        day.until = millis(today.plusDays(1).atStartOfDay(now.getZone()));

        List<Event> tomorrow = new ArrayList<>();
        JSONArray events = answer.getJSONArray("events");
        for (int i = 0; i < events.length(); i++) {
            Event e = new Event(events.getJSONObject(i), now.getZone());
            if (!e.end.isAfter(now)) continue;
            if (e.start.toLocalDate().isAfter(today)) {
                if (e.start.toLocalDate().equals(today.plusDays(1))) tomorrow.add(e);
                continue;
            }
            day.events.add(e);
            day.until = Math.min(day.until, millis(e.start.isAfter(now) ? e.start : e.end));
        }
        if (day.events.isEmpty() && !tomorrow.isEmpty()) day.events.add(tomorrow.get(0));
        day.noCalendar = answer.optBoolean("calendar_error") && day.events.isEmpty();

        JSONArray things = kept.getJSONArray("things");
        JSONArray ticked = list(saved, "ticked");
        day.count = kept.getInt("count");
        for (int i = 0; i < things.length(); i++) {
            JSONObject t = things.getJSONObject(i);
            int was = find(ticked, t.getString("key"), t.getString("due"));
            boolean gone = was >= 0 && ticked.getJSONObject(was).getLong("until") <= ms;
            if (was >= 0) day.count--;
            if (!gone) day.things.add(new Thing(t, was >= 0));
        }
        for (int i = 0; i < ticked.length(); i++) {
            JSONObject t = ticked.getJSONObject(i);
            long until = t.getLong("until");
            if (until <= ms) continue;
            day.until = Math.min(day.until, until);
            if (find(things, t.getString("key"), t.getString("due")) < 0) {
                day.things.add(Math.min(t.getInt("place"), day.things.size()), new Thing(t, true));
            }
        }

        if (ms - at >= OLD) day.from = at;
        else day.until = Math.min(day.until, at + OLD);
        return day;
    }

    private static long millis(ZonedDateTime at) {
        return at.toInstant().toEpochMilli();
    }
}
