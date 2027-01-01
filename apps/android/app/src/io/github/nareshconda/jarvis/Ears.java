package io.github.nareshconda.jarvis;

import android.content.Context;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import java.util.ArrayList;
import java.util.List;

/**
 * Talks and listens through your glasses or headset instead of the phone. Android calls this the communication device.
 * It is the same line a phone call uses, so music can't play over it at the same time.
 */
final class Ears {
    /** Who wants the line kept open. It closes a moment after the last one lets go, so it isn't dropped between hearing you and answering. */
    static final int WAKE = 1, TALK = 2;
    private static final int SPEAKER = 2, SCO = 7, LE = 26;
    private static int holders;
    /** We chose where the sound goes, so it is ours to undo. Undoing the web page's own choice sends its voice to the ear speaker. */
    private static boolean ours;
    private static boolean glasses;
    private static AudioManager audio;
    private static String wanted = "";
    private static final Handler main = new Handler(Looper.getMainLooper());

    /** Meta's glasses by their usual names, or exactly the one chosen in Settings. */
    static boolean matches(String chosen, String name) {
        return chosen.isEmpty() ? name.toLowerCase(java.util.Locale.ROOT).matches(".*(\\bmeta\\b|ray.?ban|oakley|glasses).*") : chosen.equals(name);
    }

    private static boolean bluetooth(AudioDeviceInfo d) { return d != null && (d.getType() == SCO || d.getType() == LE); }

    private static List<AudioDeviceInfo> connected(Context c) {
        List<AudioDeviceInfo> l = new ArrayList<AudioDeviceInfo>();
        if (Build.VERSION.SDK_INT < 31) return l;
        try { for (Object d : ((AudioManager) c.getSystemService(Context.AUDIO_SERVICE)).getAvailableCommunicationDevices()) if (bluetooth((AudioDeviceInfo) d)) l.add((AudioDeviceInfo) d); }
        catch (RuntimeException ignored) { }
        return l;
    }

    /** The names of what is connected now. */
    static List<String> names(Context c) {
        List<String> l = new ArrayList<String>();
        for (AudioDeviceInfo d : connected(c)) { String n = String.valueOf(d.getProductName()); if (!l.contains(n)) l.add(n); }
        return l;
    }

    /** The name of the glasses or headset to use, or null if it isn't connected. */
    static String find(Context c, String chosen) { for (String n : names(c)) if (matches(chosen, n)) return n; return null; }

    private static AudioDeviceInfo device(Context c) { for (AudioDeviceInfo d : connected(c)) if (matches(wanted, String.valueOf(d.getProductName()))) return d; return null; }

    /** Opens the line. Returns false if the glasses aren't there. */
    static synchronized boolean hold(Context c, String chosen, int who) {
        if (Build.VERSION.SDK_INT < 31) return false;
        wanted = chosen;
        if (audio == null) audio = (AudioManager) c.getApplicationContext().getSystemService(Context.AUDIO_SERVICE);
        main.removeCallbacks(close);
        boolean ok = open(c);
        if (ok) holders |= who; else drop(who);
        return ok;
    }

    private static boolean open(Context c) {
        AudioDeviceInfo d = device(c);
        if (d == null) return false;
        return choose(d);
    }

    private static boolean choose(AudioDeviceInfo d) {
        try {
            AudioDeviceInfo now = audio.getCommunicationDevice();
            if (now != null && now.getId() == d.getId()) return true;
            boolean ok = audio.setCommunicationDevice(d);
            ours |= ok;
            return ok;
        } catch (RuntimeException e) { return false; }
    }

    /** For a conversation: your glasses if they may be used and are there, or else headphones, or else the loudspeaker. Never the ear speaker. */
    static synchronized boolean talk(Context c, String chosen, boolean useGlasses) {
        wanted = chosen;
        glasses = useGlasses;
        if (audio == null) audio = (AudioManager) c.getApplicationContext().getSystemService(Context.AUDIO_SERVICE);
        main.removeCallbacks(close);
        holders |= TALK;
        return keep(c);
    }

    /** How good a choice something is when the glasses aren't used. The lowest wins. */
    static int rank(int type, boolean theGlasses) {
        return type == 3 || type == 4 || type == 22 ? 0 : (type == SCO || type == LE) && !theGlasses ? 1 : type == SPEAKER ? 2 : 9;          // plugged in, Bluetooth, loudspeaker
    }

    /** Whether sound goes through the glasses at this moment. */
    static boolean ready() {
        try { return audio != null && Build.VERSION.SDK_INT >= 31 && bluetooth(audio.getCommunicationDevice()); } catch (RuntimeException e) { return false; }
    }

    /** Whether a recording really comes from a headset. Some phones don't say. */
    static boolean from(AudioDeviceInfo d) { return d == null || bluetooth(d); }

    /** The web page makes its own choice when it starts, and things get plugged in or taken off. Returns true while the glasses are used. */
    static synchronized boolean keep(Context c) {
        if ((holders & TALK) == 0) return false;
        if (Build.VERSION.SDK_INT < 31) {
            boolean own = !audio.isWiredHeadsetOn() && !audio.isBluetoothA2dpOn();
            if (own && !audio.isSpeakerphoneOn()) { audio.setSpeakerphoneOn(true); ours = true; }
            return false;
        }
        if (glasses && open(c)) return true;
        AudioDeviceInfo best = null;
        int least = 9;
        try {
            for (Object o : audio.getAvailableCommunicationDevices()) {
                AudioDeviceInfo d = (AudioDeviceInfo) o;
                int r = rank(d.getType(), bluetooth(d) && matches(wanted, String.valueOf(d.getProductName())));
                if (r < least) { least = r; best = d; }
            }
        } catch (RuntimeException ignored) { }
        if (best != null) choose(best);
        return false;
    }

    static synchronized void drop(int who) {
        holders &= ~who;
        if (holders != 0 || audio == null) return;
        main.removeCallbacks(close);
        main.postDelayed(close, 4000);
    }

    private static final Runnable close = new Runnable() {
        @Override public void run() {
            synchronized (Ears.class) {
                if (holders != 0 || audio == null || !ours) return;
                ours = false;
                try { if (Build.VERSION.SDK_INT < 31) audio.setSpeakerphoneOn(false); else audio.clearCommunicationDevice(); } catch (RuntimeException ignored) { }
            }
        }
    };

    private Ears() { }
}
