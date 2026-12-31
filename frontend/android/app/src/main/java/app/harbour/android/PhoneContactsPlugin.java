package app.harbour.android;

import android.Manifest;
import android.annotation.SuppressLint;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.ContactsContract.CommonDataKinds.Email;
import android.provider.ContactsContract.CommonDataKinds.Nickname;
import android.provider.ContactsContract.CommonDataKinds.Organization;
import android.provider.ContactsContract.CommonDataKinds.Phone;
import android.provider.ContactsContract.CommonDataKinds.StructuredName;
import android.provider.ContactsContract.Data;
import android.provider.Settings;
import com.getcapacitor.JSObject;
import com.getcapacitor.PermissionState;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Reads the phone's contacts for the Contacts page. The app only has permission to read them, so nothing here can
 * change them. Asking for that permission is Capacitor's own checkPermissions and requestPermissions.
 */
@CapacitorPlugin(
    name = "PhoneContacts",
    permissions = @Permission(alias = "contacts", strings = { Manifest.permission.READ_CONTACTS })
)
public class PhoneContactsPlugin extends Plugin {

    /** Which phone this is: an id that stays the same for this app on this phone, and the name its owner gave it. */
    @SuppressLint("HardwareIds")
    @PluginMethod
    public void device(PluginCall call) {
        ContentResolver resolver = getContext().getContentResolver();
        String name = Settings.Global.getString(resolver, Settings.Global.DEVICE_NAME);
        JSObject result = new JSObject();
        result.put("id", Settings.Secure.getString(resolver, Settings.Secure.ANDROID_ID));
        result.put("name", name == null || name.trim().isEmpty() ? Build.MODEL : name.trim());
        call.resolve(result);
    }

    /** Everyone in the phone's contacts. Plugin calls run off the main thread, so a long list doesn't freeze the app. */
    @PluginMethod
    public void read(PluginCall call) {
        if (getPermissionState("contacts") != PermissionState.GRANTED) {
            call.reject("Harbour isn't allowed to read this phone's contacts");
            return;
        }
        try {
            JSObject result = new JSObject();
            result.put("people", new JSONArray(everyone(getContext())));
            call.resolve(result);
        } catch (JSONException | RuntimeException e) {
            call.reject("Couldn't read this phone's contacts", e);
        }
    }

    /** The app's page in Android's settings, for when Android won't show its question again. */
    @PluginMethod
    public void openSettings(PluginCall call) {
        Uri app = Uri.fromParts("package", getContext().getPackageName(), null);
        getActivity().startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, app));
        call.resolve();
    }

    static Collection<JSONObject> everyone(Context context) throws JSONException {
        // DATA1 to DATA4 mean something different for each kind of row; see the cases below.
        String[] columns = {
            Data.CONTACT_ID, Data.DISPLAY_NAME_PRIMARY, Data.MIMETYPE, Data.DATA1, Data.DATA2, Data.DATA3, Data.DATA4,
        };
        String[] kinds = {
            StructuredName.CONTENT_ITEM_TYPE, Phone.CONTENT_ITEM_TYPE, Email.CONTENT_ITEM_TYPE,
            Organization.CONTENT_ITEM_TYPE, Nickname.CONTENT_ITEM_TYPE,
        };
        Map<Long, JSONObject> people = new LinkedHashMap<>();
        try (
            Cursor rows = context.getContentResolver().query(
                Data.CONTENT_URI, columns, Data.MIMETYPE + " IN (?, ?, ?, ?, ?)", kinds, Data.CONTACT_ID + ", " + Data._ID)
        ) {
            // Null when the phone's contacts can't be reached, which mustn't pass for having none.
            if (rows == null) throw new IllegalStateException("No contacts provider");
            while (rows.moveToNext()) {
                long id = rows.getLong(0);
                JSONObject person = people.get(id);
                if (person == null) {
                    person = new JSONObject().put("id", String.valueOf(id)).put("name", text(rows, 1))
                        .put("phones", new JSONArray()).put("emails", new JSONArray());
                    people.put(id, person);
                }
                switch (rows.getString(2)) {
                    case Phone.CONTENT_ITEM_TYPE -> add(person, "phones", text(rows, 3));
                    case Email.CONTENT_ITEM_TYPE -> add(person, "emails", text(rows, 3));
                    case Nickname.CONTENT_ITEM_TYPE -> fill(person, "nickname", text(rows, 3));
                    case Organization.CONTENT_ITEM_TYPE -> {
                        fill(person, "org", text(rows, 3));
                        fill(person, "title", text(rows, 6));
                    }
                    case StructuredName.CONTENT_ITEM_TYPE -> {
                        // One person can have a name from each of several accounts. A first and last name go together.
                        if (person.has("given") && person.has("family")) break;
                        if (!text(rows, 5).isEmpty() || !person.has("given")) {
                            person.remove("given");
                            person.remove("family");
                            fill(person, "given", text(rows, 4));
                            fill(person, "family", text(rows, 5));
                        }
                    }
                    default -> {}
                }
            }
        }
        return people.values();
    }

    private static String text(Cursor rows, int column) {
        String value = rows.getString(column);
        return value == null ? "" : value.trim();
    }

    private static void add(JSONObject person, String key, String value) throws JSONException {
        if (!value.isEmpty()) person.getJSONArray(key).put(value);
    }

    /** Sets a detail that has none yet. */
    private static void fill(JSONObject person, String key, String value) throws JSONException {
        if (!value.isEmpty() && !person.has(key)) person.put(key, value);
    }
}
