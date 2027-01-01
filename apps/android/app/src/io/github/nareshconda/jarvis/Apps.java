package io.github.nareshconda.jarvis;

import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.LauncherActivityInfo;
import android.content.pm.LauncherApps;
import android.content.pm.ShortcutInfo;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.drawable.AdaptiveIconDrawable;
import android.graphics.drawable.Drawable;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.os.UserHandle;
import android.os.UserManager;
import android.util.LruCache;
import android.widget.ImageView;
import android.widget.Toast;
import java.text.Collator;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** The installed apps and the shortcuts other apps have added: finding them, drawing their icons and opening them. Work profile apps are included. */
final class Apps {
    static final class App {
        /** One of these two is set. */
        final LauncherActivityInfo info;
        final ShortcutInfo cut;
        final String label, key;
        App(LauncherActivityInfo info, long profile) {
            this.info = info;
            cut = null;
            label = String.valueOf(info.getLabel());
            key = info.getComponentName().flattenToShortString() + "#" + profile;
        }
        App(ShortcutInfo cut, long profile) {
            info = null;
            this.cut = cut;
            CharSequence l = cut.getShortLabel() != null && cut.getShortLabel().length() > 0 ? cut.getShortLabel() : cut.getLongLabel();
            label = l == null || l.length() == 0 ? "Shortcut" : l.toString();
            key = key(cut, profile);
        }
        static String key(ShortcutInfo s, long profile) { return "shortcut:" + s.getPackage() + "/" + s.getId() + "#" + profile; }
        String pkg() { return cut != null ? cut.getPackage() : info.getComponentName().getPackageName(); }
        UserHandle user() { return cut != null ? cut.getUserHandle() : info.getUser(); }
    }

    /** FLAG_MATCH_... in LauncherApps.ShortcutQuery */
    private static final int DYNAMIC = 1, PINNED = 2, MANIFEST = 8;

    private static LauncherApps la(Context c) { return (LauncherApps) c.getSystemService(Context.LAUNCHER_APPS_SERVICE); }

    @SuppressWarnings("unchecked")
    private static List<ShortcutInfo> shortcuts(Context c, UserHandle u, String pkg, ComponentName from, int flags) {
        LauncherApps.ShortcutQuery q = new LauncherApps.ShortcutQuery();
        q.setQueryFlags(flags);
        if (pkg != null) q.setPackage(pkg);
        if (from != null) q.setActivity(from);
        try { List<ShortcutInfo> l = la(c).getShortcuts(q, u); if (l != null) return l; }
        catch (RuntimeException ignored) { }                             // not the home screen, or the phone is still locked
        return new ArrayList<ShortcutInfo>();
    }

    /** Every shortcut added to this home screen. Android keeps another home screen's shortcuts hidden from us. */
    private static void addShortcuts(Context c, UserHandle u, long profile, List<App> all) {
        Set<String> gone = new Prefs(c).deleted();
        for (ShortcutInfo s : shortcuts(c, u, null, null, PINNED))
            if (!s.getPackage().equals(c.getPackageName()) && !gone.contains(App.key(s, profile))) all.add(new App(s, profile));
    }

    /** Tells Android that this home screen holds a shortcut too, or doesn't any more, so it stays when the old home screen lets go of it. */
    static void hold(Context c, App a, boolean on) {
        if (a.cut == null) return;
        Set<String> ids = new HashSet<String>();
        for (ShortcutInfo s : shortcuts(c, a.user(), a.pkg(), null, PINNED)) ids.add(s.getId());
        if (on ? !ids.add(a.cut.getId()) : !ids.remove(a.cut.getId())) return;
        try { la(c).pinShortcuts(a.pkg(), new ArrayList<String>(ids), a.user()); } catch (RuntimeException ignored) { }
    }

    /** What an app offers when you hold its icon, such as "New tab". */
    static List<ShortcutInfo> actions(Context c, App a) {
        List<ShortcutInfo> l = new ArrayList<ShortcutInfo>();
        if (a.info == null) return l;
        for (ShortcutInfo s : shortcuts(c, a.user(), a.pkg(), a.info.getComponentName(), DYNAMIC | MANIFEST)) if (s.isEnabled() && s.getShortLabel() != null) l.add(s);
        Collections.sort(l, new Comparator<ShortcutInfo>() { @Override public int compare(ShortcutInfo x, ShortcutInfo y) { return x.isDynamic() == y.isDynamic() ? x.getRank() - y.getRank() : x.isDynamic() ? 1 : -1; } });
        return l.size() > 4 ? l.subList(0, 4) : l;
    }

    static void open(Context c, ShortcutInfo s) {
        if (!s.isEnabled()) { Toast.makeText(c, s.getDisabledMessage() != null && s.getDisabledMessage().length() > 0 ? s.getDisabledMessage() : "This shortcut doesn't work any more", Toast.LENGTH_LONG).show(); return; }
        try { la(c).startShortcut(s, null, null); }
        catch (RuntimeException e) { Toast.makeText(c, "This shortcut can't be opened", Toast.LENGTH_SHORT).show(); }
    }

