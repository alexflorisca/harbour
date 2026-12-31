package app.harbour.android;

import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.ArrayList;

/**
 * Listens through the phone's speech recognition until nothing more has been said for `pause`, or it is told to stop.
 * Phones differ in how short a pause ends the recogniser, and most ignore being asked to wait, so the pause is timed
 * here: the recogniser is asked to carry on, or started again where it can't.
 */
final class Dictation implements RecognitionListener {

    interface Listener {
        /** Everything heard since `start`, each time there is more. */
        void onWords(String words);

        /** Listening is over. `error` is a SpeechRecognizer code when it stopped because something is wrong, else 0. */
        void onDone(String words, int error);
    }

    /** For stopping soon after someone finishes, though not when they stop for a thought. */
    static final long SHORT_PAUSE = 2000;
    /** For taking time over the words. Also how long there is to start talking, whatever the pause. */
    static final long LONG_PAUSE = 8000;
    /** How long the recogniser has to give its last words once it is told to stop. */
    private static final long LAST_WORDS = 2500;
    private static final int MOST_FAILURES = 3;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final SpeechRecognizer recognizer;
    private final Listener listener;
    private final long pause;
    /** One long session with pauses in it, on phones that can. */
    private boolean segmented = Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU;
    private boolean listening;
    private boolean stopping;
    private String heard = "";
    /** Words that may still change as the sentence goes on. */
    private String pending = "";
    private long lastHeard;
    private int failures;

    static boolean available(Context context) {
        return SpeechRecognizer.isRecognitionAvailable(context);
    }

    Dictation(Context context, long pause, Listener listener) {
        this.pause = pause;
        this.listener = listener;
        recognizer = SpeechRecognizer.createSpeechRecognizer(context);
        recognizer.setRecognitionListener(this);
    }

    boolean listening() {
        return listening;
    }

    void start() {
        if (listening) return;
        listening = true;
        stopping = false;
        heard = "";
        pending = "";
        failures = 0;
        lastHeard = SystemClock.elapsedRealtime();
        main.postDelayed(quiet, LONG_PAUSE);
        begin();
    }

    /** Stops, once the last words are in. */
    void stop() {
        if (!listening || stopping) return;
        stopping = true;
        recognizer.stopListening();
        main.postDelayed(giveUpWaiting, LAST_WORDS);
    }

    /** Stops at once, saying nothing more. */
    void destroy() {
        listening = false;
        main.removeCallbacksAndMessages(null);
        recognizer.destroy();
    }

    private final Runnable giveUpWaiting = () -> finish(0);
    private final Runnable again = this::begin;
    private final Runnable quiet = this::stop;

    private void begin() {
        if (!listening) return;
        if (stopping) {
            finish(0);
            return;
        }
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, LONG_PAUSE)
            .putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, LONG_PAUSE);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            // Punctuation tells the server where one thing ends and the next begins.
            intent.putExtra(RecognizerIntent.EXTRA_ENABLE_FORMATTING, RecognizerIntent.FORMATTING_OPTIMIZE_QUALITY);
            if (segmented) {
                intent.putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION,
                    RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS);
            }
        }
        recognizer.startListening(intent);
    }

    private void keep(Bundle results) {
        String words = best(results);
        heard = join(heard, words.isEmpty() ? pending : words);
        pending = "";
        listener.onWords(heard);
    }

    /** The recogniser has stopped by itself: carry on, unless it was asked to or it has been quiet for long enough. */
    private void carryOn() {
        long enough = heard.isEmpty() ? LONG_PAUSE : pause;
        if (stopping || SystemClock.elapsedRealtime() - lastHeard >= enough) finish(0);
        else main.postDelayed(again, 100);
    }

    private void finish(int error) {
        if (!listening) return;
        listening = false;
        main.removeCallbacksAndMessages(null);
        heard = join(heard, pending);
        pending = "";
        listener.onDone(heard, error);
    }

    /** Starts the pause again: something was just said. */
    private void waitForMore() {
        lastHeard = SystemClock.elapsedRealtime();
        main.removeCallbacks(quiet);
        if (!stopping) main.postDelayed(quiet, pause);
    }

    /** Talking again after a pause, before the first word of it is known. */
    @Override
    public void onBeginningOfSpeech() {
        if (listening && !heard.isEmpty()) waitForMore();
    }

    @Override
    public void onPartialResults(Bundle partial) {
        String words = best(partial);
        // The same words can be sent again while nothing is being said.
        if (!listening || words.isEmpty() || words.equals(pending)) return;
        pending = words;
        failures = 0;
        waitForMore();
        listener.onWords(join(heard, pending));
    }

    @Override
    public void onResults(Bundle results) {
        if (!listening) return;
        keep(results);
        carryOn();
    }

    @Override
    public void onSegmentResults(Bundle results) {
        if (listening) keep(results);
    }

    @Override
    public void onEndOfSegmentedSession() {
        if (listening) carryOn();
    }

    @Override
    public void onError(int code) {
        if (!listening) return;
        // What was heard before the error is kept.
        heard = join(heard, pending);
        pending = "";
        boolean silent = code == SpeechRecognizer.ERROR_NO_MATCH || code == SpeechRecognizer.ERROR_SPEECH_TIMEOUT;
        if (stopping || silent) {
            carryOn();
        } else if (code != SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS && ++failures <= MOST_FAILURES) {
            // Often only busy from the last time. A recogniser that can't do long sessions says so with an error too.
            segmented = false;
            main.postDelayed(again, 300);
        } else {
            finish(code);
        }
    }

    static String join(String a, String b) {
        if (a.isEmpty()) return b;
        if (b.isEmpty()) return a;
        return a + " " + b;
    }

    private static String best(Bundle bundle) {
        ArrayList<String> found = bundle == null ? null : bundle.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        return found == null || found.isEmpty() || found.get(0) == null ? "" : found.get(0).trim();
    }

    @Override public void onReadyForSpeech(Bundle params) {}
    @Override public void onRmsChanged(float rmsdB) {}
    @Override public void onBufferReceived(byte[] buffer) {}
    @Override public void onEndOfSpeech() {}
    @Override public void onEvent(int eventType, Bundle params) {}
}
