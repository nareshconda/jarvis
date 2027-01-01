package io.github.nareshconda.jarvis;

import android.content.Intent;
import android.graphics.drawable.GradientDrawable;
import android.graphics.Typeface;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.TextUtils;
import android.text.format.DateFormat;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import org.json.JSONObject;

/** One page with the next days, the reminders and the latest notes. */
final class TodayView extends ScrollView {
    private static final int AHEAD = 14, MOST = 12;
    private final HomeHost act;
    private final Status source;
    private final LinearLayout box;
    private final Handler main = new Handler(Looper.getMainLooper());
    private JSONObject data;
    private boolean busy, failed;
    private long loaded = -1;
    private int picked = -1;

    TodayView(HomeHost act, Prefs prefs) {
        super(act);
        this.act = act;
        source = new Status(act, prefs, null);
        setVerticalScrollBarEnabled(false);
        setFillViewport(true);
        box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(dp(20), dp(14), dp(20), dp(24));
        addView(box, new LayoutParams(-1, -2));
        draw();
    }

    private int dp(int v) { return Ui.dp(act, v); }

    /** Called when the page is on screen, and every minute while it stays there. */
    void show() {
        draw();
        if (!busy && (loaded < 0 || SystemClock.elapsedRealtime() - loaded > 55000)) load();
    }

    private void load() {
        busy = true;
        new Thread("today") {
            @Override public void run() {
                JSONObject o = null;
                try { o = source.jarvis("/api/notes/data", 20000); } catch (RuntimeException ignored) { }
                final JSONObject got = o;
                main.post(new Runnable() {
                    @Override public void run() {
                        busy = false;
                        failed = got == null;
                        if (got != null) { data = got; loaded = SystemClock.elapsedRealtime(); }
                        draw();
                    }
                });
            }
        }.start();
    }

    // ---- drawing ----

