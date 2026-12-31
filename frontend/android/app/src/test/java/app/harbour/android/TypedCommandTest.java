package app.harbour.android;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.content.Intent;
import android.os.Looper;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.webkit.CookieManager;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.IOException;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.function.BooleanSupplier;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.Shadows;
import org.robolectric.android.controller.ActivityController;
import org.robolectric.annotation.Config;

/** Run with `./gradlew test`. */
@RunWith(RobolectricTestRunner.class)
@Config(sdk = 35, application = android.app.Application.class, qualifiers = "w411dp-h891dp-xxhdpi")
public class TypedCommandTest {

    private static final String KINDS = "\"kinds\":[{\"kind\":\"task\",\"label\":\"Task\"},{\"kind\":\"note\",\"label\":\"Note\"}],\"notes\":[]";
    private static final String FILMS = "{\"question\":false,\"actions\":[{\"type\":\"note\",\"text\":\"Space Jam\",\"into\":{\"id\":\"f1\",\"title\":\"Films\"}},"
        + "{\"type\":\"task\",\"text\":\"Buy popcorn\",\"due\":null,\"repeat\":null,\"list\":null,\"priority\":0}]," + KINDS + "}";

    private final Context context = RuntimeEnvironment.getApplication();
    private final List<JSONObject> received = new CopyOnWriteArrayList<>();
    private volatile String planned = FILMS;
    private volatile String saved = "{\"failed\":[],\"others\":[]}";
    private volatile int status = 200;
    private PretendServer server;
    private ActivityController<TypedCommandActivity> box;

    @Before
    public void start() throws IOException {
        server = new PretendServer(body -> status, body -> {
            try {
                JSONObject asked = new JSONObject(body);
                received.add(asked);
                return asked.has("actions") ? saved : planned;
            } catch (JSONException e) {
                return "{}";
            }
        });
        context.getSharedPreferences("recall_server", Context.MODE_PRIVATE).edit().putString("url", server.address()).commit();
        CookieManager.getInstance().setCookie(server.address(), "recall_session=abc");
        open();
    }

    @After
    public void stop() throws IOException {
        server.close();
    }

    private void open() {
        box = Robolectric.buildActivity(TypedCommandActivity.class).setup();
    }

    private <T extends View> T part(int id) {
        return box.get().findViewById(id);
    }

    private void type(String words) {
        this.<EditText>part(R.id.typed_command_input).setText(words);
    }

    private void go() {
        this.<EditText>part(R.id.typed_command_input).onEditorAction(EditorInfo.IME_ACTION_GO);
    }

    private LinearLayout rows() {
        return part(R.id.voice_command_actions);
    }

    private static void until(BooleanSupplier done) throws InterruptedException {
        for (int i = 0; i < 200 && !done.getAsBoolean(); i++) {
            Thread.sleep(25);
            Shadows.shadowOf(Looper.getMainLooper()).idle();
        }
        assertTrue(done.getAsBoolean());
    }

    @Test
    public void onlyWhatIsTickedIsSaved() throws Exception {
        type("add space jam to my list of films and buy popcorn");
        go();
        until(() -> rows().getChildCount() == 2);
        assertEquals("add space jam to my list of films and buy popcorn", received.get(0).getString("text"));
        assertEquals("Note \u25be · Adds to “Films”", ((TextView) rows().getChildAt(0).findViewById(R.id.action_kind)).getText().toString());
        ((CheckBox) rows().getChildAt(1).findViewById(R.id.action_keep)).setChecked(false);
        part(R.id.voice_command_primary).performClick();
        until(() -> box.get().isFinishing());
        assertEquals(1, received.get(1).getJSONArray("actions").length());
        assertEquals("f1", received.get(1).getJSONArray("actions").getJSONObject(0).getJSONObject("into").getString("id"));
        box.pause().stop();
        open();
        assertEquals(View.GONE, part(R.id.typed_command_carry_on).getVisibility());
    }

    @Test
    public void changingTheWordsHasThemReadAgain() throws Exception {
        type("space jam");
        go();
        until(() -> rows().getChildCount() == 2);
        type("space jam to films");
        assertEquals(0, rows().getChildCount());
        part(R.id.voice_command_primary).performClick();
        until(() -> rows().getChildCount() == 2);
        assertEquals("space jam to films", received.get(1).getString("text"));
        assertFalse(received.get(1).has("actions"));
    }

    @Test
    public void whatWasNotSavedWaitsBehindALine() throws Exception {
        status = 500;
        type("Dear diary");
        go();
        until(() -> part(R.id.voice_command_error).getVisibility() == View.VISIBLE);
        box.pause().stop();
        open();
        EditText input = part(R.id.typed_command_input);
        assertEquals("", input.getText().toString());
        part(R.id.typed_command_carry_on).performClick();
        assertEquals("Dear diary", input.getText().toString());
        assertEquals(View.GONE, part(R.id.typed_command_carry_on).getVisibility());
    }

    @Test
    public void aQuestionGoesToAsk() throws Exception {
        planned = "{\"question\":true,\"actions\":[]," + KINDS + "}";
        type("when did I last water the fern?");
        go();
        until(() -> box.get().isFinishing());
        assertEquals("app.harbour.android.quick.ask.when did I last water the fern?", Shadows.shadowOf(box.get()).getNextStartedActivity().getAction());
    }

    @Test
    public void anEmailOpensToReadOverOnceItIsDrafted() throws Exception {
        saved = "{\"failed\":[],\"others\":[{\"label\":\"Email draft\",\"text\":\"Hello\",\"open\":\"/mail?compose=1\"}]}";
        type("email Jo hello");
        go();
        until(() -> rows().getChildCount() == 2);
        part(R.id.voice_command_primary).performClick();
        until(() -> box.get().isFinishing());
        Intent next = Shadows.shadowOf(box.get()).getNextStartedActivity();
        assertEquals("app.harbour.android.quick.open./mail?compose=1", next.getAction());
        assertNull(Shadows.shadowOf(box.get()).getNextStartedActivity());
    }
}
