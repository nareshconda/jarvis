package io.github.nareshconda.jarvis;

import android.content.Context;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.RouteInfo;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.util.ArrayList;
import java.util.List;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

/** Which machines are on, and the temperature. Asks Jarvis, and checks from the phone itself where Jarvis can't say. */
final class Status {
    interface Shown { void status(List<Device> devices, Boolean[] on, String warmth); }

    /** Null means not known. */
    private Boolean[] on = new Boolean[0];
    private List<Device> devices = new ArrayList<Device>();
    private String warmth = "";
    private final Context c;
    private final Prefs prefs;
    private final Shown shown;
    private final Handler main = new Handler(Looper.getMainLooper());
    private volatile boolean busy;
    private long noLoginBefore, boardAgain, pingAgain;

    Status(Context c, Prefs prefs, Shown shown) { this.c = c.getApplicationContext(); this.prefs = prefs; this.shown = shown; }

    void refresh() {
        if (busy) return;
        busy = true;
        new Thread("status") {
            @Override public void run() { try { look(); } catch (RuntimeException ignored) { } finally { busy = false; } }
        }.start();
    }

    private void tell() {
        final Boolean[] now = on.clone();
        final List<Device> all = devices;
        final String w = warmth;
        main.post(new Runnable() { @Override public void run() { shown.status(all, now, w); } });
    }

    private void look() {
        List<Device> want = prefs.devices();
        if (!Device.write(want).equals(Device.write(devices))) { on = new Boolean[want.size()]; devices = want; }
        String home = prefs.home(), away = prefs.away();
        if (home.isEmpty()) { tell(); return; }
        boolean near = MainActivity.reachable(home), machines = false, addresses = false;
        String base = root(near || away.isEmpty() ? home : away), ids = prefs.warmthFrom(), ips = "";
        for (Device d : devices) {
            if (d.kind.equals(Device.ENTITY)) ids += "," + d.at;
            if (d.kind.equals(Device.ADDRESS)) { addresses = true; ips += (ips.isEmpty() ? "?ip=" : "&ip=") + d.at; }
            machines |= d.kind.equals(Device.MACHINE);
        }
        JSONObject w = near || !away.isEmpty() ? get(base + "/api/home/states?ids=" + ids, near, 9000) : null, states = w == null ? null : w.optJSONObject("states");
        boolean there = answered;
        if (w != null) { String t = read(w); if (!t.isEmpty()) warmth = t; }
        if (there) { for (int i = 0; i < on.length; i++) if (devices.get(i).kind.equals(Device.JARVIS)) on[i] = true; }
        boolean missing = entities(states);
        if (missing && states != null && SystemClock.elapsedRealtime() >= boardAgain) {
            boardAgain = SystemClock.elapsedRealtime() + 1800000;         // Jarvis shares some kinds, such as a media player, only once it has read the dashboards they're on
            tell();
            if (get(base + "/api/home/board", near, 20000) != null && (w = get(base + "/api/home/states?ids=" + ids, near, 9000)) != null) entities(w.optJSONObject("states"));
        }
        if (there) tell();
        if (!there) { alone(home); tell(); return; }
        if (addresses) {
            JSONObject got = SystemClock.elapsedRealtime() < pingAgain ? null : get(base + "/api/device_ping" + ips, near, 15000), all = got == null ? null : got.optJSONObject("ips");
            if (got == null && SystemClock.elapsedRealtime() >= pingAgain) pingAgain = SystemClock.elapsedRealtime() + 600000;       // this Jarvis can't do it yet
            for (int i = 0; i < on.length; i++) {
                Device d = devices.get(i);
                if (d.kind.equals(Device.ADDRESS)) on[i] = all != null && all.has(d.at) ? Boolean.valueOf(all.optBoolean(d.at)) : near ? Boolean.valueOf(ping(d.at)) : null;       // at home the phone can ask itself
            }
            tell();
        }
        if (!machines) return;
        JSONObject s = get(base + "/api/pc_status", near, 40000);          // it waits for machines that are off
        for (int i = 0; i < on.length; i++) {
            Device d = devices.get(i);
            if (!d.kind.equals(Device.MACHINE)) continue;
            JSONObject one = s == null ? null : s.optJSONObject(d.at);
            on[i] = one == null ? null : Boolean.valueOf(one.optString("text").startsWith("Online"));
            String at = one == null && near ? where(d) : null;
            if (at != null) on[i] = ping(at);
        }
        tell();
    }

    /** Fills in what Home Assistant said. Returns true if it left some out. */
    private boolean entities(JSONObject states) {
        boolean missing = false;
        for (int i = 0; i < on.length; i++) {
            Device d = devices.get(i);
            if (!d.kind.equals(Device.ENTITY)) continue;
            JSONObject one = states == null ? null : states.optJSONObject(d.at);
            missing |= one == null;
            on[i] = one == null ? null : Device.power(one.optString("state"));
        }
        return missing;
    }

    /** Where the phone itself can ping something, or null. */
    private String where(Device d) { return d.kind.equals(Device.ADDRESS) ? d.at : !d.ip.isEmpty() ? d.ip : d.kind.equals(Device.MACHINE) && d.at.equals("zero") ? zero() : null; }

    /** Jarvis isn't answering. If anything else at home does, then we're home and Jarvis is the one that's off. */
    private void alone(String home) {
        String host = Uri.parse(home).getHost();
        boolean any = false;
        Boolean[] found = new Boolean[on.length];
        for (int i = 0; i < found.length; i++) {
            Device d = devices.get(i);
            String at = d.kind.equals(Device.JARVIS) ? CfAccess.isPublicName(host) ? null : host : d.kind.equals(Device.ENTITY) ? null : where(d);
            if (at != null) { found[i] = ping(at); any |= found[i]; }
        }
        on = any ? found : new Boolean[on.length];
    }

