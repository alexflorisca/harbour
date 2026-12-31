package app.harbour.android;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** A page of the app that a widget can open, and which of them each widget shows. */
enum Page {
    HOME("home", R.string.page_home, R.drawable.ic_home),
    MAIL("mail", R.string.page_mail, R.drawable.ic_mail),
    CALENDAR("calendar", R.string.page_calendar, R.drawable.ic_calendar),
    TASKS("tasks", R.string.page_tasks, R.drawable.ic_tasks),
    JOURNAL("journal", R.string.page_journal, R.drawable.ic_journal),
    HABITS("habits", R.string.page_habits, R.drawable.ic_habits),
    NOTEBOOKS("notebooks", R.string.page_notebooks, R.drawable.ic_notebooks),
    COOKING("cooking", R.string.page_cooking, R.drawable.ic_cooking),
    MONEY("finance", R.string.page_finance, R.drawable.ic_finance),
    PLANTS("plants", R.string.page_plants, R.drawable.ic_plants),
    CONTACTS("contacts", R.string.page_contacts, R.drawable.ic_contacts),
    ASK("ask", R.string.page_ask, R.drawable.ic_ask);

    /** A core page's name, or a module's, as useGoTo in the web app knows it. */
    final String place;
    final int label;
    final int icon;

    Page(String place, int label, int icon) {
        this.place = place;
        this.label = label;
        this.icon = icon;
    }

    private static SharedPreferences saved(Context context) {
        return context.getSharedPreferences("widgets", Context.MODE_PRIVATE);
    }

    private static String key(int widgetId) {
        return "pages." + widgetId;
    }

    /** The pages chosen for a widget, or `unchosen` when none have been. */
    static List<Page> chosen(Context context, int widgetId, Page... unchosen) {
        String places = saved(context).getString(key(widgetId), null);
        if (places == null) return Arrays.asList(unchosen);
        List<Page> pages = new ArrayList<>();
        for (String place : places.split(",")) for (Page p : values()) if (p.place.equals(place)) pages.add(p);
        return pages.isEmpty() ? Arrays.asList(unchosen) : pages;
    }

    static void choose(Context context, int widgetId, List<Page> pages) {
        List<String> places = new ArrayList<>();
        for (Page p : pages) places.add(p.place);
        saved(context).edit().putString(key(widgetId), String.join(",", places)).apply();
    }

    static void forget(Context context, int[] widgetIds) {
        SharedPreferences.Editor edit = saved(context).edit();
        for (int id : widgetIds) edit.remove(key(id));
        edit.apply();
    }
}
