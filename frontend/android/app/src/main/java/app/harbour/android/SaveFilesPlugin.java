package app.harbour.android;

import android.app.DownloadManager;
import android.content.Context;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.webkit.CookieManager;
import android.webkit.MimeTypeMap;
import android.widget.Toast;
import com.getcapacitor.Plugin;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Saves files the web app downloads to the phone's Downloads, with Android's own progress notification. A web view
 * ignores downloads unless the app takes them. The web app needs no call for this: it asks only whether the plugin is
 * there.
 */
@CapacitorPlugin(name = "SaveFiles")
public class SaveFilesPlugin extends Plugin {

    private static final Pattern FULL_NAME = Pattern.compile("filename\\*=UTF-8''([^;\\s]+)", Pattern.CASE_INSENSITIVE);

    @Override
    public void load() {
        getBridge().getWebView().setDownloadListener((url, agent, disposition, mime, length) -> {
            int said = save(getContext(), url, disposition) ? R.string.save_started : R.string.save_failed;
            Toast.makeText(getContext(), said, Toast.LENGTH_SHORT).show();
        });
    }

    /** Hands a file on the Harbour server to Android to download. False when it's from anywhere else, or can't be. */
    static boolean save(Context context, String url, String disposition) {
        String server = ServerAddress.get(context);
        // The login goes with the request, so it must never go to another site.
        if (server == null || !url.startsWith(server + "/")) return false;
        String name = name(disposition);
        try {
            DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url))
                .setTitle(name)
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            // The server calls every download plain bytes; the real kind lets a tap on the notification open the file.
            String mime = MimeTypeMap.getSingleton().getMimeTypeFromExtension(ending(name));
            if (mime != null) request.setMimeType(mime);
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) request.addRequestHeader("Cookie", cookie);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            } else {
                // Before Android 10 the shared folder needs a permission, so it goes in the app's own.
                request.setDestinationInExternalFilesDir(context, Environment.DIRECTORY_DOWNLOADS, name);
            }
            context.getSystemService(DownloadManager.class).enqueue(request);
            return true;
        } catch (RuntimeException e) {
            return false;
        }
    }

    /** The file's name as the server gives it, without anything a file name can't hold. */
    static String name(String disposition) {
        Matcher m = FULL_NAME.matcher(disposition == null ? "" : disposition);
        String name = m.find() ? Uri.decode(m.group(1)) : "";
        name = name.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]", " ").replaceAll("^[.\\s]+", "").trim();
        return name.isEmpty() ? "Harbour file" : name;
    }

    private static String ending(String name) {
        return name.substring(name.lastIndexOf('.') + 1).toLowerCase(Locale.ROOT);
    }
}
