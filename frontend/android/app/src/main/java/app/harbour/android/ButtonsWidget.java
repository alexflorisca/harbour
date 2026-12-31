package app.harbour.android;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.os.Bundle;
import android.view.View;
import android.widget.RemoteViews;
import java.util.List;

/** A widget that is rows of buttons. It lays them out for the size it was given, and again when it is resized. */
abstract class ButtonsWidget extends AppWidgetProvider {

    /** Starts the action of every intent that QuickActionPlugin passes to the web app. */
    static final String ACTION_PREFIX = "app.harbour.android.quick.";

    /** About the narrowest and shortest a button can be, in dp, with its label under it. */
    private static final int BUTTON_WIDTH = 60;
    private static final int BUTTON_HEIGHT = 62;
    /** A button narrower than this is drawn small, without its label. */
    private static final int NARROW = 48;

    static final class Button {
        final int label;
        final int icon;
        final int background;
        final Intent intent;

        private Button(int label, int icon, int background, Intent intent) {
            this.label = label;
            this.icon = icon;
            this.background = background;
            this.intent = intent;
        }
    }

    /** What this widget shows, in order. */
    abstract List<Button> buttons(Context context, int widgetId);

    static Button plus(Context context) {
        return new Button(R.string.widget_new, R.drawable.ic_new, R.drawable.widget_plus, overlay(context, NewActivity.class));
    }

    static Button speak(Context context) {
        return new Button(R.string.widget_speak, R.drawable.ic_speak, R.drawable.widget_action, overlay(context, VoiceCommandActivity.class));
    }

    static Button aiAdd(Context context) {
        return new Button(R.string.widget_ai_add, R.drawable.ic_ai_add, R.drawable.widget_plus, overlay(context, TypedCommandActivity.class));
    }

    static Button add(int label, int icon, Intent intent) {
        return new Button(label, icon, R.drawable.widget_action, intent);
    }

    static Button page(Context context, Page page) {
        return new Button(page.label, page.icon, R.drawable.widget_page, open(context, "go." + page.place));
    }

    /** A box over the home screen that does its job without opening the app. */
    static Intent overlay(Context context, Class<?> activity) {
        return new Intent(context, activity).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
    }

    /** Opens the app to do something, such as "scan" or "go.tasks". */
    static Intent open(Context context, String action) {
        return new Intent(context, MainActivity.class).setAction(ACTION_PREFIX + action).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
    }

    @Override
    public void onUpdate(Context context, AppWidgetManager manager, int[] ids) {
        for (int id : ids) draw(context, manager, id);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context context, AppWidgetManager manager, int id, Bundle options) {
        draw(context, manager, id);
    }

    final void draw(Context context, AppWidgetManager manager, int id) {
        List<Button> buttons = buttons(context, id);
        Bundle options = manager.getAppWidgetOptions(id);
        boolean portrait = context.getResources().getConfiguration().orientation != Configuration.ORIENTATION_LANDSCAPE;
        // The smallest width and largest height are its size with the phone upright, and the others on its side.
        int width = options.getInt(portrait ? AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH : AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH);
        int height = options.getInt(portrait ? AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT : AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT);
        // Not known until the launcher has placed it: one row, until it says.
        if (width <= 0) width = buttons.size() * BUTTON_WIDTH;
        if (height <= 0) height = BUTTON_HEIGHT;

        int columns = columns(buttons.size(), width, height);
        int rows = (buttons.size() + columns - 1) / columns;
        boolean narrow = width / columns < NARROW;
        boolean labelled = !narrow && height / rows >= BUTTON_HEIGHT;

        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_buttons);
        views.removeAllViews(android.R.id.background);
        for (int row = 0; row < rows; row++) {
            RemoteViews line = new RemoteViews(context.getPackageName(), R.layout.widget_row);
            line.removeAllViews(R.id.widget_row);
            for (int i = row * columns; i < (row + 1) * columns; i++) {
                line.addView(R.id.widget_row, i < buttons.size()
                    ? view(context, buttons.get(i), narrow, labelled)
                    : new RemoteViews(context.getPackageName(), R.layout.widget_space));
            }
            views.addView(android.R.id.background, line);
        }
        manager.updateAppWidget(id, views);
    }

    /** As few rows as the buttons fit in at full size, or as many as the height has room for, evenly filled. */
    static int columns(int count, int width, int height) {
        if (count <= 1) return 1;
        int across = Math.max(1, width / BUTTON_WIDTH);
        int needed = (count + across - 1) / across;
        int rows = Math.max(1, Math.min(needed, height / BUTTON_HEIGHT));
        return (count + rows - 1) / rows;
    }

    private static RemoteViews view(Context context, Button button, boolean narrow, boolean labelled) {
        RemoteViews view = new RemoteViews(context.getPackageName(), narrow ? R.layout.widget_button_small : R.layout.widget_button);
        boolean page = button.background == R.drawable.widget_page;
        view.setImageViewResource(R.id.widget_icon, button.icon);
        view.setInt(R.id.widget_icon, "setBackgroundResource", button.background);
        view.setInt(R.id.widget_icon, "setColorFilter", page ? context.getColor(R.color.ic_launcher_background) : 0xFFFFFFFF);
        view.setTextViewText(R.id.widget_label, context.getString(button.label));
        view.setViewVisibility(R.id.widget_label, labelled ? View.VISIBLE : View.GONE);
        view.setContentDescription(R.id.widget_button, context.getString(button.label));
        // Intents that differ in their action or activity are kept apart, so they can share a request code.
        view.setOnClickPendingIntent(R.id.widget_button, PendingIntent.getActivity(
            context, 0, button.intent, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT));
        return view;
    }
}
