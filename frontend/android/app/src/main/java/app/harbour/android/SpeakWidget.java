package app.harbour.android;

import android.content.Context;
import java.util.Collections;
import java.util.List;

/** Only Speak. */
public class SpeakWidget extends ButtonsWidget {

    @Override
    List<Button> buttons(Context context, int widgetId) {
        return Collections.singletonList(speak(context));
    }
}
