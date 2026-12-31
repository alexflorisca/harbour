package app.harbour.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.Manifest;
import android.app.Application;
import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.provider.MediaStore;
import android.webkit.CookieManager;
import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowContentResolver;

/** Run with `./gradlew test`. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = Application.class)
public class RecordingsTest {

    private static final long HOUR = 3_600_000L;

    private final Application context = RuntimeEnvironment.getApplication();
    private final long now = System.currentTimeMillis();
    private final Shelf shelf = new Shelf();
    private final List<String> received = Collections.synchronizedList(new ArrayList<>());
    /** The server's answer to a recording whose upload holds this text; 200 to the rest. */
    private volatile String awkward = "nothing";
    private volatile int answer = 200;
    private PretendServer server;

    /** The phone's list of audio files. */
    private final class Shelf extends ContentProvider {

        final List<Object[]> rows = new ArrayList<>();

        void add(long id, String name, String folder, long recordedAt, long changedAt) {
            rows.add(new Object[] { id, name, "audio/mp4", recordedAt, changedAt / 1000, folder });
            Uri uri = Uri.withAppendedPath(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, String.valueOf(id));
            Shadows.shadowOf(context.getContentResolver()).registerInputStreamSupplier(uri,
                () -> new ByteArrayInputStream(("sound of " + name).getBytes(StandardCharsets.UTF_8)));
        }

        @Override
        public Cursor query(Uri uri, String[] columns, String where, String[] args, String order) {
            assertEquals("relative_path LIKE ?", where);
            MatrixCursor cursor = new MatrixCursor(columns);
            for (Object[] row : rows) if (((String) row[5]).startsWith(args[0].replace("%", ""))) cursor.addRow(row);
            return cursor;
        }

        @Override
        public boolean onCreate() {
            return true;
        }

        @Override
        public String getType(Uri uri) {
            return null;
        }

        @Override
        public Uri insert(Uri uri, ContentValues values) {
            throw new AssertionError("Recordings are only read");
        }

        @Override
        public int update(Uri uri, ContentValues values, String where, String[] args) {
            throw new AssertionError("Recordings are only read");
        }

        @Override
        public int delete(Uri uri, String where, String[] args) {
            throw new AssertionError("Recordings are only read");
        }
    }

    @Before
    public void phoneAndServer() throws Exception {
        ShadowContentResolver.registerProviderInternal(MediaStore.AUTHORITY, shelf);
        Shadows.shadowOf(context).grantPermissions(Manifest.permission.READ_MEDIA_AUDIO);
        server = new PretendServer(body -> {
            if (body.contains(awkward)) return answer;
            received.add(body);
            return 200;
        });
        String address = server.address();
        context.getSharedPreferences("recall_server", Context.MODE_PRIVATE).edit().putString("url", address).commit();
        CookieManager.getInstance().setCookie(address, "recall_session=abc");
        Recordings.turnOn(context);
    }

    @After
    public void close() throws Exception {
        server.close();
    }

    private Recordings.Outcome send() {
        return Recordings.send(context, () -> false);
    }

    /** One recorded since this was turned on, and finished a while ago as far as the phone says. */
    private void fresh(long id, String name) {
        shelf.add(id, name, "Recordings/", now + 1000, now - 60_000);
    }

    @Test
    public void aNewRecordingIsSentOnceWithItsNameAndTime() {
        fresh(1, "Café ideas.m4a");
        assertEquals(Recordings.Outcome.DONE, send());
        assertEquals(Recordings.Outcome.DONE, send());
        assertEquals(1, received.size());
        String body = received.get(0);
        assertTrue(body, body.contains("name=\"file\"; filename=\"Café ideas.m4a\""));
        assertTrue(body, body.contains("sound of Café ideas.m4a"));
        assertTrue(body, body.contains("name=\"older\"\r\n\r\nfalse"));
        assertTrue(body, body.matches("(?s).*name=\"recorded_at\"\r\n\r\n\\d{4}-\\d\\d-\\d\\dT[^\r]+(Z|[+-]\\d\\d:\\d\\d)\r\n.*"));
        assertEquals(1, Recordings.sent(context));
    }

    @Test
    public void olderOnesWaitToBeAskedFor() {
        shelf.add(1, "Last week.m4a", "Recordings/", now - 24 * HOUR, now - 24 * HOUR);
        // Copied into the folder just now, as Recorder does when sharing is switched on, but recorded long ago.
        shelf.add(2, "Last year.m4a", "Recordings/", now - 9000 * HOUR, now - 60_000);
        send();
        assertEquals(0, received.size());
        assertEquals(2, Recordings.left(context)[1]);
        Recordings.sendOlder(context);
        send();
        assertEquals(2, received.size());
        assertTrue(received.get(0).contains("name=\"older\"\r\n\r\ntrue"));
    }

    @Test
    public void phoneCallsAndMusicAreNeverSent() {
        shelf.add(1, "Sam.m4a", "Recordings/Call/", now + 1000, now - 60_000);
        shelf.add(2, "Sam.m4a", "Recordings/Call recordings/", now + 1000, now - 60_000);
        shelf.add(3, "Song.m4a", "Music/", now + 1000, now - 60_000);
        shelf.add(4, "Memo.m4a", "Recordings/Voice Recorder/", now + 1000, now - 60_000);
        send();
        assertEquals(1, received.size());
        assertTrue(received.get(0).contains("Memo.m4a"));
    }

    @Test
    public void oneStillBeingWrittenIsLeftUntilItIsFinished() {
        shelf.add(1, "Now.m4a", "Recordings/", now + 1000, now);
        assertEquals(Recordings.Outcome.STILL_WRITING, send());
        assertEquals(0, received.size());
    }

    @Test
    public void whatTheServerWontTakeDoesntHoldUpTheRest() {
        fresh(1, "Huge.m4a");
        fresh(2, "Small.m4a");
        awkward = "Huge";
        answer = 500;
        assertEquals(Recordings.Outcome.TRY_AGAIN, send());
        assertEquals(1, received.size());
        assertEquals(1, Recordings.left(context)[0]);
        assertNotNull(Recordings.problem(context));
        // Too large, now and always: not offered again.
        answer = 413;
        assertEquals(Recordings.Outcome.DONE, send());
        assertEquals(0, Recordings.left(context)[0]);
        assertNull(Recordings.problem(context));
        assertEquals(1, Recordings.sent(context));
    }

    @Test
    public void withTheServerAwayNothingIsLost() throws Exception {
        fresh(1, "Memo.m4a");
        server.close();
        assertEquals(Recordings.Outcome.TRY_AGAIN, send());
        assertEquals(1, Recordings.left(context)[0]);
        assertNotNull(Recordings.problem(context));
    }

    @Test
    public void signedOutItWaitsForHarbourToBeOpened() {
        fresh(1, "Memo.m4a");
        awkward = "Memo";
        answer = 401;
        assertEquals(Recordings.Outcome.DONE, send());
        assertEquals(1, Recordings.left(context)[0]);
    }

    @Test
    public void thePhoneIsWatchedOnlyWhileThisIsOn() {
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        JobInfo watch = jobs.getPendingJob(RecordingsJob.WATCH);
        assertEquals(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, watch.getTriggerContentUris()[0].getUri());
        assertNotNull(jobs.getPendingJob(RecordingsJob.SEND));
        fresh(1, "Memo.m4a");
        Recordings.turnOff(context);
        assertEquals(0, jobs.getAllPendingJobs().size());
        RecordingsJob.start(context);
        assertEquals(0, jobs.getAllPendingJobs().size());
        send();
        assertEquals(0, received.size());
        assertFalse(Recordings.on(context));
    }
}
