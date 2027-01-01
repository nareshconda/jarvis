package io.github.nareshconda.jarvis;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.text.format.DateFormat;
import android.view.View;
import java.text.SimpleDateFormat;
import java.util.Calendar;
import java.util.Date;
import java.util.Locale;

/** The clock on the first page. The ticks fill up with the minutes of the hour, the thick arc is the battery. */
final class RingView extends View {
    private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG), text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private String india = "", warm = "";
    private int battery = 100;
    private boolean charging;
    private float shown;
    private ValueAnimator sweep;

    RingView(Context c) {
        super(c);
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeCap(Paint.Cap.ROUND);
        text.setTextAlign(Paint.Align.CENTER);
        describe();
    }

    void battery(int percent, boolean charging) {
        this.battery = percent;
        this.charging = charging;
        if (sweep == null || !sweep.isRunning()) shown = percent;
        describe();
        invalidate();
    }

    void india(String s) { india = s; describe(); invalidate(); }

    void warm(String s) { warm = s; describe(); invalidate(); }

    void tick() { describe(); invalidate(); }

    void arrive() {
        if (sweep != null) sweep.cancel();
        sweep = ValueAnimator.ofFloat(0, battery);
        sweep.setDuration(600);
        sweep.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() { @Override public void onAnimationUpdate(ValueAnimator a) { shown = Math.min((Float) a.getAnimatedValue(), battery); invalidate(); } });
        sweep.start();
    }

    private void describe() {
        setContentDescription("Open the clock app. " + DateFormat.getTimeFormat(getContext()).format(new Date()) + ", " + india + ", " + warm + ", battery " + battery + " percent" + (charging ? ", charging" : ""));
    }

    @Override protected void onDraw(Canvas c) {
        float x = getWidth() / 2f, y = getHeight() / 2f, r = Math.min(x, y) - 3 * getResources().getDisplayMetrics().density;
        if (r <= 0) return;
        float d = r / 113;                                                // everything grows and shrinks with the space there is
        Calendar now = Calendar.getInstance();
        int minute = now.get(Calendar.MINUTE);
        for (int i = 0; i < 60; i++) {
            boolean big = i % 5 == 0;
            double a = Math.PI * 2 * i / 60 - Math.PI / 2;
            float in = r - (big ? 9 : 5) * d;
            line.setStrokeWidth((big ? 2.2f : 1.4f) * d);
            line.setColor(i <= minute ? Theme.c(0xFF00D2FF) : Theme.c(0x3300D2FF));
            c.drawLine(x + (float) Math.cos(a) * in, y + (float) Math.sin(a) * in, x + (float) Math.cos(a) * r, y + (float) Math.sin(a) * r, line);
        }
        float arc = r - 20 * d;
        box.set(x - arc, y - arc, x + arc, y + arc);
        line.setStrokeWidth(6 * d);
        line.setColor(Theme.c(0x1F00D2FF));
        c.drawOval(box, line);
        line.setColor(charging ? 0xFF00FF6A : battery <= 20 ? 0xFFFFC247 : Theme.c(0xFF1FB6E0));
        if (shown > 0) c.drawArc(box, -90, 3.6f * shown, false, line);

        String time = DateFormat.getTimeFormat(getContext()).format(now.getTime()), date = new SimpleDateFormat("EEEE d MMMM", Locale.getDefault()).format(now.getTime());
        String[] words = { india, warm, time, date, battery + "%" };
        float[] size = { .108f, .108f, .56f, .108f, .092f }, down = { -.58f, -.42f, .175f, .41f, .60f };     // all as parts of the ring, so the gaps stay even at any size
        int[] shade = { Theme.c(0xFFE6F1F5), Theme.c(0xFFE6F1F5), Theme.c(0xFFE6F1F5), Theme.c(0xFFB9CBD4), Theme.c(0xFF8FA6B2) };
        float small = arc * size[3];                                      // India, the weather and the date share one size, whichever needs the least
        for (int pass = 0; pass < 2; pass++) for (int i = 0; i < words.length; i++) {
            boolean shared = i != 2 && i != 4;
            if (pass == 0 && !shared) continue;
            text.setTypeface(i == 2 ? Typeface.create("sans-serif-light", Typeface.NORMAL) : Typeface.DEFAULT);
            text.setColor(shade[i]);
            text.setTextSize(shared ? small : arc * size[i]);
            float edge = Math.max(Math.abs(down[i]), Math.abs(down[i] - size[i] * .72f)), room = 2 * arc * (float) Math.sqrt(1 - edge * edge) - arc * .22f, w = text.measureText(words[i]);
            if (w > room) text.setTextSize(text.getTextSize() * room / w);
            if (pass == 0) small = Math.min(small, text.getTextSize());
            else c.drawText(words[i], x, y + arc * down[i], text);
        }
    }
}
