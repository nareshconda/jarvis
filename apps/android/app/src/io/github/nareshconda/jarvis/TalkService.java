package io.github.nareshconda.jarvis;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.net.wifi.WifiManager;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;

/** Keeps the microphone and the connection alive with the screen off, and shows that it is doing so. */
public class TalkService extends Service {
    static final String STOP = "io.github.nareshconda.jarvis.STOP";
    private static final int ID = 1, TYPE_MICROPHONE = 128, REMOVE = 1;
    private PowerManager.WakeLock cpu;
    private WifiManager.WifiLock wifi;

    static void start(Context c) {
        Intent i = new Intent(c, TalkService.class);
        try { c.startService(i); return; } catch (IllegalStateException ignored) { }     // fine while the app is on screen
        try { c.startForegroundService(i); }
        catch (RuntimeException e) { Log.w("JarvisDuplex", "Could not start the background service", e); }
    }

    static void stop(Context c) { c.stopService(new Intent(c, TalkService.class)); }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public int onStartCommand(Intent i, int flags, int startId) {
        if (i != null && STOP.equals(i.getAction())) {
            MainActivity.endFromOutside();
            stopSelf();
            return START_NOT_STICKY;
        }
        try {
            startForeground(ID, note(), TYPE_MICROPHONE);
        } catch (RuntimeException e) {                         // Android refuses if the microphone isn't allowed
            Log.w("JarvisDuplex", "Could not go to the foreground", e);
            stopSelf();
            return START_NOT_STICKY;
        }
        if (cpu == null) {
            cpu = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "JarvisDuplex:talk");
            cpu.setReferenceCounted(false);
            wifi = ((WifiManager) getApplicationContext().getSystemService(WIFI_SERVICE)).createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "JarvisDuplex:talk");
            wifi.setReferenceCounted(false);
        }
        cpu.acquire(4 * 60 * 60 * 1000L);                       // never longer than four hours, whatever goes wrong
        wifi.acquire();
        return START_NOT_STICKY;
    }

    private Notification note() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        NotificationChannel ch = new NotificationChannel("talk", "Talking to Jarvis", 2);      // 2 = low, no sound
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, TalkService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent set = PendingIntent.getActivity(this, 2, new Intent(this, SettingsActivity.class), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "talk")
                .setSmallIcon(R.drawable.ic_talk).setColor(0xFF00D2FF)
                .setContentTitle("Jarvis is listening").setContentText("Tap to open, or Stop to turn the microphone off.")
                .setContentIntent(open).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE)
                .addAction(new Notification.Action.Builder(null, "Stop", stop).build())
                .addAction(new Notification.Action.Builder(null, "Settings", set).build())
                .build();
    }

    @Override public void onTaskRemoved(Intent i) {              // swiped away from recent apps
        MainActivity.endFromOutside();
        stopSelf();
    }

    @Override public void onDestroy() {
        if (cpu != null && cpu.isHeld()) cpu.release();
        if (wifi != null && wifi.isHeld()) wifi.release();
        stopForeground(REMOVE);
        super.onDestroy();
    }
}
