package io.github.nareshconda.jarvis;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import java.io.InputStream;
import java.util.List;
import org.json.JSONObject;

/** Everything the owner can change, plus the small rules about addresses. */
final class Prefs {
    private final SharedPreferences p;
    /** The owner's own starting values, from res/raw/mine.json. That file isn't part of the shared source, and nothing breaks without it. */
    private static JSONObject mine;

    Prefs(Context c) {
        p = c.getSharedPreferences("duplex", Context.MODE_PRIVATE);
        if (mine != null) return;
        JSONObject found = new JSONObject();
        int id = c.getResources().getIdentifier("mine", "raw", c.getPackageName());
        if (id != 0) try (InputStream in = c.getResources().openRawResource(id)) { byte[] b = new byte[in.available()]; int n = in.read(b); found = new JSONObject(new String(b, 0, n, "UTF-8")); } catch (Exception ignored) { }
        mine = found;
    }

    boolean ready() { return p.contains("home"); }
    String home() { return p.getString("home", mine.optString("home")); }
    String away() { return p.getString("away", ""); }
    boolean autoStart() { return p.getBoolean("auto", true); }
    boolean background() { return p.getBoolean("background", true); }
    boolean overLock() { return p.getBoolean("lock", false); }
    int quietMinutes() { return p.getInt("quiet", 10); }

    boolean wake() { return p.getBoolean("wake", false); }
    void setWake(boolean on) { p.edit().putBoolean("wake", on).apply(); }
    /** 0 strict, 1 normal, 2 easy */
    int ease() { return p.getInt("ease", 1); }
    int wakeQuiet() { return p.getInt("wakeQuiet", 45); }
    void saveWake(boolean on, int ease, int quietSeconds) { p.edit().putBoolean("wake", on).putInt("ease", ease).putInt("wakeQuiet", quietSeconds).apply(); }
    double cutoff() { return cutoff(ease()); }
    static double cutoff(int ease) { return ease == 0 ? 0.97 : ease == 1 ? 0.90 : 0.75; }

    private static String day(int ago) { java.util.Calendar c = java.util.Calendar.getInstance(); c.add(java.util.Calendar.DATE, -ago); return new java.text.SimpleDateFormat("yyyyMMdd", java.util.Locale.ROOT).format(c.getTime()); }
    /** Adds to today's listening times. Only today and yesterday are kept. */
    void listened(long locked, long open, long far) {
        long[] had = heard(0);
        String keep = "";
        for (String d : p.getString("heard", "").split(";")) if (d.startsWith(day(1))) keep = d + ";";
        p.edit().putString("heard", keep + day(0) + "," + (had[0] + locked) + "," + (had[1] + open) + "," + (had[2] + far)).apply();
    }
    long[] heard(int ago) {
        for (String d : p.getString("heard", "").split(";")) {
            String[] n = d.split(",");
            if (n.length == 4 && n[0].equals(day(ago))) return new long[] { Long.parseLong(n[1]), Long.parseLong(n[2]), Long.parseLong(n[3]) };
        }
        return new long[3];
    }

    boolean restInSaver() { return p.getBoolean("restInSaver", false); }

    // ---- glasses or a headset, and the sounds ----
    /** 0 never, 1 while the phone is locked, 2 always */
    int ears() { return p.getInt("ears", 1); }
    /** The Bluetooth name you chose. Empty means smart glasses by the usual names. */
    String earName() { return p.getString("earName", ""); }
    /** 0 quiet, 1 normal, 2 loud */
    int chime() { return p.getInt("chime", 1); }
    /** Which of the sounds in Chime. */
    int tone() { return p.getInt("tone", 0); }
    void saveEars(int when, String name, int chime, int tone) { p.edit().putInt("ears", when).putString("earName", name).putInt("chime", chime).putInt("tone", tone).apply(); }
    /** The glasses' microphone hears a clearer voice through a narrower line, so it gets a little more leeway. */
    double earCutoff() { return ease() == 0 ? 0.90 : ease() == 1 ? 0.75 : 0.60; }

