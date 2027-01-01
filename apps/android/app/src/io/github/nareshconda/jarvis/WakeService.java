package io.github.nareshconda.jarvis;

import android.app.KeyguardManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.media.AudioDeviceCallback;
import android.media.AudioDeviceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.util.Log;

/** Waits for "Hey Jarvis". The sound is checked in memory on the phone and thrown away. Nothing is stored or sent. */
public class WakeService extends Service {
    static final String OFF = "io.github.nareshconda.jarvis.WAKE_OFF";
    private static final int ID = 2, ID_ASK = 3, TYPE_MICROPHONE = 128, REMOVE = 1;

    static volatile boolean alive;
    /** Jarvis itself has the microphone. */
    static volatile boolean talking;
    /** The try-it button in Settings: show the score, don't open anything. */
    static volatile boolean trying;
    static volatile double best;
    /** The glasses or headset being listened through, or empty for the phone's own microphone. */
    static volatile String through = "";
    /** For the message in Settings: the line to the glasses was tried and didn't open. */
    static volatile boolean earsFailed;

    private final Object bell = new Object();
    private volatile boolean stop, locked;
    private volatile long holdUntil, earsAgain;
    /** Whether the glasses should be used right now. Looked up twice a second rather than for every bit of sound. */
    private volatile boolean ears, near;
    /** The phone is saving power, and the owner wants that to pause this too. */
    private volatile boolean resting;
    private volatile boolean devicesChanged = true;
    private long devicesAt;
    private int failures;
    private PowerManager power;
    private AudioManager audio;
    private final Handler later = new Handler(Looper.getMainLooper());
    private final Runnable again = new Runnable() { @Override public void run() { devicesChanged = true; ring(); } };
    private Thread ear;
    private Prefs prefs;
    private PowerManager.WakeLock cpu;

    static void start(Context c) {
        Intent i = new Intent(c, WakeService.class);
        try { c.startService(i); return; } catch (IllegalStateException ignored) { }
        try { c.startForegroundService(i); } catch (RuntimeException e) { Log.w("JarvisDuplex", "Could not start listening", e); }
    }

    static void stop(Context c) { c.stopService(new Intent(c, WakeService.class)); }

    /** Android doesn't let an app switch the microphone on by itself after a restart, so ask for one tap. */
    static void askForTap(Context c) {
        NotificationManager nm = (NotificationManager) c.getSystemService(NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel("ask", "Hey Jarvis needs a tap", 3));
        PendingIntent open = PendingIntent.getActivity(c, 3, new Intent(c, SettingsActivity.class).setAction(SettingsActivity.ARM).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE);
        nm.notify(ID_ASK, new Notification.Builder(c, "ask").setSmallIcon(R.drawable.ic_talk).setColor(0xFF00D2FF).setAutoCancel(true)
                .setContentTitle("Tap to turn \u201cHey Jarvis\u201d back on").setContentText("The phone or the app restarted.").setContentIntent(open).build());
    }

    @Override public IBinder onBind(Intent i) { return null; }

