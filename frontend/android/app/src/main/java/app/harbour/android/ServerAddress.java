package app.harbour.android;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.net.Uri;
import android.text.InputType;
import android.widget.EditText;
import android.widget.FrameLayout;
import com.getcapacitor.CapConfig;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

/**
 * The Harbour server this app opens. The build can set a default (HARBOUR_SERVER_URL); the person can
 * change it in Settings, or when the app can't reach the server, and their choice is kept on the phone.
 */
final class ServerAddress {

    private static final String PREFS = "recall_server";
    private static final String KEY = "url";

    private ServerAddress() {}

    /** The address in use, or null when none is set yet. */
    static String get(Context context) {
        String saved = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null);
        return saved != null ? saved : CapConfig.loadDefault(context).getServerUrl();
    }

    /** Capacitor's config with the chosen address in place of the built-in one. */
    static CapConfig config(Context context) {
        String saved = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null);
        if (saved == null) return CapConfig.loadDefault(context);
        try {
            JSONObject json = new JSONObject(readAsset(context, "capacitor.config.json"));
            JSONObject server = json.optJSONObject("server");
            if (server == null) server = new JSONObject();
            server.put("url", saved);
            json.put("server", server);
            File dir = new File(context.getFilesDir(), "capacitor");
            if (!dir.isDirectory() && !dir.mkdirs()) return CapConfig.loadDefault(context);
            try (FileOutputStream out = new FileOutputStream(new File(dir, "capacitor.config.json"))) {
                out.write(json.toString().getBytes(StandardCharsets.UTF_8));
            }
            return CapConfig.loadFromFile(context, dir.getAbsolutePath());
        } catch (Exception e) {
            return CapConfig.loadDefault(context);
        }
    }

    /** Asks for the address and restarts the app on it. Cancellable only when an address is already set. */
    static void ask(Activity activity) {
        String current = get(activity);
        EditText field = new EditText(activity);
        field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        field.setSingleLine(true);
        field.setHint("https://harbour.example.com");
        field.setText(current != null ? current : "https://");
        field.setSelection(field.getText().length());
        FrameLayout box = new FrameLayout(activity);
        int pad = Math.round(20 * activity.getResources().getDisplayMetrics().density);
        box.setPadding(pad, pad / 2, pad, 0);
        box.addView(field);

        AlertDialog.Builder builder = new AlertDialog.Builder(activity)
            .setTitle(R.string.server_address_title)
            .setMessage(R.string.server_address_help)
            .setView(box)
            .setPositiveButton(R.string.server_address_connect, null)
            .setCancelable(current != null);
        if (current != null) builder.setNegativeButton(android.R.string.cancel, null);
        AlertDialog dialog = builder.create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            String url = clean(field.getText().toString());
            if (url == null) {
                field.setError(activity.getString(R.string.server_address_invalid));
                return;
            }
            dialog.dismiss();
            if (url.equals(current)) {
                activity.recreate();
                return;
            }
            activity.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, url).commit();
            activity.recreate();
        }));
        dialog.show();
    }

    /** The address without a trailing slash, or null unless it is an https address. */
    static String clean(String text) {
        String url = text.trim();
        while (url.endsWith("/")) url = url.substring(0, url.length() - 1);
        if (!url.contains("://")) url = "https://" + url;
        Uri uri = Uri.parse(url);
        if (!"https".equals(uri.getScheme()) || uri.getHost() == null || uri.getHost().isEmpty()) return null;
        return url;
    }

    private static String readAsset(Context context, String name) throws Exception {
        try (InputStream in = context.getAssets().open(name)) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            return out.toString("UTF-8");
        }
    }
}