    // ---- doing things in other apps ----
    /** The apps messages are sent from. */
    static final List<String> TALKING = java.util.Arrays.asList("com.whatsapp", "com.whatsapp.w4b", "com.google.android.gm", "com.samsung.android.messaging", "com.google.android.apps.messaging", "org.telegram.messenger", "org.thoughtcrime.securesms");
    private static final String[] EVERYDAY = { "com.google.android.apps.maps", "com.google.android.youtube", "com.spotify.music", "com.google.android.calendar", "com.samsung.android.calendar", "com.sec.android.app.clockpackage", "com.google.android.deskclock", "com.sec.android.gallery3d", "com.google.android.apps.photos" };
    java.util.Set<String> handsApps() {
        java.util.Set<String> all = new java.util.HashSet<String>(TALKING);
        java.util.Collections.addAll(all, EVERYDAY);
        return new java.util.HashSet<String>(p.getStringSet("handsApps", all));
    }
    void saveHandsApps(java.util.Set<String> s) { p.edit().putStringSet("handsApps", s).apply(); }
    /** Every app, also ones installed later, apart from those that are always off limits and those left out by hand. */
    boolean handsAll() { return p.getBoolean("handsAll", false); }
    java.util.Set<String> handsNot() { return new java.util.HashSet<String>(p.getStringSet("handsNot", new java.util.HashSet<String>())); }
    void saveHandsNot(java.util.Set<String> s) { p.edit().putStringSet("handsNot", s).apply(); }
    boolean handsMay(String app) { return handsAll() ? !handsNot().contains(app) : handsApps().contains(app); }
    /** A spoken yes is enough to send a message. Off unless the owner wants it. */
    boolean handsVoice() { return p.getBoolean("handsVoice", false); }

    boolean smallBox() { return p.getBoolean("small", true); }
    void setSmallBox(boolean on) { p.edit().putBoolean("small", on).apply(); }

    // ---- the home screen ----
    String haHome() { return p.getString("haHome", mine.optString("haHome")); }
    String haAway() { return p.getString("haAway", mine.optString("haAway")); }
    void saveHa(String home, String away) { p.edit().putString("haHome", home).putString("haAway", away).apply(); }
    boolean haClean() { return p.getBoolean("haClean", true); }
    // ---- colours ----
    int hue() { return p.getInt("hue", Theme.BLUE); }
    int strength() { return p.getInt("strength", 100); }
    void saveColour(int hue, int strength) { p.edit().putInt("hue", hue).putInt("strength", strength).apply(); }
    /** Which icons take the theme's colour. The others keep their own. */
    boolean tintHome() { return p.getBoolean("blueIcons", true); }
    /** These three started out as part of the home screen's switch, so until they are set they do what it does. */
    boolean tintRow() { return p.getBoolean("tintRow", tintHome()); }
    boolean tintClosed() { return p.getBoolean("tintClosed", tintHome()); }
    boolean tintFolders() { return p.getBoolean("tintFolders", tintHome()); }
    boolean tintApps() { return p.getBoolean("tintApps", false); }

    // ---- the live wallpaper ----
    static final int HUD = 0, GIF = 1, VIDEO = 2;
    int live() { return p.getInt("live", HUD); }
    /** Different for every file that is chosen. */
    String liveMark() { return live() + ":" + p.getLong("liveAt", 0); }
    void setLive(int kind) { p.edit().putInt("live", kind).putLong("liveAt", System.currentTimeMillis()).commit(); }

    void put(String key, boolean on) { p.edit().putBoolean(key, on).apply(); }
    java.util.List<PageInfo> pages() { return PageInfo.read(p.getString("pages", "[{\"t\":\"chat\",\"n\":\"Jarvis chat\"}]")); }
    void savePages(java.util.List<PageInfo> l) { p.edit().putString("pages", PageInfo.write(l)).apply(); }
    boolean hasShortcuts() { return p.contains("shortcuts"); }
    java.util.List<String> shortcuts() {
        java.util.List<String> l = new java.util.ArrayList<String>();
        for (String s : p.getString("shortcuts", "").split("\n")) if (!s.isEmpty()) l.add(s);
        return l;
    }
    String warmthFrom() { return p.getString("warmth", "weather.forecast_home"); }
    void saveWarmth(String s) { p.edit().putString("warmth", s).apply(); }

    /** The lights in the status line. */
    List<Device> devices() {
        if (p.contains("devices")) return Device.read(p.getString("devices", "[]"));
        List<Device> l = Device.read(mine.has("devices") ? mine.optJSONArray("devices").toString() : "[{\"n\":\"Jarvis\",\"k\":\"jarvis\"}]");
        for (int i = 0; i < l.size(); i++) {                              // what versions before 2.9 kept separately
            Device d = l.get(i);
            String old = d.kind.equals(Device.ENTITY) ? p.getString(d.name.equals("PS5") ? "ps5" : d.name.equals("TV") ? "tv" : "", "") : "";
            if (!old.equals("media_player.tv") && Device.entity(old)) l.set(i, new Device(d.name, d.kind, old, ""));
            if (d.at.equals("zero") && Device.address(p.getString("zero", ""))) d.ip = p.getString("zero", "");
        }
        return l;
    }
    void saveDevices(List<Device> l) { p.edit().putString("devices", Device.write(l)).apply(); }

