package io.github.nareshconda.jarvis;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.AccessibilityServiceInfo;
import android.accessibilityservice.GestureDescription;
import android.app.Activity;
import android.app.KeyguardManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.telephony.PhoneNumberUtils;
import android.telephony.TelephonyManager;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.webkit.CookieManager;
import android.webkit.WebSettings;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.WeakHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Does things in other apps for Jarvis, while you watch. Jarvis's page decides the steps, this class decides what is allowed.
 * It only wakes up during a task, only in the apps you chose, always shows a Stop button, and asks before anything is sent, bought, shared or deleted.
 */
public class Hands extends AccessibilityService {
    /** The Jarvis page that asked. */
    interface Page { void js(String code); Activity activity(); /** Its address, such as https://jarvis.local:5446 */ String base(); }

    /** Brings the Jarvis window back just as it was. */
    static final String BACK = "io.github.nareshconda.jarvis.BACK";
    static final int MOST_STEPS = 60;
    private static final long MOST_TIME = 6 * 60000L;
    /** Only Jarvis's own page is told this word. A picture or a document shown inside a page can't know it. */
    private static final String KEY = UUID.randomUUID().toString().replace("-", "");
    private static volatile Hands open;
    private static volatile Page page;
    private static volatile boolean busy;

    private final Handler main = new Handler(Looper.getMainLooper());
    private Handler worker;
    private Prefs prefs;
    private WindowManager windows;
    private View pill, question;
    private TextView words;
    private volatile long lastEvent, began;
    private volatile boolean stopped;
    private volatile CountDownLatch waiting;
    private int steps;
    private final List<AccessibilityNodeInfo> nodes = new ArrayList<AccessibilityNodeInfo>();
    private final List<String> labels = new ArrayList<String>();

    // ---- being there ----

    static boolean on() { return open != null; }
    static boolean busy(Page p) { return busy && (p == null || p == page); }

    /** That page is going away, so whatever it was doing stops. */
    static void forget(Page p) { Hands h = open; if (h != null && busy && p == page) h.end(); }

    /** The Jarvis pages that are open now, so they hear about it when an app is installed or removed. */
    private static final Set<Page> pages = Collections.newSetFromMap(new WeakHashMap<Page, Boolean>());
    /** The names of the apps it may open, ready to hand over. Looking them all up takes a moment, so that happens on the side. */
    private static volatile String known = "[]";

    /** Tells a Jarvis page what the phone can do. */
    static void greet(Page p) { pages.add(p); p.js(hello()); }

    static String hello() {
        Hands h = open;
        return "window.jdHands={v:1,key:'" + KEY + "',on:" + on() + ",voice:" + (h != null && h.prefs.handsVoice()) + ",all:" + (h != null && h.prefs.handsAll()) + ",apps:" + (h == null ? "[]" : known) + "};window.dispatchEvent(new Event('jdhands'))";
    }

    /** Settings changed, or an app came or went. */
    static void refresh() { Hands h = open; if (h == null) return; h.worker.removeCallbacks(h.lookUp); h.worker.postDelayed(h.lookUp, 1500); }

    private final Runnable lookUp = new Runnable() {
        @Override public void run() {
            JSONArray a = new JSONArray();
            for (String n : allowedNames()) if (a.length() < 500) a.put(cut(n, 60));
            known = a.toString().replace("\u2028", " ").replace("\u2029", " ");
            main.post(new Runnable() { @Override public void run() { for (Page p : new ArrayList<Page>(pages)) p.js(hello()); } });
        }
    };

    private final BroadcastReceiver apps = new BroadcastReceiver() { @Override public void onReceive(Context c, Intent i) { refresh(); } };

