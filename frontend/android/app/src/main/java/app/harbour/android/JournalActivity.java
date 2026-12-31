package app.harbour.android;

import android.Manifest;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.SpeechRecognizer;
import android.view.View;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import java.time.Instant;
import java.time.LocalDate;
import java.util.UUID;
import org.json.JSONObject;

/**
 * A new journal entry over the home screen, typed or spoken. It never shows what was written before: past entries stay
 * in the app, and words left unsaved wait behind a line to tap, as someone else may be looking.
 */
public class JournalActivity extends AppCompatActivity {

    private static final int MIC_REQUEST = 1;
    private static final String DRAFT = "journal";

    private EditText input;
    private TextView error;
    private TextView carryOn;
    private ImageButton mic;
    private ImageButton save;
    private ProgressBar busy;
    private Dictation dictation;
    /** What was in the box when listening began. */
    private String before = "";
    /** Sent again with the same id if the first try's answer was lost, so an entry isn't added twice. */
    private String id = newId();
    private boolean saving;
    private boolean saved;
    /** The box was closed or covered, so anything in it has been kept as unfinished. */
    private boolean left;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_journal);
        input = findViewById(R.id.journal_input);
        error = findViewById(R.id.journal_error);
        carryOn = findViewById(R.id.journal_carry_on);
        mic = findViewById(R.id.journal_mic);
        save = findViewById(R.id.journal_save);
        busy = findViewById(R.id.journal_busy);
        View root = findViewById(R.id.journal_root);
        root.setOnClickListener(v -> finish());
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        carryOn.setVisibility(drafts().contains(DRAFT) ? View.VISIBLE : View.GONE);
        carryOn.setOnClickListener(v -> {
            input.setText(Dictation.join(drafts().getString(DRAFT, ""), text()));
            input.setSelection(input.length());
            drafts().edit().remove(DRAFT).apply();
            carryOn.setVisibility(View.GONE);
        });
        save.setOnClickListener(v -> save());
        if (Dictation.available(this)) mic.setOnClickListener(v -> speakOrStop());
        else mic.setVisibility(View.GONE);
        input.requestFocus();
    }

    private SharedPreferences drafts() {
        return getSharedPreferences("drafts", Context.MODE_PRIVATE);
    }

    private String text() {
        return input.getText().toString().trim();
    }

    private static String newId() {
        return UUID.randomUUID().toString().replace("-", "");
    }

    private void speakOrStop() {
        if (saving) return;
        if (dictation != null && dictation.listening()) {
            dictation.stop();
        } else if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
            listen();
        } else {
            ActivityCompat.requestPermissions(this, new String[] { Manifest.permission.RECORD_AUDIO }, MIC_REQUEST);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != MIC_REQUEST) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) listen();
        else showError(getString(R.string.microphone_off));
    }

    private void listen() {
        if (dictation == null) dictation = new Dictation(this, Dictation.LONG_PAUSE, new Dictation.Listener() {
            @Override
            public void onWords(String words) {
                show(words);
            }

            @Override
            public void onDone(String words, int code) {
                show(words);
                listening(false);
                if (code == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) showError(getString(R.string.microphone_off));
                else if (code != 0) showError(getString(R.string.voice_command_recognition_failed));
            }
        });
        before = text();
        error.setVisibility(View.GONE);
        listening(true);
        dictation.start();
    }

    private void show(String words) {
        input.setText(Dictation.join(before, words));
        input.setSelection(input.length());
    }

    /** Typing waits while listening, as the words heard replace what is in the box. */
    private void listening(boolean on) {
        input.setEnabled(!on);
        save.setEnabled(!on);
        save.setAlpha(on ? 0.35f : 1f);
        mic.setImageResource(on ? R.drawable.voice_command_done : R.drawable.voice_command_mic);
        mic.setContentDescription(getString(on ? R.string.journal_stop : R.string.journal_speak));
        if (!on) input.requestFocus();
    }

    private void save() {
        String text = text();
        if (text.isEmpty() || saving) return;
        setSaving(true);
        error.setVisibility(View.GONE);
        Context app = getApplicationContext();
        String entry = id;
        new Thread(() -> {
            RecallServer.Reply reply;
            try {
                reply = RecallServer.postJson(app, "/api/journal", new JSONObject()
                    .put("id", entry).put("day", LocalDate.now().toString()).put("text", text)
                    .put("written_at", Instant.now().toString()), 15000);
            } catch (org.json.JSONException e) {
                reply = new RecallServer.Reply(null, app.getString(R.string.server_failed));
            }
            String problem = reply.error;
            new Handler(Looper.getMainLooper()).post(() -> {
                setSaving(false);
                if (problem == null) {
                    saved = true;
                    if (left) forget(text);
                    Toast.makeText(app, R.string.journal_added, Toast.LENGTH_SHORT).show();
                    finish();
                } else {
                    showError(problem);
                    if (left) Toast.makeText(app, R.string.journal_kept, Toast.LENGTH_SHORT).show();
                }
            });
        }).start();
    }

    /** Takes back what was kept as unfinished when the box was left before the server answered. */
    private void forget(String text) {
        String draft = drafts().getString(DRAFT, "");
        if (draft.equals(text)) drafts().edit().remove(DRAFT).apply();
        else if (draft.endsWith("\n\n" + text)) drafts().edit().putString(DRAFT, draft.substring(0, draft.length() - text.length() - 2)).apply();
    }

    private void setSaving(boolean on) {
        saving = on;
        input.setEnabled(!on);
        save.setVisibility(on ? View.INVISIBLE : View.VISIBLE);
        busy.setVisibility(on ? View.VISIBLE : View.GONE);
    }

    private void showError(String message) {
        error.setText(message);
        error.setVisibility(View.VISIBLE);
    }

    @Override
    protected void onStop() {
        super.onStop();
        left = true;
        if (isChangingConfigurations() || saved) return;
        String text = text();
        if (!text.isEmpty()) {
            drafts().edit().putString(DRAFT, joined(drafts().getString(DRAFT, ""), text)).apply();
            if (!saving) Toast.makeText(getApplicationContext(), R.string.journal_kept, Toast.LENGTH_SHORT).show();
        }
        finish();
    }

    private static String joined(String a, String b) {
        return a.isEmpty() ? b : a + "\n\n" + b;
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (dictation != null) dictation.destroy();
    }
}
