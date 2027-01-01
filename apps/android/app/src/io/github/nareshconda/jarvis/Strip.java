package io.github.nareshconda.jarvis;

import android.content.Context;
import android.view.MotionEvent;
import android.view.ViewConfiguration;
import android.widget.LinearLayout;

/** The page names and the shared row. Swipe up on either for all apps. Slide along the names to run through the pages. */
final class Strip extends LinearLayout {
    interface Listener { void up(); void slide(float pages, boolean done); }

    Listener listener;
    /** The part you can slide along. */
    LinearLayout names;
    private final int slop;
    private float x0, y0;
    private boolean sliding, up;

    Strip(Context c) { super(c); slop = ViewConfiguration.get(c).getScaledTouchSlop(); setOrientation(VERTICAL); }

    @Override public boolean onInterceptTouchEvent(MotionEvent e) {
        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) { x0 = e.getX(); y0 = e.getY(); sliding = up = false; }
        else if (e.getActionMasked() == MotionEvent.ACTION_MOVE) decide(e);
        return sliding || up;
    }

    private void decide(MotionEvent e) {
        if (sliding || up || listener == null) return;
        float dx = Math.abs(e.getX() - x0), dy = y0 - e.getY();
        if (names != null && y0 < names.getBottom() && dx > slop && dx > Math.abs(dy)) { sliding = true; x0 = e.getX(); }
        else if (dy > slop * 2 && dy > dx * 1.3f) { up = true; listener.up(); }
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        int a = e.getActionMasked();
        if (a == MotionEvent.ACTION_MOVE) decide(e);
        if (sliding && listener != null) {
            boolean done = a == MotionEvent.ACTION_UP || a == MotionEvent.ACTION_CANCEL;
            listener.slide((e.getX() - x0) / Ui.dp(getContext(), 42), done);
            if (done) sliding = false;
        }
        return true;
    }
}