    static void ask(Context c) {
        Toast.makeText(c, "Choose Installed apps, then Jarvis phone control, and turn it on", Toast.LENGTH_LONG).show();
        try { c.startActivity(new Intent("android.settings.ACCESSIBILITY_SETTINGS").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (RuntimeException ignored) { }
    }

    @Override protected void onServiceConnected() {
        prefs = new Prefs(this);
        windows = (WindowManager) getSystemService(WINDOW_SERVICE);
        HandlerThread t = new HandlerThread("hands");
        t.start();
        worker = new Handler(t.getLooper());
        watch(false);
        open = this;
        IntentFilter f = new IntentFilter(Intent.ACTION_PACKAGE_ADDED);
        f.addAction(Intent.ACTION_PACKAGE_REMOVED);
        f.addAction(Intent.ACTION_PACKAGE_CHANGED);
        f.addDataScheme("package");
        registerReceiver(apps, f);
        worker.post(lookUp);
    }

    @Override public boolean onUnbind(Intent i) { gone(); return super.onUnbind(i); }
    @Override public void onDestroy() { gone(); super.onDestroy(); }
    private void gone() { if (open != this) return; open = null; end(); try { unregisterReceiver(apps); } catch (RuntimeException ignored) { } if (worker != null) worker.getLooper().quitSafely(); }
    @Override public void onAccessibilityEvent(AccessibilityEvent e) { lastEvent = SystemClock.uptimeMillis(); }
    @Override public void onInterrupt() { }

    /** Android only tells us about other apps while a task is running. */
    private void watch(boolean on) {
        AccessibilityServiceInfo i = getServiceInfo();
        if (i == null) return;
        i.eventTypes = on ? AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED | AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED | AccessibilityEvent.TYPE_VIEW_SCROLLED : 0;
        setServiceInfo(i);
    }

    // ---- requests from the page ----

    /** A console line, "jd:do {...}", because the page has no other way into the app. Returns true if it was one. */
    static boolean heard(String line, final Page from) {
        if (!line.startsWith("jd:do ")) return false;
        final JSONObject o;
        try { o = new JSONObject(line.substring(6)); } catch (JSONException e) { return true; }
        if (!KEY.equals(o.optString("key"))) return true;
        final int id = o.optInt("id");
        final String act = o.optString("act");
        final Hands h = open;
        if (h == null) { reply(from, id, bad("Phone control isn't turned on in the app's settings.")); return true; }
        if (busy && from != page) { reply(from, id, bad("Another Jarvis window is already doing something on the phone.")); return true; }
        if (act.equals("start")) { h.start(from, id, o.optString("task")); return true; }
        if (act.equals("contacts")) { h.worker.post(new Runnable() { @Override public void run() { reply(from, id, h.contacts(o.optString("name"))); } }); return true; }
        if (act.equals("done")) { h.main.post(new Runnable() { @Override public void run() { h.done(from, id, o.optString("say"), o.optBoolean("show")); } }); return true; }
        if (!busy) { reply(from, id, bad("Start a task first.")); return true; }
        h.worker.post(new Runnable() {
            @Override public void run() {
                JSONObject r;
                try { r = h.step(act, o); } catch (Exception e) { Log.w("JarvisDuplex", "A step failed", e); r = bad("That step didn't work."); }
                reply(from, id, r);
            }
        });
        return true;
    }

    private static JSONObject fine() { try { return new JSONObject().put("ok", true); } catch (JSONException e) { return new JSONObject(); } }
    private static JSONObject bad(String why) { try { return new JSONObject().put("ok", false).put("error", why); } catch (JSONException e) { return new JSONObject(); } }

    private static void reply(final Page to, int id, JSONObject o) {
        try { o.put("id", id); } catch (JSONException ignored) { }
        final String js = "window.jdDid&&window.jdDid(" + o.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + ")";
        new Handler(Looper.getMainLooper()).post(new Runnable() { @Override public void run() { to.js(js); } });
    }

    // ---- a task ----

    private void start(final Page from, final int id, final String task) {
        final Activity a = from.activity();
        KeyguardManager k = (KeyguardManager) getSystemService(KEYGUARD_SERVICE);
        if (!k.isKeyguardLocked()) { begin(from, id, task); return; }
        if (a == null) { reply(from, id, bad("The phone is locked. Unlock it first.")); return; }
        k.requestDismissKeyguard(a, new KeyguardManager.KeyguardDismissCallback() {       // Android asks for the fingerprint or PIN. No app can skip that
            @Override public void onDismissSucceeded() { begin(from, id, task); }
            @Override public void onDismissCancelled() { reply(from, id, bad("The phone stayed locked, so nothing was done.")); }
            @Override public void onDismissError() { reply(from, id, bad("The phone is locked. Unlock it first.")); }
        });
    }

    private void begin(Page from, int id, String task) {
        end();
        page = from;
        busy = true;
        stopped = false;
        steps = 0;
        began = SystemClock.elapsedRealtime();
        watch(true);
        pill(task.trim().isEmpty() ? "Jarvis is using your phone" : "Jarvis: " + task.trim());
        main.removeCallbacks(tooLong);
        main.postDelayed(tooLong, MOST_TIME);
        Activity a = from.activity();
        if (a instanceof MainActivity) a.moveTaskToBack(true);             // out of the way, but still listening
        JSONObject r = fine();
        try { r.put("apps", new JSONArray(allowedNames())); } catch (JSONException ignored) { }
        reply(from, id, r);
    }

    private void done(Page from, int id, String say, boolean show) {
        boolean was = busy;
        end();
        if (was && !say.isEmpty()) Toast.makeText(this, cut(say, 120), Toast.LENGTH_LONG).show();
        Activity a = from.activity();
        if (was && show && a != null) go(new Intent(this, a.getClass()).setAction(BACK));
        reply(from, id, fine());
    }

    private final Runnable tooLong = new Runnable() { @Override public void run() { halt("That took too long, so I stopped."); } };

    /** Your Stop button, or a limit. The page hears about it with id 0. */
    private void halt(String why) {
        Page p = page;
        boolean was = busy;
        end();
        if (!was || p == null) return;
        JSONObject o = bad(why);
        try { o.put("stopped", true); } catch (JSONException ignored) { }
        reply(p, 0, o);
    }

    private void end() {
        stopped = true;
        busy = false;
        page = null;
        main.removeCallbacks(tooLong);
        CountDownLatch w = waiting;
        if (w != null) w.countDown();
        main.post(new Runnable() { @Override public void run() { if (busy) return; drop(pill); drop(question); pill = question = null; } });
        if (open == this) watch(false);
        synchronized (nodes) { nodes.clear(); labels.clear(); }
    }

    // ---- steps ----

    private JSONObject step(String act, JSONObject o) throws Exception {
        if (stopped) return bad("You pressed Stop.").put("stopped", true);
        if (++steps > MOST_STEPS) { main.post(new Runnable() { @Override public void run() { halt("That took too many steps, so I stopped."); } }); return bad("That took too many steps.").put("stopped", true); }
        say(o.optString("say"));
        if (act.equals("look")) return o.optBoolean("image") ? withPicture(screen()) : screen();
        if (act.equals("wait")) { SystemClock.sleep(Math.max(200, Math.min(5000, o.optInt("ms", 1000)))); return screen(); }
        if (act.equals("open")) return openApp(o.optString("app"));
        if (act.equals("whatsapp")) return whatsapp(o.optString("number"), o.optString("text"));
        if (act.equals("sms")) return sms(o.optString("number"), o.optString("text"));
        if (act.equals("email")) return email(o);
        if (act.equals("home")) { performGlobalAction(GLOBAL_ACTION_HOME); return settled(); }
        // from here on something in the app itself is touched
        String where = String.valueOf(here());
        if (!may(where)) return refuse(where);
        if (HandRules.never(site(root()), "")) return bad("That website is off limits. Please do that part yourself.");
        if (act.equals("back")) { performGlobalAction(GLOBAL_ACTION_BACK); return settled(); }
        int n = o.optInt("n", -1);
        AccessibilityNodeInfo it;
        String label;
        synchronized (nodes) { it = n < 0 || n >= nodes.size() ? null : nodes.get(n); label = it == null ? "" : labels.get(n); }
        if (it == null || !it.refresh() || !it.isVisibleToUser() || !where.equals(String.valueOf(it.getPackageName()))) return screen().put("ok", false).put("error", "That isn't on the screen any more. Here is what is.");
        String id = it.getViewIdResourceName();
        boolean ok;
        if (act.equals("tap") || act.equals("hold")) {
            if (HandRules.asks(label, id) && !(o.optBoolean("yes") && prefs.handsVoice() && HandRules.sends(label, id) && Prefs.TALKING.contains(where)) && !confirm(label.isEmpty() ? "Do it" : label, where)) return no();
            if (!it.refresh() || !where.equals(here())) return screen().put("ok", false).put("error", "The screen changed while you were deciding.");
            ok = act.equals("tap") ? tap(it) : it.performAction(AccessibilityNodeInfo.ACTION_LONG_CLICK);
        } else if (act.equals("type")) {
            if (it.isPassword()) return bad("I don't type passwords. Please do that part yourself.");
            Bundle b = new Bundle();
            String t = o.optString("text");
            b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, t.length() > 8000 ? t.substring(0, 8000) : t);
            it.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
            ok = it.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, b);
        } else if (act.equals("enter")) {
            if (!HandRules.finds(label + " " + it.getHintText(), id) && !confirm("Enter", where)) return no();
            ok = it.performAction(0x01020054);                              // the keyboard's own Enter
        } else if (act.equals("scroll")) {
            ok = it.performAction("up".equals(o.optString("dir")) ? AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD : AccessibilityNodeInfo.ACTION_SCROLL_FORWARD);
        } else return bad("I don't know how to do that: " + act);
        JSONObject r = settled();
        return ok ? r : r.put("ok", false).put("error", "The app didn't take that.");
    }

