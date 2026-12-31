package app.harbour.android;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.view.LayoutInflater;
import android.view.View;
import android.widget.CheckBox;
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import androidx.appcompat.app.AppCompatActivity;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.TextStyle;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * A box over the home screen that takes a request in plain words, spoken or typed. The server works out what it asks
 * for, and the person checks that before anything is saved.
 */
abstract class CommandActivity extends AppCompatActivity {

    enum Stage { LISTENING, PLANNING, REVIEW, SAVING, IDLE }

    final Handler main = new Handler(Looper.getMainLooper());
    Stage stage = Stage.IDLE;
    private final List<JSONObject> actions = new ArrayList<>();
    private final List<CheckBox> boxes = new ArrayList<>();
    /** What an action can be kept as, for one that was taken for the wrong thing: {"kind", "label"}. */
    private JSONArray kinds = new JSONArray();
    /** The notes changed last, to add to: {"id", "title"}. */
    private JSONArray notes = new JSONArray();

    TextView status;
    ImageButton primary;
    private TextView error;
    private LinearLayout list;
    private ScrollView listScroll;
    private ProgressBar busy;

    /** Shows `layout`, which has the parts named voice_command_*. Tapping beside the box closes it. */
    final void show(int layout) {
        setContentView(layout);
        status = findViewById(R.id.voice_command_status);
        error = findViewById(R.id.voice_command_error);
        list = findViewById(R.id.voice_command_actions);
        listScroll = findViewById(R.id.voice_command_scroll);
        primary = findViewById(R.id.voice_command_primary);
        busy = findViewById(R.id.voice_command_busy);
        View root = findViewById(R.id.voice_command_root);
        root.setOnClickListener(v -> {
            if (stage != Stage.SAVING) finish();
        });
        // Apps draw behind the keyboard and system bars on newer Android, so lift the box clear of them.
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
    }

    /** What to say when nothing was found to add or do. */
    abstract int nothingFound();

    /** Hears the server's reading of the request first. True when there is nothing left to check. */
    boolean planned(JSONObject answer) {
        return false;
    }

    /** Everything ticked was saved, and the box is about to close. It may have been left already. */
    void saved(JSONObject answer) {}

    void setStage(Stage next) {
        stage = next;
        error.setVisibility(View.GONE);
        listScroll.setVisibility(next == Stage.REVIEW || next == Stage.SAVING ? View.VISIBLE : View.GONE);
        busy.setVisibility(next == Stage.PLANNING || next == Stage.SAVING ? View.VISIBLE : View.GONE);
        primary.setEnabled(next != Stage.REVIEW || anyChecked());
        for (CheckBox b : boxes) b.setEnabled(next == Stage.REVIEW);
    }

    /** Asks the server, at `path`, what `text` asks for, then shows it. */
    final void plan(String path, String text) {
        setStage(Stage.PLANNING);
        Context app = getApplicationContext();
        new Thread(() -> {
            RecallServer.Reply reply;
            try {
                reply = RecallServer.postJson(app, path, new JSONObject().put("text", text), 60000);
            } catch (org.json.JSONException e) {
                reply = new RecallServer.Reply(null, app.getString(R.string.server_failed));
            }
            RecallServer.Reply done = reply;
            main.post(() -> {
                if (isFinishing()) return;
                if (done.error != null) {
                    setStage(Stage.IDLE);
                    showError(done.error);
                    return;
                }
                try {
                    JSONObject answer = new JSONObject(done.body);
                    if (answer.has("kinds")) kinds = answer.getJSONArray("kinds");
                    if (answer.has("notes")) notes = answer.getJSONArray("notes");
                    if (planned(answer)) return;
                    showActions(answer.getJSONArray("actions"));
                } catch (Exception e) {
                    setStage(Stage.IDLE);
                    showError(getString(R.string.server_failed));
                }
            });
        }).start();
    }

    private void showActions(JSONArray found) throws org.json.JSONException {
        clearActions();
        if (found.length() == 0) {
            setStage(Stage.IDLE);
            showError(getString(nothingFound()));
            return;
        }
        for (int i = 0; i < found.length(); i++) {
            actions.add(found.getJSONObject(i));
            View row = LayoutInflater.from(this).inflate(R.layout.voice_command_row, list, false);
            CheckBox box = row.findViewById(R.id.action_keep);
            box.setOnCheckedChangeListener((b, checked) -> primary.setEnabled(anyChecked()));
            boxes.add(box);
            list.addView(row);
            int at = i;
            TextView kind = row.findViewById(R.id.action_kind);
            row.findViewById(R.id.action_text).setOnClickListener(v -> box.toggle());
            kind.setOnClickListener(v -> chooseKind(kind, at));
            describe(at);
        }
        setStage(Stage.REVIEW);
    }