    private static final ExecutorService worker = Executors.newSingleThreadExecutor();
    private static final Handler main = new Handler(Looper.getMainLooper());
    private static final LruCache<String, Bitmap> icons = new LruCache<String, Bitmap>(24 * 1024 * 1024) {
        @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount(); }
    };

    interface Done { void apps(List<App> all); }

    static void load(final Context c, final Done done) {
        final Context app = c.getApplicationContext();
        worker.execute(new Runnable() {
            @Override public void run() {
                final List<App> all = new ArrayList<App>();
                LauncherApps la = (LauncherApps) app.getSystemService(Context.LAUNCHER_APPS_SERVICE);
                UserManager um = (UserManager) app.getSystemService(Context.USER_SERVICE);
                for (UserHandle u : um.getUserProfiles()) {
                    try { for (LauncherActivityInfo i : la.getActivityList(null, u)) if (!i.getComponentName().getPackageName().equals(app.getPackageName())) all.add(new App(i, um.getSerialNumberForUser(u))); }
                    catch (RuntimeException ignored) { }                 // a locked or paused profile
                    addShortcuts(app, u, um.getSerialNumberForUser(u), all);
                }
                final Collator order = Collator.getInstance();
                Collections.sort(all, new Comparator<App>() { @Override public int compare(App a, App b) { return order.compare(a.label, b.label); } });
                main.post(new Runnable() { @Override public void run() { done.apps(all); } });
            }
        });
    }

    static void forget() { icons.evictAll(); }

    /** Puts the icon in when it's ready, without holding up scrolling. */
    static void icon(final ImageView v, final App a, final boolean themed, final int size) {
        final String k = a.key + themed + size;
        v.setTag(k);
        Bitmap have = icons.get(k);
        v.setImageBitmap(have);
        if (have != null) return;
        final Context c = v.getContext().getApplicationContext();
        worker.execute(new Runnable() {
            @Override public void run() {
                Bitmap b = null;
                try { b = draw(c, a, themed, size); } catch (RuntimeException ignored) { }
                if (b == null) return;
                icons.put(k, b);
                final Bitmap ready = b;
                main.post(new Runnable() { @Override public void run() { if (k.equals(v.getTag())) v.setImageBitmap(ready); } });
            }
        });
    }

    private static Bitmap draw(Context c, App a, boolean themed, int size) {
        Drawable d = a.cut != null ? la(c).getShortcutIconDrawable(a.cut, c.getResources().getDisplayMetrics().densityDpi) : a.info.getIcon(0);
        if (d == null) d = c.getPackageManager().getDefaultActivityIcon();
        Bitmap b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        Canvas k = new Canvas(b);
        if (!themed) {
            d = c.getPackageManager().getUserBadgedIcon(d, a.user());
            d.setBounds(0, 0, size, size);
            d.draw(k);
            return b;
        }
        float r = size / 2f;
        Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setColor(Theme.c(0xFF0E212C));
        k.drawCircle(r, r, r - 1, p);
        k.save();
        Path round = new Path();
        round.addCircle(r, r, r - 2, Path.Direction.CW);
        k.clipPath(round);
        int over = Math.round(size * 0.22f);                             // these layers are made larger than the icon they show
        Drawable line = null;
        if (d instanceof AdaptiveIconDrawable) {
            try { line = (Drawable) AdaptiveIconDrawable.class.getMethod("getMonochrome").invoke(d); } catch (Exception olderAndroid) { }
            if (line != null) {
                line = line.mutate();
                line.setColorFilter(new PorterDuffColorFilter(Theme.c(0xFF7FE8FF), PorterDuff.Mode.SRC_IN));
                line.setBounds(-over, -over, size + over, size + over);
                line.draw(k);
            } else {
                Drawable back = ((AdaptiveIconDrawable) d).getBackground(), front = ((AdaptiveIconDrawable) d).getForeground();
                if (back != null) { back = back.mutate(); back.setColorFilter(blue(0.28f)); back.setBounds(-over, -over, size + over, size + over); back.draw(k); }
                if (front != null) { front = front.mutate(); front.setBounds(-over, -over, size + over, size + over); front.setColorFilter(dark(front, size) ? light() : blue(1f)); front.draw(k); }
            }
        } else {
            int in = Math.round(size * 0.17f);
            d = d.mutate();
            d.setColorFilter(blue(1f));
            d.setBounds(in, in, size - in, size - in);
            d.draw(k);
        }
        k.restore();
        p.setStyle(Paint.Style.STROKE);
        p.setStrokeWidth(Math.max(1.5f, size / 90f));
        p.setColor(Theme.c(0x5900D2FF));
        k.drawCircle(r, r, r - 2, p);
        if (!a.user().equals(Process.myUserHandle())) {           // a small dot marks work apps
            p.setStyle(Paint.Style.FILL);
            p.setColor(0xFFFFC247);
            k.drawCircle(size * 0.86f, size * 0.86f, size * 0.09f, p);
        }
        return b;
    }

    /** A black or nearly black drawing, which would disappear on the dark tile. */
    private static boolean dark(Drawable d, int size) {
        Bitmap b = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888);
        d.setColorFilter(null);
        d.draw(new Canvas(b));
        long sum = 0, seen = 0;
        for (int y = 0; y < size; y += 3) for (int x = 0; x < size; x += 3) {
            int c = b.getPixel(x, y), a = Color.alpha(c);
            if (a < 60) continue;
            sum += a * (long) (0.213f * Color.red(c) + 0.715f * Color.green(c) + 0.072f * Color.blue(c));
            seen += a;
        }
        return seen > 0 && sum / seen < 62;
    }

    /** How much red, green and blue the brightest part of an icon gets. */
    private static float[] tone() { int c = Theme.c(0xFF8CEDFF); return new float[] { Color.red(c) / 255f, Color.green(c) / 255f, Color.blue(c) / 255f }; }

    /** Dark becomes light, in the theme's colour. */
    private static ColorMatrixColorFilter light() {
        float r = -0.213f, g = -0.715f, b = -0.072f;
        float[] t = tone(), m = new float[20];
        for (int i = 0; i < 3; i++) { m[i * 5] = r * t[i]; m[i * 5 + 1] = g * t[i]; m[i * 5 + 2] = b * t[i]; m[i * 5 + 4] = 255 * t[i]; }
        m[18] = 1;
        return new ColorMatrixColorFilter(new ColorMatrix(m));
    }

    /** Any colours, turned into shades of the theme's colour. */
    static ColorMatrixColorFilter blue(float s) {
        float r = 0.213f, g = 0.715f, b = 0.072f;
        float[] t = tone(), m = new float[20];
        for (int i = 0; i < 3; i++) { m[i * 5] = r * t[i] * s; m[i * 5 + 1] = g * t[i] * s; m[i * 5 + 2] = b * t[i] * s; m[i * 5 + 4] = 28 * t[i] * s; }
        m[18] = 1;
        return new ColorMatrixColorFilter(new ColorMatrix(m));
    }

    static void open(Context c, App a) {
        if (a.cut != null) { open(c, a.cut); return; }
        try { ((LauncherApps) c.getSystemService(Context.LAUNCHER_APPS_SERVICE)).startMainActivity(a.info.getComponentName(), a.info.getUser(), null, null); }
        catch (RuntimeException e) { Toast.makeText(c, a.label + " can't be opened", Toast.LENGTH_SHORT).show(); }
    }

    static void details(Context c, App a) {
        if (a.cut != null) {
            try { c.startActivity(new Intent("android.settings.APPLICATION_DETAILS_SETTINGS", Uri.fromParts("package", a.pkg(), null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (RuntimeException ignored) { }
            return;
        }
        try { ((LauncherApps) c.getSystemService(Context.LAUNCHER_APPS_SERVICE)).startAppDetailsActivity(a.info.getComponentName(), a.info.getUser(), null, null); }
        catch (RuntimeException ignored) { }
    }

    static void uninstall(Context c, App a) {
        try { c.startActivity(new Intent(Intent.ACTION_DELETE, Uri.fromParts("package", a.pkg(), null)).putExtra(Intent.EXTRA_USER, a.user()).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); }
        catch (RuntimeException ignored) { }
    }

    /** A sensible first set of shortcuts, from whatever this phone uses. */
    static List<String> suggest(Context c, List<App> all) {
        List<String> pkgs = new ArrayList<String>();
        Intent[] usual = { new Intent(Intent.ACTION_DIAL), new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_MESSAGING), new Intent("android.media.action.STILL_IMAGE_CAMERA"),
                new Intent(Intent.ACTION_VIEW, Uri.parse("https://example.com")), new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_GALLERY), new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_CALENDAR) };
        for (Intent i : usual) {
            ComponentName n = i.resolveActivity(c.getPackageManager());
            if (n != null) pkgs.add(n.getPackageName());
        }
        Collections.addAll(pkgs, "io.homeassistant.companion.android", "com.whatsapp", "com.google.android.youtube", "com.spotify.music", "com.anthropic.claude", "com.termux", "com.android.settings");
        List<String> keys = new ArrayList<String>();
        for (String p : pkgs)
            for (App a : all)
                if (keys.size() < 11 && a.info != null && a.pkg().equals(p) && !keys.contains(a.key)) { keys.add(a.key); break; }
        return keys;
    }

    private Apps() { }
}
