package io.github.nareshconda.jarvis;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** What is on the app pages and the bottom row, and the rules for moving things about. No Android in here, so it can be tested anywhere. */
final class Shelf {
    /** One app or shortcut, a folder of them, or a widget. */
    static final class Item {
        String app, name;
        List<String> inside;
        /** A widget's number, or 0. Its size is in squares. */
        int widget, w = 1, h = 1;
        /** The square its top left corner is in, counted row by row. -1 when it has none, as in the shared row. */
        int at = -1;
        Item(String app) { this.app = app; }
        Item(int widget, String name, int w, int h) { app = "@widget" + widget; this.widget = widget; this.name = name; this.w = w; this.h = h; }
        boolean folder() { return inside != null; }
    }

    /** Home, Apps, the shared row, then any pages you added. */
    final List<List<Item>> pages = new ArrayList<List<Item>>();
    final List<String> names = new ArrayList<String>();

    Shelf() { for (int i = 0; i < 3; i++) { pages.add(new ArrayList<Item>()); names.add(i == 0 ? "Home" : i == 1 ? "Apps" : ""); } }

    // ---- pages ----

    /** How many swipeable pages there are. The shared row isn't one. */
    int turns() { return pages.size() - 1; }
    /** From the place in the swipe order to the place in here, and back. -1 when it isn't one of these pages. */
    int index(int turn) { return turn < 0 || turn >= turns() ? -1 : turn < ROW ? turn : turn + 1; }
    static int turn(int index) { return index < ROW ? index : index - 1; }

    int addPage(String name) { pages.add(new ArrayList<Item>()); names.add(name); return pages.size() - 1; }

    /** A name that isn't taken yet. */
    String freeName() { for (int n = 3; ; n++) if (!names.contains("Page " + n)) return "Page " + n; }

    void removePage(int index) { if (index > ROW) { pages.remove(index); names.remove(index); } }

    /** Swaps an added page with the one before or after it. */
    boolean movePage(int index, int by) {
        int to = index + by;
        if (index <= ROW || to <= ROW || to >= pages.size()) return false;
        java.util.Collections.swap(pages, index, to);
        java.util.Collections.swap(names, index, to);
        return true;
    }

    // ---- fitting things onto a page ----

    /** Gives each thing the first free place it fits in, row by row. Returns the squares, with the number of rows used at the end. */
    static int[] pack(int[] w, int[] h, int columns) {
        int[] at = new int[w.length + 1];
        java.util.BitSet taken = new java.util.BitSet();
        int rows = 0;
        for (int i = 0; i < w.length; i++) {
            int wide = Math.max(1, Math.min(columns, w[i])), high = Math.max(1, h[i]);
            for (int s = 0; ; s++) {
                if (s % columns + wide > columns) continue;
                boolean free = true;
                for (int y = 0; y < high && free; y++) for (int x = 0; x < wide && free; x++) free = !taken.get(s + y * columns + x);
                if (!free) continue;
                for (int y = 0; y < high; y++) taken.set(s + y * columns, s + y * columns + wide);
                at[i] = s;
                rows = Math.max(rows, s / columns + high);
                break;
            }
        }
        at[w.length] = rows;
        return at;
    }

    // ---- the free grid ----

    private static java.util.BitSet taken(List<Item> l, Item without, int columns) {
        java.util.BitSet b = new java.util.BitSet();
        for (Item i : l) if (i != without && i.at >= 0) fill(b, i.at, i.w, i.h, columns);
        return b;
    }

    private static void fill(java.util.BitSet b, int at, int w, int h, int columns) { for (int y = 0; y < h; y++) b.set(at + y * columns, at + y * columns + w); }

    private static boolean clear(java.util.BitSet b, int at, int w, int h, int columns, int rows) {
        if (at < 0 || at % columns + w > columns || at / columns + h > rows) return false;
        for (int y = 0; y < h; y++) { int n = b.nextSetBit(at + y * columns); if (n >= 0 && n < at + y * columns + w) return false; }
        return true;
    }

    /** The free place closest to a square, or -1. */
    private static int nearest(java.util.BitSet b, int from, int w, int h, int columns, int rows) {
        int best = -1;
        double least = 1e9;
        for (int s = 0; s < columns * rows; s++) {
            if (!clear(b, s, w, h, columns, rows)) continue;
            double d = Math.hypot(s % columns - from % columns, (s / columns - from / columns) * 1.01);
            if (d < least - 1e-9) { least = d; best = s; }
        }
        return best;
    }

