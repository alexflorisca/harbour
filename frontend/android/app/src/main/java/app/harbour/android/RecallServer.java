package app.harbour.android;

import android.content.Context;
import android.webkit.CookieManager;
import java.io.FileInputStream;
import java.io.File;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.function.BooleanSupplier;
import org.json.JSONObject;

/** Calls to the Harbour server from native screens, signed in with the web app's login cookie. */
final class RecallServer {

    private RecallServer() {}

    /** A reply from the server: the body on success, else what went wrong, in words for the person. */
    static final class Reply {
        final String body;
        final String error;
        /** The HTTP status, 401 when signed out, or 0 when there was no answer. */
        final int status;

        Reply(String body, String error) {
            this(body, error, 0);
        }

        Reply(String body, String error, int status) {
            this.body = body;
            this.error = error;
            this.status = status;
        }
    }

    /** Posts JSON and returns the reply. Blocks, so call it off the main thread. */
    static Reply postJson(Context context, String path, JSONObject json, int readTimeout) {
        byte[] body = json.toString().getBytes(StandardCharsets.UTF_8);
        return call(context, "POST", path, "application/json", readTimeout, out -> out.write(body));
    }

    /** Fetches an address. Blocks, so call it off the main thread. */
    static Reply get(Context context, String path, int timeout) {
        return call(context, "GET", path, null, timeout, null);
    }

    /** Null on success, else what went wrong, in words for the person. Blocks, so call it off the main thread. */
    static String addTask(Context context, String text) {
        try {
            byte[] body = new JSONObject().put("text", text).put("quick", true).toString().getBytes(StandardCharsets.UTF_8);
            return send(context, "/api/tasks", "application/json", 15000, out -> out.write(body));
        } catch (org.json.JSONException e) {
            return context.getString(R.string.server_failed);
        }
    }

    /** Uploads a file as a new item, as the app's own upload does. Null on success, else what went wrong. */
    static String upload(Context context, File file, String name, String mime) {
        return uploadTo(context, "/api/upload", "files", name, mime, Map.of(), () -> false, () -> new FileInputStream(file)).error;
    }

    interface Contents {
        InputStream open() throws Exception;
    }

    /** Uploads a file as the form's `field`, beside its other `fields`, giving up once `stopped`. Blocks, so call it off the main thread. */
    static Reply uploadTo(Context context, String path, String field, String name, String mime, Map<String, String> fields, BooleanSupplier stopped, Contents contents) {
        String boundary = "recall" + System.nanoTime();
        return call(context, "POST", path, "multipart/form-data; boundary=" + boundary, 120000, out -> {
            StringBuilder head = new StringBuilder();
            for (Map.Entry<String, String> f : fields.entrySet()) {
                head.append("--").append(boundary).append("\r\nContent-Disposition: form-data; name=\"").append(f.getKey()).append("\"\r\n\r\n")
                    .append(f.getValue()).append("\r\n");
            }
            head.append("--").append(boundary).append("\r\nContent-Disposition: form-data; name=\"").append(field).append("\"; filename=\"")
                .append(name.replaceAll("[\"\\r\\n]", "")).append("\"\r\nContent-Type: ").append(mime).append("\r\n\r\n");
            out.write(head.toString().getBytes(StandardCharsets.UTF_8));
            try (InputStream in = contents.open()) {
                byte[] buf = new byte[64 * 1024];
                int n;
                while ((n = in.read(buf)) > 0) {
                    if (stopped.getAsBoolean()) throw new InterruptedIOException();
                    out.write(buf, 0, n);
                }
            }
            out.write(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
        });
    }

    private interface Body {
        void write(OutputStream out) throws Exception;
    }

    private static String send(Context context, String path, String contentType, int readTimeout, Body body) {
        return call(context, "POST", path, contentType, readTimeout, body).error;
    }

    /** `body` is null for a GET, which has none. */
    private static Reply call(Context context, String method, String path, String contentType, int readTimeout, Body body) {
        String server = ServerAddress.get(context);
        if (server == null) return new Reply(null, context.getString(R.string.server_signed_out), 401);
        String cookie = CookieManager.getInstance().getCookie(server);
        if (cookie == null || !(cookie.contains("recall_token=") || cookie.contains("recall_session="))) return new Reply(null, context.getString(R.string.server_signed_out), 401);
        HttpURLConnection conn = null;
        try {
            conn = (HttpURLConnection) new URL(server + path).openConnection();
            conn.setRequestMethod(method);
            conn.setConnectTimeout(Math.min(10000, readTimeout));
            conn.setReadTimeout(readTimeout);
            conn.setRequestProperty("Cookie", cookie);
            if (body != null) {
                conn.setDoOutput(true);
                conn.setChunkedStreamingMode(0);
                conn.setRequestProperty("Content-Type", contentType);
                try (OutputStream out = conn.getOutputStream()) {
                    body.write(out);
                }
            }
            int status = conn.getResponseCode();
            if (status >= 200 && status < 300) {
                if (status == 204) return new Reply("", null, status);
                try (InputStream in = conn.getInputStream()) {
                    java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
                    byte[] buf = new byte[16 * 1024];
                    int n;
                    while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                    return new Reply(out.toString("UTF-8"), null, status);
                }
            }
            if (status == 401) return new Reply(null, context.getString(R.string.server_signed_out), status);
            return new Reply(null, context.getString(R.string.server_failed), status);
        } catch (Exception e) {
            return new Reply(null, context.getString(R.string.server_offline));
        } finally {
            if (conn != null) conn.disconnect();
        }
    }
}
