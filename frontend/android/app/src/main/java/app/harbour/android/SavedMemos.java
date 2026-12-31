package app.harbour.android;

import android.content.Context;
import java.io.File;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Voice memos were recorded here before Speak replaced them. One whose upload failed may still be waiting to go. */
final class SavedMemos {

    private SavedMemos() {}

    static void send(Context app) {
        File[] left = new File(app.getFilesDir(), "voice-memos").listFiles();
        if (left == null || left.length == 0) return;
        new Thread(() -> {
            for (File f : left) {
                String title = "Voice memo " + new SimpleDateFormat("yyyy-MM-dd HH.mm", Locale.ROOT).format(new Date(f.lastModified())) + ".m4a";
                if (RecallServer.upload(app, f, title, "audio/mp4") == null) f.delete();
            }
        }).start();
    }
}