    /** The first free place, or -1. With "low" it starts at the highest row in use and goes down, then looks above it. */
    static int free(List<Item> l, int w, int h, int columns, int rows, boolean low) {
        java.util.BitSet b = taken(l, null, columns);
        int start = 0;
        if (low) { start = b.isEmpty() ? rows - h : b.nextSetBit(0) / columns; }
        for (int y = Math.max(0, start); y < rows; y++) for (int x = 0; x < columns; x++) if (clear(b, y * columns + x, w, h, columns, rows)) return y * columns + x;
        for (int y = Math.min(start, rows) - 1; y >= 0; y--) for (int x = 0; x < columns; x++) if (clear(b, y * columns + x, w, h, columns, rows)) return y * columns + x;
        return -1;
    }

    /**
     * Puts something in a square. Whatever is in the way steps aside to the closest free place.
     * Returns only those that have to move, with where to, or null if it can't be done.
     */
    static java.util.Map<Item, Integer> makeRoom(List<Item> l, Item moving, int at, int w, int h, int columns, int rows) {
        java.util.BitSet want = new java.util.BitSet();
        if (!clear(want, at, w, h, columns, rows)) return null;
        fill(want, at, w, h, columns);
        List<Item> out = new ArrayList<Item>();
        java.util.BitSet b = new java.util.BitSet();
        b.or(want);
        for (Item i : l) {
            if (i == moving || i.at < 0) continue;
            java.util.BitSet mine = new java.util.BitSet();
            fill(mine, i.at, i.w, i.h, columns);
            if (mine.intersects(want)) out.add(i); else b.or(mine);
        }
        java.util.Collections.sort(out, new java.util.Comparator<Item>() { @Override public int compare(Item x, Item y) { return y.w * y.h - x.w * x.h; } });      // the big ones choose first
        java.util.Map<Item, Integer> to = new java.util.IdentityHashMap<Item, Integer>();
        for (Item i : out) {
            int s = nearest(b, i.at, i.w, i.h, columns, rows);
            if (s < 0) return null;
            fill(b, s, i.w, i.h, columns);
            to.put(i, s);
        }
        return to;
    }

    /** Gives a place to everything that hasn't got one, or whose place is taken. Returns what doesn't fit. */
    static List<Item> arrange(List<Item> l, int columns, int rows, boolean low) {
        java.util.BitSet b = new java.util.BitSet();
        List<Item> lost = new ArrayList<Item>(), left = new ArrayList<Item>();
        int have = 0;
        for (Item i : l) {
            i.w = Math.min(i.w, columns);
            if (clear(b, i.at, i.w, i.h, columns, low ? rows : 1000)) { fill(b, i.at, i.w, i.h, columns); have++; } else { i.at = -1; lost.add(i); }
        }
        if (have == 0) {                                                  // from before there were gaps: keep the order and look it had
            int[] w = new int[l.size()], h = new int[l.size()];
            for (int n = 0; n < w.length; n++) { w[n] = l.get(n).w; h[n] = l.get(n).h; }
            int[] at = pack(w, h, columns);
            if (!low || at[w.length] <= rows) {
                for (int n = 0; n < w.length; n++) l.get(n).at = at[n] + (low ? (rows - at[w.length]) * columns : 0);
                return left;
            }
        }
        for (Item i : lost) {
            i.at = free(l, i.w, i.h, columns, rows, low);
            if (i.at < 0 && !low) i.at = free(l, i.w, i.h, columns, rows + 100, false);
            if (i.at < 0) left.add(i);
        }
        return left;
    }

    static final int ROW = 2;
    /** The "All apps" button. It lives in the shared row, wherever you put it. */
    static final String ALL = "@all";

