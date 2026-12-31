package app.harbour.android;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Keeps what the phone shows outside the app up to date with the server, about every quarter of an hour, whether or not
 * the app is open. An alarm is used rather than a job because it also goes off while the phone lies unused, when jobs can
 * wait for hours: something added on the computer has to reach the phone in time to alert.
 */
final class PhoneRefresh {

    private static final long EVERY = 15 * 60_000L;
    /** Android gives a woken app about ten seconds of network. */
    static final int TIMEOUT = 8000;

    private PhoneRefresh() {}

    /** Refreshes straight away, in the background. */
    static void now(Context context) {
        now(context, () -> {});
    }

    static void now(Context context, Runnable after) {
        Context app = context.getApplicationContext();
        // Set before the work, so nothing that goes wrong in it can be the last refresh.
        if (needed(app)) next(app);
        RecordingsJob.start(app);
        new Thread(() -> {
            try {
                run(app);
            } finally {
                after.run();
            }
        }, "harbour-refresh").start();
    }

    /** Whether anything outside the app is kept up to date. If not, the phone isn't woken for it. */
    private static boolean needed(Context app) {
        return Alerts.on(app) || TodayWidget.placed(app);
    }

    /** One at a time, or an older answer could land on top of a newer one. */
    private static synchronized void run(Context app) {
        Alerts.sendTicks(app);
        TodayWidget.sendTicks(app);
        refreshAlerts(app);
        TodayWidget.refresh(app);
    }

    private static void refreshAlerts(Context app) {
        if (!Alerts.on(app)) return;
        RecallServer.Reply reply = RecallServer.get(app, Alerts.path(app), TIMEOUT);
        // With no answer the phone goes by what it already has.
        if (reply.body == null) return;
        try {
            JSONArray alerts = new JSONObject(reply.body).getJSONArray("alerts");
            Alerts.update(app, alerts);
        } catch (JSONException e) {
            // Not an answer from Harbour, such as a sign-in page on the way to it.
        }
    }

    private static void next(Context app) {
        Intent intent = new Intent(app, AlertReceiver.class).setAction(AlertReceiver.REFRESH);
        PendingIntent alarm = PendingIntent.getBroadcast(app, 0, intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        app.getSystemService(AlarmManager.class).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + EVERY, alarm);
    }
}
