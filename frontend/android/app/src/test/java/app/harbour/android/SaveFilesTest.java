package app.harbour.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.app.DownloadManager;
import android.content.Context;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.annotation.Config;
import org.robolectric.shadows.ShadowDownloadManager;

/** Run with `./gradlew test`. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = android.app.Application.class)
public class SaveFilesTest {

    private final Context context = RuntimeEnvironment.getApplication();
    private final ShadowDownloadManager downloads = Shadows.shadowOf(context.getSystemService(DownloadManager.class));

    @Before
    public void server() {
        context.getSharedPreferences("recall_server", Context.MODE_PRIVATE).edit()
            .putString("url", "https://harbour.example").commit();
    }

    @Test
    public void savesAFileFromTheServerUnderItsOwnName() {
        String disposition = "attachment; filename=\"Caf? menu.pdf\"; filename*=UTF-8''Caf%C3%A9%20menu.pdf";
        assertTrue(SaveFilesPlugin.save(context, "https://harbour.example/api/files/1/content?download=true", disposition));
        assertEquals(1, downloads.getRequestCount());
        assertEquals("Café menu.pdf", Shadows.shadowOf(downloads.getRequest(0)).getTitle().toString());
    }

    @Test
    public void takesNothingFromAnotherSite() {
        assertFalse(SaveFilesPlugin.save(context, "https://harbour.example.attacker.test/a.pdf", ""));
        assertFalse(SaveFilesPlugin.save(context, "https://elsewhere.example/a.pdf", ""));
        assertEquals(0, downloads.getRequestCount());
    }

    @Test
    public void aNameCannotLeaveTheFolder() {
        assertEquals("etc passwd", SaveFilesPlugin.name("attachment; filename*=UTF-8''..%2Fetc%2Fpasswd").replaceAll("\\s+", " "));
        assertEquals("Harbour file", SaveFilesPlugin.name(null));
    }
}
