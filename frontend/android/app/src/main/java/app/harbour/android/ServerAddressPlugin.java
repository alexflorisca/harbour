package app.harbour.android;

import android.net.Uri;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

/** Lets Settings show and change the server address the app opens. */
@CapacitorPlugin(name = "ServerAddress")
public class ServerAddressPlugin extends Plugin {

    @PluginMethod
    public void get(PluginCall call) {
        JSObject result = new JSObject();
        result.put("url", ServerAddress.get(getContext()));
        call.resolve(result);
    }

    /** Opens the address box. The app restarts on the new address if the person changes it. */
    @PluginMethod
    public void change(PluginCall call) {
        getActivity().runOnUiThread(() -> ServerAddress.ask(getActivity()));
        call.resolve();
    }

    /** recall://server and recall://retry are the links on the page shown when the server can't be reached. */
    @Override
    public Boolean shouldOverrideLoad(Uri url) {
        if (!"recall".equals(url.getScheme())) return null;
        if ("server".equals(url.getHost())) ServerAddress.ask(getActivity());
        else getActivity().recreate();
        return true;
    }
}
