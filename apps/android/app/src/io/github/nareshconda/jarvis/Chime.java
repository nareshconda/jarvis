package io.github.nareshconda.jarvis;

import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;
import android.os.SystemClock;
import android.os.Vibrator;
import android.util.Log;

/** The sounds Jarvis makes itself: two soft rising notes when it starts listening, and the same two falling and fading away when it stops by itself. Three kinds to choose from. */
final class Chime {
    static final int RATE = 44100;
    /** How long the closing notes take with everything around them, in milliseconds. */
    static final int OVER = 1900;
    private static final int CALL = 0, MUSIC = 3, HEADSET_CALL = 6;

    static final String[] NAMES = { "Marimba", "Glass", "Bubble" };

    /** Each note starts gently and dies away by itself, the way a struck bar or a drop does. That is what keeps it from sounding like an alarm. */
    static short[] sound(int kind, int level, int lead, boolean over) {
        double[] out = new double[RATE * (lead + (over ? 1100 : kind == 1 ? 900 : kind == 0 ? 720 : 420)) / 1000];
        int at = RATE * lead / 1000;
        if (over) {
            int next = at + RATE * 220 / 1000;
            if (kind == 0) { bar(out, at, 880, 0.8, 1.3); bar(out, next, 587.3, 1, 2.2); }
            else if (kind == 1) { glass(out, at, 1174.7, 0.7); glass(out, next, 784, 0.9); }
            else { drop(out, at, 800, 520); drop(out, next, 600, 380); }
        }
        else if (kind == 0) { bar(out, at, 587.3, 1, 1); bar(out, at + RATE * 170 / 1000, 880, 0.95, 1); }
        else if (kind == 1) { glass(out, at, 784, 0.8); glass(out, at + RATE * 190 / 1000, 1174.7, 0.9); }
        else { drop(out, at, 420, 640); drop(out, at + RATE * 160 / 1000, 560, 860); }
        double top = 0;
        for (double x : out) top = Math.max(top, Math.abs(x));
        double gain = 32767 / top * (level == 0 ? 0.3 : level == 1 ? 0.6 : 0.92) * (over ? 0.75 : 1);
        short[] s = new short[out.length];
        for (int i = 0; i < s.length; i++) s[i] = (short) (out[i] * gain * Math.min(1, (s.length - 1 - i) / (RATE * (over ? 0.5 : 0.06))));
        return s;
    }

    /** From nothing to full in a few milliseconds, without a click. */
    private static double rise(double t, double over) { return t >= over ? 1 : 0.5 - 0.5 * Math.cos(Math.PI * t / over); }

    private static void bar(double[] out, int at, double f, double loud, double ring) {
        for (int i = at; i < out.length; i++) {
            double t = (i - at) / (double) RATE, a = 2 * Math.PI * f * t;
            out[i] += loud * rise(t, 0.007) * (Math.sin(a) * Math.exp(-t / (0.17 * ring)) + 0.18 * Math.sin(2 * a) * Math.exp(-t / 0.09) + 0.12 * Math.sin(3.93 * a) * Math.exp(-t / 0.035));
        }
    }

    private static void glass(double[] out, int at, double f, double loud) {
        for (int i = at; i < out.length; i++) {
            double t = (i - at) / (double) RATE, a = 2 * Math.PI * f * t;
            out[i] += loud * rise(t, 0.014) * (Math.sin(a) * Math.exp(-t / 0.26) + 0.35 * Math.sin(1.003 * a) * Math.exp(-t / 0.3) + 0.08 * Math.sin(2.76 * a) * Math.exp(-t / 0.08));
        }
    }

    private static void drop(double[] out, int at, double from, double to) {
        double a = 0;
        for (int i = at; i < out.length; i++) {
            double t = (i - at) / (double) RATE;
            a += 2 * Math.PI * (from + (to - from) * Math.min(1, t / 0.09)) / RATE;
            out[i] += rise(t, 0.01) * Math.exp(-t / 0.07) * (Math.sin(a) + 0.12 * Math.sin(2 * a));
        }
    }

    static void play(final Context any, final int kind, final int level, final boolean ears, final boolean over) {
        final Context c = any.getApplicationContext();
        if (!over) try { ((Vibrator) c.getSystemService(Context.VIBRATOR_SERVICE)).vibrate(new long[] { 0, 50, 120, 50 }, -1); } catch (RuntimeException ignored) { }
        new Thread("chime") {
            @Override public void run() {
                AudioManager a = (AudioManager) c.getSystemService(Context.AUDIO_SERVICE);
                int[] streams = ears ? new int[] { CALL, HEADSET_CALL } : new int[] { MUSIC }, was = new int[2], set = new int[2];
                AudioTrack t = null;
                try {
                    for (int i = 0; i < streams.length; i++) {
                        set[i] = -1;
                        if (level == 0) continue;
                        try {                                             // turned up for the sound itself, then back
                            was[i] = a.getStreamVolume(streams[i]);
                            int want = Math.round(a.getStreamMaxVolume(streams[i]) * (level == 1 ? 0.5f : 0.75f));
                            if (was[i] < want) { a.setStreamVolume(streams[i], want, 0); set[i] = want; }
                        } catch (RuntimeException ignored) { }
                    }
                    short[] s = sound(kind, level, ears ? 180 : 20, over);                          // a call line swallows the first moment
                    t = new AudioTrack(new AudioAttributes.Builder().setUsage(ears ? AudioAttributes.USAGE_VOICE_COMMUNICATION : AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build(),
                            new AudioFormat.Builder().setSampleRate(RATE).setEncoding(AudioFormat.ENCODING_PCM_16BIT).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build(), s.length * 2, AudioTrack.MODE_STATIC, AudioManager.AUDIO_SESSION_ID_GENERATE);
                    t.write(s, 0, s.length);
                    t.play();
                    SystemClock.sleep(s.length * 1000L / RATE + 250);
                } catch (RuntimeException e) { Log.w("JarvisDuplex", "The sound didn't play", e); }
                finally {
                    if (t != null) t.release();
                    for (int i = 0; i < streams.length; i++) {
                        try { if (set[i] >= 0 && a.getStreamVolume(streams[i]) == set[i]) a.setStreamVolume(streams[i], was[i], 0); } catch (RuntimeException ignored) { }
                    }
                }
            }
        }.start();
    }

    private Chime() { }
}