    @Override public void onCreate() {
        super.onCreate();
        prefs = new Prefs(this);
        power = (PowerManager) getSystemService(POWER_SERVICE);
        cpu = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "JarvisDuplex:wake");
        cpu.setReferenceCounted(false);
        IntentFilter f = new IntentFilter(Intent.ACTION_SCREEN_OFF);
        f.addAction(Intent.ACTION_SCREEN_ON);
        f.addAction(Intent.ACTION_USER_PRESENT);
        f.addAction(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED);
        registerReceiver(screen, f);
        audio = (AudioManager) getSystemService(AUDIO_SERVICE);
        audio.registerAudioDeviceCallback(devices, later);
        locked = keyguard();
    }

    private boolean keyguard() { return ((KeyguardManager) getSystemService(KEYGUARD_SERVICE)).isKeyguardLocked(); }

    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            if (!PowerManager.ACTION_POWER_SAVE_MODE_CHANGED.equals(i.getAction())) locked = Intent.ACTION_SCREEN_OFF.equals(i.getAction()) || !Intent.ACTION_USER_PRESENT.equals(i.getAction()) && keyguard();
            ring();
        }
    };

    /** Glasses put on or taken off. */
    private final AudioDeviceCallback devices = new AudioDeviceCallback() {
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] d) { earsAgain = 0; failures = 0; devicesChanged = true; ring(); later.postDelayed(again, 4000); }          // Android needs a moment before they can be used
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] d) { devicesChanged = true; ring(); }
    };

    /** The glasses are used while the phone is away, unless there's music or a call, which need them more. */
    private void look() {
        int when = prefs.ears();
        long now = SystemClock.elapsedRealtime();
        resting = prefs.restInSaver() && power.isPowerSaveMode();
        if (resting && !trying) { near = ears = false; devicesChanged = true; return; }
        if (devicesChanged || now - devicesAt > 30000) { devicesChanged = false; devicesAt = now; near = when > 0 && Ears.find(this, prefs.earName()) != null; }
        ears = near && (when == 2 || locked || trying) && now >= earsAgain && audio.getMode() == AudioManager.MODE_NORMAL && !audio.isMusicActive();
    }

    private void ring() { synchronized (bell) { bell.notifyAll(); } }

    @Override public int onStartCommand(Intent i, int flags, int id) {
        if (i != null && OFF.equals(i.getAction())) { prefs.setWake(false); stopSelf(); return START_NOT_STICKY; }
        if (!trying && !prefs.wake()) { stopSelf(); return START_NOT_STICKY; }
        try {
            startForeground(ID, note(), TYPE_MICROPHONE);
        } catch (RuntimeException e) {
            Log.w("JarvisDuplex", "Could not listen from the background", e);
            if (prefs.wake()) askForTap(this);
            stopSelf();
            return START_NOT_STICKY;
        }
        ((NotificationManager) getSystemService(NOTIFICATION_SERVICE)).cancel(ID_ASK);
        alive = true;
        if (ear == null) {
            ear = new Thread("hey-jarvis") { @Override public void run() { listen(); } };
            ear.start();
        }
        ring();
        return START_STICKY;
    }

    /** Off while Jarvis is talking. While the phone is locked it listens through your glasses only, unless the owner allowed the lock screen. */
    private boolean mayListen() {
        return !talking && SystemClock.elapsedRealtime() >= holdUntil && (trying || !resting && prefs.wake() && (!locked || ears || prefs.overLock()));
    }

    private void listen() {
        android.os.Process.setThreadPriority(android.os.Process.THREAD_PRIORITY_AUDIO);
        Gate model;
        try { model = new Gate(new HeyJarvis(getResources().openRawResource(R.raw.hey_jarvis))); }
        catch (Exception e) { Log.e("JarvisDuplex", "The model didn't load", e); stopSelf(); return; }
        while (!stop) {
            look();
            if (!mayListen()) {
                boolean soon = near && prefs.wake() && !talking && SystemClock.elapsedRealtime() >= earsAgain;         // only waiting for music or a call to end
                if (soon) cpu.acquire(); else if (cpu.isHeld()) cpu.release();
                synchronized (bell) {
                    if (!stop && !mayListen()) {
                        long wait = holdUntil - SystemClock.elapsedRealtime();
                        try { bell.wait(wait > 0 ? wait : talking || trying ? 1000 : soon ? 2000 : 60000); } catch (InterruptedException ignored) { }
                    }
                }
                continue;
            }
            if (prefs.overLock() || ears) cpu.acquire(); else if (cpu.isHeld()) cpu.release();
            if (!session(model)) SystemClock.sleep(2000);            // the microphone was busy, try again shortly
        }
        if (cpu.isHeld()) cpu.release();
    }

    /** One stretch of listening. Returns false if the microphone couldn't be used. */
    private boolean session(Gate model) {
        AudioRecord mic = null;
        final boolean far = ears;
        try {
            int least = AudioRecord.getMinBufferSize(16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            mic = new AudioRecord(far ? MediaRecorder.AudioSource.VOICE_COMMUNICATION : MediaRecorder.AudioSource.VOICE_RECOGNITION, 16000, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(least, 32000));
            if (mic.getState() != AudioRecord.STATE_INITIALIZED) return false;
            mic.startRecording();
            model.reset();
            short[] sound = new short[Gate.BLOCK];                         // a tenth of a second at a time, so the processor can nap in between
            int have = 0, steps = 0;
            boolean on = !far;                                             // Android only gives the line to an app that is already recording
            long by = SystemClock.elapsedRealtime() + 7000;
            if (far && !Ears.hold(this, prefs.earName(), Ears.WAKE)) by = 0;
            while (!stop && mayListen()) {
                int n = mic.read(sound, have, sound.length - have);
                if (n < 0) return false;
                have += n;
                if (have < sound.length) continue;
                have = 0;
                if (++steps % 5 == 0) {
                    look();
                    if (ears != far) return true;                          // start again with the other microphone
                    if (on && far && steps % 20 == 0 && !(Ears.ready() && Ears.from(mic.getRoutedDevice()))) return true;
                }
                if (!on) {                                                 // until the glasses are really the ones listening, nothing is looked at
                    if (Ears.ready() && Ears.from(mic.getRoutedDevice())) {
                        String who = Ears.find(this, prefs.earName());
                        through = who == null ? "" : who;
                        earsFailed = false;
                        failures = 0;
                        model.reset();
                        on = true;
                    } else if (SystemClock.elapsedRealtime() > by) {
                        earsAgain = SystemClock.elapsedRealtime() + Times.retry(++failures);     // busy, folded or out of reach. The phone may sleep until then
                        earsFailed = true;
                        return true;
                    }
                    continue;
                }
                if (far) farFor += 100; else if (locked) lockedFor += 100; else openFor += 100;
                if (steps % 3000 == 0) count();
                double p = model.hear(sound);
                if (trying) { if (p > best) best = p; continue; }
                if (p > (far ? prefs.earCutoff() : prefs.cutoff())) {
                    holdUntil = SystemClock.elapsedRealtime() + 6000;    // time for Jarvis to open; it then says it's talking
                    open(far);
                }
            }
            return true;
        } catch (RuntimeException e) {
            Log.w("JarvisDuplex", "Microphone trouble", e);
            return false;
        } finally {
            count();
            through = "";
            if (far) Ears.drop(Ears.WAKE);
            if (mic != null) { try { mic.stop(); } catch (RuntimeException ignored) { } mic.release(); }
        }
    }

    /** How long it listened, for the line in Settings. In milliseconds: phone locked, phone open, through the glasses. */
    private long lockedFor, openFor, farFor;
    private void count() { if (lockedFor + openFor + farFor == 0) return; prefs.listened(lockedFor, openFor, farFor); lockedFor = openFor = farFor = 0; }

    private void open(boolean far) {
        try {
            startActivity(new Intent(this, MainActivity.class).setAction(MainActivity.WOKEN).putExtra(MainActivity.EARS, far).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (RuntimeException e) { Log.w("JarvisDuplex", "Could not open", e); }
    }

    private Notification note() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        NotificationChannel ch = new NotificationChannel("wake", "Waiting for Hey Jarvis", 1);      // 1 = quiet, tucked away
        ch.setShowBadge(false);
        nm.createNotificationChannel(ch);
        PendingIntent set = PendingIntent.getActivity(this, 4, new Intent(this, SettingsActivity.class), PendingIntent.FLAG_IMMUTABLE);
        PendingIntent off = PendingIntent.getService(this, 5, new Intent(this, WakeService.class).setAction(OFF), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "wake").setSmallIcon(R.drawable.ic_talk).setColor(0xFF00D2FF)
                .setContentTitle("Say \u201cHey Jarvis\u201d").setContentText("Listening on this phone only.")
                .setContentIntent(set).setOngoing(true).setCategory(Notification.CATEGORY_SERVICE)
                .addAction(new Notification.Action.Builder(null, "Turn off", off).build()).build();
    }

    @Override public void onDestroy() {
        stop = true;
        alive = false;
        ring();
        if (audio != null) audio.unregisterAudioDeviceCallback(devices);
        later.removeCallbacks(again);
        try { unregisterReceiver(screen); } catch (RuntimeException ignored) { }
        stopForeground(REMOVE);
        super.onDestroy();
    }
}
