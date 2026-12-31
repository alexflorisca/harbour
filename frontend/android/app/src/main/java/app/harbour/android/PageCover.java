package app.harbour.android;

import android.app.Activity;
import android.graphics.drawable.ColorDrawable;
import android.webkit.WebView;

/**
 * Opened again from a widget or a notification, the app comes forward showing the page it was left on. This hides that until
 * the page asked for is up. Used on the main thread.
 */
final class PageCover {

    /** Whether the app is out of sight. With it on screen already, there is nothing to hide. */
    static boolean away;

    private static Runnable late;

    private PageCover() {}

    /** Covers the page for `ms` at most, for when the new one can't come up. */
    static void put(Activity activity, WebView web, int ms) {
        if (!away) return;
        web.setForeground(new ColorDrawable(OpeningPlugin.background(activity)));
        web.removeCallbacks(late);
        late = () -> web.setForeground(null);
        web.postDelayed(late, ms);
    }

    /** Takes it off once what the web app shows now has been drawn. Called from any thread. */
    static void takeOff(WebView web) {
        web.post(() -> {
            if (web.getForeground() == null) return;
            web.postVisualStateCallback(0, new WebView.VisualStateCallback() {
                @Override
                public void onComplete(long id) {
                    web.removeCallbacks(late);
                    web.setForeground(null);
                }
            });
        });
    }
}
