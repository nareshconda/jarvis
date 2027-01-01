package io.github.nareshconda.jarvis;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.view.View;
import android.view.ViewGroup;
import java.util.Map;

/** A page where everything stays in the square you put it, with gaps wherever you like. */
final class Grid extends ViewGroup {
    /** Where something is, and how many squares it takes up. */
    static final class Spot extends LayoutParams {
        final int at, w, h;
        Spot(int at, int w, int h) { super(-1, -1); this.at = at; this.w = w; this.h = h; }
    }

    final int columns;
    /** The first page: it grows upwards from the bottom, only as high as it needs to be, and the clock gets the rest. */
    private final boolean low;
    private int rows, cellW, cellH, top;
    private boolean wide;
    private View lifted;
    /** What had to step aside for the thing being held, and where to. */
    private Map<Shelf.Item, Integer> aside;
    private int ghost = -1, ghostW, ghostH;
    private boolean bad;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG), line = new Paint(Paint.ANTI_ALIAS_FLAG), dot = new Paint(Paint.ANTI_ALIAS_FLAG);

    Grid(Context c, int columns, boolean low) {
        super(c);
        this.columns = columns;
        this.low = low;
        rows = low ? 4 : 6;
        line.setStyle(Paint.Style.STROKE);
        line.setStrokeWidth(Ui.dp(c, 2));
        dot.setColor(Theme.c(0x597FE8FF));
        setWillNotDraw(false);
        setClipChildren(false);
    }

    private static Spot spot(View v) { return (Spot) v.getLayoutParams(); }
    int rows() { return rows; }
    int cellW() { return cellW; }
    int cellH() { return cellH > 0 ? cellH : Ui.dp(getContext(), 82); }

    @Override protected void onMeasure(int w, int h) {
        int width = MeasureSpec.getSize(w), tall = 0, need = 0, first = Integer.MAX_VALUE;
        cellW = width / columns;
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            Spot s = spot(c);
            need = Math.max(need, s.at / columns + s.h);
            first = Math.min(first, s.at / columns);
            if (s.w * s.h > 1 || c instanceof Widgets.Held) continue;
            c.measure(MeasureSpec.makeMeasureSpec(cellW, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            tall = Math.max(tall, c.getMeasuredHeight());
        }
        if (tall == 0) tall = Ui.dp(getContext(), 82);
        if (low) {
            cellH = tall;
            top = wide ? 0 : Math.min(rows, first);
            setMeasuredDimension(width, (rows - top) * cellH);
        } else {
            int room = MeasureSpec.getSize(h);
            rows = Math.max(need, Math.max(4, Math.min(10, room / tall)));       // never fewer than what's already on the page
            cellH = room / rows;
            top = 0;
            setMeasuredDimension(width, room);
        }
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            Spot s = spot(c);
            c.measure(MeasureSpec.makeMeasureSpec(s.w * cellW, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(s.h * cellH, MeasureSpec.EXACTLY));
        }
    }

    int left(int at) { return at % columns * cellW; }
    int top(int at) { return (at / columns - top) * cellH; }

    @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            Spot s = spot(c);
            c.layout(left(s.at), top(s.at), left(s.at) + s.w * cellW, top(s.at) + s.h * cellH);
        }
    }

    /** Shows every row there is, so there's somewhere to drop things. */
    void widen(boolean on) { if (wide == on) return; wide = on; requestLayout(); invalidate(); }

    private int now(View v) { Integer a = aside == null ? null : aside.get(v.getTag()); return a == null ? spot(v).at : a; }

    /** What is showing at a point just now. */
    View showing(float x, float y) {
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            int at = now(c);
            if (c != lifted && x >= left(at) && y >= top(at) && x < left(at) + spot(c).w * cellW && y < top(at) + spot(c).h * cellH) return c;
        }
        return null;
    }

    /** How far a point is from the middle of an icon. */
    float off(View v, float x, float y) { return (float) Math.hypot(x - left(now(v)) - cellW / 2f, y - top(now(v)) - Ui.dp(getContext(), 33)); }

    /** The square something of this size would land in when its middle is held here. */
    int square(float x, float y, int w, int h) {
        int c = Math.round((x - w * cellW / 2f) / cellW), r = Math.round((y - h * cellH() / 2f) / cellH()) + top;
        return Math.max(0, Math.min(columns - w, c)) + Math.max(0, Math.min(rows - h, r)) * columns;
    }

    void lift(View v) { lifted = v; v.setVisibility(INVISIBLE); }

    /** Marks where it would land, and lets others step aside. With "bad" it can't go there. */
    void mark(int at, int w, int h, Map<Shelf.Item, Integer> others, boolean bad) {
        ghost = at;
        ghostW = w;
        ghostH = h;
        this.bad = bad;
        aside = others;
        move(150);
        invalidate();
    }

    int marked() { return ghost; }

    private void move(long time) {
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            float x = left(now(c)) - left(spot(c).at), y = top(now(c)) - top(spot(c).at);
            c.animate().cancel();
            if (time == 0) { c.setTranslationX(x); c.setTranslationY(y); } else c.animate().translationX(x).translationY(y).setDuration(time).start();
        }
    }

    void clear() { if (ghost < 0 && aside == null) return; ghost = -1; aside = null; move(150); invalidate(); }

    /** Puts everything back as it was. */
    void settle() {
        if (lifted != null) lifted.setVisibility(VISIBLE);
        lifted = null;
        ghost = -1;
        aside = null;
        move(0);
        widen(false);
        invalidate();
    }

    @Override protected void onDraw(Canvas c) {
        if (!wide) return;
        float r = Ui.dp(getContext(), 1);
        for (int y = 1; y < rows - top; y++) for (int x = 1; x < columns; x++) c.drawCircle(x * cellW, y * cellH, r * 1.4f, dot);
        if (ghost < 0) return;
        float in = Ui.dp(getContext(), 4), round = Ui.dp(getContext(), 18);
        RectF f = new RectF(left(ghost) + in, top(ghost) + in, left(ghost) + ghostW * cellW - in, top(ghost) + ghostH * cellH - in);
        fill.setColor(bad ? 0x33FF5C5C : Theme.c(0x2600D2FF));
        line.setColor(bad ? 0xCCFF5C5C : Theme.c(0xCC00D2FF));
        c.drawRoundRect(f, round, round, fill);
        c.drawRoundRect(f, round, round, line);
    }
}
