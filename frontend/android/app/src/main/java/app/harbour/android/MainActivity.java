package app.harbour.android;

import android.os.Bundle;
import androidx.activity.EdgeToEdge;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.PluginHandle;

public class MainActivity extends BridgeActivity {

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        OpeningPlugin.keepLogo(this, this::opening);
        registerPlugin(OpeningPlugin.class);
        registerPlugin(ShareTargetPlugin.class);
        registerPlugin(QuickActionPlugin.class);
        registerPlugin(ServerAddressPlugin.class);
        registerPlugin(AlertsPlugin.class);
        registerPlugin(PhoneContactsPlugin.class);
        registerPlugin(SaveFilesPlugin.class);
        registerPlugin(RecordingsPlugin.class);
        config = ServerAddress.config(this);
        super.onCreate(savedInstanceState);
        EdgeToEdge.enable(this);
        OpeningPlugin.paint(this, getBridge() == null ? null : getBridge().getWebView());
        if (ServerAddress.get(this) == null) ServerAddress.ask(this);
    }

    /** Null when there's no page to wait for: the address is still to be given, or the phone can't show web pages. */
    private OpeningPlugin opening() {
        if (getBridge() == null || ServerAddress.get(this) == null) return null;
        PluginHandle handle = getBridge().getPlugin("Opening");
        return handle == null ? null : (OpeningPlugin) handle.getInstance();
    }

    /** On the way out, so what was changed in the app shows outside it. */
    @Override
    public void onStop() {
        super.onStop();
        PhoneRefresh.now(this);
    }
}
