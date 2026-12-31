package app.harbour.android;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.speech.SpeechRecognizer;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.TextView;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Quick add from the home screen: say or type what is wanted, in plain words, such as "add Space Jam to my films". It
 * opens listening, and stops by itself soon after the last words; the keyboard is a tap away. The AI turns the words into
 * something to add or do anywhere in Harbour, and the person checks it before it is saved. Changing the words afterwards
 * has them read again.
 */
public class QuickAddActivity extends CommandActivity {

    private static final int MIC_REQUEST = 1;
    private static final String DRAFT = "typed";

    private EditText input;
    private TextView carryOn;
    /** Speaks while typing, and types while listening. */
    private ImageButton other;
    /** Null until it listens, and on a phone that can't. */
    private Dictation dictation;
    /** What was in the box when listening began. */
    private String before = "";
    /** The words are being put in the box from here, rather than typed. */
    private boolean filling;
    /** Whether any of the words were said aloud. */
    private boolean spoken;
    /** Why no AI read it, when none did. */
    private String byRules = "";
    private boolean finished;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        show(R.layout.activity_quick_add);
        input = findViewById(R.id.quick_add_input);
        other = findViewById(R.id.quick_add_other);
        // One line to type in, that wraps: Enter sends it.
        input.setHorizontallyScrolling(false);
        input.setMaxLines(6);
        // What was left unsaved could be a journal entry, so it waits behind a line and isn't shown by itself.
        carryOn = findViewById(R.id.quick_add_carry_on);
        carryOn.setVisibility(drafts().contains(DRAFT) ? View.VISIBLE : View.GONE);
        carryOn.setOnClickListener(v -> {
            type();
            input.setText(Dictation.join(drafts().getString(DRAFT, ""), text()));
            input.setSelection(input.length());
            drafts().edit().remove(DRAFT).apply();
            carryOn.setVisibility(View.GONE);
        });
        input.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable s) {
                if (filling) return;
                clearActions();
                setStage(Stage.IDLE);
            }
        });
        input.setOnEditorActionListener((v, action, event) -> {
            boolean enter = event != null && event.getKeyCode() == KeyEvent.KEYCODE_ENTER && event.getAction() == KeyEvent.ACTION_DOWN;
            if (action != EditorInfo.IME_ACTION_GO && !enter) return false;
            read();
            return true;
        });
        // Tapping the words while listening is for changing them.
        input.setOnFocusChangeListener((v, focused) -> {
            if (focused && stage == Stage.LISTENING) type();
        });
        other.setOnClickListener(v -> {
            if (stage == Stage.LISTENING) type();
            else speak();
        });
        primary.setOnClickListener(v -> {
            if (stage == Stage.LISTENING) dictation.stop();
            else if (stage == Stage.REVIEW) save();
            else read();
        });
        setStage(Stage.IDLE);
        // So the AI has started by the time there is something to ask it.
        Context app = getApplicationContext();
        new Thread(() -> RecallServer.postJson(app, "/api/typed/ready", new JSONObject(), 10000)).start();
        if (Dictation.available(this)) {
            speak();
        } else {
            other.setVisibility(View.GONE);
            getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            input.requestFocus();
        }
    }

    private void speak() {
        if (stage == Stage.SAVING || stage == Stage.PLANNING) return;
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) listen();
        else ActivityCompat.requestPermissions(this, new String[] { Manifest.permission.RECORD_AUDIO }, MIC_REQUEST);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != MIC_REQUEST) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) {
            listen();
            return;
        }
        type();
        showError(getString(R.string.microphone_off));
    }

    /** Starts listening; what is said is added to what is in the box. */
    private void listen() {
        clearActions();
        input.clearFocus();
        hideKeyboard();
        before = text();
        setStage(Stage.LISTENING);
        if (dictation == null) dictation = new Dictation(this, Dictation.SHORT_PAUSE, words);
        dictation.start();
    }

    private final Dictation.Listener words = new Dictation.Listener() {
        @Override
        public void onWords(String said) {
            fill(said);
        }

        @Override
        public void onDone(String said, int error) {
            fill(said);
            setStage(Stage.IDLE);
            if (!said.isEmpty()) read();
            else if (error == 0) showError(getString(R.string.quick_add_nothing_heard));
            else if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) showError(getString(R.string.microphone_off));
            else showError(getString(R.string.voice_command_recognition_failed));
        }
    };

    private void fill(String said) {
        if (said.isEmpty()) return;
        spoken = true;
        filling = true;
        input.setText(Dictation.join(before, said));
        input.setSelection(input.length());
        filling = false;
    }

    /** Leaves the words heard so far in the box, to type in. */
    private void type() {
        if (dictation != null) dictation.destroy();
        dictation = null;
        if (stage == Stage.LISTENING) setStage(Stage.IDLE);
        input.requestFocus();
        getSystemService(InputMethodManager.class).showSoftInput(input, 0);
    }

    private void hideKeyboard() {
        getSystemService(InputMethodManager.class).hideSoftInputFromWindow(input.getWindowToken(), 0);
    }

    private void read() {
        if (stage == Stage.IDLE && !text().isEmpty()) plan(text(), spoken);
    }

    private String text() {
        return input.getText().toString().trim();
    }

    @Override
    boolean planned(JSONObject answer) {
        byRules = answer.optString("by_rules");
        if (!answer.optBoolean("question")) return false;
        // Something to find out rather than to add, which Ask answers.
        finished = true;
        startActivity(ButtonsWidget.open(this, "ask." + text()));
        finish();
        return true;
    }

    @Override
    void saved(JSONObject answer) {
        finished = true;
        // Kept as unfinished if the box was left before the server answered.
        String draft = drafts().getString(DRAFT, "");
        if (draft.equals(text())) drafts().edit().remove(DRAFT).apply();
        else if (draft.endsWith("\n" + text())) drafts().edit().putString(DRAFT, draft.substring(0, draft.length() - text().length() - 1)).apply();
        if (isFinishing()) return;
        // Some have more to do, such as an email to read over and send. With several, they wait where they are kept.
        JSONArray others = answer.optJSONArray("others");
        String open = "";
        int opens = 0;
        for (int i = 0; others != null && i < others.length(); i++) {
            JSONObject one = others.optJSONObject(i);
            if (one == null || one.isNull("open") || one.optString("open").isEmpty()) continue;
            open = one.optString("open");
            opens++;
        }
        if (opens == 1) startActivity(ButtonsWidget.open(this, "open." + open));
    }

    @Override
    void setStage(Stage next) {
        super.setStage(next);
        boolean working = next == Stage.PLANNING || next == Stage.SAVING;
        boolean listening = next == Stage.LISTENING;
        boolean reviewing = next == Stage.REVIEW;
        input.setEnabled(!working);
        other.setEnabled(!working);
        other.setAlpha(working ? 0.35f : 1f);
        other.setImageResource(listening ? R.drawable.quick_add_type : R.drawable.voice_command_mic);
        other.setContentDescription(getString(listening ? R.string.quick_add_type : R.string.quick_add_speak));
        primary.setVisibility(working || (next == Stage.IDLE && text().isEmpty()) ? View.INVISIBLE : View.VISIBLE);
        primary.setImageResource(next == Stage.IDLE ? R.drawable.quick_task_send : R.drawable.voice_command_done);
        primary.setContentDescription(getString(listening ? R.string.voice_command_done : reviewing ? R.string.voice_command_save : R.string.quick_add_go));
        // Room for what was found.
        if (reviewing) hideKeyboard();
        if (next == Stage.PLANNING) status.setText(R.string.voice_command_thinking);
        else if (next == Stage.SAVING) status.setText(R.string.voice_command_saving);
        else if (listening) status.setText(R.string.voice_command_listening);
        else if (!reviewing) status.setText(R.string.quick_add_check);
        else if (byRules.isEmpty()) status.setText(R.string.voice_command_review);
        else status.setText(byRules);
    }

    private SharedPreferences drafts() {
        return getSharedPreferences("drafts", Context.MODE_PRIVATE);
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (isChangingConfigurations() || finished) return;
        String draft = drafts().getString(DRAFT, "");
        if (!text().isEmpty()) drafts().edit().putString(DRAFT, draft.isEmpty() ? text() : draft + "\n" + text()).apply();
        finish();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (dictation != null) dictation.destroy();
    }
}
