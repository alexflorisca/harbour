package app.harbour.android;

import android.Manifest;
import android.os.Build;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

/** Turns sending the phone's recordings to Harbour on and off, from Settings, and says how it is going. */
@CapacitorPlugin(
    name = "Recordings",
    permissions = {
        @Permission(alias = "audio", strings = { Manifest.permission.READ_MEDIA_AUDIO }),
        @Permission(alias = "storage", strings = { Manifest.permission.READ_EXTERNAL_STORAGE }),
    }
)
public class RecordingsPlugin extends Plugin {

    @PluginMethod
    public void status(PluginCall call) {
        JSObject status = new JSObject();
        status.put("supported", Recordings.supported());
        status.put("on", Recordings.on(getContext()));
        status.put("allowed", Recordings.allowed(getContext()));
        int[] left = Recordings.left(getContext());
        status.put("sent", Recordings.sent(getContext()));
        status.put("waiting", left[0]);
        status.put("older", left[1]);
        status.put("problem", Recordings.problem(getContext()));
        call.resolve(status);
    }

    /** Asks to read the phone's audio if need be. Answers with the status, where `allowed` says what the person chose. */
    @PluginMethod
    public void turnOn(PluginCall call) {
        if (Recordings.supported() && !Recordings.allowed(getContext())) {
            requestPermissionForAlias(Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU ? "audio" : "storage", call, "answered");
        } else {
            answered(call);
        }
    }

    @PermissionCallback
    private void answered(PluginCall call) {
        if (Recordings.supported() && Recordings.allowed(getContext())) Recordings.turnOn(getContext());
        status(call);
    }

    @PluginMethod
    public void turnOff(PluginCall call) {
        Recordings.turnOff(getContext());
        status(call);
    }

    @PluginMethod
    public void sendOlder(PluginCall call) {
        Recordings.sendOlder(getContext());
        status(call);
    }
}