    private JSONObject no() throws JSONException { return stopped ? bad("You pressed Stop.").put("stopped", true) : bad("You said no, so I didn't do it.").put("declined", true); }

    /** Taps the thing itself, or whatever around it listens, or else the middle of it. */
    private boolean tap(AccessibilityNodeInfo it) {
        AccessibilityNodeInfo p = it;
        for (int i = 0; i < 4 && p != null; i++, p = p.getParent()) if (p.isClickable()) return p.performAction(AccessibilityNodeInfo.ACTION_CLICK);
        Rect r = new Rect();
        it.getBoundsInScreen(r);
        if (r.isEmpty()) return false;
        Path f = new Path();
        f.moveTo(r.exactCenterX(), r.exactCenterY());
        return dispatchGesture(new GestureDescription.Builder().addStroke(new GestureDescription.StrokeDescription(f, 0, 60)).build(), null, null);
    }

    // ---- starting things the quick way ----

    private boolean go(Intent i) { try { startActivity(i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)); return true; } catch (RuntimeException e) { return false; } }

    private JSONObject openApp(String name) throws JSONException {
        PackageManager pm = getPackageManager();
        List<ResolveInfo> all = pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0);
        List<String> names = new ArrayList<String>();
        for (ResolveInfo r : all) names.add(String.valueOf(r.loadLabel(pm)));
        int n = HandRules.match(names, name);
        if (n < 0) return bad("There's no app called " + name + " on this phone.");
        Intent i = pm.getLaunchIntentForPackage(all.get(n).activityInfo.packageName);
        if (i == null || !go(i)) return bad(names.get(n) + " didn't open.");
        return settled();
    }

    private String installed(String... any) { for (String p : any) if (getPackageManager().getLaunchIntentForPackage(p) != null) return p; return null; }

    /** With the country in front, the way WhatsApp wants it. */
    private String whole(String number) {
        String iso = ((TelephonyManager) getSystemService(TELEPHONY_SERVICE)).getNetworkCountryIso();
        if (iso == null || iso.isEmpty()) iso = Locale.getDefault().getCountry();
        String e = PhoneNumberUtils.formatNumberToE164(number, iso.toUpperCase(Locale.ROOT));
        return (e == null ? number : e).replaceAll("[^0-9]", "");
    }

    private JSONObject whatsapp(String number, String text) throws JSONException {
        String app = installed("com.whatsapp", "com.whatsapp.w4b"), to = whole(number);
        if (app == null) return bad("WhatsApp isn't on this phone.");
        if (to.length() < 7) return bad("That phone number doesn't look right.");
        return go(new Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/" + to + "?text=" + Uri.encode(text))).setPackage(app)) ? settled() : bad("WhatsApp didn't open.");
    }

    private JSONObject sms(String number, String text) throws JSONException {
        return go(new Intent(Intent.ACTION_SENDTO, Uri.fromParts("smsto", number, null)).putExtra("sms_body", text)) ? settled() : bad("The messages app didn't open.");
    }

    /** Opens a filled-in email in Gmail. Sending it is a separate step, and that one asks you. */
    private JSONObject email(JSONObject o) throws Exception {
        String app = installed("com.google.android.gm");
        if (app == null) return bad("Gmail isn't on this phone.");
        Intent i = new Intent(Intent.ACTION_SEND).setPackage(app).setType("message/rfc822").putExtra(Intent.EXTRA_EMAIL, list(o.optJSONArray("to"))).putExtra(Intent.EXTRA_CC, list(o.optJSONArray("cc")))
                .putExtra(Intent.EXTRA_SUBJECT, o.optString("subject")).putExtra(Intent.EXTRA_TEXT, o.optString("body"));
        JSONObject a = o.optJSONObject("attach");
        if (a != null) {
            Uri file;
            if ("photo".equals(a.optString("kind")) || "glasses".equals(a.optString("kind"))) {
                file = Eyes.newest(this, "glasses".equals(a.optString("kind")));
                if (file == null) return bad(Eyes.canSeePhotos(this) ? "I couldn't find a photo to attach." : "The app isn't allowed to see your photos yet. Turn that on in the app's settings.");
            } else {
                byte[] b = fetch(a.optString("url"));
                if (b == null) return bad("I couldn't fetch that file from Jarvis, or it is over 15 MB.");
                file = Share.put(this, a.optString("name", "file"), b);
            }
            i.putExtra(Intent.EXTRA_STREAM, file).setClipData(android.content.ClipData.newRawUri("", file));
        }
        return go(i) ? settled() : bad("Gmail didn't open.");
    }

    /** A file from Jarvis itself, and from nowhere else. */
    private byte[] fetch(String path) {
        Page p = page;
        if (p == null || !path.startsWith("/") || path.startsWith("//") || path.contains("\\")) return null;
        String url = p.base() + path;
        HttpsURLConnection h = null;
        try {
            h = JarvisLogin.open(url, prefs.trusted(Prefs.origin(Uri.parse(url))));
            h.setInstanceFollowRedirects(false);
            h.setConnectTimeout(6000);
            h.setReadTimeout(20000);
            String cookie = CookieManager.getInstance().getCookie(url);
            if (cookie != null) h.setRequestProperty("Cookie", cookie);
            h.setRequestProperty("User-Agent", WebSettings.getDefaultUserAgent(this));
            if (h.getResponseCode() != 200) return null;
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[16384];
            try (InputStream in = h.getInputStream()) { for (int n; (n = in.read(b)) > 0;) { o.write(b, 0, n); if (o.size() > 15 * 1024 * 1024 || stopped) return null; } }
            return o.size() == 0 ? null : o.toByteArray();
        } catch (Exception e) { return null; }
        finally { if (h != null) h.disconnect(); }
    }

    private static String[] list(JSONArray a) { String[] s = new String[a == null ? 0 : a.length()]; for (int i = 0; i < s.length; i++) s[i] = a.optString(i); return s; }

    private JSONObject contacts(String name) {
        if (checkSelfPermission("android.permission.READ_CONTACTS") != 0) return bad("The app isn't allowed to see your contacts yet. Turn that on in the app's settings.");
        if (name.trim().length() < 2) return bad("Which contact?");
        JSONArray found = new JSONArray();
        try {
            for (int kind = 0; kind < 2; kind++) {
                Cursor q = getContentResolver().query(Uri.parse("content://com.android.contacts/data/" + (kind == 0 ? "phones" : "emails")), new String[] { "display_name", "data1", "data2" }, "display_name LIKE ?", new String[] { "%" + name.trim() + "%" }, "display_name");
                for (int n = 0; q != null && q.moveToNext() && n < 12; n++) found.put(new JSONObject().put("name", q.getString(0)).put(kind == 0 ? "phone" : "email", q.getString(1)));
                if (q != null) q.close();
            }
            return fine().put("people", found);
        } catch (Exception e) { return bad("Your contacts couldn't be read."); }
    }

    // ---- reading the screen ----

    private AccessibilityNodeInfo root() { try { return getRootInActiveWindow(); } catch (RuntimeException e) { return null; } }
    private String here() { AccessibilityNodeInfo r = root(); return r == null ? null : String.valueOf(r.getPackageName()); }
    private String name(String pkg) { try { return String.valueOf(getPackageManager().getApplicationLabel(getPackageManager().getApplicationInfo(pkg, 0))); } catch (PackageManager.NameNotFoundException e) { return pkg; } }
    private boolean may(String pkg) { return !HandRules.never(pkg, name(pkg)) && (HandRules.picker(pkg) || prefs.handsMay(pkg) && getPackageManager().getLaunchIntentForPackage(pkg) != null); }

    /** The address a browser is showing, or nothing for any other app. */
    private static String site(AccessibilityNodeInfo r) {
        if (r == null || r.getPackageName() == null) return "";
        for (String id : new String[] { "url_bar", "location_bar_edit_text", "mozac_browser_toolbar_url_view" }) {
            List<AccessibilityNodeInfo> l = r.findAccessibilityNodeInfosByViewId(r.getPackageName() + ":id/" + id);
            if (l != null && !l.isEmpty() && l.get(0).getText() != null) return l.get(0).getText().toString();
        }
        return "";
    }

    private List<String> allowedNames() {
        List<String> l = new ArrayList<String>();
        Set<String> seen = new HashSet<String>();
        PackageManager pm = getPackageManager();
        for (ResolveInfo r : pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) {
            String n = String.valueOf(r.loadLabel(pm)).trim();              // the name under its icon, the one you would say
            if (!n.isEmpty() && prefs.handsMay(r.activityInfo.packageName) && !HandRules.never(r.activityInfo.packageName, n) && may(r.activityInfo.packageName) && seen.add(n)) l.add(n);
        }
        Collections.sort(l);
        return l;
    }

    private JSONObject refuse(String pkg) throws JSONException {
        synchronized (nodes) { nodes.clear(); labels.clear(); }
        String n = pkg.equals("null") ? "This screen" : name(pkg);
        return bad(pkg.equals(getPackageName()) ? "Jarvis's own window is in front. Open the app you need first."
                : HandRules.never(pkg, n) ? n + " is off limits. Please do that part yourself."
                : n + " is open, but it isn't on your list of apps I may control. You can add it in the app's settings.").put("app", n);
    }

    /** Waits until the app has stopped moving, then says what is on the screen. */
    private JSONObject settled() throws JSONException {
        long from = SystemClock.uptimeMillis();
        SystemClock.sleep(350);
        while (!stopped && SystemClock.uptimeMillis() - from < 3500 && SystemClock.uptimeMillis() - lastEvent < 450) SystemClock.sleep(80);
        return stopped ? bad("You pressed Stop.").put("stopped", true) : screen();
    }

    private JSONObject screen() throws JSONException {
        AccessibilityNodeInfo r = root();
        for (int i = 0; r == null && i < 8 && !stopped; i++) { SystemClock.sleep(250); r = root(); }
        String pkg = r == null ? "null" : String.valueOf(r.getPackageName());
        if (r == null || !may(pkg)) return refuse(pkg);
        if (HandRules.never(site(r), "")) return bad("That website is off limits. Please do that part yourself.");
        JSONArray items = new JSONArray();
        synchronized (nodes) {
            nodes.clear();
            labels.clear();
            walk(r, 0, false, items);
        }
        return fine().put("app", name(pkg)).put("items", items).put("more", items.length() >= 170);
    }

    private void walk(AccessibilityNodeInfo n, int deep, boolean covered, JSONArray out) throws JSONException {
        if (n == null || deep > 70 || out.length() >= 170 || !n.isVisibleToUser()) return;
        boolean type = n.isEditable(), scroll = n.isScrollable(), tap = n.isClickable() || n.isLongClickable(), check = n.isCheckable(), hint = n.isShowingHintText();
        String text = n.isPassword() ? "" : hint ? "" : own(n), all = text;
        boolean covers = tap && !type && !scroll && text.isEmpty();
        if (covers) all = below(n, 0);
        if (type || check || tap || scroll || !covered && !text.isEmpty()) {
            JSONObject o = new JSONObject().put("n", out.length()).put("is", type ? "field" : check ? "switch" : tap ? "button" : scroll ? "list" : "text");
            if (!all.isEmpty()) o.put("text", cut(all, 400));
            CharSequence h = n.getHintText() != null ? n.getHintText() : hint ? n.getText() : null;
            if (type && h != null) o.put("hint", cut(h.toString(), 80));
            if (type && n.isPassword()) o.put("password", true);
            if (check) o.put("on", n.isChecked());
            if (n.isSelected()) o.put("selected", true);
            if (tap && !type && HandRules.asks(all, n.getViewIdResourceName())) o.put("asks", true);
            if (all.isEmpty() && n.getViewIdResourceName() != null) o.put("name", n.getViewIdResourceName().replaceFirst(".*/", ""));
            if (!n.isEnabled()) o.put("off", true);
            if (o.length() > 2 || type || scroll) { out.put(o); nodes.add(n); labels.add(type && n.isPassword() ? "" : all); }
        }
        for (int i = 0; i < n.getChildCount(); i++) walk(n.getChild(i), deep + 1, covered || covers && !all.isEmpty(), out);
    }

    private static String own(AccessibilityNodeInfo n) {
        String t = n.getText() == null ? "" : n.getText().toString().trim(), d = n.getContentDescription() == null ? "" : n.getContentDescription().toString().trim();
        return t.isEmpty() ? d : t;
    }

    private static String below(AccessibilityNodeInfo n, int deep) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; deep < 8 && i < n.getChildCount() && b.length() < 400; i++) {
            AccessibilityNodeInfo c = n.getChild(i);
            if (c == null || !c.isVisibleToUser() || c.isPassword()) continue;
            String t = own(c);
            if (t.isEmpty()) t = below(c, deep + 1);
            if (!t.isEmpty()) b.append(b.length() == 0 ? "" : ", ").append(t);
        }
        return b.toString();
    }

    private static String cut(String s, int most) { return s.length() > most ? s.substring(0, most) + "\u2026" : s; }

    private JSONObject withPicture(final JSONObject o) throws Exception {
        if (!o.optBoolean("ok")) return o;
        JSONArray l = o.getJSONArray("items");
        for (int i = 0; i < l.length(); i++) if (l.getJSONObject(i).optBoolean("password")) return o;          // never a picture of a password screen
        final CountDownLatch got = new CountDownLatch(1);
        Eyes.shoot(this, new Eyes.Seen() { @Override public void seen(JSONObject p) { try { if (p.optBoolean("ok")) o.put("image", p.getString("image")); } catch (JSONException ignored) { } got.countDown(); } });
        got.await(5, TimeUnit.SECONDS);
        return o;
    }

    // ---- what you see while it works ----

    private int dp(int v) { return Ui.dp(this, v); }

    private WindowManager.LayoutParams place(int gravity, int width, int y) {
        WindowManager.LayoutParams p = new WindowManager.LayoutParams(width, -2, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY, WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
        p.gravity = gravity;
        p.y = y;
        p.setTitle("Jarvis phone control");
        return p;
    }

    private void drop(View v) { if (v != null) try { windows.removeView(v); } catch (RuntimeException ignored) { } }

    private GradientDrawable round(int colour, int radius, int edge) { GradientDrawable g = new GradientDrawable(); g.setColor(colour); g.setCornerRadius(dp(radius)); if (edge != 0) g.setStroke(dp(1), edge); return g; }

    private TextView press(String s, int back, int ink, final Runnable does) {
        TextView t = Ui.text(this, s, 16, ink);
        t.setGravity(Gravity.CENTER);
        t.setPadding(dp(18), dp(11), dp(18), dp(11));
        t.setBackground(round(back, 22, 0));
        t.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { does.run(); } });
        return t;
    }

    private void pill(final String s) {
        LinearLayout b = new LinearLayout(this);
        b.setGravity(Gravity.CENTER_VERTICAL);
        b.setPadding(dp(18), dp(6), dp(6), dp(6));
        b.setBackground(round(0xF20C1B24, 28, Theme.c(0xCC00D2FF)));
        words = Ui.text(this, s, 15, Ui.TEXT);
        words.setMaxLines(2);
        b.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        b.addView(press("Stop", 0xFFFF5C5C, 0xFF2A0508, new Runnable() { @Override public void run() { halt("You pressed Stop."); } }));
        drop(pill);
        pill = b;
        WindowManager.LayoutParams at = place(Gravity.TOP | Gravity.CENTER_HORIZONTAL, getResources().getDisplayMetrics().widthPixels - dp(24), dp(6));
        at.flags |= WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON;
        try { windows.addView(b, at); } catch (RuntimeException e) { Log.w("JarvisDuplex", "No Stop button", e); halt("I couldn't show the Stop button, so I didn't start."); }
    }

    private void say(final String s) { if (!s.isEmpty()) main.post(new Runnable() { @Override public void run() { if (words != null) words.setText(cut(s, 90)); } }); }

    /** Shows what is about to happen, taken from the screen itself and not from what the model says. Waits for your tap. */
    private boolean confirm(final String button, String pkg) {
        final StringBuilder b = new StringBuilder();
        AccessibilityNodeInfo r = root();
        Rect area = new Rect();
        if (r != null) { r.getBoundsInScreen(area); top(r, area.top + area.height() / 7, b, 0); fields(r, b, 0); }
        final String title = name(pkg) + ": " + cut(button, 40) + "?";
        final CountDownLatch w = new CountDownLatch(1);
        final boolean[] yes = { false };
        waiting = w;
        main.post(new Runnable() {
            @Override public void run() {
                if (!busy) { w.countDown(); return; }
                LinearLayout box = new LinearLayout(Hands.this);
                box.setOrientation(LinearLayout.VERTICAL);
                box.setPadding(dp(22), dp(18), dp(22), dp(18));
                box.setBackground(round(0xFA0C1B24, 26, Theme.c(0xCC00D2FF)));
                box.addView(Ui.text(Hands.this, title, 19, Ui.TEXT));
                TextView t = Ui.text(Hands.this, b.length() == 0 ? "Jarvis wants to tap this now." : b.toString().trim(), 15, 0xFFB9CBD4);
                t.setMaxLines(12);
                t.setPadding(0, dp(8), 0, dp(16));
                box.addView(t);
                LinearLayout row = new LinearLayout(Hands.this);
                LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(0, -2, 1);
                p.rightMargin = dp(10);
                row.addView(press("Cancel", Ui.RAISED, Ui.TEXT, new Runnable() { @Override public void run() { w.countDown(); } }), p);
                row.addView(press("Yes", Theme.c(Ui.CYAN), Theme.c(0xFF00202A), new Runnable() { @Override public void run() { yes[0] = true; w.countDown(); } }), new LinearLayout.LayoutParams(0, -2, 1));
                box.addView(row);
                question = box;
                try { windows.addView(box, place(Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL, getResources().getDisplayMetrics().widthPixels - dp(24), dp(24))); } catch (RuntimeException e) { w.countDown(); }
            }
        });
        try { w.await(60, TimeUnit.SECONDS); } catch (InterruptedException ignored) { }
        waiting = null;
        main.post(new Runnable() { @Override public void run() { drop(question); question = null; } });
        SystemClock.sleep(150);
        return yes[0] && !stopped;
    }

    /** The words at the top of the screen, which is where the name of the person is. */
    private static void top(AccessibilityNodeInfo n, int above, StringBuilder b, int deep) {
        if (n == null || deep > 40 || b.length() > 90 || !n.isVisibleToUser()) return;
        Rect r = new Rect();
        n.getBoundsInScreen(r);
        if (r.top > above) return;
        String t = n.getText() == null || n.isEditable() ? "" : n.getText().toString().trim();
        if (!t.isEmpty() && r.bottom < above * 2) b.append(cut(t, 60)).append('\n');
        for (int i = 0; i < n.getChildCount(); i++) top(n.getChild(i), above, b, deep + 1);
    }

    private static void fields(AccessibilityNodeInfo n, StringBuilder b, int deep) {
        if (n == null || deep > 60 || b.length() > 900 || !n.isVisibleToUser()) return;
        if (n.isEditable() && !n.isPassword() && !n.isShowingHintText() && n.getText() != null && n.getText().length() > 0) b.append('\u201c').append(cut(n.getText().toString().trim(), 350)).append("\u201d\n");
        for (int i = 0; i < n.getChildCount(); i++) fields(n.getChild(i), b, deep + 1);
    }
}
