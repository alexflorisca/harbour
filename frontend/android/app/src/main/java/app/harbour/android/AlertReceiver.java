package app.harbour.android;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** An alert that is due, a button on one, and the moments after which Android has forgotten the alarms or they are wrong. */
public class AlertReceiver extends BroadcastReceiver {

    static final String DUE = "app.harbour.android.alert.DUE";
    static final String REFRESH = "app.harbour.android.alert.REFRESH";
    static final String DONE = "app.harbour.android.alert.DONE";
    static final String LATER = "app.harbour.android.alert.LATER";
    static final String NOT_NOW = "app.harbour.android.alert.NOT_NOW";

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        String key = intent.getStringExtra("key");
        if (key != null) Alerts.clear(context, key);
        if (LATER.equals(action)) {
            Alerts.later(context, key);
            return;
        }
        if (NOT_NOW.equals(action)) {
            Alerts.dismiss(context, intent.getStringExtra("meeting"));
            return;
        }
        // The alert first: it mustn't wait for the network.
        Alerts.check(context);
        if (DUE.equals(action)) return;
        if (DONE.equals(action)) Alerts.tick(context, intent.getStringExtra("task"), intent.getStringExtra("due"));
        // A refresh, a tick to send, or the phone restarting, its clock changing or the app being updated.
        PendingResult result = goAsync();
        PhoneRefresh.now(context, result::finish);
    }
}