    /** Something else from Jarvis, logged in the same way. Null if it can't be had. */
    JSONObject jarvis(String path, int patience) {
        String home = prefs.home(), away = prefs.away();
        boolean near = MainActivity.reachable(home);
        return !near && away.isEmpty() ? null : get(root(near ? home : away) + path, near, patience);
    }

    private static String root(String voice) { return voice.replaceFirst("/voice[^/]*/?$", "").replaceFirst("/+$", ""); }

    private boolean answered;

    private JSONObject get(String url, boolean near, int patience) {
        answered = false;
        for (int go = 0; go < 2; go++) {
            HttpsURLConnection h = null;
            try {
                h = JarvisLogin.open(url, prefs.trusted(Prefs.origin(Uri.parse(url))));
                h.setInstanceFollowRedirects(false);
                h.setConnectTimeout(5000);
                h.setReadTimeout(patience);
                String cookie = CookieManager.getInstance().getCookie(url), agent = WebSettings.getDefaultUserAgent(c);
                if (cookie != null) h.setRequestProperty("Cookie", cookie);
                h.setRequestProperty("User-Agent", agent);
                int code = h.getResponseCode();
                boolean edge = String.valueOf(h.getHeaderField("Location")).contains(".cloudflareaccess.com");
                answered = near ? true : code < 500 && !edge && code != 403;
                if (code == 200) {
                    InputStream in = h.getInputStream();
                    ByteArrayOutputStream o = new ByteArrayOutputStream();
                    byte[] b = new byte[8192];
                    for (int n; (n = in.read(b)) > 0 && o.size() < 2000000;) o.write(b, 0, n);
                    return new JSONObject(o.toString("UTF-8"));
                }
                if (go > 0 || code != 401 && code != 403 && code / 100 != 3 || SystemClock.elapsedRealtime() < noLoginBefore) return null;
                if (!near) { if (MainActivity.cloudflare(prefs, url, agent) != null) { pause(); return null; } continue; }
                if (prefs.user().isEmpty() || prefs.password().isEmpty()) return null;
                String at = url.replaceFirst("(https://[^/]+).*", "$1") + "/login";
                JarvisLogin l = JarvisLogin.signIn(at, prefs.user(), prefs.password(), prefs.trusted(Prefs.origin(Uri.parse(url))));
                if (l.result != JarvisLogin.OK) { pause(); return null; }
                for (String k : l.cookies) CookieManager.getInstance().setCookie(at, k);
            } catch (Exception e) { return null; }
            finally { if (h != null) h.disconnect(); }
        }
        return null;
    }

    /** After a refused login, leave it for ten minutes, so the home screen can't lock you out by trying. */
    private void pause() { noLoginBefore = SystemClock.elapsedRealtime() + 600000; }

    private String read(JSONObject all) {
        JSONObject states = all.optJSONObject("states"), one = states == null ? null : states.optJSONObject(prefs.warmthFrom());
        JSONObject more = one == null ? null : one.optJSONObject("attributes");
        return one == null ? "" : words(one.optString("state"), more == null ? null : more.has("temperature") ? more.optString("temperature") : more.has("current_temperature") ? more.optString("current_temperature") : null);
    }

    /** "partlycloudy" and 13.2 become "13° Partly cloudy". A plain sensor becomes "21.4°". */
    static String words(String state, String degrees) {
        try {
            if (degrees == null || degrees.isEmpty() || degrees.equals("null")) return trim(Double.parseDouble(state), true) + "\u00b0";
            String sky = state.replace('-', ' ').replace("partlycloudy", "partly cloudy").replace("clear night", "clear").replace("snowy rainy", "sleet").replace("lightning rainy", "thunderstorms").replace("lightning", "thunder").replace("windy variant", "windy");
            boolean plain = sky.isEmpty() || sky.equals("unavailable") || sky.equals("unknown");
            return trim(Double.parseDouble(degrees), false) + "\u00b0" + (plain ? "" : " " + Character.toUpperCase(sky.charAt(0)) + sky.substring(1));
        } catch (NumberFormatException e) { return ""; }
    }

    private static String trim(double d, boolean tenth) { return tenth && Math.rint(d) != d ? String.valueOf(Math.round(d * 10) / 10.0) : String.valueOf(Math.round(d)); }

    private static boolean ping(String at) {
        try { return new ProcessBuilder("/system/bin/ping", "-c", "1", "-W", "2", at).redirectErrorStream(true).start().waitFor() == 0; }
        catch (Exception e) { return false; }
    }

    /** A small computer that runs the home's DNS: the address the phone uses for DNS, unless that's the router. */
    private String zero() {
        try {
            ConnectivityManager m = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = m.getActiveNetwork();
            LinkProperties l = n == null ? null : m.getLinkProperties(n);
            if (l == null) return null;
            for (InetAddress d : l.getDnsServers()) {
                if (!(d instanceof Inet4Address) || !d.isSiteLocalAddress()) continue;
                boolean router = false;
                for (RouteInfo r : l.getRoutes()) router |= r.isDefaultRoute() && d.equals(r.getGateway());
                if (!router && !d.getHostAddress().equals(Uri.parse(prefs.home()).getHost())) return d.getHostAddress();
            }
        } catch (RuntimeException ignored) { }
        return null;
    }
}
