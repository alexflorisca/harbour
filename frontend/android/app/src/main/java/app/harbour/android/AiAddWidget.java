package app.harbour.android;

import android.content.Context;
import java.util.Collections;
import java.util.List;

/** Only Quick add. Its name is from when typing was AI add, as widgets on home screens are known by it. */
public class AiAddWidget extends ButtonsWidget {

    @Override
    List<Button> buttons(Context context, int widgetId) {
        return Collections.singletonList(quickAdd(context));
    }
}
