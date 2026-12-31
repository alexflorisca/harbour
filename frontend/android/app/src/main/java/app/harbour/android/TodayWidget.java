package app.harbour.android;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Paint;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.RemoteViews;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.TextStyle;
import java.util.Locale;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * What's next and the things to do today, as on Home. A tap on a ring ticks it off; a tap on anything else opens it.
 * PhoneRefresh asks the server for it, and Today keeps it.
 */
public class TodayWidget extends AppWidgetProvider {

    private static final String TICK = "app.harbour.android.today.TICK";
    private static final String DRAW = "app.harbour.android.today.DRAW";
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("HH:mm", Locale.UK);

    /** Heights in dp, as in the layouts, at the ordinary text size. The edges include the gap in the middle. */
    private static final int EDGES = 28;
    private static final int EVENT = 46;
    private static final int THING = 36;
    private static final int NOTE = 24;

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (TICK.equals(action)) {
            try {
                Today.tap(context, intent.getStringExtra("key"), intent.getStringExtra("due"), ZonedDateTime.now());
            } catch (JSONException e) {
                // Kept by an older version. The next answer replaces it.
            }
            draw(context);
            refreshNow(context);
        } else if (DRAW.equals(action)) {
            draw(context);
        } else {
            super.onReceive(context, intent);
        }
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        draw(context);
        refreshNow(context);
    }

    /** Keeps the app running until it's done: Android may stop it as soon as a broadcast has been dealt with. */
    private void refreshNow(Context context) {
        PendingResult result = goAsync();
        PhoneRefresh.now(context, result == null ? () -> {} : result::finish);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        draw(context);
    }

    // ---------- the server, from PhoneRefresh ----------

    static boolean placed(Context context) {
        return ids(context).length > 0;
    }

    /** Tells the server what was ticked, oldest first. Whatever can't be sent waits for the next refresh. Blocks. */
    static void sendTicks(Context context) {
        try {
            for (JSONObject tick; (tick = Today.waiting(context)) != null; Today.sent(context)) {
                RecallServer.Reply reply = RecallServer.postJson(context, "/api/today/tick", tick, PhoneRefresh.TIMEOUT);
                // A refusal, such as for a task deleted since, would be the same again. Anything else may work later.
                boolean refused = reply.status >= 400 && reply.status < 500 && reply.status != 401 && reply.status != 429;
                if (reply.error != null && !refused) return;
                AlertsPlugin.changed();
            }
        } catch (JSONException e) {
            // Kept by an older version. The next answer replaces it.
        }
    }

    /** Asks for today and draws it. Blocks. */
    static void refresh(Context context) {
        if (!placed(context)) return;
        RecallServer.Reply reply = RecallServer.get(context, "/api/today?day=" + LocalDate.now(), PhoneRefresh.TIMEOUT);
        if (reply.status == 401) Today.forget(context);
        try {
            if (reply.body != null) Today.keep(context, reply.body, System.currentTimeMillis());
        } catch (JSONException e) {
            // Not an answer from Harbour, such as a sign-in page on the way to it.
        }
        draw(context);
    }

    // ---------- drawing ----------

    private static int[] ids(Context context) {
        return AppWidgetManager.getInstance(context).getAppWidgetIds(new ComponentName(context, TodayWidget.class));
    }

    /** Draws every Today widget from what is kept on the phone, and again when that next changes by itself. */
    static void draw(Context context) {
        int[] ids = ids(context);
        if (ids.length == 0) return;
        ZonedDateTime now = ZonedDateTime.now();
        Today.Day day = null;
        try {
            day = Today.at(context, now);
        } catch (JSONException | java.time.DateTimeException e) {
            // Nothing readable is the same as nothing kept.
        }
        AppWidgetManager manager = AppWidgetManager.getInstance(context);
        for (int id : ids) manager.updateAppWidget(id, views(context, day, now, height(context, manager, id)));
        if (day != null) {
            // Doesn't wake the phone: nobody is looking while it sleeps.
            context.getSystemService(AlarmManager.class).set(AlarmManager.RTC, day.until + 500, PendingIntent.getBroadcast(
                context, 0, new Intent(context, TodayWidget.class).setAction(DRAW),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        }
    }

    private static int height(Context context, AppWidgetManager manager, int id) {
        // The largest height is its size with the phone upright, and the smallest on its side.
        boolean portrait = context.getResources().getConfiguration().orientation != Configuration.ORIENTATION_LANDSCAPE;
        int height = manager.getAppWidgetOptions(id).getInt(
            portrait ? AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT : AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT);
        // Not known until the launcher has placed it.
        return height > 0 ? height : 180;
    }

    static RemoteViews views(Context context, Today.Day day, ZonedDateTime now, int height) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_today);
        views.removeAllViews(R.id.today_events);
        views.removeAllViews(R.id.today_things);
        views.setOnClickPendingIntent(android.R.id.background, activity(context, "go.home"));

        String said = null;
        String note = null;
        if (day == null) {
            said = context.getString(R.string.today_none);
        } else {
            if (day.from > 0) note = context.getString(R.string.today_from, ago(context, day.from, now));
            else if (day.noCalendar) note = context.getString(R.string.today_no_calendar);
            if (day.events.isEmpty() && day.things.isEmpty() && !day.noCalendar) {
                said = context.getString(now.getHour() >= 17 ? R.string.today_clear_evening : R.string.today_clear_day);
            }
            float scale = Math.max(1, context.getResources().getConfiguration().fontScale);
            Fit fit = Fit.in(height, scale, day.events.size(), day.things.size(), day.count > day.things.size(), note != null);
            // With room for one, someone in a meeting wants to know what comes after it.
            int first = fit.events == 1 && day.events.size() > 1 && !day.events.get(0).start.isAfter(now) ? 1 : 0;
            for (Today.Event e : day.events.subList(first, first + fit.events)) views.addView(R.id.today_events, event(context, e, now));
            int left = day.count;
            for (Today.Thing t : day.things.subList(0, fit.things)) {
                views.addView(R.id.today_things, thing(context, t, now.toLocalDate()));
                if (!t.ticked) left--;
            }
            views.setViewVisibility(R.id.today_gap, fit.events > 0 && fit.things > 0 ? View.VISIBLE : View.GONE);
            if (fit.more && left > 0) {
                String more = context.getString(R.string.today_more, left);
                note = note == null ? more : more + " · " + note;
                views.setOnClickPendingIntent(R.id.today_note, activity(context, "go.tasks"));
            }
        }
        views.setViewVisibility(R.id.today_said, said == null ? View.GONE : View.VISIBLE);
        views.setTextViewText(R.id.today_said, said);
        views.setViewVisibility(R.id.today_note, note == null ? View.GONE : View.VISIBLE);
        views.setTextViewText(R.id.today_note, note);
        return views;
    }

    /** How many of each there is room for, and whether there's a line at the bottom to say how many are left. */
    static final class Fit {
        final int events;
        final int things;
        final boolean more;

        private Fit(int events, int things, boolean more) {
            this.events = events;
            this.things = things;
            this.more = more;
        }

        /** `longer` when there are more things than the phone was sent. */
        static Fit in(int height, float scale, int events, int things, boolean longer, boolean note) {
            float room = height - EDGES;
            Fit all = fill(note ? room - NOTE * scale : room, scale, events, things, note);
            if (note || all.things == things && !longer) return all;
            // Saying how many are left isn't worth the only thing there was room for.
            Fit noted = fill(room - NOTE * scale, scale, events, things, true);
            return noted.things > 0 ? noted : all;
        }

        /** The next event and three things come first, as on Home. Then they take turns for what's left. */
        private static Fit fill(float room, float scale, int events, int things, boolean more) {
            int e = 0;
            int t = 0;
            while (true) {
                boolean event = e < events && room >= EVENT * scale;
                boolean thing = t < things && room >= THING * scale;
                if (!event && !thing) return new Fit(e, t, more);
                if (event && (!thing || e == 0 || t >= 3 * e)) {
                    e++;
                    room -= EVENT * scale;
                } else {
                    t++;
                    room -= THING * scale;
                }
            }
        }
    }

    private static RemoteViews event(Context context, Today.Event e, ZonedDateTime now) {
        RemoteViews view = new RemoteViews(context.getPackageName(), R.layout.widget_today_event);
        view.setTextViewText(R.id.today_title, e.title);
        view.setTextViewText(R.id.today_when, when(context, e, now) + (e.place.isEmpty() ? "" : " · " + e.place));
        view.setOnClickPendingIntent(R.id.today_event, activity(context, "open." + e.open));
        return view;
    }

    static String when(Context context, Today.Event e, ZonedDateTime now) {
        LocalDate today = now.toLocalDate();
        String end = TIME.format(e.end);
        if (!e.start.isAfter(now)) {
            // An event that ends at midnight ends today.
            boolean todayStill = !e.end.isAfter(today.plusDays(1).atStartOfDay(now.getZone()));
            return todayStill ? context.getString(R.string.today_now_until, end) : context.getString(R.string.today_now);
        }
        String hours = context.getString(R.string.today_hours, TIME.format(e.start), end);
        return e.start.toLocalDate().equals(today) ? hours : context.getString(R.string.today_tomorrow, hours);
    }

    private static RemoteViews thing(Context context, Today.Thing t, LocalDate today) {
        RemoteViews view = new RemoteViews(context.getPackageName(), t.ticked ? R.layout.widget_today_ticked : R.layout.widget_today_thing);
        view.setTextViewText(R.id.today_text, t.text);
        if (t.ticked) {
            view.setInt(R.id.today_text, "setPaintFlags", Paint.STRIKE_THRU_TEXT_FLAG | Paint.ANTI_ALIAS_FLAG);
        } else {
            view.setInt(R.id.today_ring, "setImageLevel", t.priority);
            LocalDate due = LocalDate.parse(t.due);
            String when = due.isBefore(today)
                ? context.getString(R.string.today_late, due.getDayOfWeek().getDisplayName(TextStyle.SHORT, Locale.UK))
                : t.time;
            view.setTextViewText(R.id.today_time, when);
            view.setViewVisibility(R.id.today_time, when == null ? View.GONE : View.VISIBLE);
        }
        view.setContentDescription(R.id.today_ring, context.getString(t.ticked ? R.string.today_untick : R.string.today_tick, t.text));
        view.setOnClickPendingIntent(R.id.today_thing, activity(context, "open." + t.open));
        // The address only keeps one row's intent apart from another's.
        Intent tick = new Intent(context, TodayWidget.class).setAction(TICK)
            .setData(Uri.fromParts("tick", t.key + "/" + t.due, null))
            .putExtra("key", t.key).putExtra("due", t.due);
        view.setOnClickPendingIntent(R.id.today_ring, PendingIntent.getBroadcast(
            context, 0, tick, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        return view;
    }

    private static String ago(Context context, long from, ZonedDateTime now) {
        ZonedDateTime at = Instant.ofEpochMilli(from).atZone(ZoneId.systemDefault());
        return at.toLocalDate().equals(now.toLocalDate()) ? TIME.format(at) : context.getString(R.string.today_yesterday);
    }

    private static PendingIntent activity(Context context, String action) {
        return PendingIntent.getActivity(
            context, 0, ButtonsWidget.open(context, action), PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }
}
