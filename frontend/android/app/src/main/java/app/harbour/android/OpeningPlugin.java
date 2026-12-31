package app.harbour.android;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;
import android.os.SystemClock;
import android.webkit.WebView;
import androidx.core.content.ContextCompat;
import androidx.core.splashscreen.SplashScreen;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/**
 * Opens the app without a white screen before its first page: the logo stays up until that page is there, on the background
 * the web app last said it has, which may not be the phone's own light or dark.
 */
@CapacitorPlugin(name = "Opening")
public class OpeningPlugin extends Plugin {

    private static final String PREFS = "opening";
    private static final String BACKGROUND = "background";
    /** The longest the logo stays, for when the page can't come up or is slow to. */
    private static final int LOGO_MS = 2500;

    private volatile boolean drawn;

    /** Keeps the logo up until the page is there. For before the activity is created. */
    static void keepLogo(Activity activity, java.util.function.Supplier<OpeningPlugin> plugin) {
        long until = SystemClock.uptimeMillis() + LOGO_MS;
        SplashScreen.installSplashScreen(activity).setKeepOnScreenCondition(() -> {
            OpeningPlugin opening = plugin.get();
            return opening != null && !opening.drawn && SystemClock.uptimeMillis() < until;
        });
    }

    /** The app's background: as the web app last had it, or until it has said, to suit the phone. */
    static int background(Context context) {
        SharedPreferences prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        return prefs.contains(BACKGROUND) ? prefs.getInt(BACKGROUND, 0) : ContextCompat.getColor(context, R.color.page_background);
    }

    /** Puts that background behind the page, where it shows until the page draws its own. */
    static void paint(Activity activity, WebView web) {
        int colour = background(activity);
        activity.getWindow().getDecorView().setBackgroundColor(colour);
        if (web != null) web.setBackgroundColor(colour);
    }

    static void remember(Context context, String theme, String background) {
        SharedPreferences.Editor edit = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit();
        // One that follows the phone isn't kept, as the phone may have changed by the next opening.
        if ("system".equals(theme)) edit.remove(BACKGROUND);
        else edit.putInt(BACKGROUND, Color.parseColor(background));
        edit.apply();
    }

    /** Called with the theme chosen ("light", "dark" or "system") and the background that gives. */
    @PluginMethod
    public void look(PluginCall call) {
        String theme = call.getString("theme", "system");
        try {
            remember(getContext(), theme, call.getString("background", ""));
        } catch (IllegalArgumentException e) {
            call.reject("Not a colour");
            return;
        }
        getActivity().runOnUiThread(() -> {
            paint(getActivity(), getBridge().getWebView());
            // The phone shows the logo before any of the app runs, so it has to be told beforehand.
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                int style = "dark".equals(theme) ? R.style.AppTheme_Launch_Dark : "light".equals(theme) ? R.style.AppTheme_Launch_Light : 0;
                getActivity().getSplashScreen().setSplashScreenTheme(style);
            }
        });
        call.resolve();
    }

    /** Called once the first page is there. */
    @PluginMethod
    public void drawn(PluginCall call) {
        drawn = true;
        call.resolve();
    }
}
