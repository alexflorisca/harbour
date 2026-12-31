package app.harbour.android;

import android.Manifest;
import android.content.ContentUris;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.MediaStore;
import java.io.IOException;
import java.io.InputStream;
import java.time.Instant;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BooleanSupplier;
import java.util.regex.Pattern;

/**
 * Sends what is recorded in the phone's own recorder app to Harbour, which makes a note of each. Recorder apps, Google's
 * among them, keep recordings in the phone's Recordings folder, where Android lets an app that may read audio find them.
 * They are only read. RecordingsJob says when to look.
 */
final class Recordings {

    private static final String PREFS = "recordings";
    private static final String FOLDER = "Recordings/";
    private static final Pattern CALLS = Pattern.compile("(?<![a-z])calls?(?![a-z])", Pattern.CASE_INSENSITIVE);
    /** One changed more recently than this may still be being written. */
    static final long SETTLED = 10_000L;
    /** Before this, a date is a recorder that didn't set one. */
    private static final long YEAR_2000 = 946_684_800_000L;

    /** How a round of sending ended. */
    enum Outcome { DONE, STILL_WRITING, TRY_AGAIN }

    static final class Recording {
        final long id;
        final String name;
        final String mime;
        final long recordedAt;
        final long changedAt;

        Recording(long id, String name, String mime, long recordedAt, long changedAt) {
            this.id = id;
            this.name = name;
            this.mime = mime;
            this.recordedAt = recordedAt;
            this.changedAt = changedAt;
        }
    }

    private Recordings() {}

