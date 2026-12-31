package app.harbour.android;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.TextView;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Type to Harbour from the home screen: what is wanted, in plain words, such as "add Space Jam to my films". The AI
 * turns it into something to add or do anywhere in Harbour, and the person checks it before it is saved. Changing the
 * words afterwards has them read again.
 */
public class TypedCommandActivity extends CommandActivity {

    private static final String DRAFT = "typed";

    private EditText input;
    private TextView carryOn;
    /** Why no AI read it, when none did. */
    private String byRules = "";
    private boolean finished;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        show(R.layout.activity_typed_command);
        input = findViewById(R.id.typed_command_input);
        // One line to type in, that wraps: Enter sends it.
        input.setHorizontallyScrolling(false);
        input.setMaxLines(6);
        // What was left unsaved could be a journal entry, so it waits behind a line and isn't shown by itself.
        carryOn = findViewById(R.id.typed_command_carry_on);
        carryOn.setVisibility(drafts().contains(DRAFT) ? View.VISIBLE : View.GONE);
        carryOn.setOnClickListener(v -> {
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
        primary.setOnClickListener(v -> {
            if (stage == Stage.REVIEW) save();
            else read();
        });
        setStage(Stage.IDLE);
        input.requestFocus();
    }

    private void read() {
        if (stage == Stage.IDLE && !text().isEmpty()) plan("/api/typed/plan", text());
    }

    private String text() {
        return input.getText().toString().trim();
    }

    @Override
    int nothingFound() {
        return R.string.typed_command_nothing;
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
            JSONObject other = others.optJSONObject(i);
            if (other == null || other.isNull("open") || other.optString("open").isEmpty()) continue;
            open = other.optString("open");
            opens++;
        }
        if (opens == 1) startActivity(ButtonsWidget.open(this, "open." + open));
    }

    @Override
    void setStage(Stage next) {
        super.setStage(next);
        boolean working = next == Stage.PLANNING || next == Stage.SAVING;
        input.setEnabled(!working);
        boolean reviewing = next == Stage.REVIEW;
        primary.setVisibility(working || (!reviewing && text().isEmpty()) ? View.INVISIBLE : View.VISIBLE);
        primary.setImageResource(reviewing ? R.drawable.voice_command_done : R.drawable.quick_task_send);
        primary.setContentDescription(getString(reviewing ? R.string.voice_command_save : R.string.typed_command_go));
        // Room for what was found.
        if (reviewing) getSystemService(InputMethodManager.class).hideSoftInputFromWindow(input.getWindowToken(), 0);
        if (next == Stage.PLANNING) status.setText(R.string.voice_command_thinking);
        else if (next == Stage.SAVING) status.setText(R.string.voice_command_saving);
        else if (!reviewing) status.setText(R.string.typed_command_check);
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
}
