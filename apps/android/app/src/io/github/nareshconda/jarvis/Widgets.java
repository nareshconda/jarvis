package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.appwidget.AppWidgetHost;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.util.SizeF;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;

/** Other apps' widgets: asking Android for them, showing them and letting them go. */
final class Widgets {
    interface Ready { void add(int id, AppWidgetProviderInfo info); }

    static final int BIND = 41, CONFIGURE = 42;
    private static final int HOST = 77;
    private final Activity act;
    private final AppWidgetHost host;
    private final AppWidgetManager manager;
    /** Kept between redraws, so a widget isn't rebuilt every time an icon moves. */
    private final Map<Integer, Held> views = new HashMap<Integer, Held>();
    private int waiting;
    private AppWidgetProviderInfo waitingFor;
    /** The finger is on something in a widget that moves up and down itself. */
    Pager pager;
    Ready ready;
    Runnable changed;

    Widgets(Activity act) {
        this.act = act;
        manager = AppWidgetManager.getInstance(act);
        host = new AppWidgetHost(act.getApplicationContext(), HOST) {
            @Override protected AppWidgetHostView onCreateView(Context c, int id, AppWidgetProviderInfo info) { return new Held(c); }
            @Override protected void onProvidersChanged() { if (changed != null) changed.run(); }
        };
    }

    void start() { try { host.startListening(); } catch (RuntimeException e) { Log.w("JarvisDuplex", "Widgets can't update", e); } }
    void stop() { try { host.stopListening(); } catch (RuntimeException ignored) { } }

    /** The widget with this number, or null if its app is gone. */
    Held view(int id) {
        Held v = views.get(id);
        if (v != null) { if (v.getParent() != null) ((ViewGroup) v.getParent()).removeView(v); return v; }
        AppWidgetProviderInfo info = manager.getAppWidgetInfo(id);
        if (info == null) return null;
        try { v = (Held) host.createView(act, id, info); } catch (RuntimeException e) { Log.w("JarvisDuplex", "A widget couldn't be shown", e); return null; }
        v.owner = this;
        int gap = Ui.dp(act, 5);
        v.setPadding(gap, gap, gap, gap);
        views.put(id, v);
        return v;
    }

    void remove(int id) { views.remove(id); host.deleteAppWidgetId(id); }

    /** Lets go of numbers that no page uses, left over from adding a widget halfway. */
    void tidy(Set<Integer> used) {
        for (int id : host.getAppWidgetIds()) if (!used.contains(id) && id != waiting) remove(id);
    }

    boolean canChange(int id) {
        AppWidgetProviderInfo i = manager.getAppWidgetInfo(id);
        return i != null && i.configure != null && (number(i, "widgetFeatures") & 1) != 0;
    }

    void change(int id) { try { host.startAppWidgetConfigureActivityForResult(act, id, 0, 0, null); } catch (RuntimeException e) { Toast.makeText(act, "This widget has no settings to open", Toast.LENGTH_SHORT).show(); } }

    // ---- adding one ----

