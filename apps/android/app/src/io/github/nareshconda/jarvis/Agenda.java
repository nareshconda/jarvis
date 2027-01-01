package io.github.nareshconda.jarvis;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

/** Notes, calendar and reminders as Jarvis sends them, put in order for the Today page. No Android in here, so it can be tested anywhere. */
final class Agenda {
    static final class Entry { String title; long start, end; boolean allDay; }
    static final class Reminder { String title; long due = -1; boolean allDay, late; }
    static final class Note { String id, title; boolean pinned; }

    final List<Entry> events = new ArrayList<Entry>();
    final List<Reminder> reminders = new ArrayList<Reminder>();
    final List<Note> notes = new ArrayList<Note>();

    private static final long DAY = 86400000L;
    private static final Pattern TIME = Pattern.compile("(\\d{4})-(\\d\\d)-(\\d\\d)(?:[T ](\\d\\d):(\\d\\d)(?::\\d\\d(?:\\.\\d+)?)?(Z|[+-]\\d\\d:?\\d\\d)?)?.*");

    /** -1 if it isn't a time. A time without a zone means this phone's zone. */
    static long time(String s) {
        Matcher m = TIME.matcher(s == null ? "" : s);
        if (!m.matches()) return -1;
        String z = m.group(6);
        Calendar c = Calendar.getInstance(z == null ? TimeZone.getDefault() : TimeZone.getTimeZone(z.equals("Z") ? "GMT" : "GMT" + z));
        c.clear();
        c.set(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)) - 1, Integer.parseInt(m.group(3)), m.group(4) == null ? 0 : Integer.parseInt(m.group(4)), m.group(5) == null ? 0 : Integer.parseInt(m.group(5)));
        return c.getTimeInMillis();
    }

    private static boolean dateOnly(String s) { return s != null && s.length() == 10; }

    /** Midnight at the start of the day that is n days after t. Counts days, not hours, so clock changes don't matter. */
    static long midnight(long t, int n) {
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(t);
        c.set(Calendar.HOUR_OF_DAY, 0); c.set(Calendar.MINUTE, 0); c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0);
        c.add(Calendar.DAY_OF_MONTH, n);
        return c.getTimeInMillis();
    }

    static Agenda read(JSONObject o, long now) {
        Agenda a = new Agenda();
        JSONArray l = o.optJSONArray("events");
        for (int i = 0; l != null && i < l.length(); i++) {
            JSONObject e = l.optJSONObject(i);
            if (e == null) continue;
            Entry x = new Entry();
            x.title = text(e, "summary", "(no title)");
            x.start = time(e.optString("start"));
            x.end = time(e.optString("end"));
            if (x.start < 0) continue;
            boolean whole = x.end - x.start >= 23 * 3600000L && x.start == midnight(x.start, 0) && x.end == midnight(x.end, 0);
            x.allDay = dateOnly(e.optString("start")) || whole;
            if (x.end <= x.start) x.end = x.allDay ? midnight(x.start, 1) : x.start + 60000;
            if (x.end > now) a.events.add(x);
        }
        Collections.sort(a.events, new Comparator<Entry>() {
            @Override public int compare(Entry p, Entry q) { return p.start != q.start ? Long.compare(p.start, q.start) : p.allDay != q.allDay ? (p.allDay ? -1 : 1) : p.title.compareToIgnoreCase(q.title); }
        });
        l = o.optJSONArray("reminders");
        for (int i = 0; l != null && i < l.length(); i++) {
            JSONObject e = l.optJSONObject(i);
            if (e == null || "completed".equals(e.optString("status"))) continue;
            Reminder r = new Reminder();
            r.title = text(e, "summary", "(no title)");
            String due = e.isNull("due") ? "" : e.optString("due");
            r.due = time(due);
            r.allDay = dateOnly(due);
            r.late = r.due >= 0 && (r.allDay ? midnight(r.due, 1) <= now : r.due < now);
            a.reminders.add(r);
        }
        Collections.sort(a.reminders, new Comparator<Reminder>() {              // soonest first, the ones without a time last
            @Override public int compare(Reminder p, Reminder q) { return Long.compare(p.due < 0 ? Long.MAX_VALUE : p.due, q.due < 0 ? Long.MAX_VALUE : q.due); }
        });
        l = o.optJSONArray("notes");
        for (int i = 0; l != null && i < l.length(); i++) {
            JSONObject e = l.optJSONObject(i);
            if (e == null) continue;
            Note n = new Note();
            n.id = e.optString("id");
            n.title = text(e, "summary", "Untitled");
            n.pinned = e.optBoolean("favorite");
            a.notes.add(n);
        }
        return a;
    }

    private static String text(JSONObject o, String key, String otherwise) { String s = o.isNull(key) ? "" : o.optString(key).trim(); return s.isEmpty() ? otherwise : s; }

    /** What happens on the day n days from now, including things that began earlier and are still going. */
    List<Entry> on(long now, int n) {
        long from = midnight(now, n), to = midnight(now, n + 1);
        List<Entry> l = new ArrayList<Entry>();
        for (Entry e : events) if (e.start < to && e.end > from) l.add(e);
        return l;
    }

    static String day(long t, long now) {
        long d = midnight(t, 0);
        if (d == midnight(now, 0)) return "Today";
        if (d == midnight(now, 1)) return "Tomorrow";
        if (d == midnight(now, -1)) return "Yesterday";
        return new SimpleDateFormat("EEE d MMM", Locale.getDefault()).format(t);
    }
}