    private void draw() {
        int y = getScrollY();
        box.removeAllViews();
        long now = System.currentTimeMillis();
        if (data == null) {
            TextView t = Ui.text(act, failed ? "Couldn't load your calendar and notes from Jarvis.\n\nTap to try again." : "Loading your calendar and notes", 16, Theme.c(Ui.MUTED));
            t.setGravity(Gravity.CENTER);
            t.setPadding(0, dp(120), 0, 0);
            if (failed) t.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { failed = false; draw(); load(); } });
            box.addView(t);
            return;
        }
        Agenda a = Agenda.read(data, now);
        calendar(a, now);
        reminders(a, now);
        notes(a);
        if (failed) box.addView(Ui.text(act, "Jarvis isn't answering, so this may be out of date.", 13, 0xFFFFC247));
        scrollTo(0, y);
    }

    private void heading(String s, final String tab, boolean first) {
        LinearLayout r = new LinearLayout(act);
        r.setGravity(Gravity.CENTER_VERTICAL);
        TextView t = Ui.text(act, s, 20, Theme.c(Ui.TEXT));
        r.addView(t, new LinearLayout.LayoutParams(0, -2, 1));
        TextView all = Ui.text(act, "Open", 14, Theme.c(Ui.CYAN));
        all.setGravity(Gravity.CENTER);
        all.setPadding(dp(12), 0, dp(4), 0);
        all.setContentDescription("Open " + s);
        all.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { open(tab, null); } });
        r.addView(all, new LinearLayout.LayoutParams(-2, dp(44)));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = first ? 0 : dp(20);
        box.addView(r, p);
    }

    private void none(String s) {
        TextView t = Ui.text(act, s, 15, Theme.c(Ui.MUTED));
        t.setPadding(0, dp(4), 0, dp(4));
        box.addView(t);
    }

    private GradientDrawable shape(int colour, int radius) { GradientDrawable g = new GradientDrawable(); g.setColor(colour); g.setCornerRadius(dp(radius)); return g; }

    private String clock(long t) { return DateFormat.getTimeFormat(act).format(new Date(t)); }

    /** Seven days across, then what's on. Tap a day to see only that one. */
    private void calendar(Agenda a, long now) {
        heading("Coming up", "Calendar", true);
        LinearLayout week = new LinearLayout(act);
        for (int i = 0; i < 7; i++) {
            final int n = i;
            Date d = new Date(Agenda.midnight(now, i));
            boolean on = picked == i, has = !a.on(now, i).isEmpty();
            LinearLayout c = new LinearLayout(act);
            c.setOrientation(LinearLayout.VERTICAL);
            c.setGravity(Gravity.CENTER);
            TextView name = Ui.text(act, new SimpleDateFormat("EEE", Locale.getDefault()).format(d), 12, on ? Theme.c(0xFF00202A) : Theme.c(Ui.MUTED)), number = Ui.text(act, new SimpleDateFormat("d", Locale.getDefault()).format(d), 18, on ? Theme.c(0xFF00202A) : i == 0 ? Theme.c(Ui.CYAN) : Theme.c(Ui.TEXT));
            name.setGravity(Gravity.CENTER);
            number.setGravity(Gravity.CENTER);
            View dot = new View(act);
            dot.setBackground(shape(!has ? 0 : on ? Theme.c(0xFF00202A) : Theme.c(Ui.CYAN), 3));
            c.addView(name);
            c.addView(number);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(5), dp(5));
            p.topMargin = dp(4);
            c.addView(dot, p);
            c.setBackground(shape(on ? Theme.c(Ui.CYAN) : Theme.c(0xFF0E212C), 14));
            c.setContentDescription(new SimpleDateFormat("EEEE d MMMM", Locale.getDefault()).format(d) + (has ? ", something on" : ", nothing on"));
            c.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { picked = picked == n ? -1 : n; draw(); } });
            p = new LinearLayout.LayoutParams(0, dp(70), 1);
            p.leftMargin = i == 0 ? 0 : dp(5);
            week.addView(c, p);
        }
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, -2);
        p.topMargin = dp(4);
        p.bottomMargin = dp(8);
        box.addView(week, p);

        int shown = 0;
        for (int i = picked < 0 ? 0 : picked; i < (picked < 0 ? AHEAD : picked + 1) && shown < MOST; i++) {
            List<Agenda.Entry> l = a.on(now, i);
            if (l.isEmpty()) continue;
            TextView day = Ui.text(act, Agenda.day(Agenda.midnight(now, i), now), 14, i == 0 ? Theme.c(Ui.CYAN) : Theme.c(0xFFB9CBD4));
            day.setTypeface(Typeface.DEFAULT_BOLD);
            day.setPadding(0, dp(8), 0, dp(2));
            box.addView(day);
            for (Agenda.Entry e : l) { if (shown++ >= MOST) break; event(e, Agenda.midnight(now, i), now); }
        }
        if (shown == 0) none(picked < 0 ? "Nothing in the next two weeks." : "Nothing on this day.");
    }

    private void event(Agenda.Entry e, long day, long now) {
        boolean running = !e.allDay && e.start <= now && e.end > now, began = e.start < day;
        LinearLayout r = row("Calendar");
        TextView t = Ui.text(act, e.allDay || began && e.end >= Agenda.midnight(day, 1) ? "All day" : began ? "Until" : clock(e.start), 15, running ? Theme.c(Ui.CYAN) : Theme.c(0xFFB9CBD4));
        r.addView(t, new LinearLayout.LayoutParams(dp(74), -2));
        String until = e.allDay ? null : running ? "Now, until " + clock(e.end) : e.end - e.start > 60000 && e.end <= Agenda.midnight(day, 1) ? "Until " + clock(e.end) : null;
        r.addView(two(e.title, until, Theme.c(Ui.MUTED)), new LinearLayout.LayoutParams(0, -2, 1));
        box.addView(r);
    }

    private void reminders(Agenda a, long now) {
        heading("Reminders", "Reminders", false);
        if (a.reminders.isEmpty()) { none("Nothing to remember right now."); return; }
        int n = 0;
        for (Agenda.Reminder x : a.reminders) {
            if (n++ == 8) { none((a.reminders.size() - 8) + " more"); break; }
            LinearLayout r = row("Reminders");
            View ring = new View(act);
            GradientDrawable g = shape(0, 9);
            g.setStroke(dp(2), x.late ? 0xFFFF7A7A : Theme.c(0xFF4F7C8E));
            ring.setBackground(g);
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(dp(18), dp(18));
            p.rightMargin = dp(14);
            r.addView(ring, p);
            String when = x.due < 0 ? null : Agenda.day(x.due, now) + (x.allDay ? "" : ", " + clock(x.due)) + (x.late ? ", overdue" : "");
            r.addView(two(x.title, when, x.late ? 0xFFFF9A9A : Theme.c(Ui.MUTED)), new LinearLayout.LayoutParams(0, -2, 1));
            box.addView(r);
        }
    }

    private void notes(Agenda a) {
        heading("Recent notes", "Notes", false);
        if (a.notes.isEmpty()) { none("No notes yet."); return; }
        LinearLayout line = null;
        for (int i = 0; i < Math.min(8, a.notes.size()); i++) {
            final Agenda.Note n = a.notes.get(i);
            if (i % 2 == 0) { line = new LinearLayout(act); LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, dp(76)); p.topMargin = dp(8); box.addView(line, p); }
            TextView t = Ui.text(act, (n.pinned ? "\u2605 " : "") + n.title, 15, Theme.c(Ui.TEXT));
            t.setMaxLines(2);
            t.setEllipsize(TextUtils.TruncateAt.END);
            t.setGravity(Gravity.CENTER_VERTICAL);
            t.setPadding(dp(14), dp(8), dp(12), dp(8));
            t.setBackground(shape(Theme.c(0xFF0E212C), 16));
            t.setContentDescription("Note: " + n.title + (n.pinned ? ", pinned" : ""));
            t.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { open("Notes", n.title); } });
            LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -1, 1);
            if (i % 2 == 1) p.leftMargin = dp(8);
            line.addView(t, p);
        }
        if (Math.min(8, a.notes.size()) % 2 == 1) line.addView(new View(act), new LinearLayout.LayoutParams(0, 1, 1));
    }

    private LinearLayout row(final String tab) {
        LinearLayout r = new LinearLayout(act);
        r.setGravity(Gravity.CENTER_VERTICAL);
        r.setMinimumHeight(dp(46));
        r.setPadding(0, dp(5), 0, dp(5));
        r.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { open(tab, null); } });
        return r;
    }

    private View two(String title, String small, int colour) {
        LinearLayout c = new LinearLayout(act);
        c.setOrientation(LinearLayout.VERTICAL);
        TextView t = Ui.text(act, title, 16, Theme.c(Ui.TEXT));
        t.setMaxLines(2);
        t.setEllipsize(TextUtils.TruncateAt.END);
        c.addView(t);
        if (small != null) c.addView(Ui.text(act, small, 13, colour));
        return c;
    }

    /** Jarvis's own Notes page, on the right tab, with one note open if that's what was tapped. */
    private void open(String tab, String note) {
        loaded = -1;                                                      // it may be different when you come back
        act.startActivity(new Intent(act, NotesActivity.class).putExtra("tab", tab).putExtra("note", note).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }
}