    /** Shortcuts deleted in here. */
    java.util.Set<String> deleted() { return new java.util.HashSet<String>(p.getStringSet("deleted", new java.util.HashSet<String>())); }
    void setDeleted(String key, boolean gone) { java.util.Set<String> s = deleted(); if (gone ? s.add(key) : s.remove(key)) p.edit().putStringSet("deleted", s).apply(); }
    /** Shortcuts that were just added and still need a place on a page. */
    java.util.Set<String> arrivals() { return new java.util.HashSet<String>(p.getStringSet("arrivals", new java.util.HashSet<String>())); }
    void arrive(String key) { java.util.Set<String> s = arrivals(); s.add(key); p.edit().putStringSet("arrivals", s).commit(); }
    void arrived(java.util.Set<String> keys) { java.util.Set<String> s = arrivals(); s.removeAll(keys); p.edit().putStringSet("arrivals", s).apply(); }

    /** -1 for the plain Jarvis background, otherwise how dark the wallpaper is made, in percent. */
    int wallpaper() { return p.getInt("wallpaper", -1); }
    void setWallpaper(int dark) { p.edit().putInt("wallpaper", dark).apply(); }

    /** Null until the app pages have been set up. */
    Shelf shelf() { String s = p.getString("shelf", null); return s == null ? null : Shelf.read(s); }
    void saveShelf(Shelf s) { p.edit().putString("shelf", s.write()).apply(); }
    void saveShortcuts(java.util.List<String> l) {
        StringBuilder b = new StringBuilder();
        for (String s : l) b.append(s).append('\n');
        p.edit().putString("shortcuts", b.toString()).apply();
    }
    boolean isHa(Uri u) { String o = origin(u); return !o.isEmpty() && (o.equals(origin(Uri.parse(haHome()))) || o.equals(origin(Uri.parse(haAway())))); }
    /** An https address without a path. Null if it can't be used, empty if left empty. */
    static String site(String s) {
        s = s.trim();
        if (s.isEmpty()) return "";
        if (!s.contains("://")) s = "https://" + s;
        Uri u = Uri.parse(s);
        return origin(u).isEmpty() ? null : "https://" + u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : "");
    }

    String user() { return p.getString("user", ""); }
    String password() { return p.getString("password", ""); }
    void saveLogin(String user, String password) { p.edit().putString("user", user).putString("password", password).apply(); }

    String cfId() { return p.getString("cfId", ""); }
    String cfSecret() { return p.getString("cfSecret", ""); }
    void saveCloudflare(String id, String secret) { p.edit().putString("cfId", id).putString("cfSecret", secret).apply(); }

    void save(String home, String away, boolean auto, boolean background, boolean lock, int quiet) {
        p.edit().putString("home", home).putString("away", away).putBoolean("auto", auto)
                .putBoolean("background", background).putBoolean("lock", lock).putInt("quiet", quiet).apply();
    }

    String trusted(String origin) { return p.getString("cert:" + origin, ""); }
    void trust(String origin, String sha) { p.edit().putString("cert:" + origin, sha).apply(); }

    /** True for the exact host and port of one of the two saved addresses. */
    boolean isMine(Uri u) {
        String o = origin(u);
        return !o.isEmpty() && (o.equals(origin(Uri.parse(home()))) || o.equals(origin(Uri.parse(away()))));
    }

    static String origin(Uri u) {
        if (u == null || u.getHost() == null || !"https".equalsIgnoreCase(u.getScheme())) return "";
        return u.getHost().toLowerCase(java.util.Locale.ROOT) + ":" + port(u);
    }

    static int port(Uri u) { return u.getPort() > 0 ? u.getPort() : 443; }

    /** Tidies what was typed. Returns null if it can't be used. An empty box stays empty. */
    static String tidy(String s) {
        s = s.trim();
        if (s.isEmpty()) return "";
        if (s.toLowerCase(java.util.Locale.ROOT).startsWith("http://")) return null;     // the microphone needs https
        if (!s.contains("://")) s = "https://" + s;
        Uri u = Uri.parse(s);
        if (origin(u).isEmpty()) return null;
        String path = u.getPath();
        if (path == null || path.isEmpty() || path.equals("/")) s = s.replaceAll("/+$", "") + "/voice-duplex";
        return s;
    }
}
