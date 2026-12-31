package app.harbour.android;

import android.content.Intent;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Passes a home screen widget tap ("note", "scan", or "go.home" and the like for a page) to the web
 * app as an "action" event. Events are retained until the web app listens, so a tap that cold-starts the app isn't lost.
 */
@CapacitorPlugin(name = "QuickAction")
public class QuickActionPlugin extends Plugin {

    @Override
    public void load() {
        handle(getActivity().getIntent());
    }

    @Override
    protected void handleOnNewIntent(Intent intent) {
        super.handleOnNewIntent(intent);
        String action = intent == null ? null : intent.getAction();
        if (action != null && action.startsWith(ButtonsWidget.ACTION_PREFIX)) {
            String asked = action.substring(ButtonsWidget.ACTION_PREFIX.length());
            // A note is made on the server first, which can take a little longer.
            if (asked.equals("note")) PageCover.put(getActivity(), getBridge().getWebView(), 1500);
            else if (asked.startsWith("go.") || asked.startsWith("open.")) PageCover.put(getActivity(), getBridge().getWebView(), 700);
        }
        handle(intent);
    }

    @Override
    protected void handleOnResume() {
        super.handleOnResume();
        PageCover.away = false;
    }

    @Override
    protected void handleOnStop() {
        super.handleOnStop();
        PageCover.away = true;
    }

    /** The web app calls this each time a new page is up. */
    @PluginMethod
    public void shown(PluginCall call) {
        PageCover.takeOff(getBridge().getWebView());
        call.resolve();
    }

    private void handle(Intent intent) {
        String action = intent == null ? null : intent.getAction();
        if (action == null || !action.startsWith(ButtonsWidget.ACTION_PREFIX)) return;
        // Cleared so a reload or rotation doesn't run the action twice.
        getActivity().setIntent(new Intent(Intent.ACTION_MAIN));
        JSObject data = new JSObject();
        data.put("action", action.substring(ButtonsWidget.ACTION_PREFIX.length()));
        notifyListeners("action", data, true);
    }
}
