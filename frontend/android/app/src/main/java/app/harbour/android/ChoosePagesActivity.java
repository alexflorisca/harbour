package app.harbour.android;

import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.Intent;
import android.os.Bundle;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import java.util.ArrayList;
import java.util.List;

/** Choosing the pages a widget shows, when it is added and whenever its settings are opened from the home screen. */
public class ChoosePagesActivity extends AppCompatActivity {

    private int widgetId;
    private List<Page> chosen;
    private LinearLayout list;
    private View done;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        widgetId = getIntent().getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
        // Leaving without choosing means the widget isn't added.
        setResult(RESULT_CANCELED, result());
        if (widgetId == AppWidgetManager.INVALID_APPWIDGET_ID) {
            finish();
            return;
        }
        chosen = new ArrayList<>(Page.chosen(this, widgetId, provider() instanceof ShortcutsWidget ? ShortcutsWidget.UNCHOSEN : QuickWidget.UNCHOSEN));
        setContentView(R.layout.activity_choose_pages);
        View root = findViewById(R.id.choose_pages_root);
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        list = findViewById(R.id.choose_pages_list);
        done = findViewById(R.id.choose_pages_done);
        done.setOnClickListener(v -> save());
        for (Page page : Page.values()) {
            View row = LayoutInflater.from(this).inflate(R.layout.choose_pages_row, list, false);
            ((ImageView) row.findViewById(R.id.page_icon)).setImageResource(page.icon);
            ((TextView) row.findViewById(R.id.page_label)).setText(page.label);
            row.setOnClickListener(v -> {
                if (!chosen.remove(page)) chosen.add(page);
                show();
            });
            list.addView(row);
        }
        show();
    }

    /** Which widget this is for: each kind starts with its own pages. */
    private ButtonsWidget provider() {
        AppWidgetProviderInfo info = AppWidgetManager.getInstance(this).getAppWidgetInfo(widgetId);
        boolean pagesOnly = info != null && ShortcutsWidget.class.getName().equals(info.provider.getClassName());
        return pagesOnly ? new ShortcutsWidget() : new QuickWidget();
    }

    private Intent result() {
        return new Intent().putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, widgetId);
    }

    /** Numbers the chosen pages in the order they will show. */
    private void show() {
        for (int i = 0; i < Page.values().length; i++) {
            View row = list.getChildAt(i);
            int place = chosen.indexOf(Page.values()[i]);
            TextView number = row.findViewById(R.id.page_number);
            number.setText(place < 0 ? "" : String.valueOf(place + 1));
            number.setSelected(place >= 0);
            row.setSelected(place >= 0);
        }
        done.setEnabled(!chosen.isEmpty());
        done.setAlpha(chosen.isEmpty() ? 0.35f : 1f);
    }

    private void save() {
        Page.choose(this, widgetId, chosen);
        provider().draw(this, AppWidgetManager.getInstance(this), widgetId);
        setResult(RESULT_OK, result());
        finish();
    }
}
