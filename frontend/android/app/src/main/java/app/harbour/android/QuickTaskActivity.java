package app.harbour.android;

import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.KeyEvent;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import androidx.activity.OnBackPressedCallback;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.content.ContextCompat;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

/**
 * A text box over the home screen for adding tasks without opening the app. After each task it clears and stays
 * open, listing what was added, so several tasks go in one after another; tapping outside or Back closes it. The server reads dates, repeats,
 * priorities and #lists out of the text, as the app's own quick add does.
 */
public class QuickTaskActivity extends AppCompatActivity {

    private EditText input;
    private ImageButton add;
    private ProgressBar busy;
    private TextView error;
    private LinearLayout addedList;
    private boolean saving;
    private int addedCount;
    private static final int SHOWN_ADDED = 4;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_quick_task);
        input = findViewById(R.id.quick_task_input);
        add = findViewById(R.id.quick_task_add);
        busy = findViewById(R.id.quick_task_busy);
        error = findViewById(R.id.quick_task_error);
        addedList = findViewById(R.id.quick_task_added);
        View root = findViewById(R.id.quick_task_root);
        root.setOnClickListener(v -> close());
        // Apps draw behind the keyboard and system bars on newer Android, so lift the box clear of them.
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                close();
            }
        });
        add.setOnClickListener(v -> save());
        input.setOnEditorActionListener((v, actionId, event) -> {
            boolean enter = event != null && event.getKeyCode() == KeyEvent.KEYCODE_ENTER && event.getAction() == KeyEvent.ACTION_DOWN;
            if (actionId == EditorInfo.IME_ACTION_DONE || enter) {
                save();
                return true;
            }
            return false;
        });
        input.requestFocus();
    }

    private void save() {
        String text = input.getText().toString().trim();
        if (text.isEmpty() || saving) return;
        setSaving(true);
        error.setVisibility(View.GONE);
        Handler main = new Handler(Looper.getMainLooper());
        new Thread(() -> {
            String problem = RecallServer.addTask(this, text);
            main.post(() -> {
                if (problem == null) PhoneRefresh.now(this);
                if (isFinishing()) return;
                setSaving(false);
                if (problem == null) {
                    added(text);
                } else {
                    error.setText(problem);
                    error.setVisibility(View.VISIBLE);
                }
            });
        }).start();
    }

    /** Clears the box for the next task and lists the one just added, keeping only the last few in view. */
    private void added(String text) {
        addedCount++;
        // Keep anything typed while this one was saving.
        if (input.getText().toString().trim().equals(text)) input.setText("");
        input.setHint(R.string.quick_task_next_hint);
        input.requestFocus();
        TextView line = new TextView(this);
        line.setText("\u2713  " + text);
        line.setTextColor(ContextCompat.getColor(this, R.color.quick_task_hint));
        line.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        line.setSingleLine(true);
        line.setEllipsize(TextUtils.TruncateAt.END);
        line.setPadding(0, 2, 0, 2);
        addedList.addView(line);
        while (addedList.getChildCount() > SHOWN_ADDED) addedList.removeViewAt(0);
        addedList.setVisibility(View.VISIBLE);
    }

    private void close() {
        if (addedCount > 0) {
            String msg = getResources().getQuantityString(R.plurals.quick_task_added_count, addedCount, addedCount);
            Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
        }
        finish();
    }

    private void setSaving(boolean on) {
        saving = on;
        // Stay enabled so the keyboard doesn't drop between tasks; save() ignores input while busy.
        add.setVisibility(on ? View.INVISIBLE : View.VISIBLE);
        busy.setVisibility(on ? View.VISIBLE : View.GONE);
    }
}
