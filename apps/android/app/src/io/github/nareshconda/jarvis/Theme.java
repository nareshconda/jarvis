package io.github.nareshconda.jarvis;

import java.util.concurrent.ConcurrentHashMap;

/** Turns Jarvis blue into your own colour, everywhere on the home screen. Written without Android's colour helpers so it can be tested anywhere. */
final class Theme {
    /** The blue everything was drawn in. */
    static final int BLUE = 191;
    private static volatile int hue = BLUE, strength = 100;
    private static final ConcurrentHashMap<Integer, Integer> made = new ConcurrentHashMap<Integer, Integer>();

    static void set(int newHue, int newStrength) {
        if (hue == newHue && strength == newStrength) return;
        hue = newHue;
        strength = newStrength;
        made.clear();
    }

    static boolean plain() { return hue == BLUE && strength == 100; }

    /** The same shade in the chosen colour. See-through parts stay as see-through. */
    static int c(int colour) {
        if (plain()) return colour;
        Integer have = made.get(colour);
        if (have != null) return have;
        int out = shift(colour, hue - BLUE, strength / 100f);
        made.put(colour, out);
        return out;
    }

    static int shift(int colour, float turn, float strong) {
        float[] h = hsv(colour);
        float to = ((h[0] + turn) % 360 + 360) % 360, s = h[1] * strong, v = h[2];
        double want = light(colour) * 0.8;
        int rgb = rgb(to, s, v);
        for (int i = 0; i < 40 && light(rgb) < want; i++) { if (v < 1) v = Math.min(1, v + .025f); else s = Math.max(0, s - .03f); rgb = rgb(to, s, v); }     // a deep blue or red looks darker than cyan, so it's lifted until it reads as well
        return colour & 0xFF000000 | rgb & 0xFFFFFF;
    }

    static double light(int c) { return .2126 * part(c >> 16 & 255) + .7152 * part(c >> 8 & 255) + .0722 * part(c & 255); }
    private static double part(int n) { double v = n / 255.0; return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }

    static float[] hsv(int c) {
        float r = (c >> 16 & 255) / 255f, g = (c >> 8 & 255) / 255f, b = (c & 255) / 255f, max = Math.max(r, Math.max(g, b)), min = Math.min(r, Math.min(g, b)), d = max - min;
        float h = d == 0 ? 0 : max == r ? 60 * ((g - b) / d % 6) : max == g ? 60 * ((b - r) / d + 2) : 60 * ((r - g) / d + 4);
        return new float[] { h < 0 ? h + 360 : h, max == 0 ? 0 : d / max, max };
    }

    static int rgb(float h, float s, float v) {
        float c = v * s, x = c * (1 - Math.abs(h / 60 % 2 - 1)), m = v - c;
        float[] p = h < 60 ? new float[] { c, x, 0 } : h < 120 ? new float[] { x, c, 0 } : h < 180 ? new float[] { 0, c, x } : h < 240 ? new float[] { 0, x, c } : h < 300 ? new float[] { x, 0, c } : new float[] { c, 0, x };
        return Math.round((p[0] + m) * 255) << 16 | Math.round((p[1] + m) * 255) << 8 | Math.round((p[2] + m) * 255);
    }

    private Theme() { }
}
