package app.harbour.android;

import android.content.Context;
import java.util.Arrays;
import java.util.List;

/** What + offers, a tap closer: a task, a note, a journal entry or a scan. */
public class AddWidget extends ButtonsWidget {

    @Override
    List<Button> buttons(Context context, int widgetId) {
        return Arrays.asList(
            add(R.string.widget_task, R.drawable.ic_task, overlay(context, QuickTaskActivity.class)),
            add(R.string.widget_note, R.drawable.ic_note, open(context, "note")),
            add(R.string.widget_journal, R.drawable.ic_journal, overlay(context, JournalActivity.class)),
            add(R.string.widget_scan, R.drawable.ic_scan, open(context, "scan")));
    }
}
