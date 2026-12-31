package app.harbour.android;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.speech.SpeechRecognizer;
import android.view.View;
import android.widget.ImageButton;
import android.widget.TextView;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import org.json.JSONObject;

/**
 * Speak to Harbour from the home screen: the phone's speech recognition shows the words as they are said, the server
 * turns them into tasks, notes, journal entries and so on, and the person checks them before anything is saved. It stops
 * listening by itself soon after the last words.
 */
public class VoiceCommandActivity extends CommandActivity {

    private static final int MIC_REQUEST = 1;
    private static final String PLAN = "/api/voice/plan";

    private Dictation dictation;
    /** What has been said so far, over every time the mic was tapped. */
    private String heard = "";

    private TextView transcript;
    private ImageButton mic;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        show(R.layout.activity_voice_command);
        transcript = findViewById(R.id.voice_command_transcript);
        mic = findViewById(R.id.voice_command_mic);
        mic.setOnClickListener(v -> listen());
        primary.setOnClickListener(v -> {
            if (stage == Stage.LISTENING) dictation.stop();
            else if (stage == Stage.REVIEW) save();
            else if (stage == Stage.IDLE && !heard.isEmpty()) plan(PLAN, heard);
        });

        SavedMemos.send(getApplicationContext());
        // Loading the model takes a few seconds, so start while the person is still speaking.
        Context app = getApplicationContext();
        new Thread(() -> RecallServer.postJson(app, "/api/voice/warm", new JSONObject(), 10000)).start();

        if (!Dictation.available(this)) {
            showError(getString(R.string.voice_command_no_recognition));
            mic.setVisibility(View.GONE);
            return;
        }
        dictation = new Dictation(this, Dictation.SHORT_PAUSE, words);
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) listen();
        else ActivityCompat.requestPermissions(this, new String[] { Manifest.permission.RECORD_AUDIO }, MIC_REQUEST);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != MIC_REQUEST) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) listen();
        else showError(getString(R.string.microphone_off));
    }

    /** Starts listening; anything said is added to what was heard before. */
    private void listen() {
        if (dictation == null || stage == Stage.SAVING || stage == Stage.PLANNING) return;
        clearActions();
        setStage(Stage.LISTENING);
        dictation.start();
    }

    private final Dictation.Listener words = new Dictation.Listener() {
        @Override
        public void onWords(String said) {
            transcript.setText(Dictation.join(heard, said));
        }

        @Override
        public void onDone(String said, int error) {
            heard = Dictation.join(heard, said);
            transcript.setText(heard);
            if (!heard.isEmpty()) {
                plan(PLAN, heard);
                return;
            }
            setStage(Stage.IDLE);
            if (error == 0) showError(getString(R.string.voice_command_nothing_heard));
            else if (error == SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS) showError(getString(R.string.microphone_off));
            else showError(getString(R.string.voice_command_recognition_failed));
        }
    };

    @Override
    int nothingFound() {
        return R.string.voice_command_no_actions;
    }

    @Override
    void setStage(Stage next) {
        super.setStage(next);
        boolean canAct = next == Stage.LISTENING || next == Stage.REVIEW || (next == Stage.IDLE && !heard.isEmpty());
        primary.setVisibility(canAct ? View.VISIBLE : View.INVISIBLE);
        primary.setImageResource(next == Stage.LISTENING ? R.drawable.voice_command_done : R.drawable.quick_task_send);
        primary.setContentDescription(getString(next == Stage.LISTENING ? R.string.voice_command_done : R.string.voice_command_save));
        mic.setEnabled(next == Stage.REVIEW || next == Stage.IDLE);
        mic.setAlpha(mic.isEnabled() ? 1f : 0.35f);
        switch (next) {
            case LISTENING:
                status.setText(R.string.voice_command_listening);
                if (heard.isEmpty()) transcript.setText("");
                break;
            case PLANNING:
                status.setText(R.string.voice_command_thinking);
                break;
            case REVIEW:
                status.setText(R.string.voice_command_review);
                break;
            case SAVING:
                status.setText(R.string.voice_command_saving);
                break;
            default:
                status.setText(heard.isEmpty() ? R.string.voice_command_tap_mic : R.string.voice_command_review);
        }
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (dictation != null) dictation.destroy();
    }
}
