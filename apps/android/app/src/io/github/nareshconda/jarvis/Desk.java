package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.appwidget.AppWidgetProviderInfo;
import android.content.ClipData;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.ShortcutInfo;
import android.graphics.Canvas;
import android.graphics.Point;
import android.graphics.RectF;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.text.TextUtils;
import android.view.DragEvent;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.KeyEvent;
import android.view.MenuItem;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.PopupMenu;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** The pages of apps and widgets: drawing them, folders, and dragging things around. */
final class Desk implements View.OnDragListener {
    interface Host { void closeDrawer(); void openDrawer(); void rebuild(int turn); void pageMenu(); }

    static final int COLUMNS = 4;
    private static final int DRAWER = -1, FOLDER = 9, ROW = Shelf.ROW;
    static final int ROW_HIGH = 66;

    /** The pages, in the shelf's order. The shared row is something of its own, so its place in here is empty. */
    final List<Grid> grids = new ArrayList<Grid>();
    final Panel row;
    private final List<TextView> hints = new ArrayList<TextView>();
    private final Widgets widgets;
    private final Activity act;
    private final Host host;
    private final Prefs prefs;
    private final FrameLayout root;
    private final Pager pager;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final TextView bin;
    /** An invisible sheet over everything that hears about drags and lets touches through. */
    private final View sheet;
    private Shelf shelf;
    private List<Apps.App> all = new ArrayList<Apps.App>();

    // the open folder
    private Shelf.Item open;
    private FrameLayout shade;
    private LinearLayout card;
    private EditText title;
    private Panel inside;

    private static final class Drag {
        int from;
        Shelf.Item item, folder;                                         // item is null when an app comes from the drawer or a folder
        String app;
        View view;
        float x0 = Float.NaN, y0;
        boolean moved, dropped;
    }
    private Drag drag;
    private View over;
    private Panel panel;
    private Grid grid;
    private int wanted = -1, turnTo = -1, aim = -1;
    private float lastX, lastY, setX = Float.NaN, setY;
    private boolean tidied;

    Desk(Activity act, Host host, Prefs prefs, FrameLayout root, Pager pager, Widgets widgets) {
        this.act = act;
        this.host = host;
        this.prefs = prefs;
        this.root = root;
        this.pager = pager;
        this.widgets = widgets;
        shelf = prefs.shelf();
        if (shelf != null) shelf.button();
        for (int i = 0; i < (shelf == null ? 3 : shelf.pages.size()); i++) {
            grids.add(i == ROW ? null : new Grid(act, COLUMNS, i == 0));
            hints.add(null);
        }
        row = new Panel(act, 5);
        bin = Ui.text(act, "Remove", 16, Theme.c(Ui.TEXT));
        bin.setGravity(Gravity.CENTER);
        bin.setVisibility(View.GONE);
        sheet = new View(act);
        sheet.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        sheet.setOnDragListener(this);
    }

    /** How many of our own pages can be swiped to. */
    int turns() { return grids.size() - 1; }
    String name(int turn) { return shelf == null ? turn == 0 ? "Home" : "Apps" : shelf.names.get(shelf.index(turn)); }
    /** How many rows a page has. The first one shares its room with the clock. */
    int rows(int page) { return page == ROW ? 1 : page < grids.size() ? grids.get(page).rows() : 6; }

