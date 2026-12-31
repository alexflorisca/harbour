package app.harbour.android;

import android.content.Context;
import java.util.Collections;
import java.util.List;

/** Only AI add: type what you want in plain words. */
public class AiAddWidget extends ButtonsWidget {

    @Override
    List<Button> buttons(Context context, int widgetId) {
        return Collections.singletonList(aiAdd(context));
    }
}
