package io.github.nareshconda.jarvis;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.MotionEvent;
import android.view.View;
import java.util.ArrayList;
import java.util.List;

/** The frame around a widget. Pull a corner or a side, like cropping a photo. */
final class Crop extends View {
    interface Listener {
        /** The frame was pulled to here. Gives back where the widget really is now. */
        RectF pulled(RectF to);
        void done();
    }

    private final Listener listener;
    private RectF box;
    private final RectF held = new RectF();
    private int sides;                                                    // 1 left, 2 top, 4 right, 8 bottom
    private float x0, y0;
    private boolean outside;
    private final Paint shade = new Paint(), line = new Paint(Paint.ANTI_ALIAS_FLAG), corner = new Paint(Paint.ANTI_ALIAS_FLAG);

    Crop(Context c, RectF box, Listener listener) {
        super(c);
        this.box = box;
        this.listener = listener;
        shade.setColor(Theme.c(0x66040B10));
        line.setStyle(Paint.Style.STROKE);
        line.setColor(Theme.c(0xCC00D2FF));
        line.setStrokeWidth(dp(1.5f));
        corner.setStyle(Paint.Style.STROKE);
        corner.setColor(Theme.c(Ui.CYAN));
        corner.setStrokeWidth(dp(5));
        corner.setStrokeCap(Paint.Cap.ROUND);
        setContentDescription("Widget size. Drag a corner or a side");
    }

    private float dp(float v) { return v * getResources().getDisplayMetrics().density; }

    /** The widget moved for another reason. */
    void at(RectF to) { if (sides != 0 || to.equals(box)) return; box = to; edges(); invalidate(); }

    @Override protected void onSizeChanged(int w, int h, int ow, int oh) { super.onSizeChanged(w, h, ow, oh); edges(); }

    /** Pulling a handle at the side of the screen shouldn't count as the phone's Back swipe. */
    private void edges() {
        List<Rect> l = new ArrayList<Rect>();
        int s = Math.round(dp(32));
        for (float y : new float[] { box.top, box.centerY(), box.bottom }) for (float x : new float[] { box.left, box.right }) l.add(new Rect(Math.max(0, (int) x - s), Math.max(0, (int) y - s), Math.min(getWidth(), (int) x + s), (int) y + s));
        setSystemGestureExclusionRects(l);
    }

    @Override protected void onDraw(Canvas c) {
        RectF b = sides != 0 ? held : box;
        c.drawRect(0, 0, getWidth(), b.top, shade);
        c.drawRect(0, b.bottom, getWidth(), getHeight(), shade);
        c.drawRect(0, b.top, b.left, b.bottom, shade);
        c.drawRect(b.right, b.top, getWidth(), b.bottom, shade);
        c.drawRect(b, line);
        float l = Math.min(dp(20), Math.min(b.width(), b.height()) / 3), mx = b.centerX(), my = b.centerY();
        for (int i = 0; i < 4; i++) {                                    // corners
            float x = i % 2 == 0 ? b.left : b.right, y = i < 2 ? b.top : b.bottom;
            c.drawLine(x, y, x + (i % 2 == 0 ? l : -l), y, corner);
            c.drawLine(x, y, x, y + (i < 2 ? l : -l), corner);
        }
        float s = l / 1.6f;                                               // sides
        c.drawLine(mx - s, b.top, mx + s, b.top, corner);
        c.drawLine(mx - s, b.bottom, mx + s, b.bottom, corner);
        c.drawLine(b.left, my - s, b.left, my + s, corner);
        c.drawLine(b.right, my - s, b.right, my + s, corner);
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        float x = e.getX(), y = e.getY(), near = dp(30);
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                x0 = x;
                y0 = y;
                held.set(box);
                outside = x < box.left - near || x > box.right + near || y < box.top - near || y > box.bottom + near;
                sides = 0;
                if (outside) return true;
                float nl = Math.abs(x - box.left), nr = Math.abs(x - box.right), nt = Math.abs(y - box.top), nb = Math.abs(y - box.bottom);
                if (Math.min(nl, nr) < near) sides |= nl < nr ? 1 : 4;
                if (Math.min(nt, nb) < near) sides |= nt < nb ? 2 : 8;
                return true;
            case MotionEvent.ACTION_MOVE:
                if (sides == 0) return true;
                float least = dp(36);
                held.set(box);
                if ((sides & 1) != 0) held.left = Math.max(0, Math.min(x, held.right - least));
                if ((sides & 4) != 0) held.right = Math.min(getWidth(), Math.max(x, held.left + least));
                if ((sides & 2) != 0) held.top = Math.max(0, Math.min(y, held.bottom - least));
                if ((sides & 8) != 0) held.bottom = Math.min(getHeight(), Math.max(y, held.top + least));
                RectF now = listener.pulled(held);
                if ((sides & 5) == 0) { held.left = now.left; held.right = now.right; }
                if ((sides & 10) == 0) { held.top = now.top; held.bottom = now.bottom; }
                box = now;
                invalidate();
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (outside && Math.hypot(x - x0, y - y0) < dp(12)) listener.done();
                sides = 0;
                edges();
                invalidate();
                return true;
            default: return true;
        }
    }
}