    /** The Recordings folder came with Android 12. */
    static boolean supported() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.S;
    }

    static String permission() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU ? Manifest.permission.READ_MEDIA_AUDIO : Manifest.permission.READ_EXTERNAL_STORAGE;
    }

    static boolean allowed(Context context) {
        return context.checkSelfPermission(permission()) == PackageManager.PERMISSION_GRANTED;
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static boolean on(Context context) {
        return supported() && prefs(context).getBoolean("on", false);
    }

    /** From now on, what is recorded is sent. What was recorded before waits to be asked for. */
    static void turnOn(Context context) {
        if (!on(context)) prefs(context).edit().putBoolean("on", true).putLong("since", System.currentTimeMillis()).putBoolean("older", false).remove("problem").apply();
        RecordingsJob.start(context);
    }

    static void turnOff(Context context) {
        prefs(context).edit().putBoolean("on", false).apply();
        RecordingsJob.stop(context);
    }

    static void sendOlder(Context context) {
        prefs(context).edit().putBoolean("older", true).apply();
        RecordingsJob.start(context);
    }

    static int sent(Context context) {
        return prefs(context).getInt("count", 0);
    }

    /** Why the last round stopped, in words for the person, or null. */
    static String problem(Context context) {
        return prefs(context).getString("problem", null);
    }

    /** Recordings still to be sent, and `older` ones that haven't been asked for. */
    static int[] left(Context context) {
        int waiting = 0;
        int older = 0;
        for (Recording r : unsent(context)) {
            if (wanted(context, r)) waiting++;
            else older++;
        }
        return new int[] { waiting, older };
    }

    private static boolean isOlder(Context context, Recording r) {
        return r.recordedAt < prefs(context).getLong("since", 0);
    }

    private static boolean wanted(Context context, Recording r) {
        return prefs(context).getBoolean("older", false) || !isOlder(context, r);
    }

    /** Sends what there is to send, newest first, until `stopped`. Blocks. */
    static Outcome send(Context context, BooleanSupplier stopped) {
        boolean writing = false;
        String failed = null;
        for (Recording r : unsent(context)) {
            if (!on(context) || stopped.getAsBoolean()) return Outcome.DONE;
            if (!wanted(context, r)) continue;
            if (!readable(context, r)) continue;
            if (r.changedAt > System.currentTimeMillis() - SETTLED) {
                writing = true;
                continue;
            }
            RecallServer.Reply reply = upload(context, r, stopped);
            if (reply.error == null || refused(reply.status)) {
                done(context, r, reply.error == null);
            } else if (reply.status == 401) {
                // Trying again by itself won't help. Opening Harbour to sign in starts it again.
                problem(context, reply.error);
                return Outcome.DONE;
            } else if (reply.status == 0) {
                problem(context, reply.error);
                return Outcome.TRY_AGAIN;
            } else {
                // Something about this one. The rest needn't wait for it.
                failed = reply.error;
            }
        }
        problem(context, failed);
        if (failed != null) return Outcome.TRY_AGAIN;
        return writing ? Outcome.STILL_WRITING : Outcome.DONE;
    }

    /** False for one on its way out, or damaged. Told apart from the server being away, which stops the round. */
    private static boolean readable(Context context, Recording r) {
        try (InputStream in = context.getContentResolver().openInputStream(uri(r))) {
            return in != null && in.read() >= 0;
        } catch (IOException | RuntimeException e) {
            return false;
        }
    }

    private static Uri uri(Recording r) {
        return ContentUris.withAppendedId(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, r.id);
    }

    /** The server won't ever take it: it is too large, or not a recording. */
    private static boolean refused(int status) {
        return status == 413 || status == 415;
    }

    private static RecallServer.Reply upload(Context context, Recording r, BooleanSupplier stopped) {
        Map<String, String> fields = new LinkedHashMap<>();
        fields.put("recorded_at", Instant.ofEpochMilli(r.recordedAt).atZone(ZoneId.systemDefault()).toOffsetDateTime().toString());
        fields.put("older", String.valueOf(isOlder(context, r)));
        return RecallServer.uploadTo(context, "/api/recordings", "file", r.name, r.mime, fields, stopped,
            () -> context.getContentResolver().openInputStream(uri(r)));
    }

    private static synchronized void done(Context context, Recording r, boolean taken) {
        Set<String> gone = new HashSet<>(prefs(context).getStringSet("sent", Collections.emptySet()));
        gone.add(String.valueOf(r.id));
        SharedPreferences.Editor edit = prefs(context).edit().putStringSet("sent", gone);
        if (taken) edit.putInt("count", sent(context) + 1);
        edit.apply();
    }

    private static void problem(Context context, String problem) {
        prefs(context).edit().putString("problem", problem).apply();
    }

    private static List<Recording> unsent(Context context) {
        Set<String> gone = prefs(context).getStringSet("sent", Collections.emptySet());
        List<Recording> found = new ArrayList<>();
        for (Recording r : all(context)) if (!gone.contains(String.valueOf(r.id))) found.add(r);
        return found;
    }

    /** Every recording in the folder, newest first. Recorded phone calls are left out: nobody asked for those. */
    static List<Recording> all(Context context) {
        List<Recording> found = new ArrayList<>();
        if (!supported() || !allowed(context)) return found;
        String[] columns = {
            MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.MIME_TYPE,
            MediaStore.MediaColumns.DATE_TAKEN, MediaStore.MediaColumns.DATE_MODIFIED, MediaStore.MediaColumns.RELATIVE_PATH,
        };
        try (
            Cursor rows = context.getContentResolver().query(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, columns,
                MediaStore.MediaColumns.RELATIVE_PATH + " LIKE ?", new String[] { FOLDER + "%" }, MediaStore.MediaColumns.DATE_MODIFIED + " DESC")
        ) {
            while (rows != null && rows.moveToNext()) {
                String folder = rows.getString(5);
                if (folder == null || CALLS.matcher(folder).find()) continue;
                long changed = rows.getLong(4) * 1000;
                long taken = rows.getLong(3);
                String name = rows.getString(1);
                String mime = rows.getString(2);
                found.add(new Recording(rows.getLong(0), name == null ? "Recording.m4a" : name, mime == null ? "audio/mp4" : mime,
                    taken > YEAR_2000 ? taken : changed, changed));
            }
        }
        return found;
    }
}
