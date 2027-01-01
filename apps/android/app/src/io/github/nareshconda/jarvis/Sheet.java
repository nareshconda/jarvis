package io.github.nareshconda.jarvis;

import android.content.Context;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.widget.LinearLayout;

/** A full page that a swipe down puts away, unless its list still has something above to scroll to. */
final class Sheet extends LinearLayout {
    View list;
    Runnable close;
    private final int slop;
    private float x0, y0, from;
    private boolean top, pulling;
    private VelocityTracker speed;

    Sheet(Context c) { super(c); slop = ViewConfiguration.get(c).getScaledTouchSlop(); setOrientation(VERTICAL); setClickable(true); }

    /** The list asks for this as soon as it's touched. A pull down from its top is ours all the same. */
    @Override public void requestDisallowInterceptTouchEvent(boolean no) { }

    private void begin(MotionEvent e) {
        x0 = e.getX();
        y0 = e.getY();
        pulling = false;
        top = list == null || y0 < list.getTop() || !list.canScrollVertically(-1);
        if (speed != null) speed.recycle();
        speed = VelocityTracker.obtain();
    }

    @Override public boolean onInterceptTouchEvent(MotionEvent e) {
        if (e.getActionMasked() == MotionEvent.ACTION_DOWN) begin(e);
        else if (e.getActionMasked() == MotionEvent.ACTION_MOVE) pull(e);
        return pulling;
    }

    private void pull(MotionEvent e) {
        float dy = e.getY() - y0;
        if (!pulling && top && dy > slop && dy > Math.abs(e.getX() - x0) * 1.4f) { pulling = true; from = e.getRawY(); }
    }

    @Override public boolean onTouchEvent(MotionEvent e) {
        if (speed != null) { MotionEvent still = MotionEvent.obtain(e); still.setLocation(e.getRawX(), e.getRawY()); speed.addMovement(still); still.recycle(); }
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_MOVE:
                pull(e);
                if (pulling) { float d = Math.max(0, e.getRawY() - from); setTranslationY(d); setAlpha(1 - Math.min(0.6f, d / Math.max(1, getHeight()))); }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                if (pulling) {
                    float v = 0;
                    if (speed != null) { speed.computeCurrentVelocity(1000); v = speed.getYVelocity(); }
                    if (e.getActionMasked() == MotionEvent.ACTION_UP && (getTranslationY() > Ui.dp(getContext(), 110) || v > Ui.dp(getContext(), 700)) && close != null) close.run();
                    else animate().translationY(0).alpha(1).setDuration(150).start();
                }
                pulling = false;
                return true;
            default: return true;
        }
    }
}
