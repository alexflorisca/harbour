package app.harbour.android;

import android.content.Intent;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.lang.ref.WeakReference;
import org.json.JSONArray;
import org.json.JSONException;

/**
 * Lets the web app hand over what to alert about while it is open, and tells it when a notification was tapped ("open", kept
 * until it listens, so a tap that starts the app isn't lost) or answered ("changed").
 */
@CapacitorPlugin(name = "Alerts")
public class AlertsPlugin extends Plugin {

    private static WeakReference<AlertsPlugin> running = new WeakReference<>(null);

    @Override
    public void load() {
        running = new WeakReference<>(this);
        PhoneRefresh.now(getContext());
        handle(getActivity().getIntent());
    }

    @PluginMethod
    public void set(PluginCall call) {
        Alerts.set(getContext(), call.getBoolean("on", true), call.getString("morning", "08:00"), joined(call.getArray("leaveOut")),
            list(call.getArray("alerts")), list(call.getArray("unsent")), list(call.getArray("skip")));
        JSObject result = new JSObject();
        result.put("dismissed", Alerts.takeDismissed(getContext()));
        call.resolve(result);
    }

    /** Something changed on the server from outside the web app, such as a task ticked on its notification. */
    static void changed() {
        AlertsPlugin plugin = running.get();
        if (plugin != null) plugin.notifyListeners("changed", new JSObject());
    }

    @Override
    protected void handleOnNewIntent(Intent intent) {
        super.handleOnNewIntent(intent);
        String action = intent == null ? null : intent.getAction();
        if (action != null && action.startsWith(Alerts.OPEN) && intent.hasExtra("url")) PageCover.put(getActivity(), getBridge().getWebView(), 700);
        handle(intent);
    }

    private void handle(Intent intent) {
        String action = intent == null ? null : intent.getAction();
        if (action == null || !action.startsWith(Alerts.OPEN)) return;
        String url = intent.getStringExtra("url");
        // Cleared so a reload or rotation doesn't open it twice.
        getActivity().setIntent(new Intent(Intent.ACTION_MAIN));
        // Transcribe is a button, and buttons leave the notification where it is.
        Alerts.clear(getContext(), action.substring(Alerts.OPEN.length()));
        if (url == null) return;
        JSObject data = new JSObject();
        data.put("url", url);
        notifyListeners("open", data, true);
    }

    private static JSONArray list(JSArray array) {
        return array == null ? new JSONArray() : array;
    }

    private static String joined(JSArray array) {
        try {
            return array == null ? "" : String.join(",", array.<String>toList());
        } catch (JSONException e) {
            return "";
        }
    }
}