    private static String kindOf(JSONObject action) {
        return "module".equals(action.optString("type")) ? action.optString("kind") : action.optString("type");
    }

    /** Whether an action's words could be kept as any of `kinds`. A ticked habit, say, is only ever that. */
    private boolean changeable(JSONObject action) {
        for (int i = 0; i < kinds.length(); i++) if (kinds.optJSONObject(i).optString("kind").equals(kindOf(action))) return true;
        return false;
    }

    private void chooseKind(View anchor, int at) {
        if (stage != Stage.REVIEW || !changeable(actions.get(at))) return;
        List<JSONObject> into = "note".equals(kindOf(actions.get(at))) ? notesFor(actions.get(at)) : new ArrayList<>();
        PopupMenu menu = new PopupMenu(this, anchor);
        for (int i = 0; i < kinds.length(); i++) menu.getMenu().add(0, i, i, kinds.optJSONObject(i).optString("label"));
        for (int i = 0; i < into.size(); i++) {
            String title = into.get(i).optString("title");
            menu.getMenu().add(1, i, kinds.length() + i, getString(R.string.command_add_to, title.isEmpty() ? getString(R.string.command_untitled) : title));
        }
        menu.setOnMenuItemClickListener(item -> {
            JSONObject now = actions.get(at);
            JSONObject to = item.getGroupId() == 1 ? into.get(item.getItemId()) : kinds.optJSONObject(item.getItemId());
            String kind = item.getGroupId() == 1 ? "note" : to.optString("kind");
            // Choosing "Note" for words that go into one starts a new one instead.
            if (item.getGroupId() == 0 && kind.equals(kindOf(now)) && now.isNull("into")) return true;
            boolean core = "task".equals(kind) || "note".equals(kind);
            try {
                JSONObject changed = new JSONObject().put("type", core ? kind : "module").put("text", now.optString("text"));
                if ("note".equals(kind)) changed.put("options", new JSONArray(notesFor(now)));
                if (item.getGroupId() == 1) changed.put("into", to);
                if (!core) changed.put("kind", kind).put("label", to.optString("label"));
                actions.set(at, changed);
                describe(at);
            } catch (org.json.JSONException e) {
                showError(getString(R.string.server_failed));
            }
            return true;
        });
        menu.show();
    }

    /** The notes an action's words could be added to: those it offers, then the ones changed last. */
    private List<JSONObject> notesFor(JSONObject action) {
        Map<String, JSONObject> all = new LinkedHashMap<>();
        JSONObject into = action.optJSONObject("into");
        if (into != null) all.put(into.optString("id"), into);
        for (JSONArray some : new JSONArray[] { action.optJSONArray("options"), notes }) {
            for (int i = 0; some != null && i < some.length(); i++) all.putIfAbsent(some.optJSONObject(i).optString("id"), some.optJSONObject(i));
        }
        return new ArrayList<>(all.values());
    }

    /** Shows an action as its words, with what it is and when under them: "Task ▾ · Tomorrow · #shopping". */
    private void describe(int at) {
        JSONObject a = actions.get(at);
        View row = list.getChildAt(at);
        ((TextView) row.findViewById(R.id.action_text)).setText(a.optString("text"));
        row.findViewById(R.id.action_keep).setContentDescription(a.optString("text"));
        String type = a.optString("type");
        StringBuilder line = new StringBuilder("module".equals(type) ? a.optString("label")
            : getString("note".equals(type) ? R.string.widget_note : R.string.widget_task));
        if (changeable(a)) line.append(" \u25be");
        if ("task".equals(type)) {
            String due = a.isNull("due") ? "" : a.optString("due");
            String repeat = a.isNull("repeat") ? "" : a.optString("repeat");
            String listName = a.isNull("list") ? "" : a.optString("list");
            int priority = a.optInt("priority", 0);
            if (!due.isEmpty()) line.append(" · ").append(dueLabel(due)).append(a.isNull("time") ? "" : ", " + a.optString("time"));
            if (!repeat.isEmpty()) line.append(" · ").append(repeatLabel(repeat));
            if (!listName.isEmpty()) line.append(" · #").append(listName);
            if (priority > 0) line.append(" · P").append(priority);
        } else if (a.optJSONObject("into") != null) {
            String title = a.optJSONObject("into").optString("title");
            line.append(" · ").append(getString(R.string.command_adds_to, title.isEmpty() ? getString(R.string.command_untitled) : title));
        } else if (!a.isNull("detail") && !a.optString("detail").isEmpty()) {
            line.append(" · ").append(a.optString("detail"));
        }
        ((TextView) row.findViewById(R.id.action_kind)).setText(line);
    }