    void add(AppWidgetProviderInfo info) {
        forget();
        waiting = host.allocateAppWidgetId();
        waitingFor = info;
        if (manager.bindAppWidgetIdIfAllowed(waiting, info.getProfile(), info.provider, null)) { configure(); return; }
        try {                                                             // Android asks once whether this home screen may show widgets
            act.startActivityForResult(new Intent(AppWidgetManager.ACTION_APPWIDGET_BIND).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, waiting)
                    .putExtra(AppWidgetManager.EXTRA_APPWIDGET_PROVIDER, info.provider).putExtra(AppWidgetManager.EXTRA_APPWIDGET_PROVIDER_PROFILE, info.getProfile()), BIND);
        } catch (RuntimeException e) { forget(); Toast.makeText(act, "Android wouldn't allow this widget", Toast.LENGTH_LONG).show(); }
    }

    private void configure() {
        boolean optional = (number(waitingFor, "widgetFeatures") & 5) == 5;                    // it can be set up later instead
        if (waitingFor.configure == null || optional) { done(); return; }
        try { host.startAppWidgetConfigureActivityForResult(act, waiting, 0, CONFIGURE, null); } catch (RuntimeException e) { done(); }
    }

    private void done() {
        int id = waiting;
        AppWidgetProviderInfo info = waitingFor;
        waiting = 0;
        waitingFor = null;
        ready.add(id, info);
    }

    private void forget() { if (waiting != 0) remove(waiting); waiting = 0; waitingFor = null; }

    void result(int code, int result) {
        if (code != BIND && code != CONFIGURE || waiting == 0) return;
        if (result != Activity.RESULT_OK) { forget(); return; }
        if (code == BIND) configure(); else done();
    }

    /** One that another app put forward itself. It takes a number of ours. */
    int number() { return host.allocateAppWidgetId(); }
    static int freshNumber(Context c) { return new AppWidgetHost(c.getApplicationContext(), HOST).allocateAppWidgetId(); }

    /** Fields that came after Android 10. */
    static int number(AppWidgetProviderInfo i, String field) {
        try { return AppWidgetProviderInfo.class.getField(field).getInt(i); } catch (Exception olderAndroid) { return 0; }
    }

    /** How many squares a widget would like. */
    static int[] squares(AppWidgetProviderInfo i, float cellW, float cellH, int most) {
        int w = number(i, "targetCellWidth"), h = number(i, "targetCellHeight");
        if (w <= 0) w = (int) Math.ceil(i.minWidth / cellW - 0.15f);
        if (h <= 0) h = (int) Math.ceil(i.minHeight / cellH - 0.15f);
        return new int[] { Math.max(1, Math.min(Desk.COLUMNS, w)), Math.max(1, Math.min(most, h)) };
    }

    // ---- showing one ----

    /** A widget that can be held and dragged, although its own buttons take the touches. */
    static final class Held extends AppWidgetHostView {
        Widgets owner;
        private float x0, y0;
        private boolean held;
        private final int slop;
        private int toldW, toldH;

        Held(Context c) { super(c); slop = ViewConfiguration.get(c).getScaledTouchSlop(); }

        private final Runnable hold = new Runnable() {
            @Override public void run() { held = performLongClick(); if (held) performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); }
        };

        private void watch(MotionEvent e) {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    x0 = e.getX();
                    y0 = e.getY();
                    held = false;
                    removeCallbacks(hold);
                    postDelayed(hold, ViewConfiguration.getLongPressTimeout());
                    if (owner != null && owner.pager != null) owner.pager.still = scrolls(this, x0, y0);
                    break;
                case MotionEvent.ACTION_MOVE: if (Math.hypot(e.getX() - x0, e.getY() - y0) > slop) removeCallbacks(hold); break;
                default: removeCallbacks(hold);
            }
        }

        private static boolean scrolls(View v, float x, float y) {
            if (v.canScrollVertically(1) || v.canScrollVertically(-1)) return true;
            if (!(v instanceof ViewGroup)) return false;
            ViewGroup g = (ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) {
                View c = g.getChildAt(i);
                float cx = x + g.getScrollX() - c.getLeft(), cy = y + g.getScrollY() - c.getTop();
                if (c.getVisibility() == VISIBLE && cx >= 0 && cy >= 0 && cx < c.getWidth() && cy < c.getHeight() && scrolls(c, cx, cy)) return true;
            }
            return false;
        }

        @Override public boolean onInterceptTouchEvent(MotionEvent e) { watch(e); return held; }
        @Override public boolean onTouchEvent(MotionEvent e) { if (e.getActionMasked() != MotionEvent.ACTION_DOWN) watch(e); return true; }
        @Override protected void onDetachedFromWindow() { super.onDetachedFromWindow(); removeCallbacks(hold); }

        /** Tells the widget's app how much room it has, so it can choose its layout. */
        @Override protected void onSizeChanged(int w, int h, int ow, int oh) {
            super.onSizeChanged(w, h, ow, oh);
            float d = getResources().getDisplayMetrics().density;
            final int dw = Math.round((w - getPaddingLeft() - getPaddingRight()) / d), dh = Math.round((h - getPaddingTop() - getPaddingBottom()) / d);
            if (dw <= 0 || dh <= 0 || dw == toldW && dh == toldH) return;
            toldW = dw;
            toldH = dh;
            post(new Runnable() {
                @SuppressWarnings({ "unchecked", "rawtypes" }) @Override public void run() {
                    Bundle b = new Bundle();
                    if (Build.VERSION.SDK_INT >= 31) { ArrayList l = new ArrayList(); l.add(new SizeF(dw, dh)); b.putParcelableArrayList("appWidgetSizes", l); }
                    try { updateAppWidgetSize(b, dw, dh, dw, dh); } catch (RuntimeException ignored) { }
                }
            });
        }
    }
}
