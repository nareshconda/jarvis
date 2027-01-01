package io.github.nareshconda.jarvis;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Shader;
import android.view.MotionEvent;
import android.view.View;

/** A bar of colours with a round handle. */
final class Slider extends View {
    interface Moved { void to(int value, boolean done); }

    private int[] colours;
    private final int most;
    private int value;
    private final Moved moved;
    private final Paint bar = new Paint(Paint.ANTI_ALIAS_FLAG), knob = new Paint(Paint.ANTI_ALIAS_FLAG), edge = new Paint(Paint.ANTI_ALIAS_FLAG);

    Slider(Context c, String name, int[] colours, int value, int most, Moved moved) {
        super(c);
        this.colours = colours;
        this.value = value;
        this.most = most;
        this.moved = moved;
        edge.setStyle(Paint.Style.STROKE);
        edge.setColor(0xFFFFFFFF);
        edge.setStrokeWidth(Ui.dp(c, 3));
        setContentDescription(name);
        setMinimumHeight(Ui.dp(c, 48));
    }

    void colours(int[] c) { colours = c; invalidate(); }
    void value(int v) { value = v; invalidate(); }

    private float inset() { return Ui.dp(getContext(), 16); }

    @Override protected void onDraw(Canvas c) {
        float in = inset(), y = getHeight() / 2f, h = Ui.dp(getContext(), 8), wide = getWidth() - 2 * in, x = in + wide * value / most;
        bar.setShader(new LinearGradient(in, 0, in + wide, 0, colours, null, Shader.TileMode.CLAMP));
        c.drawRoundRect(new RectF(in - h, y - h, in + wide + h, y + h), h, h, bar);
        float at = value * (colours.length - 1) / (float) most;
        int i = Math.min(colours.length - 2, (int) at);
        knob.setColor(mix(colours[i], colours[i + 1], at - i));
        c.drawCircle(x, y, Ui.dp(getContext(), 13), knob);
        c.drawCircle(x, y, Ui.dp(getContext(), 13), edge);
    }

    private static int mix(int a, int b, float t) {
        int o = 0xFF;
        for (int s = 16; s >= 0; s -= 8) o = o << 8 | Math.round((a >> s & 255) * (1 - t) + (b >> s & 255) * t);
        return o;
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int a = e.getActionMasked();
        if (a == MotionEvent.ACTION_DOWN) getParent().requestDisallowInterceptTouchEvent(true);
        value = Math.max(0, Math.min(most, Math.round((e.getX() - inset()) / (getWidth() - 2 * inset()) * most)));
        invalidate();
        moved.to(value, a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL);
        return true;
    }
}
