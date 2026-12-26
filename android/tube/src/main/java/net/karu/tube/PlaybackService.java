package net.karu.tube;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.IBinder;
import android.os.PowerManager;

/**
 * "Play in the background" (You → Settings, this phone only): while it's on and a video plays, this keeps Karu-tube
 * running when the app is left or the screen is locked, with a notification that says what plays and has Pause / Play.
 * MainActivity starts it (while the app is in front: Android doesn't allow it from behind) and stops it when nothing
 * plays: at once in front, after STOP_MS behind (so the next song, or Play in the notification, still works).
 */
public class PlaybackService extends Service {
    static final String CHANNEL = "playing";
    static final String TOGGLE = "net.karu.tube.TOGGLE";
    static final int ID = 1;

    static volatile String title = "", channel = "";
    static volatile boolean playing;
    private PowerManager.WakeLock wake;

    static void show(Context c) {
        try { c.startForegroundService(new Intent(c, PlaybackService.class)); } catch (Exception ignored) {}   // (refused from behind: fine)
    }
    static void hide(Context c) { c.stopService(new Intent(c, PlaybackService.class)); }

    @Override public int onStartCommand(Intent i, int flags, int startId) {
        if (i != null && TOGGLE.equals(i.getAction())) {
            MainActivity a = MainActivity.current;
            if (a != null) a.toggleFromNotification();
        }
        startForeground(ID, build(), ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK);
        if (wake == null) {
            wake = getSystemService(PowerManager.class).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "karutube:playing");
            wake.setReferenceCounted(false);
        }
        wake.acquire(4 * 3600 * 1000L);   // (released when the service stops; a ceiling in case it never does)
        return START_NOT_STICKY;
    }

    /** What plays changed (a new video, paused, playing): the notification follows. */
    static void update(Context c) {
        if (!running) return;
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        try { nm.notify(ID, build(c)); } catch (Exception ignored) {}
    }
    static volatile boolean running;
    @Override public void onCreate() { super.onCreate(); running = true; }

    private Notification build() { return build(this); }
    static Notification build(Context c) {
        NotificationManager nm = c.getSystemService(NotificationManager.class);
        if (nm.getNotificationChannel(CHANNEL) == null) {
            NotificationChannel ch = new NotificationChannel(CHANNEL, "Playing", NotificationManager.IMPORTANCE_LOW);
            ch.setDescription("What Karu-tube plays while you're in another app");
            ch.setShowBadge(false);
            nm.createNotificationChannel(ch);
        }
        PendingIntent open = PendingIntent.getActivity(c, 0, new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        PendingIntent toggle = PendingIntent.getService(c, 1, new Intent(c, PlaybackService.class).setAction(TOGGLE),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        String t = title == null || title.isEmpty() ? "Karu-tube" : title;
        return new Notification.Builder(c, CHANNEL)
                .setSmallIcon(R.drawable.ic_stat_play)
                .setContentTitle(t)
                .setContentText(channel == null || channel.isEmpty() ? (playing ? "Playing" : "Paused") : channel + (playing ? "" : " · paused"))
                .setContentIntent(open)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setCategory(Notification.CATEGORY_TRANSPORT)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .addAction(new Notification.Action.Builder(null, playing ? "Pause" : "Play", toggle).build())
                .build();
    }

    @Override public void onDestroy() {
        running = false;
        if (wake != null && wake.isHeld()) wake.release();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent i) { return null; }
}
