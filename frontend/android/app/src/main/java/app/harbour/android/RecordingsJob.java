package app.harbour.android;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.provider.MediaStore;

/**
 * Two jobs, both with Harbour closed. WATCH is started by Android when the phone's audio changes, so a recording is
 * noticed moments after it is saved. SEND sends what there is once there is a connection, and is tried again, less and
 * less often, while the server can't be reached.
 */
public class RecordingsJob extends JobService {

    static final int WATCH = 7301;
    static final int SEND = 7302;
    private static final long FIRST_RETRY = 60_000L;

    /** Only touched on the main thread, where Android starts and stops jobs. */
    private static Sending sending;

    /** Looks now, and from now on. Called whenever Harbour opens and when the phone has restarted, as Android forgets WATCH. */
    static void start(Context context) {
        if (!Recordings.on(context) || !Recordings.allowed(context)) return;
        watch(context);
        send(context, 0);
    }

    static void stop(Context context) {
        JobScheduler jobs = context.getSystemService(JobScheduler.class);
        jobs.cancel(WATCH);
        jobs.cancel(SEND);
    }

    private static JobInfo.Builder job(Context context, int id) {
        return new JobInfo.Builder(id, new ComponentName(context, RecordingsJob.class));
    }

    private static void watch(Context context) {
        context.getSystemService(JobScheduler.class).schedule(job(context, WATCH)
            .addTriggerContentUri(new JobInfo.TriggerContentUri(MediaStore.Audio.Media.EXTERNAL_CONTENT_URI, JobInfo.TriggerContentUri.FLAG_NOTIFY_FOR_DESCENDANTS))
            .setTriggerContentUpdateDelay(Recordings.SETTLED)
            .setTriggerContentMaxDelay(6 * Recordings.SETTLED)
            .build());
    }

    private static void send(Context context, long delay) {
        // Scheduling a job that is running stops it, which would cut a recording off part way. It looks again at the end.
        Sending now = sending;
        if (now != null) {
            now.again = true;
            return;
        }
        context.getSystemService(JobScheduler.class).schedule(job(context, SEND)
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setMinimumLatency(delay)
            .setBackoffCriteria(FIRST_RETRY, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
            .build());
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        if (params.getJobId() == WATCH) {
            // Android watches once for each time it is asked.
            start(this);
            return false;
        }
        sending = new Sending(params);
        sending.start();
        return true;
    }

    /** Out of time, or the connection went. What wasn't sent is sent when Android starts the job again. */
    @Override
    public boolean onStopJob(JobParameters params) {
        if (params.getJobId() != SEND || sending == null) return false;
        sending.stopped = true;
        sending = null;
        return Recordings.on(this);
    }

    private final class Sending extends Thread {

        private final JobParameters params;
        volatile boolean stopped;
        volatile boolean again;

        Sending(JobParameters params) {
            super("harbour-recordings");
            this.params = params;
        }

        @Override
        public void run() {
            Recordings.Outcome outcome;
            try {
                outcome = Recordings.send(getApplicationContext(), () -> stopped);
            } catch (RuntimeException e) {
                // Such as the phone's storage being away for a moment.
                outcome = Recordings.Outcome.TRY_AGAIN;
            }
            Recordings.Outcome ended = outcome;
            getMainExecutor().execute(() -> finish(ended));
        }

        private void finish(Recordings.Outcome outcome) {
            if (stopped) return;
            sending = null;
            jobFinished(params, outcome == Recordings.Outcome.TRY_AGAIN);
            if (outcome == Recordings.Outcome.STILL_WRITING) send(RecordingsJob.this, Recordings.SETTLED);
            else if (outcome == Recordings.Outcome.DONE && again) send(RecordingsJob.this, 0);
        }
    }
}
