package io.github.nareshconda.jarvis;

import android.content.Context;
import android.view.View;
import android.view.ViewGroup;

/** Rows of icons and widgets that make room while something is being dragged over them. */
final class Panel extends ViewGroup {
    /** How many squares something takes up. */
    static final class Size extends LayoutParams {
        final int w, h;
        Size(int w, int h) { super(-1, -1); this.w = w; this.h = h; }
    }

    final int columns;
    private int cellW, cellH, gap = -1, gapW = 1, gapH = 1, rows;
    /** The one being dragged, if it came from here. */
    private View lifted;
    /** The squares things rest in, and the ones they are in while something is held over them. */
    private int[] rest = { 0 }, now = { 0 };
    private int gapAt = -1;

    Panel(Context c, int columns) { super(c); this.columns = columns; }

    private static int wide(View v) { return v.getLayoutParams() instanceof Size ? ((Size) v.getLayoutParams()).w : 1; }
    private static int high(View v) { return v.getLayoutParams() instanceof Size ? ((Size) v.getLayoutParams()).h : 1; }

    int cellW() { return cellW; }
    int cellH() { return cellH > 0 ? cellH : Ui.dp(getContext(), 86); }

    /** Works out both sets of squares. */
    private void plan() {
        int n = getChildCount();
        int[] w = new int[n], h = new int[n];
        for (int i = 0; i < n; i++) { w[i] = wide(getChildAt(i)); h[i] = high(getChildAt(i)); }
        rest = Shelf.pack(w, h, columns);
        rows = rest[n];
        now = new int[n];
        gapAt = -1;
        if (lifted == null && gap < 0) { System.arraycopy(rest, 0, now, 0, n); return; }
        int m = others() + (gap >= 0 ? 1 : 0), k = 0, seen = 0;
        int[] ow = new int[m], oh = new int[m], who = new int[m];
        for (int i = 0; i <= n; i++) {
            if (seen == gap && k == gap) { ow[k] = gapW; oh[k] = gapH; who[k++] = -1; }
            if (i == n) break;
            if (getChildAt(i) == lifted) continue;
            ow[k] = w[i];
            oh[k] = h[i];
            who[k++] = i;
            seen++;
        }
        int[] at = Shelf.pack(ow, oh, columns);
        for (int i = 0; i < m; i++) if (who[i] < 0) gapAt = at[i]; else now[who[i]] = at[i];
        rows = Math.max(rows, at[m]);
    }

    @Override protected void onMeasure(int w, int h) {
        int width = MeasureSpec.getSize(w);
        cellW = width / columns;
        cellH = 0;
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            if (c.getLayoutParams() instanceof Size) continue;
            c.measure(MeasureSpec.makeMeasureSpec(cellW, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            cellH = Math.max(cellH, c.getMeasuredHeight());
        }
        if (cellH == 0) cellH = Ui.dp(getContext(), 86);
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            if (c.getLayoutParams() instanceof Size) c.measure(MeasureSpec.makeMeasureSpec(wide(c) * cellW, MeasureSpec.EXACTLY), MeasureSpec.makeMeasureSpec(high(c) * cellH, MeasureSpec.EXACTLY));
        }
        plan();
        setMeasuredDimension(width, MeasureSpec.getMode(h) == MeasureSpec.EXACTLY ? MeasureSpec.getSize(h) : rows * cellH);
    }

    @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            int x = rest[i] % columns * cellW, y = rest[i] / columns * cellH;
            c.layout(x, y, x + wide(c) * cellW, y + high(c) * cellH);
        }
    }

    /** Everything that can be moved, without the lifted one. */
    int others() { return getChildCount() - (lifted != null ? 1 : 0); }

    /** The n-th of those. */
    View other(int n) {
        for (int i = 0; i < getChildCount(); i++) { View c = getChildAt(i); if (c == lifted) continue; if (n-- == 0) return c; }
        return null;
    }

    int gap() { return gap; }

    private boolean in(int square, int w, int h, float x, float y) {
        float left = square % columns * cellW, top = square / columns * cellH;
        return x >= left && y >= top && x < left + w * cellW && y < top + h * cellH;
    }

    /** What is showing at a point just now. */
    View showing(float x, float y) {
        if (now.length != getChildCount()) return null;
        for (int i = 0; i < getChildCount(); i++) { View c = getChildAt(i); if (c != lifted && in(now[i], wide(c), high(c), x, y)) return c; }
        return null;
    }

    /** How far a point is from the middle of an icon. */
    float off(View v, float x, float y) {
        int square = now[indexOfChild(v)];
        float dx = x - (square % columns + 0.5f) * cellW, dy = y - square / columns * cellH - Ui.dp(getContext(), 33);            // both kinds of tile have their icon there
        return (float) Math.sqrt(dx * dx + dy * dy);
    }

    /** Where something held at this point would go: how many of the others would come before it. */
    int place(float x, float y) {
        if (gap >= 0 && gapAt >= 0 && in(gapAt, gapW, gapH, x, y)) return gap;
        View v = showing(x, y);
        if (v == null) return others();
        int before = 0;
        for (int i = 0; i < getChildCount() && getChildAt(i) != v; i++) if (getChildAt(i) != lifted) before++;
        return before + (x > (now[indexOfChild(v)] % columns + wide(v) / 2f) * cellW ? 1 : 0);
    }

    /** The size of what is being held over this page. */
    void holding(int w, int h) { gapW = Math.min(columns, w); gapH = h; }

    /** Picks something up. Its own place is the first gap. */
    void lift(View v) { lifted = v; gapW = wide(v); gapH = high(v); gap = indexOfChild(v); v.setVisibility(INVISIBLE); plan(); }

    void open(int at) {
        if (at == gap) return;
        gap = at;
        int had = rows;
        plan();
        if (rows != had) requestLayout();
        for (int i = 0; i < getChildCount(); i++) {
            View c = getChildAt(i);
            if (c != lifted) c.animate().translationX((now[i] % columns - rest[i] % columns) * cellW).translationY((now[i] / columns - rest[i] / columns) * cellH).setDuration(150).start();
        }
    }

    /** Puts everything back as it was. */
    void settle() {
        if (lifted != null) lifted.setVisibility(VISIBLE);
        lifted = null;
        boolean had = gap >= 0;
        gap = -1;
        gapW = gapH = 1;
        plan();
        for (int i = 0; i < getChildCount(); i++) { View c = getChildAt(i); c.animate().cancel(); c.setTranslationX(0); c.setTranslationY(0); }
        if (had) requestLayout();
    }
}
