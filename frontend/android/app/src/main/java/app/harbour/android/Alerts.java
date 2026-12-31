package app.harbour.android;

import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.text.format.DateFormat;
import java.time.LocalDateTime;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Date;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * What to alert about, kept on the phone so it alerts on time with no connection. The server works out the list
 * (backend/app/alerts.py); PhoneRefresh fetches it, and the web app hands over its own copy while it is open. One alarm
 * is set at a time, for whatever comes next.
 */
final class Alerts {

    /** On the intent of a tapped notification, with the page to open as "url". */
    static final String OPEN = "app.harbour.android.alert.open.";

    private static final String PREFS = "alerts";
    private static final String REMINDERS = "reminders";
    private static final String SUMMARY = "summary";
    /** One heard of this late is still worth showing; past that, it's old news. */
    private static final long LATE = 60 * 60_000L;
    private static final long REMEMBER = 3 * 24 * 60 * 60_000L;
    private static final long SNOOZE = 60 * 60_000L;

    private Alerts() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean on(Context context) {
        return prefs(context).getBoolean("on", false);
    }

    /** The server's address for this phone's alerts. */
    static String path(Context context) {
        SharedPreferences prefs = prefs(context);
        return "/api/alerts?morning=" + Uri.encode(prefs.getString("morning", "08:00")) + "&skip=" + Uri.encode(prefs.getString("leaveOut", ""));
    }

    /** What the web app knows: the choices in Settings, the server's list, and what was changed here with no connection. */
    static synchronized void set(Context context, boolean on, String morning, String leaveOut, JSONArray alerts, JSONArray unsent, JSONArray skip) {
        SharedPreferences prefs = prefs(context);
        boolean starting = on && !prefs.getBoolean("on", false);
        prefs.edit().putBoolean("on", on).putString("morning", morning).putString("leaveOut", leaveOut)
            .putString("alerts", alerts.toString()).putString("unsent", unsent.toString()).putString("skip", skip.toString()).apply();
        // Turned on just now: what is already past was shown another way, or wasn't wanted.
        if (starting) {
            JSONObject shown = object(context, "shown");
            long now = System.currentTimeMillis();
            for (JSONObject a : all(context)) if (when(context, a) <= now) put(shown, a.optString("key"), now);
            save(context, "shown", shown);
        }
        check(context);
    }

    /** A newer list from the server. */
    static synchronized void update(Context context, JSONArray alerts) {
        prefs(context).edit().putString("alerts", alerts.toString()).apply();
        check(context);
    }

