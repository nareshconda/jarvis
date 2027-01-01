package io.github.nareshconda.jarvis;

import android.Manifest;
import android.app.AlertDialog;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.LauncherApps;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.graphics.drawable.GradientDrawable;
import android.graphics.Rect;
import android.os.BatteryManager;
import android.os.Bundle;
import android.os.UserHandle;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.BaseAdapter;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.GridView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/** The Jarvis home screen: clock, ask bar and shortcuts first, then the chat and your dashboards as pages to swipe to. */
public class HomeActivity extends HomeHost implements Desk.Host {
    private static final int COLUMNS = Desk.COLUMNS, KEEP = 3;
    static final String WIDGET = "io.github.nareshconda.jarvis.WIDGET";
    private Prefs prefs;
    private FrameLayout root;
    private Pager pager;
    private RingView ring;
    private LinearLayout dots, lights;
    private View bottom, rest;
    private EditText ask;
    private TodayView today;
    private float slideFrom = -1;
    private TextView voice;
    private final List<TextView> lamps = new ArrayList<TextView>();
    private Status status;
    private Desk desk;
    private Widgets widgets;
    /** The swipe order: our own pages of apps and widgets, then Today at this place, then the web pages. */
    private int todayAt;
    private final List<WebPage> pages = new ArrayList<WebPage>();
    private List<Apps.App> all = new ArrayList<Apps.App>();
    private String built = "";
    private int hue = -1, strength;
    private boolean started, listening;
    // the drawer, which is also the search
    private Sheet drawer;
    private EditText search;
    private final List<Apps.App> found = new ArrayList<Apps.App>();
    private BaseAdapter cells;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = new Prefs(this);
        root = new FrameLayout(this);
        root.setFitsSystemWindows(true);
        root.setBackgroundColor(Theme.c(Ui.BG));
        setContentView(root);
        status = new Status(this, prefs, new Status.Shown() { @Override public void status(List<Device> devices, Boolean[] on, String warmth) { light(devices, on, warmth); } });
        root.getViewTreeObserver().addOnGlobalLayoutListener(new ViewTreeObserver.OnGlobalLayoutListener() {
            @Override public void onGlobalLayout() {                      // no room for the bottom row while the keyboard is up
                Rect r = new Rect();
                root.getWindowVisibleDisplayFrame(r);
                int want = root.getRootView().getHeight() - r.bottom > dp(160) ? View.GONE : View.VISIBLE;
                if (bottom != null && bottom.getVisibility() != want) { bottom.setVisibility(want); dots.setVisibility(want); }
            }
        });
        widgets = new Widgets(this);
        widgets.ready = new Widgets.Ready() { @Override public void add(int id, AppWidgetProviderInfo info) { desk.addWidget(id, info); } };
        widgets.changed = new Runnable() { @Override public void run() { reload(); } };
        Badges.changed = badges;
        build();
        pinned(getIntent());
        IntentFilter f = new IntentFilter(Intent.ACTION_TIME_TICK);
        f.addAction(Intent.ACTION_TIME_CHANGED);
        f.addAction(Intent.ACTION_TIMEZONE_CHANGED);
        f.addAction(Intent.ACTION_BATTERY_CHANGED);
        registerReceiver(clock, f);
        ((LauncherApps) getSystemService(LAUNCHER_APPS_SERVICE)).registerCallback(changes);
        reload();
    }

    @Override protected void onStart() {
        super.onStart();
        started = true;
        if (!signature().equals(built)) build();
        widgets.start();
        root.removeCallbacks(letGo);
        if (!prefs.arrivals().isEmpty()) reload();
        ring.arrive();
        abroad();
        voice();
        root.postDelayed(voiceSoon, 1200);                               // it may only just be starting
        root.post(poll);
        WebPage p = current();
        if (p != null) p.show();
        if (prefs.wake() && !WakeService.alive && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) WakeService.start(this);
    }

    @Override protected void onStop() {
        super.onStop();
        started = false;
        widgets.stop();
        root.removeCallbacks(poll);
        for (WebPage p : pages) p.hide();
        root.postDelayed(letGo, 300000);
    }

    @Override protected void onDestroy() {
        if (Badges.changed == badges) Badges.changed = null;
        try { unregisterReceiver(clock); } catch (RuntimeException ignored) { }
        ((LauncherApps) getSystemService(LAUNCHER_APPS_SERVICE)).unregisterCallback(changes);
        for (WebPage p : pages) p.drop();
        super.onDestroy();
    }

    /** The Home button while already here. */
    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (Hands.BACK.equals(i.getAction())) return;
        closeDrawer();
        desk.shut();
        desk.uncrop();
        if (pinned(i)) return;
        pager.go(0, started);
    }

    /** Another app offered a widget, and you said yes. */
    private boolean pinned(Intent i) {
        int id = i != null && WIDGET.equals(i.getAction()) ? i.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0) : 0;
        AppWidgetProviderInfo info = id == 0 ? null : AppWidgetManager.getInstance(this).getAppWidgetInfo(id);
        if (info == null) return false;
        i.setAction(Intent.ACTION_MAIN);                                  // only once
        desk.addWidget(id, info);
        return true;
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code == Live.PICK) { if (result == RESULT_OK && data != null && data.getData() != null) { seen(); Live.picked(this, data.getData()); } }
        else if (code == Widgets.BIND || code == Widgets.CONFIGURE) widgets.result(code, result); else super.onActivityResult(code, result, data);
    }

    private final Runnable badges = new Runnable() { @Override public void run() { desk.count(); if (cells != null) cells.notifyDataSetChanged(); } };

    @Override public void onBackPressed() {
        if (drawer.getVisibility() == View.VISIBLE) { closeDrawer(); pager.go(0, false); return; }
        if (desk.cropping()) { desk.uncrop(); return; }
        if (desk.folderOpen()) { desk.shut(); return; }
        WebPage p = current();
        if (p != null && p.back()) return;
        if (pager.page() == 0 && !isHome()) { moveTaskToBack(true); return; }
        pager.go(0, true);                                                // a home screen never closes
    }

    /** Whether this is what the phone's Home button opens. */
    private boolean isHome() {
        ResolveInfo r = getPackageManager().resolveActivity(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), PackageManager.MATCH_DEFAULT_ONLY);
        return r != null && r.activityInfo != null && getPackageName().equals(r.activityInfo.packageName);
    }

    @Override public void onTrimMemory(int level) {
        super.onTrimMemory(level);
        if (level < TRIM_MEMORY_RUNNING_LOW || level == TRIM_MEMORY_UI_HIDDEN) return;
        for (WebPage p : pages) if (!started || p != current()) p.drop();
    }

    private final BroadcastReceiver clock = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            if (ring == null) return;
            if (!Intent.ACTION_BATTERY_CHANGED.equals(i.getAction())) { ring.tick(); abroad(); return; }
            int s = i.getIntExtra(BatteryManager.EXTRA_STATUS, 0);
            ring.battery(100 * i.getIntExtra(BatteryManager.EXTRA_LEVEL, 0) / Math.max(1, i.getIntExtra(BatteryManager.EXTRA_SCALE, 100)), s == BatteryManager.BATTERY_STATUS_CHARGING || s == BatteryManager.BATTERY_STATUS_FULL);
        }
    };

    private final LauncherApps.Callback changes = new LauncherApps.Callback() {
        @Override public void onPackageRemoved(String p, UserHandle u) { reload(); }
        @Override public void onPackageAdded(String p, UserHandle u) { reload(); }
        @Override public void onPackageChanged(String p, UserHandle u) { Apps.forget(); reload(); }
        @Override public void onPackagesAvailable(String[] p, UserHandle u, boolean r) { reload(); }
        @Override public void onPackagesUnavailable(String[] p, UserHandle u, boolean r) { reload(); }
        @SuppressWarnings("rawtypes") public void onShortcutsChanged(String p, List l, UserHandle u) { Apps.forget(); root.removeCallbacks(again); root.postDelayed(again, 700); }
    };

    private final Runnable again = new Runnable() { @Override public void run() { reload(); } };

    private void reload() {
        Apps.load(this, new Apps.Done() {
            @Override public void apps(List<Apps.App> list) {
                all = list;
                desk.apps(all);
                filter();
            }
        });
    }

    // ---- building the screen ----

    private String signature() { return PageInfo.write(prefs.pages()) + prefs.tintHome() + prefs.tintRow() + prefs.tintClosed() + prefs.tintFolders() + prefs.tintApps() + prefs.hue() + "/" + prefs.strength() + Device.write(prefs.devices()) + prefs.haHome() + prefs.haAway() + prefs.haClean() + prefs.home() + prefs.away(); }

    private void build() {
        built = signature();
        if (prefs.hue() != hue || prefs.strength() != strength) Apps.forget();
        hue = prefs.hue();
        strength = prefs.strength();
        Theme.set(hue, strength);
        backdrop();
        for (WebPage p : pages) p.drop();
        pages.clear();
        root.removeAllViews();
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        pager = new Pager(this);
        widgets.pager = pager;
        desk = new Desk(this, this, prefs, root, pager, widgets);
        todayAt = desk.turns();
        pager.own = todayAt + 1;
        pager.flat = todayAt;
        pager.addView(first());
        for (int i = 1; i < todayAt; i++) pager.addView(desk.page(i));
        today = new TodayView(this, prefs);
        pager.addView(today);
        for (PageInfo i : prefs.pages()) { WebPage p = new WebPage(this, i); pages.add(p); pager.addView(p); }
        pager.listener = new Pager.Listener() {
            @Override public void page(int n) { turned(); }
            @Override public void up() { openDrawer(false); }
            @Override public void down() { shade(); }
        };
        column.addView(pager, new LinearLayout.LayoutParams(-1, 0, 1));
        Strip strip = new Strip(this);
        dots = new LinearLayout(this);
        dots.setGravity(Gravity.CENTER);
        strip.addView(dots, new LinearLayout.LayoutParams(-1, dp(34)));
        FrameLayout row = new FrameLayout(this);                          // the same on every page
        row.setPadding(dp(10), 0, dp(10), 0);
        row.addView(desk.row, new FrameLayout.LayoutParams(-1, -1));
        bottom = row;
        strip.addView(row, new LinearLayout.LayoutParams(-1, dp(Desk.ROW_HIGH)));
        strip.names = dots;
        strip.listener = new Strip.Listener() {
            @Override public void up() { openDrawer(false); }
            @Override public void slide(float by, boolean done) { slid(by, done); }
        };
        column.addView(strip, new LinearLayout.LayoutParams(-1, -2));
        root.addView(column, new FrameLayout.LayoutParams(-1, -1));
        root.addView(makeDrawer(), new FrameLayout.LayoutParams(-1, -1));
        desk.cover();
        marks(pager.page());
        if (!all.isEmpty()) desk.apps(all);
        Intent battery = registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
        if (battery != null) clock.onReceive(this, battery);
    }

    /** The time in India, with the day when it's a different one there. */
    private void abroad() {
        if (ring == null) return;
        TimeZone z = TimeZone.getTimeZone("Asia/Kolkata");
        Date now = new Date();
        java.text.DateFormat f = android.text.format.DateFormat.getTimeFormat(this);
        f.setTimeZone(z);
        SimpleDateFormat there = new SimpleDateFormat("EEE", Locale.getDefault()), here = new SimpleDateFormat("EEE", Locale.getDefault());
        there.setTimeZone(z);
        String day = there.format(now);
        ring.india("IST " + f.format(now) + (day.equals(here.format(now)) ? "" : " " + day));
    }

    /** Green is on, red is off, grey is not known. */
    private void light(List<Device> devices, Boolean[] on, String warmth) {
        if (!warmth.isEmpty()) ring.warm(warmth);
        if (devices.size() != lamps.size() || on.length != lamps.size()) return;          // the list was just changed
        for (int i = 0; i < lamps.size(); i++) {
            TextView t = lamps.get(i);
            GradientDrawable d = round(on[i] == null ? 0xFF4F6673 : on[i] ? 0xFF00E676 : 0xFFFF5C5C, 4, 0);
            d.setBounds(0, 0, dp(8), dp(8));
            t.setCompoundDrawables(d, null, null, null);
            t.setContentDescription(devices.get(i).name + (on[i] == null ? ", not known" : on[i] ? ", on" : ", off"));
        }
    }

    /** The status line, in one row if they fit and otherwise in two. */
    private void lamps() {
        lights.removeAllViews();
        lamps.clear();
        List<Device> l = prefs.devices();
        float room = getResources().getDisplayMetrics().widthPixels - dp(30);
        for (int size = 12; size >= 10; size--) if (gap(l, size, room) >= dp(3)) { lamps(l, size, gap(l, size, room)); break; }
        if (lamps.isEmpty() && !l.isEmpty()) {
            int half = (l.size() + 1) / 2, size = 12;
            while (size > 9 && Math.min(gap(l.subList(0, half), size, room), gap(l.subList(half, l.size()), size, room)) < dp(3)) size--;
            lamps(l.subList(0, half), size, gap(l.subList(0, half), size, room));
            if (half < l.size()) lamps(l.subList(half, l.size()), size, gap(l.subList(half, l.size()), size, room));
        }
        light(l, new Boolean[l.size()], "");
    }

    /** The space left on both sides of each name. */
    private int gap(List<Device> l, int size, float room) {
        android.graphics.Paint pen = new android.graphics.Paint();
        pen.setTextSize(android.util.TypedValue.applyDimension(android.util.TypedValue.COMPLEX_UNIT_SP, size, getResources().getDisplayMetrics()));
        float wide = 0;
        for (Device d : l) wide += pen.measureText(d.name) + dp(12);
        return Math.min(dp(6), (int) ((room - wide) / (2 * l.size())));
    }

    private void lamps(List<Device> l, int size, int side) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER);
        for (Device d : l) {
            TextView t = Ui.text(this, d.name, size, Theme.c(0xFFB9CBD4));
            t.setSingleLine(true);
            t.setGravity(Gravity.CENTER_VERTICAL);
            t.setCompoundDrawablePadding(dp(4));
            t.setPadding(Math.max(dp(2), side), dp(5), Math.max(dp(2), side), dp(5));
            row.addView(t);
            lamps.add(t);
        }
        lights.addView(row, new LinearLayout.LayoutParams(-1, -2));
    }

    /** The line between the clock and the lights. */
    private void voice() {
        if (voice == null) return;
        boolean on = prefs.wake(), alive = on && WakeService.alive;
        voice.setText(!on ? "Voice activation is off" : alive ? "Voice activation is on" : "Voice activation is paused. Tap to start");
        voice.setTextColor(Theme.c(alive ? Ui.CYAN : Ui.MUTED));
        voice.setContentDescription(voice.getText() + (on ? alive ? ". Tap to turn it off" : "" : ". Tap to turn it on"));
    }

    private final Runnable voiceSoon = new Runnable() { @Override public void run() { voice(); } };

    /** Once a minute, and only while the first page is on screen. */
    private final Runnable poll = new Runnable() {
        @Override public void run() {
            root.removeCallbacks(this);
            if (!started) return;
            if (pager.page() == 0) status.refresh();
            if (pager.page() == todayAt) today.show();
            root.postDelayed(this, 60000);
        }
    };

    /** Dashboards keep their line to Home Assistant open, even out of sight. Close them once the home screen hasn't been looked at for five minutes. */
    private final Runnable letGo = new Runnable() { @Override public void run() { if (!started) for (WebPage p : pages) if (!p.working()) p.drop(); } };

    private int dp(int v) { return Ui.dp(this, v); }

    private GradientDrawable round(int colour, int radius, int edge) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(colour);
        g.setCornerRadius(dp(radius));
        if (edge != 0) g.setStroke(dp(1), edge);
        return g;
    }

    private View first() {
        LinearLayout v = new LinearLayout(this);
        v.setOrientation(LinearLayout.VERTICAL);
        v.setPadding(dp(14), dp(4), dp(14), 0);
        rest = v;
        v.setFocusableInTouchMode(true);                                  // so the ask bar isn't waiting for typing all the time
        v.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View x) { pageMenu(); return true; } });
        ring = new RingView(this);
        ring.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View x) { pageMenu(); return true; } });
        ring.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View x) { clockApp(); } });
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, 0, 1);
        p.topMargin = dp(4);
        p.bottomMargin = dp(8);
        v.addView(ring, p);
        voice = Ui.text(this, "", 13, Theme.c(Ui.MUTED));
        voice.setGravity(Gravity.CENTER);
        voice.setPadding(dp(16), dp(4), dp(16), dp(4));
        voice.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View x) { hey(!prefs.wake() || !WakeService.alive); } });
        p = new LinearLayout.LayoutParams(-2, -2);
        p.gravity = Gravity.CENTER_HORIZONTAL;
        v.addView(voice, p);
        voice();
        lights = new LinearLayout(this);
        lights.setOrientation(LinearLayout.VERTICAL);
        lights.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View x) { status.refresh(); } });
        lamps();
        p = new LinearLayout.LayoutParams(-1, -2);
        p.bottomMargin = dp(8);
        v.addView(lights, p);

        LinearLayout bar = new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setBackground(round(Theme.c(0xFF10222D), 28, Theme.c(0x4000D2FF)));
        bar.setPadding(dp(8), 0, dp(6), 0);
        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.ic_fg);
        if (!Theme.plain()) mark.setColorFilter(Apps.blue(1f));
        mark.setScaleX(1.5f);
        mark.setScaleY(1.5f);
        bar.addView(mark, new LinearLayout.LayoutParams(dp(40), dp(40)));
        ask = new EditText(this) {
            @Override public boolean onKeyPreIme(int key, KeyEvent e) {
                if (key == KeyEvent.KEYCODE_BACK && e.getAction() == KeyEvent.ACTION_UP) { hideKeyboard(); rest.requestFocus(); }
                return super.onKeyPreIme(key, e);
            }
        };
        ask.setHint("Ask Jarvis");
        ask.setHintTextColor(Theme.c(0xFFB9CBD4));
        ask.setTextColor(Theme.c(Ui.TEXT));
        ask.setTextSize(17);
        ask.setSingleLine(true);
        ask.setBackgroundColor(0);
        ask.setPadding(dp(8), 0, dp(8), 0);
        ask.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        ask.setImeOptions(EditorInfo.IME_ACTION_SEND | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        ask.setOnEditorActionListener(new TextView.OnEditorActionListener() {
            @Override public boolean onEditorAction(TextView v, int id, KeyEvent e) { if (e == null || e.getAction() == KeyEvent.ACTION_DOWN) ask(); return true; }
        });
        bar.addView(ask, new LinearLayout.LayoutParams(0, -1, 1));
        ImageView mic = new ImageView(this);
        mic.setImageResource(R.drawable.ic_talk);
        mic.setColorFilter(Theme.c(0xFF00202A));
        mic.setPadding(dp(11), dp(11), dp(11), dp(11));
        mic.setBackground(round(Theme.c(Ui.CYAN), 23, 0));
        mic.setContentDescription("Talk to Jarvis");
        mic.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View x) { talk(true); } });
        bar.addView(mic, new LinearLayout.LayoutParams(dp(46), dp(46)));
        p = new LinearLayout.LayoutParams(-1, dp(58));
        p.leftMargin = p.rightMargin = dp(4);
        v.addView(bar, p);

        p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = dp(10);
        v.addView(desk.grids.get(0), p);
        return v;
    }

    // ---- pages ----

    private WebPage current() { int n = pager.page() - todayAt - 1; return n >= 0 && n < pages.size() ? pages.get(n) : null; }

    @Override void swipeHeld() { pager.hold = true; }

    /** Sliding along the page names: the pages follow, and the nearest one stays. */
    private void slid(float by, boolean done) {
        if (slideFrom < 0) slideFrom = pager.page();
        float at = Math.max(0, Math.min(pages.size() + todayAt, slideFrom + by));
        int near = Math.round(at);
        pager.peek(at);
        if (near != marked) { marks(near); root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); }
        if (done) { slideFrom = -1; pager.go(near, true); }
    }

    private int marked;

    private void turned() {
        marks(pager.page());
        desk.shut();
        WebPage now = current();
        for (WebPage p : pages) if (p != now) p.hide();
        if (now == null) { hideKeyboard(); if (started) root.post(poll); return; }
        if (started) now.show();
        int alive = 0;
        for (WebPage p : pages) if (p.alive()) alive++;
        while (alive-- > KEEP) {                                          // let go of the one you haven't looked at for longest
            WebPage oldest = null;
            for (WebPage p : pages) if (p.alive() && p != now && (oldest == null || p.used < oldest.used)) oldest = p;
            if (oldest != null) oldest.drop();
        }
    }

    /** Along the bottom: a dot for each page and the name of the one you're on. Tap to jump. */
    private void marks(int now) {
        marked = now;
        dots.removeAllViews();
        for (int i = 0; i <= pages.size() + todayAt; i++) {
            final int to = i;
            boolean on = i == now;
            String name = i < todayAt ? desk.name(i) : i == todayAt ? "Today" : pages.get(i - todayAt - 1).info.name;
            FrameLayout f = new FrameLayout(this);
            f.setContentDescription(name);
            f.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { pager.go(to, Math.abs(to - pager.page()) == 1); } });
            if (on) {
                TextView t = Ui.text(this, name, 13, Theme.c(Ui.TEXT));
                t.setSingleLine(true);
                t.setMaxWidth(dp(150));
                t.setEllipsize(TextUtils.TruncateAt.END);
                t.setPadding(dp(13), dp(4), dp(13), dp(5));
                t.setBackground(round(Theme.c(0xFF14303D), 14, 0));
                f.addView(t, new FrameLayout.LayoutParams(-2, -2, Gravity.CENTER));
                f.setPadding(dp(5), 0, dp(5), 0);
                dots.addView(f, new LinearLayout.LayoutParams(-2, -1));
            } else {
                View d = new View(this);
                d.setBackground(round(Theme.c(0xFF3B5563), 4, 0));
                f.addView(d, new FrameLayout.LayoutParams(dp(7), dp(7), Gravity.CENTER));
                dots.addView(f, new LinearLayout.LayoutParams(dp(26), -1));
            }
        }
    }

    // ---- all apps and search ----

    private View makeDrawer() {
        drawer = new Sheet(this);
        drawer.close = new Runnable() { @Override public void run() { closeDrawer(); } };
        drawer.setBackgroundColor(Theme.c(Ui.BG));
        drawer.setVisibility(View.GONE);
        LinearLayout top = new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(dp(18), dp(10), dp(6), dp(6));
        search = new EditText(this) {
            /** Back closes All apps straight away, instead of only putting the keyboard away first. */
            @Override public boolean onKeyPreIme(int key, KeyEvent e) {
                if (key != KeyEvent.KEYCODE_BACK) return super.onKeyPreIme(key, e);
                if (e.getAction() == KeyEvent.ACTION_UP && !e.isCanceled()) onBackPressed();
                return true;
            }
        };
        search.setHint("Search apps");
        search.setHintTextColor(Theme.c(0xFF8FA6B2));
        search.setTextColor(Theme.c(Ui.TEXT));
        search.setTextSize(17);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        search.setImeOptions(EditorInfo.IME_ACTION_GO | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
        search.setBackground(round(Theme.c(0xFF10222D), 26, 0));
        search.setPadding(dp(18), 0, dp(18), 0);
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { filter(); }
            @Override public void afterTextChanged(Editable e) { }
        });
        search.setOnEditorActionListener(new TextView.OnEditorActionListener() {
            @Override public boolean onEditorAction(TextView v, int id, KeyEvent e) {
                if ((e == null || e.getAction() == KeyEvent.ACTION_DOWN) && !found.isEmpty() && search.length() > 0) { Apps.App a = found.get(0); closeDrawer(); Apps.open(HomeActivity.this, a); }
                return true;
            }
        });
        top.addView(search, new LinearLayout.LayoutParams(0, dp(52), 1));
        ImageView gear = new ImageView(this);
        gear.setImageResource(R.drawable.ic_gear);
        gear.setPadding(dp(13), dp(13), dp(13), dp(13));
        gear.setContentDescription("Home screen settings");
        gear.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { settings(); } });
        top.addView(gear, new LinearLayout.LayoutParams(dp(50), dp(50)));
        drawer.addView(top, new LinearLayout.LayoutParams(-1, -2));

        GridView g = new GridView(this);
        g.setNumColumns(COLUMNS);
        g.setPadding(dp(12), dp(4), dp(12), dp(20));
        g.setClipToPadding(false);
        g.setVerticalSpacing(dp(8));
        g.setSelector(android.R.color.transparent);
        cells = new BaseAdapter() {
            @Override public int getCount() { return found.size(); }
            @Override public Object getItem(int n) { return found.get(n); }
            @Override public long getItemId(int n) { return n; }
            @Override public View getView(int n, View old, ViewGroup parent) {
                final Apps.App a = found.get(n);
                View c = old != null ? old : desk.cell("");
                ((TextView) c.findViewById(android.R.id.title)).setText(a.label);
                Apps.icon((ImageView) c.findViewById(android.R.id.icon), a, prefs.tintApps(), dp(54));
                Badges.put(c.findViewById(android.R.id.icon), Badges.of(a));
                c.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { closeDrawer(); Apps.open(HomeActivity.this, a); } });
                c.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View v) { hideKeyboard(); return desk.fromDrawer(v, a); } });
                return c;
            }
        };
        g.setAdapter(cells);
        drawer.list = g;
        drawer.addView(g, new LinearLayout.LayoutParams(-1, 0, 1));
        filter();
        return drawer;
    }

    private void filter() {
        if (search == null) return;
        String q = search.getText().toString().trim(), low = q.toLowerCase(Locale.getDefault());
        found.clear();
        for (Apps.App a : all) if (low.isEmpty() || a.label.toLowerCase(Locale.getDefault()).startsWith(low)) found.add(a);
        if (!low.isEmpty()) for (Apps.App a : all) if (!found.contains(a) && a.label.toLowerCase(Locale.getDefault()).contains(low)) found.add(a);
        cells.notifyDataSetChanged();
    }

    /** Sends what was typed to Jarvis's chat, and turns to that page. */
    private void ask() {
        String q = ask.getText().toString().trim();
        if (q.isEmpty()) return;
        ask.setText("");
        hideKeyboard();
        rest.requestFocus();
        for (int i = 0; i < pages.size(); i++)
            if (PageInfo.CHAT.equals(pages.get(i).info.type)) {
                pages.get(i).ask(q);
                pager.go(i + todayAt + 1, false);
                return;
            }
        Toast.makeText(this, "Turn on the Jarvis chat page in the home screen settings first", Toast.LENGTH_LONG).show();
    }

    @Override public void openDrawer() { openDrawer(false); }

    private void openDrawer(boolean typing) {
        desk.shut();
        search.setText("");
        drawer.animate().cancel();
        drawer.setAlpha(0);
        drawer.setTranslationY(dp(40));
        drawer.setVisibility(View.VISIBLE);
        drawer.animate().alpha(1).translationY(0).setDuration(160).start();
        if (typing) {
            search.requestFocus();
            search.postDelayed(new Runnable() { @Override public void run() { ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(search, 0); } }, 80);
        } else search.clearFocus();
    }

    @Override public void closeDrawer() {
        hideKeyboard();
        drawer.animate().cancel();
        drawer.setVisibility(View.GONE);
        drawer.setTranslationY(0);
        drawer.setAlpha(1);
        rest.requestFocus();
    }

    private void hideKeyboard() { ((InputMethodManager) getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(root.getWindowToken(), 0); }

    private void settings() { closeDrawer(); startActivity(new Intent(this, HomeSettingsActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }

    // ---- hold an empty spot ----

    /** Builds the pages again after one was added, moved or removed. Goes to a page, or stays where it is with -1. */
    @Override public void rebuild(int turn) {
        int to = turn < 0 ? pager.page() : turn;
        build();
        pager.go(to, false);
        turned();
    }

    @Override public void pageMenu() {
        if (!desk.ready()) return;
        final boolean count = !Badges.allowed(this);
        final List<String> l = new ArrayList<String>();
        l.add("Add a widget");
        l.add("Wallpaper");
        l.add("Colours");
        l.add("Add a page");
        if (desk.mayRename()) l.add("Rename this page");
        if (desk.mayMove(-1)) l.add("Move this page left");
        if (desk.mayMove(1)) l.add("Move this page right");
        if (desk.mayRemove()) l.add("Remove this page");
        if (count) l.add("Show notification counts");
        final boolean listens = prefs.wake();
        l.add(listens ? "Turn off \u201cHey Jarvis\u201d" : "Turn on \u201cHey Jarvis\u201d");
        l.add("Home screen settings");
        new AlertDialog.Builder(this).setItems(l.toArray(new String[0]), new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface d, int i) {
                String s = l.get(i);
                if (s.equals("Add a widget")) new WidgetPicker(HomeActivity.this, desk.cellW(), desk.cellH(), 6, new WidgetPicker.Picked() { @Override public void widget(AppWidgetProviderInfo info) { widgets.add(info); } }).show();
                else if (s.equals("Wallpaper")) wallpaper();
                else if (s.equals("Colours")) colours();
                else if (s.equals("Add a page")) named("Add a page", desk.freeName(), true);
                else if (s.equals("Rename this page")) named("Rename this page", desk.name(pager.page()), false);
                else if (s.equals("Move this page left")) desk.movePage(-1);
                else if (s.equals("Move this page right")) desk.movePage(1);
                else if (s.startsWith("Turn o")) hey(!listens);
                else if (s.equals("Show notification counts")) Badges.ask(HomeActivity.this);
                else if (s.equals("Remove this page")) new AlertDialog.Builder(HomeActivity.this).setTitle("Remove " + desk.name(pager.page()) + "?").setMessage("Its apps and shortcuts stay in All apps. Its folders and widgets go.")
                        .setNegativeButton("Cancel", null).setPositiveButton("Remove", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d2, int w) { desk.removePage(); } }).show();
                else settings();
            }
        }).show();
    }

    private void hey(boolean on) {
        if (on && (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) != 0 || !android.provider.Settings.canDrawOverlays(this))) { startActivity(new Intent(this, SettingsActivity.class)); return; }          // never set up yet
        prefs.setWake(on);
        if (on) WakeService.start(this); else WakeService.stop(this);
        voice();
        root.postDelayed(voiceSoon, 700);
        Toast.makeText(this, on ? "\u201cHey Jarvis\u201d is on" : "\u201cHey Jarvis\u201d is off. The side button and mic still work", Toast.LENGTH_SHORT).show();
    }

    private void named(String title, String name, final boolean add) {
        final EditText e = new EditText(this);
        e.setText(name);
        e.setSelectAllOnFocus(true);
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        FrameLayout f = new FrameLayout(this);
        f.setPadding(dp(20), dp(8), dp(20), 0);
        f.addView(e);
        AlertDialog d = new AlertDialog.Builder(this).setTitle(title).setView(f).setNegativeButton("Cancel", null).setPositiveButton(add ? "Add" : "Rename", new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface x, int w) { String n = e.getText().toString().trim(); if (add) desk.addPage(n); else desk.renamePage(n); }
        }).create();
        d.getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        d.show();
        e.requestFocus();
    }

    /** Behind the pages: plain Jarvis, or the phone's wallpaper made darker so the words stay readable. */
    private void backdrop() {
        int dark = prefs.wallpaper(), colour = dark < 0 ? Theme.c(Ui.BG) : dark * 255 / 100 << 24 | Theme.c(0xFF040B10) & 0xFFFFFF;
        root.setBackgroundColor(colour);
        getWindow().setStatusBarColor(colour);
        getWindow().setNavigationBarColor(colour);
    }

    /** Lets the wallpaper show through. */
    private void seen() { if (prefs.wallpaper() < 0) { prefs.setWallpaper(30); backdrop(); } }

    /** The theme's colour, and which icons take it. */
    private void colours() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(20), dp(10), dp(20), 0);
        final int[] now = { prefs.hue(), prefs.strength() }, rainbow = new int[13];
        for (int i = 0; i < 13; i++) rainbow[i] = 0xFF000000 | Theme.rgb(i * 30 % 360, .85f, 1);
        final Slider[] both = new Slider[2];
        both[1] = new Slider(this, "Strength of the colour", new int[] { 0xFFB8C4CA, 0xFF000000 | Theme.rgb(now[0] % 360, 1, 1) }, now[1], 100, new Slider.Moved() {
            @Override public void to(int v, boolean done) { now[1] = v; if (done) recolour(now[0], v); }
        });
        both[0] = new Slider(this, "Colour", rainbow, now[0], 360, new Slider.Moved() {
            @Override public void to(int v, boolean done) { now[0] = v; both[1].colours(new int[] { 0xFFB8C4CA, 0xFF000000 | Theme.rgb(v % 360, 1, 1) }); if (done) recolour(v, now[1]); }
        });
        box.addView(Ui.text(this, "Colour", 14, Ui.MUTED));
        box.addView(both[0], new LinearLayout.LayoutParams(-1, dp(48)));
        box.addView(Ui.text(this, "Strength, from grey to full colour", 14, Ui.MUTED));
        box.addView(both[1], new LinearLayout.LayoutParams(-1, dp(48)));
        TextView t = Ui.text(this, "Colour the icons in these places. The others keep their original look.", 14, Ui.MUTED);
        t.setPadding(0, dp(10), 0, 0);
        box.addView(t);
        String[] names = { "Home screen", "Bottom row", "Closed folders", "Inside an open folder", "App menu" };
        final String[] keys = { "blueIcons", "tintRow", "tintClosed", "tintFolders", "tintApps" };
        boolean[] on = { prefs.tintHome(), prefs.tintRow(), prefs.tintClosed(), prefs.tintFolders(), prefs.tintApps() };
        for (int i = 0; i < on.length; i++) prefs.put(keys[i], on[i]);    // from now on each stands by itself
        for (int i = 0; i < on.length; i++) {
            final String key = keys[i];
            Switch s = new Switch(this);
            s.setText(names[i]);
            s.setTextSize(16);
            s.setMinHeight(dp(48));
            s.setChecked(on[i]);
            s.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() { @Override public void onCheckedChanged(CompoundButton c, boolean yes) { prefs.put(key, yes); rebuild(-1); } });
            box.addView(s);
        }
        ScrollView scroll = new ScrollView(this);                         // for large text
        scroll.addView(box);
        final AlertDialog d = new AlertDialog.Builder(this).setTitle("Colours").setView(scroll).setPositiveButton("Done", null).setNeutralButton("Jarvis blue", null).create();
        d.getWindow().setGravity(Gravity.BOTTOM);
        d.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        d.show();
        d.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { now[0] = Theme.BLUE; now[1] = 100; both[0].value(now[0]); both[1].value(100); both[1].colours(new int[] { 0xFFB8C4CA, 0xFF000000 | Theme.rgb(now[0], 1, 1) }); recolour(now[0], 100); }
        });
    }

    private void recolour(int hue, int strength) { prefs.saveColour(hue, strength); rebuild(-1); }

    private void wallpaper() {
        final int was = prefs.wallpaper();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(22), dp(10), dp(22), 0);
        final Switch on = new Switch(this);
        on.setText("Show the phone's wallpaper");
        on.setTextSize(16);
        on.setMinHeight(dp(52));
        on.setChecked(was >= 0);
        box.addView(on);
        box.addView(Ui.text(this, "How dark to make it", 14, Theme.c(Ui.MUTED)));
        final SeekBar dark = new SeekBar(this);
        dark.setMax(85);
        dark.setProgress(was < 0 ? 45 : was);
        dark.setPadding(dp(14), dp(14), dp(14), dp(14));
        box.addView(dark);
        on.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() { @Override public void onCheckedChanged(CompoundButton c, boolean yes) { prefs.setWallpaper(yes ? dark.getProgress() : -1); backdrop(); } });
        dark.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onProgressChanged(SeekBar s, int n, boolean mine) { if (!mine) return; prefs.setWallpaper(n); if (!on.isChecked()) on.setChecked(true); backdrop(); }
            @Override public void onStartTrackingTouch(SeekBar s) { }
            @Override public void onStopTrackingTouch(SeekBar s) { }
        });
        final AlertDialog[] shown = new AlertDialog[1];
        String[] names = { "Jarvis live wallpaper", "My own video or GIF", "Phone's wallpapers" };
        for (int i = 0; i < names.length; i++) {
            final int n = i;
            android.widget.Button b = Ui.button(this, names[i], false);
            b.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    shown[0].dismiss();
                    if (n == 1) { Live.pick(HomeActivity.this); return; }                // shown once you've chosen one
                    seen();
                    if (n == 0) { Live.jarvis(HomeActivity.this); return; }
                    try { startActivity(Intent.createChooser(new Intent(Intent.ACTION_SET_WALLPAPER), "Choose a wallpaper")); }
                    catch (RuntimeException e) { Toast.makeText(HomeActivity.this, "Change it in the phone's Settings, under Wallpaper and style", Toast.LENGTH_LONG).show(); }
                }
            });
            box.addView(b);
        }
        AlertDialog d = new AlertDialog.Builder(this).setTitle("Wallpaper").setView(box).setPositiveButton("Done", null).create();
        shown[0] = d;
        d.getWindow().setGravity(Gravity.BOTTOM);
        d.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
        d.show();
    }

    /** The phone's own clock app, whichever that is. */
    private void clockApp() {
        List<String> names = new ArrayList<String>();
        ResolveInfo r = getPackageManager().resolveActivity(new Intent("android.intent.action.SHOW_ALARMS"), PackageManager.MATCH_DEFAULT_ONLY);
        if (r != null && r.activityInfo != null) names.add(r.activityInfo.packageName);
        java.util.Collections.addAll(names, "com.sec.android.app.clockpackage", "com.google.android.deskclock", "com.android.deskclock");
        for (String p : names) {
            Intent i = getPackageManager().getLaunchIntentForPackage(p);
            if (i == null) continue;
            try { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return; } catch (RuntimeException ignored) { }
        }
        Toast.makeText(this, "No clock app found", Toast.LENGTH_SHORT).show();
    }

    /** Pulls down the notifications, like other launchers do. */
    private void shade() {
        try { Class.forName("android.app.StatusBarManager").getMethod("expandNotificationsPanel").invoke(getSystemService("statusbar")); }
        catch (Exception ignored) { }
    }
}