    static Shelf read(String json) {
        Shelf s = new Shelf();
        try {
            JSONArray both = new JSONArray(json);
            for (int p = 0; p < both.length(); p++) {
                JSONArray a = both.getJSONArray(p);
                if (p > ROW) s.addPage("Page " + p);
                for (int i = 0; i < a.length(); i++) {
                    JSONObject o = a.optJSONObject(i);
                    if (o == null) { s.pages.get(p).add(new Item(a.getString(i))); continue; }
                    if (o.has("page")) { s.names.set(p, o.getString("page")); continue; }
                    Item f = o.has("widget") ? new Item(o.getInt("widget"), o.optString("name"), Math.max(1, o.optInt("w", 2)), Math.max(1, o.optInt("h", 2))) : new Item(o.has("app") ? o.getString("app") : null);
                    f.at = o.optInt("at", -1);
                    if (f.app != null) { s.pages.get(p).add(f); continue; }
                    f.name = o.optString("name", "Folder");
                    f.inside = new ArrayList<String>();
                    JSONArray in = o.getJSONArray("apps");
                    for (int k = 0; k < in.length(); k++) f.inside.add(in.getString(k));
                    s.pages.get(p).add(f);
                }
            }
            if (both.length() < 3) s.makeRow();
        } catch (JSONException ignored) { }
        return s;
    }

    /** The first time: what stood in the last line of the first page becomes the row that every page shares. */
    void makeRow() {
        List<Item> home = pages.get(0), row = pages.get(ROW);
        int n = home.size() % 4 == 0 ? Math.min(4, home.size()) : home.size() % 4;
        for (int i = 0; i < n; i++) row.add(home.remove(home.size() - n + i));
    }

    String write() {
        JSONArray both = new JSONArray();
        try {
            for (int p = 0; p < pages.size(); p++) {
                JSONArray a = new JSONArray();
                if (p > 0 && p != ROW) a.put(new JSONObject().put("page", names.get(p)));
                for (Item i : pages.get(p)) {
                    if (i.widget > 0) { a.put(new JSONObject().put("widget", i.widget).put("name", i.name).put("w", i.w).put("h", i.h).put("at", i.at)); continue; }
                    if (!i.folder()) { if (i.at < 0) a.put(i.app); else a.put(new JSONObject().put("app", i.app).put("at", i.at)); continue; }
                    JSONArray in = new JSONArray();
                    for (String k : i.inside) in.put(k);
                    a.put(new JSONObject().put("name", i.name).put("apps", in).put("at", i.at));
                }
                both.put(a);
            }
        } catch (JSONException ignored) { }
        return both.toString();
    }

    /** Makes sure there is exactly one "All apps" button, in the middle to begin with. */
    void button() {
        Item have = null;
        for (int p = 0; p < pages.size(); p++)
            for (int n = pages.get(p).size() - 1; n >= 0; n--)
                if (ALL.equals(pages.get(p).get(n).app)) { if (p == ROW && have == null) have = pages.get(p).get(n); else pages.get(p).remove(n); }
        if (have == null) { List<Item> row = pages.get(ROW); row.add((row.size() + 1) / 2, new Item(ALL)); }
    }

    int pageOf(Item i) { for (int p = 0; p < pages.size(); p++) if (at(pages.get(p), i) >= 0) return p; return -1; }

    static int at(List<Item> l, Item i) { for (int n = 0; n < l.size(); n++) if (l.get(n) == i) return n; return -1; }

    void remove(Item i) { int p = pageOf(i); if (p >= 0) pages.get(p).remove(at(pages.get(p), i)); i.at = -1; }

    /** Takes one app out of a folder. A folder with a single app left turns back into that app. */
    void takeOut(Item folder, String app) {
        folder.inside.remove(app);
        if (folder.inside.size() == 1) { folder.app = folder.inside.get(0); folder.inside = null; folder.name = null; }
        else if (folder.inside.isEmpty()) remove(folder);
    }

    /** Puts something in front of "before", or at the end. */
    void put(int page, Item i, Item before) {
        List<Item> l = pages.get(page);
        int n = before == null ? -1 : at(l, before);
        l.add(n < 0 ? l.size() : n, i);
    }

    /** Drops an app onto another app, which makes a folder, or onto a folder. */
    void join(Item target, String app, String name) {
        if (target.widget > 0 || app.startsWith("@")) return;
        if (!target.folder()) {
            if (target.app.equals(app)) return;
            target.inside = new ArrayList<String>();
            target.inside.add(target.app);
            target.app = null;
            target.name = name;
        }
        if (!target.inside.contains(app)) target.inside.add(app);
    }

    boolean has(String app) {
        for (List<Item> p : pages) for (Item i : p) if (i.folder() ? i.inside.contains(app) : i.app.equals(app)) return true;
        return false;
    }
}