    /** Any page but the first. */
    View page(int turn) {
        int i = turn < ROW ? turn : turn + 1;
        FrameLayout f = new FrameLayout(act);
        f.setPadding(dp(14), dp(18), dp(14), 0);
        TextView hint = Ui.text(act, "Room for more.\n\nHold here to add widgets, or open All apps, hold an app and drag it here.", 16, Theme.c(Ui.MUTED));
        hint.setGravity(Gravity.CENTER);
        hint.setPadding(dp(24), 0, dp(24), 0);
        hints.set(i, hint);
        f.addView(hint, new FrameLayout.LayoutParams(-1, -1));
        f.addView(grids.get(i), new FrameLayout.LayoutParams(-1, -1));
        f.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View v) { host.pageMenu(); return true; } });
        return f;
    }

    /** Goes on last, so it lies on top. */
    void cover() {
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(dp(210), dp(42), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        p.bottomMargin = dp(ROW_HIGH - 4);
        root.addView(bin, p);
        root.addView(sheet, new FrameLayout.LayoutParams(-1, -1));
    }

    private int dp(int v) { return Ui.dp(act, v); }

    private static GradientDrawable round(int colour, float radius, int edgeWidth, int edge) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(colour);
        g.setCornerRadius(radius);
        if (edgeWidth > 0) g.setStroke(edgeWidth, edge);
        return g;
    }

    // ---- drawing ----

    void apps(List<Apps.App> list) {
        all = list;
        if (drag != null) return;                                         // don't rebuild under someone's finger
        if (shelf == null) {
            shelf = new Shelf();
            for (String k : prefs.hasShortcuts() ? prefs.shortcuts() : Apps.suggest(act, all)) shelf.pages.get(0).add(new Shelf.Item(k));
            shelf.makeRow();
            shelf.button();
            if (!all.isEmpty()) prefs.saveShelf(shelf);
        }
        if (!tidied && !all.isEmpty()) {
            tidied = true;
            Set<Integer> used = new HashSet<Integer>();
            for (List<Shelf.Item> p : shelf.pages) for (Shelf.Item i : p) if (i.widget > 0) used.add(i.widget);
            widgets.tidy(used);
        }
        if (!settle()) draw();
    }

    /** Finds a place for shortcuts that were just added. Returns true if that made a new page. */
    private boolean settle() {
        Set<String> fresh = prefs.arrivals(), done = new HashSet<String>();
        int before = shelf.pages.size();
        for (Apps.App a : all) {
            if (a.cut == null || !fresh.contains(a.key)) continue;
            Apps.hold(act, a, true);
            done.add(a.key);
            if (!shelf.has(a.key)) put(room(1, 1, 1), new Shelf.Item(a.key));
        }
        if (done.isEmpty()) return false;
        prefs.arrived(done);
        prefs.saveShelf(shelf);
        if (shelf.pages.size() == before) return false;
        root.post(new Runnable() { @Override public void run() { host.rebuild(-1); } });
        return true;
    }

    /** Whether something is on the phone right now, and so takes up room. */
    private boolean here(Shelf.Item i) { return Shelf.ALL.equals(i.app) || i.widget > 0 || (i.folder() ? !contents(i).isEmpty() : find(i.app) != null); }

    /** Everything on a page that is on the phone right now. */
    private List<Shelf.Item> present(int page) {
        List<Shelf.Item> l = new ArrayList<Shelf.Item>();
        for (Shelf.Item i : shelf.pages.get(page)) if (here(i)) l.add(i);
        return l;
    }

    private boolean rowHasRoom() { return present(ROW).size() < 5; }

    /** A page with room for something, looking at one page first. Makes a new page if they are all full. */
    private int room(int first, int w, int h) {
        if (first >= 0 && first < shelf.pages.size() && spot(first, w, h) >= 0) return first;
        for (int p = first == 0 ? 0 : 1; p < shelf.pages.size(); p++) if (p != ROW && spot(p, w, h) >= 0) return p;
        return shelf.addPage(shelf.freeName());
    }

    private int spot(int page, int w, int h) { return Shelf.free(present(page), w, h, COLUMNS, rows(page), page == 0); }

    /** Puts something in the first free place of a page. */
    private void put(int page, Shelf.Item i) { i.at = spot(page, i.w, i.h); shelf.put(page, i, null); }

    /** The page on screen, if it's one of ours. */
    private int current() { return shelf == null ? -1 : shelf.index(pager.page()); }

    /** Puts a new thing on a page and shows it there. */
    private void add(Shelf.Item i, String label) {
        int at = current(), page = room(at < 0 ? 0 : at, i.w, i.h);
        boolean made = page >= grids.size();
        put(page, i);
        prefs.saveShelf(shelf);
        if (page != at) Toast.makeText(act, label + " added to " + shelf.names.get(page), Toast.LENGTH_SHORT).show();
        if (made) { host.rebuild(Shelf.turn(page)); return; }
        draw();
        if (page != at) pager.go(Shelf.turn(page), true);
    }

    void addWidget(int id, AppWidgetProviderInfo info) {
        if (shelf == null) { widgets.remove(id); return; }
        if (shelf.has("@widget" + id)) return;
        String name = String.valueOf(info.loadLabel(act.getPackageManager()));
        int[] s = Widgets.squares(info, cellW(), cellH(), 6);
        int at = current();
        if (at == 0 && spot(0, s[0], s[1]) < 0 && s[1] > 1 && spot(0, s[0], s[1] - 1) >= 0) s[1]--;       // a little less high on the first page, rather than somewhere else
        add(new Shelf.Item(id, name, s[0], s[1]), name);
    }

    float cellW() { int w = grids.get(0).cellW(); return w > 0 ? w : dp(82); }
    float cellH() { return grids.get(0).cellH(); }

    // ---- pages ----

    void addPage(String name) { int p = shelf.addPage(name.isEmpty() ? shelf.freeName() : name); prefs.saveShelf(shelf); host.rebuild(Shelf.turn(p)); }
    String freeName() { return shelf == null ? "" : shelf.freeName(); }
    boolean ready() { return shelf != null; }
    boolean mayRename() { int p = current(); return p == 1 || p > ROW; }
    boolean mayRemove() { return current() > ROW; }
    boolean mayMove(int by) { int p = current(); return p > ROW && p + by > ROW && p + by < shelf.pages.size(); }
    void renamePage(String name) { if (name.isEmpty()) return; shelf.names.set(current(), name); prefs.saveShelf(shelf); host.rebuild(pager.page()); }
    void movePage(int by) { int p = current(); if (shelf.movePage(p, by)) { prefs.saveShelf(shelf); host.rebuild(Shelf.turn(p + by)); } }
    void removePage() {
        int p = current();
        for (Shelf.Item i : shelf.pages.get(p)) if (i.widget > 0) widgets.remove(i.widget);
        shelf.removePage(p);
        prefs.saveShelf(shelf);
        host.rebuild(Shelf.turn(p) - 1);
    }

    private Apps.App find(String key) { for (Apps.App a : all) if (a.key.equals(key)) return a; return null; }

    /** The apps of a folder that are on the phone right now. */
    private List<Apps.App> contents(Shelf.Item f) {
        List<Apps.App> l = new ArrayList<Apps.App>();
        for (String k : f.inside) { Apps.App a = find(k); if (a != null) l.add(a); }
        return l;
    }

    LinearLayout cell(String label) {
        LinearLayout c = new LinearLayout(act);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setGravity(Gravity.CENTER_HORIZONTAL);
        c.setPadding(dp(2), dp(6), dp(2), dp(6));
        ImageView i = new ImageView(act);
        i.setId(android.R.id.icon);
        c.addView(i, new LinearLayout.LayoutParams(dp(54), dp(54)));
        TextView t = Ui.text(act, label, 12, Theme.c(0xFFD3E1E7));
        t.setId(android.R.id.title);
        t.setGravity(Gravity.CENTER);
        t.setSingleLine(true);
        t.setEllipsize(TextUtils.TruncateAt.END);
        t.setPadding(0, dp(5), 0, 0);
        c.addView(t, new LinearLayout.LayoutParams(-1, -2));
        return c;
    }

    private View appCell(final Apps.App a, boolean tint) {
        View c = cell(a.label);
        Apps.icon((ImageView) c.findViewById(android.R.id.icon), a, tint, dp(54));
        c.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { shut(); Apps.open(act, a); } });
        return c;
    }

    private View folderCell(final Shelf.Item f) {
        LinearLayout c = cell(f.name);
        c.removeViewAt(0);
        FrameLayout tile = new FrameLayout(act);
        tile.setId(android.R.id.icon);
        tile.setBackground(round(Theme.c(0xFF10303D), dp(18), dp(1), Theme.c(0x7300D2FF)));
        List<Apps.App> in = contents(f);
        for (int i = 0; i < Math.min(4, in.size()); i++) {
            ImageView m = new ImageView(act);
            Apps.icon(m, in.get(i), prefs.tintClosed(), dp(19));
            FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(dp(19), dp(19));
            p.leftMargin = dp(i % 2 == 0 ? 7 : 28);
            p.topMargin = dp(i < 2 ? 7 : 28);
            tile.addView(m, p);
        }
        c.addView(tile, 0, new LinearLayout.LayoutParams(dp(54), dp(54)));
        c.setContentDescription(f.name + ", folder with " + in.size() + " apps");
        c.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { openFolder(f); } });
        return c;
    }

    private View allApps() {
        View more = cell("All apps");
        ImageView i = (ImageView) more.findViewById(android.R.id.icon);
        i.setImageResource(R.drawable.ic_apps);
        i.setColorFilter(Theme.c(0xFF7FE8FF));
        i.setPadding(dp(14), dp(14), dp(14), dp(14));
        i.setBackground(round(Theme.c(0xFF0E212C), dp(27), dp(1), Theme.c(0x5900D2FF)));
        more.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { host.openDrawer(); } });
        return more;
    }

    void draw() {
        if (shelf == null) return;
        for (int p = 0; p < Math.min(grids.size(), shelf.pages.size()); p++) {
            ViewGroup to = p == ROW ? row : grids.get(p);
            if (p == ROW) row.settle(); else {
                grids.get(p).settle();
                for (Shelf.Item i : Shelf.arrange(present(p), COLUMNS, rows(p), p == 0)) { shelf.remove(i); put(1, i); }       // no place left here
            }
            to.removeAllViews();
            for (final Shelf.Item i : shelf.pages.get(p)) {
                final Apps.App a = i.folder() ? null : find(i.app);
                boolean button = Shelf.ALL.equals(i.app);
                if (i.widget > 0) {
                    Widgets.Held v = widgets.view(i.widget);
                    if (v == null) continue;                              // its app is gone, or being updated
                    v.setTag(i);
                    final int on = p;
                    v.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View x) { return begin(x, on, i, null, i.app); } });
                    to.addView(v, new Grid.Spot(i.at, i.w, i.h));
                    continue;
                }
                if (!button && (i.folder() ? contents(i).isEmpty() : a == null)) continue;       // not on the phone at the moment
                View c = button ? allApps() : i.folder() ? folderCell(i) : appCell(a, p == ROW ? prefs.tintRow() : prefs.tintHome());
                if (p == ROW) low((LinearLayout) c);
                c.setTag(i);
                final int page = p;
                c.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View v) { return begin(v, page, i, null, i.app); } });
                if (p == ROW) to.addView(c); else to.addView(c, new Grid.Spot(Math.max(0, i.at), 1, 1));
            }
            if (hints.get(p) != null) hints.get(p).setVisibility(to.getChildCount() == 0 ? View.VISIBLE : View.GONE);
        }
        count();
    }

    /** Puts the notification numbers on the icons, without redrawing anything. */
    void count() {
        if (shelf == null) return;
        for (int g = 0; g < grids.size(); g++) {
            ViewGroup p = g == ROW ? row : grids.get(g);
            for (int n = 0; n < p.getChildCount(); n++) {
                View c = p.getChildAt(n);
                if (!(c.getTag() instanceof Shelf.Item)) continue;
                Shelf.Item i = (Shelf.Item) c.getTag();
                if (i.widget > 0 || Shelf.ALL.equals(i.app)) continue;
                int sum = 0;
                if (i.folder()) for (Apps.App a : contents(i)) sum += Badges.of(a); else if (find(i.app) != null) sum = Badges.of(find(i.app));
                Badges.put(c.findViewById(android.R.id.icon), sum);
            }
        }
        if (inside != null) for (int n = 0; n < inside.getChildCount(); n++) {
            Apps.App a = find(String.valueOf(inside.getChildAt(n).getTag()));
            if (a != null) Badges.put(inside.getChildAt(n).findViewById(android.R.id.icon), Badges.of(a));
        }
    }

    /** A tile for the bottom row: no name under it, so the row stays low. */
    private void low(LinearLayout c) {
        View t = c.findViewById(android.R.id.title);
        if (c.getContentDescription() == null) c.setContentDescription(((TextView) t).getText());
        t.setVisibility(View.GONE);
        c.setPadding(0, dp(6), 0, dp(6));
    }

    /** Which set of icons is under the finger: a page's own, the shared row, or none. */
    private int under(float x, float y) {
        if (local(row, x, y)[1] > -dp(4)) return ROW;
        return current();
    }

    private void save() { prefs.saveShelf(shelf); draw(); }

    // ---- folders ----

    boolean folderOpen() { return open != null; }

    private void openFolder(final Shelf.Item f) {
        shut();
        open = f;
        shade = new FrameLayout(act);
        shade.setBackgroundColor(Theme.c(0xB3040B10));
        shade.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { shut(); } });
        card = new LinearLayout(act);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setClickable(true);
        card.setBackground(round(Theme.c(Ui.CARD), dp(26), dp(1), Theme.c(0x4000D2FF)));
        card.setPadding(dp(10), dp(10), dp(10), dp(14));
        title = new EditText(act);
        title.setText(f.name);
        title.setSelectAllOnFocus(true);
        title.setSingleLine(true);
        title.setTextSize(19);
        title.setTextColor(Theme.c(Ui.TEXT));
        title.setGravity(Gravity.CENTER);
        title.setBackgroundColor(0);
        title.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        title.setImeOptions(EditorInfo.IME_ACTION_DONE);
        title.setContentDescription("Folder name");
        title.setOnEditorActionListener(new TextView.OnEditorActionListener() { @Override public boolean onEditorAction(TextView v, int id, KeyEvent e) { keyboardAway(); title.clearFocus(); return true; } });
        card.setFocusableInTouchMode(true);                              // so the name isn't selected straight away
        card.addView(title, new LinearLayout.LayoutParams(-1, dp(52)));
        inside = new Panel(act, COLUMNS);
        for (final Apps.App a : contents(f)) {
            View c = appCell(a, prefs.tintFolders());
            c.setTag(a.key);
            c.setOnLongClickListener(new View.OnLongClickListener() { @Override public boolean onLongClick(View v) { return begin(v, FOLDER, null, f, a.key); } });
            inside.addView(c);
        }
        ScrollView scroll = new ScrollView(act);
        scroll.addView(inside, new FrameLayout.LayoutParams(-1, -2));
        count();
        card.addView(scroll, new LinearLayout.LayoutParams(-1, -2));
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER);
        p.leftMargin = p.rightMargin = dp(20);
        p.topMargin = p.bottomMargin = dp(60);
        shade.addView(card, p);
        root.addView(shade, root.indexOfChild(bin), new FrameLayout.LayoutParams(-1, -1));
        shade.setAlpha(0);
        shade.animate().alpha(1).setDuration(140).start();
        card.setScaleX(0.9f);
        card.setScaleY(0.9f);
        card.animate().scaleX(1).scaleY(1).setDuration(140).start();
        card.requestFocus();
    }

    private void keyboardAway() { ((InputMethodManager) act.getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(root.getWindowToken(), 0); }

    /** Closes the folder and keeps its name. */
    void shut() {
        if (open == null) return;
        keyboardAway();
        String n = title.getText().toString().trim();
        Shelf.Item f = open;
        open = null;
        root.removeView(shade);
        shade = null;
        inside = null;
        if (f.folder() && !n.isEmpty() && !n.equals(f.name)) {
            f.name = n;
            if (drag == null) save(); else prefs.saveShelf(shelf);
        }
    }

    /** A first name for a new folder: the kind of app it holds, if Android knows. */
    private String suggest(String... keys) {
        for (String k : keys) {
            Apps.App a = find(k);
            if (a == null || a.info == null) continue;
            try {
                int kind = ApplicationInfo.class.getField("category").getInt(a.info.getApplicationInfo());
                Object t = kind < 0 ? null : ApplicationInfo.class.getMethod("getCategoryTitle", Context.class, int.class).invoke(null, act, kind);
                if (t != null) return t.toString();
            } catch (Exception ignored) { }
        }
        return "Folder";
    }

    // ---- dragging ----

    /** An app held in the drawer. */
    boolean fromDrawer(View v, Apps.App a) { return begin(v, DRAWER, null, null, a.key); }

    private boolean begin(View v, int from, Shelf.Item item, Shelf.Item folder, String app) {
        if (drag != null || shelf == null) return true;
        final Drag d = new Drag();
        d.from = from;
        d.item = item;
        d.folder = folder;
        d.app = app;
        d.view = v;
        final boolean widget = item != null && item.widget > 0;
        final View icon = widget ? v : v.findViewById(android.R.id.icon);
        View.DragShadowBuilder shadow = new View.DragShadowBuilder(icon) {
            private final float BIG = widget ? 0.94f : 1.2f;
            @Override public void onProvideShadowMetrics(Point size, Point touch) { size.set(Math.max(1, Math.round(icon.getWidth() * BIG)), Math.max(1, Math.round(icon.getHeight() * BIG))); touch.set(size.x / 2, Math.round(size.y * (widget ? 0.5f : 0.62f))); }
            @Override public void onDrawShadow(Canvas c) { c.scale(BIG, BIG); icon.draw(c); }
        };
        drag = d;
        ClipData clip = new ClipData("app", new String[] { "application/x-jarvis-app" }, new ClipData.Item("app"));
        if (!v.startDrag(clip, shadow, d, 512)) { drag = null; menu(d); }                // 512 = solid, not see-through
        return true;
    }

    @Override public boolean onDrag(View v, DragEvent e) {
        final Drag d = drag;
        if (d == null || e.getLocalState() != d && e.getAction() == DragEvent.ACTION_DRAG_STARTED) return false;
        switch (e.getAction()) {
            case DragEvent.ACTION_DRAG_STARTED: return true;
            case DragEvent.ACTION_DRAG_LOCATION: hover(d, e.getX(), e.getY()); return true;
            case DragEvent.ACTION_DROP: d.dropped = true; drop(d, e.getX(), e.getY()); return true;
            case DragEvent.ACTION_DRAG_EXITED: clear(); return true;
            case DragEvent.ACTION_DRAG_ENDED: finish(); return true;
            default: return true;
        }
    }

    private void hover(Drag d, float x, float y) {
        if (Float.isNaN(d.x0)) { d.x0 = x; d.y0 = y; }
        if (!d.moved) {
            if (Math.hypot(x - d.x0, y - d.y0) < dp(14)) return;
            d.moved = true;
            if (d.from == DRAWER) { host.closeDrawer(); if (current() < 0) pager.go(0, false); }
            else {
                bin.setBackground(round(0xFF2A1518, dp(21), dp(1), 0x99FF7A7A));
                if (!Shelf.ALL.equals(d.app)) bin.setVisibility(View.VISIBLE);      // that button can move, but not go
                if (d.from == FOLDER) inside.lift(d.view); else if (d.from == ROW) row.lift(d.view); else grids.get(d.from).lift(d.view);
            }
        }
        if (open != null && !hits(card, x, y, dp(18))) shut();           // pulled out of the folder
        boolean onBin = bin.getVisibility() == View.VISIBLE && hits(bin, x, y, dp(3));
        bin.setScaleX(onBin ? 1.12f : 1);
        bin.setScaleY(onBin ? 1.12f : 1);
        if (onBin) { clear(); return; }
        turn(open != null ? -1 : x < dp(24) && pager.page() > 0 ? Math.min(pager.page(), turns()) - 1 : x > root.getWidth() - dp(24) && pager.page() + 1 < turns() ? pager.page() + 1 : -1);

        int spot = under(x, y);
        if (!belongs(d, spot)) { clear(); return; }
        if (open == null && spot >= 0 && spot != ROW) { over(d, spot, x, y); return; }
        ungrid();
        Panel now = open != null ? inside : spot == ROW ? row : null;
        if (now != panel) { clear(); panel = now; if (now != null) now.holding(1, 1); }
        if (now == null) return;
        float[] in = local(now, x, y);
        if (in[1] < -dp(20)) { clear(); return; }
        View there = now.showing(in[0], in[1]);
        boolean onto = open == null && joins(d, there) && now.off(there, in[0], in[1]) < dp(27);
        light(onto ? there : null);
        if (onto) { want(-1); return; }
        if (open == null && d.from != ROW && !rowHasRoom()) { clear(); return; }             // no room, but a folder is still fine
        lastX = x;
        lastY = y;
        if (now.gap() >= 0 && !Float.isNaN(setX) && Math.hypot(x - setX, y - setY) < dp(12)) return;    // things just made room, so wait until the finger really moves
        want(now.place(in[0], in[1]));
    }

    /** Whether the held app would make a folder with what's under it. */
    private static boolean joins(Drag d, View there) {
        return d.app != null && !d.app.startsWith("@") && there != null && there.getTag() instanceof Shelf.Item && !String.valueOf(((Shelf.Item) there.getTag()).app).startsWith("@");
    }

    /** Held over a page, where things can go anywhere. */
    private void over(Drag d, int page, float x, float y) {
        if (panel != null) { clear(); panel = null; }
        Grid g = grids.get(page);
        if (g != grid) { ungrid(); grid = g; g.widen(true); }
        float[] in = local(g, x, y);
        if (in[1] < -dp(20)) { light(null); aimAt(-1); return; }          // over the clock or the ask bar
        View there = g.showing(in[0], in[1]);
        boolean onto = joins(d, there) && g.off(there, in[0], in[1]) < dp(27);
        light(onto ? there : null);
        if (onto) { aimAt(-1); return; }
        int w = width(d), h = height(d), at = g.square(in[0], in[1], w, h);
        if (at == aim) return;
        Map<Shelf.Item, Integer> aside = Shelf.makeRoom(present(page), d.item, at, w, h, COLUMNS, g.rows());
        aimAt(at);
        if (aside == null) g.mark(at, w, h, null, true);
        else if (aside.isEmpty()) { g.mark(at, w, h, null, false); root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); }
        else { g.mark(at, w, h, null, false); main.postDelayed(push, 320); }      // others step aside once the finger rests
    }

    private static int width(Drag d) { return d.item == null ? 1 : d.item.w; }
    private static int height(Drag d) { return d.item == null ? 1 : d.item.h; }

    private void aimAt(int at) {
        aim = at;
        main.removeCallbacks(push);
        if (at < 0 && grid != null) grid.clear();
    }

    private final Runnable push = new Runnable() {
        @Override public void run() {
            if (drag == null || grid == null || aim < 0) return;
            int w = width(drag), h = height(drag);
            Map<Shelf.Item, Integer> aside = Shelf.makeRoom(present(grids.indexOf(grid)), drag.item, aim, w, h, COLUMNS, grid.rows());
            grid.mark(aim, w, h, aside, aside == null);
            root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        }
    };

    private void ungrid() { aimAt(-1); if (grid != null) grid.widen(false); grid = null; }

    /** The All apps button stays in the shared row, and widgets stay out of it. */
    private static boolean belongs(Drag d, int page) { return Shelf.ALL.equals(d.app) ? page == ROW : page != ROW || d.item == null || d.item.widget == 0; }

    private boolean hits(View v, float x, float y, int extra) {
        float[] in = local(v, x, y);
        return in[0] >= -extra && in[1] >= -extra && in[0] <= v.getWidth() + extra && in[1] <= v.getHeight() + extra;
    }

    private float[] local(View v, float x, float y) {
        int[] a = new int[2], b = new int[2];
        v.getLocationInWindow(a);
        sheet.getLocationInWindow(b);
        return new float[] { x + b[0] - a[0], y + b[1] - a[1] };
    }

    /** Asks for a gap, but only once the finger has rested a moment, so passing over things doesn't shuffle them. */
    private void want(int at) {
        if (at == wanted) return;
        wanted = at;
        main.removeCallbacks(make);
        if (at >= 0) main.postDelayed(make, 240);
    }

    private final Runnable make = new Runnable() {
        @Override public void run() {
            if (drag == null || panel == null || wanted < 0 || panel.gap() == wanted) return;
            panel.open(wanted);
            setX = lastX;
            setY = lastY;
            root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        }
    };

    /** Shows which icon it would join. */
    private void light(View v) {
        if (v == over) return;
        if (over != null) over.findViewById(android.R.id.icon).animate().scaleX(1).scaleY(1).setDuration(100).start();
        over = v;
        if (v != null) v.findViewById(android.R.id.icon).animate().scaleX(1.22f).scaleY(1.22f).setDuration(100).start();
    }

    private void turn(int to) {
        if (to == turnTo) return;
        turnTo = to;
        main.removeCallbacks(turnPage);
        if (to >= 0) main.postDelayed(turnPage, 550);
    }

    private final Runnable turnPage = new Runnable() { @Override public void run() { if (drag != null && turnTo >= 0) { clear(); pager.go(turnTo, true); turnTo = -1; } } };

    private void clear() {
        light(null);
        want(-1);
        setX = Float.NaN;
        if (panel != null && panel.gap() >= 0) panel.open(-1);
        aimAt(-1);
    }

    private void drop(Drag d, float x, float y) {
        if (!d.moved) { finish(); menu(d); return; }
        boolean onBin = bin.getVisibility() == View.VISIBLE && hits(bin, x, y, dp(3));
        if (onBin) { take(d); letGo(d); finish(); save(); return; }
        if (open != null) {                                               // a new place within the folder
            int n = inside.gap() >= 0 ? inside.gap() : wanted;
            if (n >= 0) {
                View before = inside.other(n);
                d.folder.inside.remove(d.app);
                int at = before == null ? -1 : d.folder.inside.indexOf(before.getTag());
                d.folder.inside.add(at < 0 ? d.folder.inside.size() : at, d.app);
            }
            Shelf.Item f = d.folder;
            finish();
            shut();
            save();
            openFolder(f);
            return;
        }
        if (over != null) {
            Shelf.Item target = (Shelf.Item) over.getTag();
            if (target != d.folder && target != d.item) {
                String was = target.app;
                take(d);
                shelf.join(target, d.app, suggest(d.app, was));
            }
            finish();
            save();
            return;
        }
        int page = under(x, y);
        if (page < 0 || !belongs(d, page)) { finish(); draw(); return; }
        Shelf.Item moving = d.item != null ? d.item : new Shelf.Item(d.app);
        if (page == ROW) {
            float[] in = local(row, x, y);
            if (d.from != ROW && !rowHasRoom()) { refuse("The bottom row is full. Move one out first, or make a folder."); return; }
            View before = row.other(row.gap() >= 0 ? row.gap() : row.place(in[0], in[1]));
            Shelf.Item next = before == null ? null : (Shelf.Item) before.getTag();
            take(d);
            shelf.put(ROW, moving, next);
        } else {
            Grid g = grids.get(page);
            float[] in = local(g, x, y);
            if (in[1] < -dp(20)) { finish(); draw(); return; }
            int at = g.square(in[0], in[1], moving.w, moving.h);
            Map<Shelf.Item, Integer> aside = Shelf.makeRoom(present(page), d.item, at, moving.w, moving.h, COLUMNS, g.rows());
            if (aside == null) { refuse("There isn't room for it there. Try another place, or hold an empty spot to add a page."); return; }
            take(d);
            for (Map.Entry<Shelf.Item, Integer> e : aside.entrySet()) e.getKey().at = e.getValue();
            moving.at = at;
            shelf.put(page, moving, null);
        }
        if (d.from == DRAWER && find(d.app) != null) Apps.hold(act, find(d.app), true);
        finish();
        save();
    }

    private void refuse(String why) { Toast.makeText(act, why, Toast.LENGTH_LONG).show(); finish(); draw(); }

    /** Removes it from where it came from. */
    private void take(Drag d) {
        if (d.item != null) shelf.remove(d.item);
        else if (d.folder != null) shelf.takeOut(d.folder, d.app);
    }

    /** A widget that was removed doesn't need to be kept up to date any more. */
    private void letGo(Drag d) { if (d.item != null && d.item.widget > 0) widgets.remove(d.item.widget); }

    /** Everything back to normal, whatever happened. */
    private void finish() {
        main.removeCallbacks(make);
        main.removeCallbacks(turnPage);
        wanted = turnTo = -1;
        setX = Float.NaN;
        light(null);
        ungrid();
        row.settle();
        for (Grid g : grids) if (g != null) g.settle();
        if (inside != null) inside.settle();
        panel = null;
        bin.setVisibility(View.GONE);
        drag = null;
    }

    // ---- held, but not moved ----

    private void menu(final Drag d) {
        if (Shelf.ALL.equals(d.app)) { Toast.makeText(act, "Drag it along this row to move it", Toast.LENGTH_SHORT).show(); return; }
        final Apps.App a = d.app == null ? null : find(d.app);
        if (d.item != null && d.item.widget > 0) { crop(d.item); return; }
        PopupMenu m = new PopupMenu(act, d.view);
        final List<ShortcutInfo> does = a == null ? new ArrayList<ShortcutInfo>() : Apps.actions(act, a);
        for (int i = 0; i < does.size(); i++) m.getMenu().add(0, 100 + i, 0, does.get(i).getShortLabel());
        if (d.from == DRAWER) m.getMenu().add(0, 1, 0, "Add to home screen");
        else if (d.item != null && d.item.folder()) { m.getMenu().add(0, 2, 0, "Open or rename"); m.getMenu().add(0, 3, 0, "Take the apps out"); m.getMenu().add(0, 4, 0, "Remove folder"); }
        else m.getMenu().add(0, 4, 0, d.from == FOLDER ? "Remove from folder" : "Remove from home screen");
        if (a != null) { m.getMenu().add(0, 5, 0, "App info"); if (a.cut == null) m.getMenu().add(0, 6, 0, "Uninstall"); else m.getMenu().add(0, 9, 0, "Delete shortcut"); }
        m.setOnMenuItemClickListener(new PopupMenu.OnMenuItemClickListener() {
            @Override public boolean onMenuItemClick(MenuItem i) {
                if (i.getItemId() >= 100) { shut(); host.closeDrawer(); Apps.open(act, does.get(i.getItemId() - 100)); return true; }
                switch (i.getItemId()) {
                    case 1: host.closeDrawer(); Apps.hold(act, a, true); add(new Shelf.Item(a.key), a.label); return true;
                    case 2: openFolder(d.item); return true;
                    case 3: {
                        int page = shelf.pageOf(d.item);
                        if (page < 0) return true;
                        List<Shelf.Item> all = new ArrayList<Shelf.Item>();
                        for (String k : d.item.inside) all.add(new Shelf.Item(k));
                        String was = shelf.write();
                        shelf.remove(d.item);
                        for (Shelf.Item x : all) {
                            boolean fits = page == ROW ? rowHasRoom() || !here(x) : spot(page, 1, 1) >= 0;
                            if (!fits) { shelf = Shelf.read(was); draw(); Toast.makeText(act, "There isn't room for them on this page", Toast.LENGTH_SHORT).show(); return true; }
                            if (page == ROW) shelf.put(page, x, null); else put(page, x);
                        }
                        break;
                    }
                    case 4: { Shelf.Item f = d.folder; take(d); letGo(d); shut(); save(); if (f != null && f.folder()) openFolder(f); return true; }
                    case 5: if (a != null) Apps.details(act, a); return true;
                    case 9: delete(a); return true;
                    default: if (a != null) Apps.uninstall(act, a); return true;
                }
                save();
                return true;
            }
        });
        m.show();
    }

    /** Takes a shortcut off every page and out of All apps. */
    private void delete(Apps.App a) {
        prefs.setDeleted(a.key, true);
        Apps.hold(act, a, false);
        for (List<Shelf.Item> p : shelf.pages)
            for (Shelf.Item i : new ArrayList<Shelf.Item>(p)) { if (i.folder() && i.inside.contains(a.key)) shelf.takeOut(i, a.key); else if (a.key.equals(i.app)) shelf.remove(i); }
        shut();
        prefs.saveShelf(shelf);
        host.rebuild(pager.page() < turns() ? pager.page() : 0);
    }

    // ---- the frame around a widget ----

    private Crop crop;
    private LinearLayout tools;

    boolean cropping() { return crop != null; }

    /** Puts the frame away. */
    void uncrop() {
        if (crop == null) return;
        root.removeView(crop);
        root.removeView(tools);
        crop = null;
        tools = null;
        for (Grid g : grids) if (g != null) g.widen(false);
        prefs.saveShelf(shelf);
    }

    private RectF frame(Grid g, Shelf.Item i) {
        float[] o = local(g, 0, 0);
        float x = g.left(i.at) - o[0], y = g.top(i.at) - o[1];
        return new RectF(x, y, x + i.w * g.cellW(), y + i.h * g.cellH());
    }

    private void crop(final Shelf.Item i) {
        uncrop();
        final int page = shelf.pageOf(i);
        if (page < 0 || page == ROW) return;
        final Grid g = grids.get(page);
        g.widen(true);
        final String before = shelf.write();
        final List<Shelf.Item> others = present(page);
        final int[] rest = new int[others.size()];                        // where everything stood, so what stepped aside comes back when you pull the frame in again
        for (int n = 0; n < rest.length; n++) rest[n] = others.get(n).at;
        final Crop c = crop = new Crop(act, frame(g, i), new Crop.Listener() {
            @Override public RectF pulled(RectF to) {
                float[] o = local(g, 0, 0);
                int l = Math.max(0, Math.min(COLUMNS - 1, Math.round((to.left + o[0]) / g.cellW()))), r = Math.max(l + 1, Math.min(COLUMNS, Math.round((to.right + o[0]) / g.cellW())));
                int off = g.top(0) / -g.cellH();                          // rows above the first one showing
                int t = Math.max(0, Math.min(g.rows() - 1, Math.round((to.top + o[1]) / g.cellH()) + off)), b = Math.max(t + 1, Math.min(g.rows(), Math.round((to.bottom + o[1]) / g.cellH()) + off));
                int at = t * COLUMNS + l, w = r - l, h = b - t;
                if (at == i.at && w == i.w && h == i.h) return frame(g, i);
                int[] now = new int[rest.length];
                for (int n = 0; n < rest.length; n++) { now[n] = others.get(n).at; others.get(n).at = rest[n]; }
                Map<Shelf.Item, Integer> aside = Shelf.makeRoom(others, i, at, w, h, COLUMNS, g.rows());
                if (aside == null) for (int n = 0; n < rest.length; n++) others.get(n).at = now[n];
                else {
                    for (Map.Entry<Shelf.Item, Integer> e : aside.entrySet()) e.getKey().at = e.getValue();
                    i.at = at;
                    i.w = w;
                    i.h = h;
                    g.settle();
                    g.widen(true);
                    for (int n = 0; n < g.getChildCount(); n++) { Shelf.Item x = (Shelf.Item) g.getChildAt(n).getTag(); g.getChildAt(n).setLayoutParams(new Grid.Spot(x.at, x.w, x.h)); }
                    root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
                }
                return frame(g, i);
            }
            @Override public void done() { uncrop(); }
        });
        root.addView(c, new FrameLayout.LayoutParams(-1, -1));
        g.getViewTreeObserver().addOnGlobalLayoutListener(new android.view.ViewTreeObserver.OnGlobalLayoutListener() {
            @Override public void onGlobalLayout() { if (crop != c) g.getViewTreeObserver().removeOnGlobalLayoutListener(this); else c.at(frame(g, i)); }
        });
        tools = new LinearLayout(act);
        tools.setBackground(round(Theme.c(Ui.RAISED), dp(24), dp(1), Theme.c(0x5900D2FF)));
        tools.setPadding(dp(6), 0, dp(6), 0);
        tool("Remove", 0xFFFF8A8A, new Runnable() { @Override public void run() { uncrop(); shelf.remove(i); widgets.remove(i.widget); save(); } });
        if (widgets.canChange(i.widget)) tool("Settings", Theme.c(Ui.TEXT), new Runnable() { @Override public void run() { uncrop(); widgets.change(i.widget); } });
        tool("Undo", Theme.c(Ui.TEXT), new Runnable() { @Override public void run() { shelf = Shelf.read(before); uncrop(); draw(); } });
        tool("Done", Theme.c(Ui.CYAN), new Runnable() { @Override public void run() { uncrop(); } });
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-2, dp(48), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        p.bottomMargin = dp(ROW_HIGH + 34);
        root.addView(tools, p);
    }

    private void tool(String name, int colour, final Runnable does) {
        TextView t = Ui.text(act, name, 16, colour);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(16), 0, dp(16), 0);
        t.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { does.run(); } });
        tools.addView(t, new LinearLayout.LayoutParams(-2, -1));
    }
}
