package io.github.nareshconda.jarvis;

import android.content.Context;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.OverScroller;

/** Full-width pages side by side. Leaves sideways movement to a page that needs it, such as a brightness slider. */
final class Pager extends ViewGroup {
    interface Listener { void page(int index); void up(); void down(); }

    private final OverScroller scroller;
    private final int slop, fling;
    private VelocityTracker speed;
    private float x0, y0, last;
    private int page, startScroll;
    private boolean sideways, vertical, told;
    /** The page said the finger is on something that moves sideways itself. */
    boolean hold;
    /** A widget under the finger scrolls up and down itself. */
    boolean still;
    Listener listener;
    /** How many of the first pages are our own, where swiping up and down means something too. */
    int own = 1;
    /** How many of those can be swiped up and down. */
    int flat = 1;

    Pager(Context c) {
        super(c);
        scroller = new OverScroller(c);
        slop = ViewConfiguration.get(c).getScaledTouchSlop();
        fling = Ui.dp(c, 420);
        setClipToPadding(false);
    }

    int page() { return page; }

    @Override protected void onMeasure(int w, int h) {
        setMeasuredDimension(MeasureSpec.getSize(w), MeasureSpec.getSize(h));
        int cw = MeasureSpec.makeMeasureSpec(getMeasuredWidth(), MeasureSpec.EXACTLY), ch = MeasureSpec.makeMeasureSpec(getMeasuredHeight(), MeasureSpec.EXACTLY);
        for (int i = 0; i < getChildCount(); i++) getChildAt(i).measure(cw, ch);
    }

    @Override protected void onLayout(boolean changed, int l, int t, int r, int b) {
        int w = r - l;
        for (int i = 0; i < getChildCount(); i++) getChildAt(i).layout(i * w, 0, (i + 1) * w, b - t);
        if (changed && scroller.isFinished()) scrollTo(page * w, 0);
    }

    void go(int to, boolean smooth) {
        to = Math.max(0, Math.min(getChildCount() - 1, to));
        boolean moved = to != page;
        page = to;
        scroller.abortAnimation();
        int target = to * getWidth();
        if (smooth && getWidth() > 0) { scroller.startScroll(getScrollX(), 0, target - getScrollX(), 0, 260); postInvalidateOnAnimation(); }
        else scrollTo(target, 0);
        if (moved && listener != null) listener.page(to);
    }

    /** Shows a place in between pages, without settling on one. */
    void peek(float at) { scroller.abortAnimation(); scrollTo(Math.round(Math.max(0, Math.min(getChildCount() - 1, at)) * getWidth()), 0); }

    @Override public void computeScroll() { if (scroller.computeScrollOffset()) { scrollTo(scroller.getCurrX(), 0); postInvalidateOnAnimation(); } }

    private void begin(MotionEvent e) {
        x0 = last = e.getX();
        y0 = e.getY();
        sideways = vertical = told = hold = still = false;
        if (speed != null) speed.recycle();
        speed = VelocityTracker.obtain();
        speed.addMovement(e);
        if (!scroller.isFinished()) { scroller.abortAnimation(); sideways = true; }     // caught in mid-slide
        startScroll = getScrollX();
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent e) {
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: begin(e); return sideways;
            case MotionEvent.ACTION_POINTER_DOWN: hold = true; return false;             // pinching
            case MotionEvent.ACTION_MOVE:
                if (speed != null) speed.addMovement(e);
                return decide(e);
            default: return false;
        }
    }

    private boolean decide(MotionEvent e) {
        if (sideways || vertical) return true;
        if (hold) return false;
        float dx = Math.abs(e.getX() - x0), dy = Math.abs(e.getY() - y0);
        if (dx > slop * (page < own ? 1.2f : 2.2f) && dx > dy * 1.8f) { sideways = true; last = e.getX(); startScroll = getScrollX(); x0 = last; return true; }
        if (page < flat && !still && dy > slop * 2 && dy > dx * 1.5f) { vertical = true; return true; }
        return false;
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        if (speed != null) speed.addMovement(e);
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: return true;
            case MotionEvent.ACTION_MOVE:
                if (!decide(e)) return true;
                if (vertical) {
                    float dy = e.getY() - y0;
                    if (!told && Math.abs(dy) > slop * 5 && listener != null) { told = true; if (dy < 0) listener.up(); else listener.down(); }
                    return true;
                }
                int max = (getChildCount() - 1) * getWidth(), to = Math.round(startScroll + x0 - e.getX());
                if (to < 0) to /= 3; else if (to > max) to = max + (to - max) / 3;
                scrollTo(to, 0);
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (sideways) {
                    float v = 0;
                    if (speed != null) { speed.computeCurrentVelocity(1000); v = speed.getXVelocity(); }
                    int w = Math.max(1, getWidth()), near = Math.round(getScrollX() / (float) w);
                    if (e.getActionMasked() == MotionEvent.ACTION_UP && Math.abs(v) > fling) near = v < 0 ? (int) Math.floor(getScrollX() / (float) w) + 1 : (int) Math.ceil(getScrollX() / (float) w) - 1;
                    go(Math.max(page - 1, Math.min(page + 1, near)), true);
                }
                sideways = vertical = false;
                if (speed != null) { speed.recycle(); speed = null; }
                return true;
            default: return true;
        }
    }
}
