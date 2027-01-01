package io.github.nareshconda.jarvis;

import java.util.Random;

/** What the Jarvis live wallpaper looks like at a moment. Only says what to draw, so it can be checked without a phone. Quiet on purpose, because icons lie on top. */
final class Hud {
    interface Pen {
        void line(float x1, float y1, float x2, float y2, float wide, float alpha);
        void arc(float x, float y, float r, float from, float sweep, float wide, float alpha);
        void dot(float x, float y, float r, float alpha);
    }

    private static final int DOTS = 46;
    private final float[] x = new float[DOTS], y = new float[DOTS], vx = new float[DOTS], vy = new float[DOTS], px = new float[DOTS], py = new float[DOTS];

    Hud() {
        Random z = new Random(7);
        for (int i = 0; i < DOTS; i++) { x[i] = z.nextFloat(); y[i] = z.nextFloat(); vx[i] = (z.nextFloat() - .5f) * .022f; vy[i] = (z.nextFloat() - .5f) * .014f; }
    }

    /** Back and forth between 0 and 1. */
    private static float bounce(float v) { v = Math.abs(v) % 2; return v > 1 ? 2 - v : v; }

    void draw(float w, float h, double seconds, Pen p) {
        float u = w / 360f, t = (float) (seconds % 3600);
        for (int i = 0; i < DOTS; i++) { px[i] = bounce(x[i] + 2 + vx[i] * t) * w; py[i] = bounce(y[i] + 2 + vy[i] * t) * h; }
        float reach = 78 * u;
        for (int i = 0; i < DOTS; i++) for (int j = i + 1; j < DOTS; j++) {
            float d = (float) Math.hypot(px[i] - px[j], py[i] - py[j]);
            if (d < reach) p.line(px[i], py[i], px[j], py[j], .8f * u, .30f * (1 - d / reach));
        }
        for (int i = 0; i < DOTS; i++) p.dot(px[i], py[i], (i % 5 == 0 ? 2.2f : 1.4f) * u, i % 5 == 0 ? .75f : .45f);
        rings(w * .5f, h * .27f, 118 * u, u, t, p);                       // behind the clock on the first page
        rings(w * .98f, h * .86f, 92 * u, u, -t * .8f, p);
    }

    private static void rings(float x, float y, float r, float u, float t, Pen p) {
        p.arc(x, y, r * 1.34f, t * 3, 70, 1.2f * u, .28f);
        p.arc(x, y, r * 1.34f, t * 3 + 180, 40, 1.2f * u, .28f);
        p.arc(x, y, r * 1.2f, -t * 7, 120, 3.5f * u, .13f);
        p.arc(x, y, r * 1.2f, -t * 7 + 160, 24, 3.5f * u, .30f);
        for (int i = 0; i < 72; i++) {
            double a = Math.toRadians(i * 5 + t * 1.5);
            float in = r * 1.42f, out = in + (i % 6 == 0 ? 8 : 4) * u, c = (float) Math.cos(a), s = (float) Math.sin(a), glow = (float) Math.max(0, Math.cos(a - t * .9));
            p.line(x + c * in, y + s * in, x + c * out, y + s * out, 1.1f * u, .10f + .35f * glow * glow * glow);
        }
        float pulse = t % 6 / 6;
        p.arc(x, y, r * (1.05f + pulse * .75f), 0, 360, 1 * u, .22f * (1 - pulse));
    }
}