    private String dueLabel(String iso) {
        try {
            LocalDate day = LocalDate.parse(iso);
            LocalDate today = LocalDate.now();
            if (day.equals(today)) return getString(R.string.voice_command_today);
            if (day.equals(today.plusDays(1))) return getString(R.string.voice_command_tomorrow);
            if (day.isAfter(today) && day.isBefore(today.plusDays(7))) return day.getDayOfWeek().getDisplayName(TextStyle.FULL, Locale.getDefault());
            return day.format(DateTimeFormatter.ofPattern(day.getYear() == today.getYear() ? "d MMM" : "d MMM yyyy", Locale.getDefault()));
        } catch (Exception e) {
            return iso;
        }
    }

    private String repeatLabel(String code) {
        switch (code) {
            case "1d": return getString(R.string.voice_command_daily);
            case "1w": return getString(R.string.voice_command_weekly);
            case "1m": return getString(R.string.voice_command_monthly);
            case "1y": return getString(R.string.voice_command_yearly);
            case "wd": return getString(R.string.voice_command_weekdays);
            default: return getString(R.string.voice_command_repeats);
        }
    }

    final boolean anyChecked() {
        for (CheckBox b : boxes) if (b.isChecked()) return true;
        return false;
    }

    final void save() {
        JSONArray chosen = new JSONArray();
        for (int i = 0; i < boxes.size(); i++) if (boxes.get(i).isChecked()) chosen.put(actions.get(i));
        if (chosen.length() == 0) return;
        setStage(Stage.SAVING);
        Context app = getApplicationContext();
        new Thread(() -> {
            RecallServer.Reply reply;
            try {
                reply = RecallServer.postJson(app, "/api/voice/apply", new JSONObject().put("actions", chosen), 30000);
            } catch (org.json.JSONException e) {
                reply = new RecallServer.Reply(null, app.getString(R.string.server_failed));
            }
            String problem = reply.error;
            JSONObject answer = answered(reply);
            JSONArray failed = answer.has("failed") ? answer.optJSONArray("failed") : new JSONArray();
            if (problem == null) PhoneRefresh.now(app);
            main.post(() -> {
                if (problem == null && failed.length() == 0) {
                    Toast.makeText(app, R.string.voice_command_saved, Toast.LENGTH_SHORT).show();
                    saved(answer);
                    if (!isFinishing()) finish();
                } else if (!isFinishing()) {
                    setStage(Stage.REVIEW);
                    if (problem == null) keepOnly(failed);
                    showError(problem == null ? getString(R.string.voice_command_not_saved) : problem);
                }
            });
        }).start();
    }

    private static JSONObject answered(RecallServer.Reply reply) {
        try {
            return reply.body == null ? new JSONObject() : new JSONObject(reply.body);
        } catch (org.json.JSONException e) {
            return new JSONObject();
        }
    }

    /** Unticks and hides what was saved, so saving again can't add it twice. */
    private void keepOnly(JSONArray failed) {
        for (int i = 0; i < boxes.size(); i++) {
            boolean left = false;
            for (int j = 0; j < failed.length(); j++) left |= failed.optString(j).equals(actions.get(i).optString("text").trim());
            if (left && boxes.get(i).isChecked()) continue;
            boxes.get(i).setChecked(false);
            list.getChildAt(i).setVisibility(View.GONE);
        }
    }

    final void clearActions() {
        actions.clear();
        boxes.clear();
        list.removeAllViews();
    }

    final void showError(String message) {
        error.setText(message);
        error.setVisibility(View.VISIBLE);
    }
}
