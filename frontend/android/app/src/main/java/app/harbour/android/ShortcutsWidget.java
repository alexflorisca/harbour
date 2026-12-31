package app.harbour.android;

import android.content.Context;
import java.util.ArrayList;
import java.util.List;

/** Only the pages someone chose, in a grid as wide as they made it. */
public class ShortcutsWidget extends ButtonsWidget {

    static final Page[] UNCHOSEN = { Page.HOME, Page.CALENDAR, Page.TASKS, Page.HABITS, Page.COOKING };

    @Override
    List<Button> buttons(Context context, int widgetId) {
        List<Button> buttons = new ArrayList<>();
        for (Page p : Page.chosen(context, widgetId, UNCHOSEN)) buttons.add(page(context, p));
        return buttons;
    }

    @Override
    public void onDeleted(Context context, int[] ids) {
        Page.forget(context, ids);
    }
}