    /** Shows whatever is due, and sets the alarm for the next. */
    static synchronized void check(Context context) {
        PendingIntent alarm = broadcast(context, AlertReceiver.DUE, null);
        AlarmManager alarms = context.getSystemService(AlarmManager.class);
        alarms.cancel(alarm);
        if (!on(context)) return;
        long now = System.currentTimeMillis();
        JSONObject shown = object(context, "shown");
        for (Iterator<String> keys = shown.keys(); keys.hasNext(); ) if (shown.optLong(keys.next()) < now - REMEMBER) keys.remove();
        Set<String> skip = strings(array(context, "skip"));
        long next = Long.MAX_VALUE;
        for (JSONObject a : all(context)) {
            String key = a.optString("key");
            if (shown.has(key) || skip.contains(key)) continue;
            long at = when(context, a);
            if (at > now) {
                next = Math.min(next, at);
            } else if (at > now - LATE) {
                show(context, a);
                put(shown, key, now);
            }
        }
        save(context, "shown", shown);
        if (next == Long.MAX_VALUE) return;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarms.canScheduleExactAlarms()) {
            alarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, alarm);
        } else {
            alarms.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, next, alarm);
        }
    }

    /** Puts an alert off for an hour. It still goes if the task is finished or moved meanwhile, as it leaves the list. */
    static synchronized void later(Context context, String key) {
        JSONObject snoozed = object(context, "snoozed");
        long now = System.currentTimeMillis();
        for (Iterator<String> keys = snoozed.keys(); keys.hasNext(); ) if (snoozed.optLong(keys.next()) < now - REMEMBER) keys.remove();
        put(snoozed, key, now + SNOOZE);
        save(context, "snoozed", snoozed);
        JSONObject shown = object(context, "shown");
        shown.remove(key);
        save(context, "shown", shown);
        check(context);
    }

    /** Remembers a task ticked from its alert, until the server has been told. */
    static synchronized void tick(Context context, String task, String due) {
        JSONArray ticks = array(context, "ticks");
        try {
            ticks.put(new JSONObject().put("task", task).put("due", due));
        } catch (JSONException e) {
            return;
        }
        save(context, "ticks", ticks);
    }

    /** Tells the server what was ticked, oldest first. Whatever can't be sent waits for the next refresh. Blocks. */
    static void sendTicks(Context context) {
        while (true) {
            JSONObject tick;
            synchronized (Alerts.class) {
                tick = array(context, "ticks").optJSONObject(0);
            }
            if (tick == null) return;
            if (RecallServer.postJson(context, "/api/alerts/done", tick, 8000).error != null) return;
            synchronized (Alerts.class) {
                JSONArray left = array(context, "ticks");
                left.remove(0);
                save(context, "ticks", left);
            }
            AlertsPlugin.changed();
        }
    }

    /** A meeting not to be offered again, for the web app to know as well. */
    static synchronized void dismiss(Context context, String meeting) {
        save(context, "dismissed", array(context, "dismissed").put(meeting));
    }

    static synchronized JSONArray takeDismissed(Context context) {
        JSONArray dismissed = array(context, "dismissed");
        prefs(context).edit().remove("dismissed").apply();
        return dismissed;
    }

    static void clear(Context context, String key) {
        context.getSystemService(NotificationManager.class).cancel(key, 0);
    }

    private static void show(Context context, JSONObject a) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        // The names show in the phone's settings, where each can be silenced on its own.
        manager.createNotificationChannel(new NotificationChannel(REMINDERS, context.getString(R.string.alerts_reminders), NotificationManager.IMPORTANCE_HIGH));
        manager.createNotificationChannel(new NotificationChannel(SUMMARY, context.getString(R.string.alerts_summary), NotificationManager.IMPORTANCE_DEFAULT));
        String key = a.optString("key");
        String text = a.optString("text");
        if (!a.isNull("starts")) text = text.replace("{time}", DateFormat.getTimeFormat(context).format(new Date(millis(a.optString("starts")))));
        PendingIntent open = open(context, key, a.optString("url"));
        Notification.Builder builder = new Notification.Builder(context, "day".equals(a.optString("kind")) ? SUMMARY : REMINDERS)
            .setSmallIcon("task".equals(a.optString("kind")) ? R.drawable.ic_task : "day".equals(a.optString("kind")) ? R.drawable.ic_tasks : R.drawable.ic_calendar)
            .setColor(context.getColor(R.color.ic_launcher_background))
            .setContentTitle(a.optString("title"))
            .setContentText(text)
            .setStyle(new Notification.BigTextStyle().bigText(text))
            .setCategory("event".equals(a.optString("kind")) || "meeting".equals(a.optString("kind")) ? Notification.CATEGORY_EVENT : Notification.CATEGORY_REMINDER)
            .setContentIntent(open)
            .setAutoCancel(true);
        if (!a.isNull("task")) {
            builder.addAction(action(context, R.string.alerts_done, broadcast(context, AlertReceiver.DONE, a)));
            builder.addAction(action(context, R.string.alerts_later, broadcast(context, AlertReceiver.LATER, a)));
        } else if (!a.isNull("meeting")) {
            builder.addAction(action(context, R.string.alerts_transcribe, open));
            builder.addAction(action(context, R.string.alerts_not_now, broadcast(context, AlertReceiver.NOT_NOW, a)));
        }
        manager.notify(key, 0, builder.build());
    }

    private static Notification.Action action(Context context, int label, PendingIntent intent) {
        return new Notification.Action.Builder(null, context.getString(label), intent).build();
    }

    /** The key is in the action, as intents that differ only in their extras would replace one another. */
    private static PendingIntent open(Context context, String key, String url) {
        Intent intent = new Intent(context, MainActivity.class).setAction(OPEN + key).putExtra("url", url).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        return PendingIntent.getActivity(context, 0, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private static PendingIntent broadcast(Context context, String action, JSONObject alert) {
        Intent intent = new Intent(context, AlertReceiver.class).setAction(action);
        if (alert != null) {
            String key = alert.optString("key");
            intent.setData(new Uri.Builder().scheme("harbour-alert").opaquePart(key).build()).putExtra("key", key);
            for (String extra : new String[] { "task", "due", "meeting" }) if (!alert.isNull(extra)) intent.putExtra(extra, alert.optString(extra));
        }
        return PendingIntent.getBroadcast(context, 0, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    /** The server's list, and what it hasn't heard of yet. */
    private static List<JSONObject> all(Context context) {
        List<JSONObject> found = new ArrayList<>();
        Set<String> keys = new HashSet<>();
        for (String name : new String[] { "alerts", "unsent" }) {
            JSONArray list = array(context, name);
            for (int i = 0; i < list.length(); i++) {
                JSONObject a = list.optJSONObject(i);
                if (a != null && keys.add(a.optString("key"))) found.add(a);
            }
        }
        return found;
    }

    private static long when(Context context, JSONObject a) {
        long snoozed = object(context, "snoozed").optLong(a.optString("key"));
        return snoozed > 0 ? snoozed : millis(a.optString("at"));
    }

    /** A time without a zone is that time wherever the phone is now. One that can't be read is long past. */
    static long millis(String at) {
        try {
            return OffsetDateTime.parse(at).toInstant().toEpochMilli();
        } catch (Exception e) {
            try {
                return LocalDateTime.parse(at).atZone(ZoneId.systemDefault()).toInstant().toEpochMilli();
            } catch (Exception unreadable) {
                return 0;
            }
        }
    }

    private static JSONObject object(Context context, String name) {
        try {
            return new JSONObject(prefs(context).getString(name, "{}"));
        } catch (JSONException e) {
            return new JSONObject();
        }
    }

    private static JSONArray array(Context context, String name) {
        try {
            return new JSONArray(prefs(context).getString(name, "[]"));
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    private static Set<String> strings(JSONArray list) {
        Set<String> found = new HashSet<>();
        for (int i = 0; i < list.length(); i++) found.add(list.optString(i));
        return found;
    }

    private static void put(JSONObject object, String key, long value) {
        try {
            object.put(key, value);
        } catch (JSONException e) {
            // Only a number that isn't one is refused.
        }
    }

    private static void save(Context context, String name, Object json) {
        prefs(context).edit().putString(name, json.toString()).apply();
    }
}
