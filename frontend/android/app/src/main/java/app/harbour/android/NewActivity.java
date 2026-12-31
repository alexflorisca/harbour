package app.harbour.android;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;

/** What + opens: a sheet over the home screen to add a task, a note, a journal entry or a scan, or
 * whatever is wanted in plain words. A widget can't open a menu of its own. */
public class NewActivity extends AppCompatActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_new);
        View root = findViewById(R.id.new_root);
        root.setOnClickListener(v -> finish());
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        on(R.id.new_task, ButtonsWidget.overlay(this, QuickTaskActivity.class));
        on(R.id.new_note, ButtonsWidget.open(this, "note"));
        on(R.id.new_journal, ButtonsWidget.overlay(this, JournalActivity.class));
        on(R.id.new_scan, ButtonsWidget.open(this, "scan"));
        on(R.id.new_quick_add, ButtonsWidget.overlay(this, QuickAddActivity.class));
    }

    private void on(int button, Intent intent) {
        findViewById(button).setOnClickListener(v -> {
            startActivity(intent);
            finish();
        });
    }
}
