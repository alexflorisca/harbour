package app.harbour.android;

import android.content.Context;
import java.util.ArrayList;
import java.util.List;

/** The main widget: + for everything that can be added, Quick add, and the pages someone chose. */
public class QuickWidget extends ButtonsWidget {

    static final Page[] UNCHOSEN = { Page.MAIL, Page.CALENDAR, Page.TASKS };

    @Override
    List<Button> buttons(Context context, int widgetId) {
        List<Button> buttons = new ArrayList<>();
        buttons.add(plus(context));
        buttons.add(quickAdd(context));
        for (Page p : Page.chosen(context, widgetId, UNCHOSEN)) buttons.add(page(context, p));
        return buttons;
    }

    @Override
    public void onDeleted(Context context, int[] ids) {
        Page.forget(context, ids);
    }
}
