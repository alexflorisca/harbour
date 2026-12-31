package app.harbour.android;

import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.ProviderInfo;
import android.database.Cursor;
import android.net.Uri;
import android.provider.OpenableColumns;
import android.util.Base64;
import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.ArrayList;

/**
 * Receives things shared to Harbour from other apps (links, text, photos, PDFs) and hands them to the web app as a
 * "shared" event. Events are retained until the web app listens, so a share that cold-starts the app isn't lost.
 */
@CapacitorPlugin(name = "ShareTarget")
public class ShareTargetPlugin extends Plugin {

    private static final long MAX_FILE_BYTES = 60L * 1024 * 1024;

    @Override
    public void load() {
        handle(getActivity().getIntent());
    }

    @Override
    protected void handleOnNewIntent(Intent intent) {
        super.handleOnNewIntent(intent);
        handle(intent);
    }

    private void handle(Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        if (!Intent.ACTION_SEND.equals(action) && !Intent.ACTION_SEND_MULTIPLE.equals(action)) return;
        // Clear it so a reload or rotation doesn't deliver the same share twice.
        getActivity().setIntent(new Intent(Intent.ACTION_MAIN));

        ArrayList<Uri> uris = new ArrayList<>();
        if (Intent.ACTION_SEND.equals(action)) {
            Uri uri = intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri != null) uris.add(uri);
        } else {
            ArrayList<Uri> list = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
            if (list != null) uris.addAll(list);
        }
        String text = intent.getStringExtra(Intent.EXTRA_TEXT);
        String subject = intent.getStringExtra(Intent.EXTRA_SUBJECT);

        // Reading files can take a moment; keep it off the UI thread.
        new Thread(() -> {
            JSObject data = new JSObject();
            data.put("text", text == null ? "" : text);
            data.put("subject", subject == null ? "" : subject);
            JSArray files = new JSArray();
            JSArray skipped = new JSArray();
            ContentResolver resolver = getContext().getContentResolver();
            for (Uri uri : uris) {
                if (!fromAnotherApp(uri)) continue;
                String name = displayName(resolver, uri);
                try {
                    byte[] bytes = read(resolver, uri);
                    if (bytes == null) {
                        skipped.put(name);
                        continue;
                    }
                    JSObject f = new JSObject();
                    f.put("name", name);
                    String mime = resolver.getType(uri);
                    f.put("mime", mime == null ? "application/octet-stream" : mime);
                    f.put("data", Base64.encodeToString(bytes, Base64.NO_WRAP));
                    files.put(f);
                } catch (Exception | OutOfMemoryError e) {
                    skipped.put(name);
                }
            }
            data.put("files", files);
            data.put("skipped", skipped);
            notifyListeners("shared", data, true);
        }).start();
    }

    /**
     * Only content shared by another app's provider. A file:// address or one of this app's own providers could
     * point at Harbour's private storage (its login, its web data), which another app must not be able to send.
     */
    private boolean fromAnotherApp(Uri uri) {
        if (!"content".equals(uri.getScheme())) return false;
        String authority = uri.getAuthority();
        // "user@authority" addresses another user's provider; nothing legitimate shares one.
        if (authority == null || authority.contains("@")) return false;
        ProviderInfo provider = getContext().getPackageManager().resolveContentProvider(authority, 0);
        return provider != null && !getContext().getPackageName().equals(provider.packageName);
    }

    private static String displayName(ContentResolver resolver, Uri uri) {
        try (Cursor c = resolver.query(uri, new String[] { OpenableColumns.DISPLAY_NAME }, null, null, null)) {
            if (c != null && c.moveToFirst() && !c.isNull(0)) return c.getString(0);
        } catch (Exception ignored) {}
        String last = uri.getLastPathSegment();
        return last == null ? "shared" : last;
    }

    /** The file's bytes, or null when it is too large to pass to the web app. */
    private static byte[] read(ContentResolver resolver, Uri uri) throws Exception {
        try (InputStream in = resolver.openInputStream(uri)) {
            if (in == null) return null;
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[256 * 1024];
            long total = 0;
            int n;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > MAX_FILE_BYTES) return null;
                out.write(buf, 0, n);
            }
            return out.toByteArray();
        }
    }
}
