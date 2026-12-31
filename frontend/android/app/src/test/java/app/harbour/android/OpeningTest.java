package app.harbour.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertThrows;

import android.content.Context;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;

@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = android.app.Application.class)
public class OpeningTest {

    private final Context context = RuntimeEnvironment.getApplication();

    @Test
    public void opensInTheThemeChosenInTheAppWhateverThePhoneHas() {
        OpeningPlugin.remember(context, "dark", "#0d1117");
        assertEquals(0xFF0D1117, OpeningPlugin.background(context));
    }

    @Test
    public void followsThePhoneWhenTheAppDoes() {
        OpeningPlugin.remember(context, "dark", "#0e0e11");
        OpeningPlugin.remember(context, "system", "#0e0e11");
        assertEquals(0xFFF6F6F8, OpeningPlugin.background(context));
        RuntimeEnvironment.setQualifiers("+night");
        assertEquals(0xFF0E0E11, OpeningPlugin.background(context));
    }

    @Test
    public void keepsWhatItHadWhenToldSomethingElse() {
        OpeningPlugin.remember(context, "dark", "#0e0e11");
        assertThrows(IllegalArgumentException.class, () -> OpeningPlugin.remember(context, "dark", "blue-ish"));
        assertEquals(0xFF0E0E11, OpeningPlugin.background(context));
    }
}
