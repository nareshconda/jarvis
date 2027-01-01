package io.github.nareshconda.jarvis;

import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.webkit.ConsoleMessage;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONObject;

/** One web page inside the launcher. It loads when you first swipe to it, sleeps while hidden, and can be thrown away to save memory. */
final class WebPage extends FrameLayout {


    final PageInfo info;
    private final HomeHost act;
    private final Prefs prefs;
    private final Handler main = new Handler(Looper.getMainLooper());
    private WebView web;
    private View message;
    private String base = "", question;
    private boolean showing, loginTried, loginDone, reloaded, ready;
    private long checked;
    private int attempt, asks;
    long used;
    /** Run in the page once it has loaded, again and again until it says "done". */
    String after;

    WebPage(HomeHost act, PageInfo info) {
        super(act);
        this.act = act;
        this.info = info;
        prefs = new Prefs(act);
        setBackgroundColor(Theme.c(Ui.BG));
    }

    boolean alive() { return web != null; }

    /** The chat asked for something in another app, and this page is steering it. */
    boolean working() { return Hands.busy(hands); }

    private final Hands.Page hands = new Hands.Page() {
        @Override public void js(String code) { if (web != null && web.getUrl() != null && mine(Uri.parse(web.getUrl()))) web.evaluateJavascript(code, null); }
        @Override public android.app.Activity activity() { return act; }
        @Override public String base() { return web == null || web.getUrl() == null ? "" : "https://" + Uri.parse(web.getUrl()).getEncodedAuthority(); }
    };

    /** Android tells a page it is hidden when another app is in front, which would slow it to a crawl. Not while it is working. */
    private final class Page extends WebView {
        Page() { super(act); }
        @Override protected void onWindowVisibilityChanged(int v) { super.onWindowVisibilityChanged(PageInfo.CHAT.equals(info.type) && Hands.on() ? VISIBLE : v); }
    }

    // ---- addresses ----

    /** The page's address on the home network, or when out. */
    private String address(boolean home) {
        if (PageInfo.WEB.equals(info.type)) return info.path;
        if (PageInfo.HA.equals(info.type)) return (home ? prefs.haHome() : prefs.haAway()) + info.path;
        String voice = home ? prefs.home() : prefs.away();
        return voice.isEmpty() ? "" : voice.replaceFirst("/voice[^/]*/?$", "/") + info.path;
    }

    private boolean mine(Uri u) {
        return PageInfo.HA.equals(info.type) ? prefs.isHa(u) : PageInfo.CHAT.equals(info.type) ? prefs.isMine(u)
                : !Prefs.origin(u).isEmpty() && Prefs.origin(u).equals(Prefs.origin(Uri.parse(info.path)));
    }

    // ---- life ----

    void show() {
        showing = true;
        used = SystemClock.elapsedRealtime();
        if (web == null) { load(); return; }
        web.onResume();
        if (PageInfo.CHAT.equals(info.type) && ready) Hands.greet(hands);
        if (used - checked > 60000) recheck();                            // you may have left home since
    }

    void hide() { showing = false; if (web != null && !working()) web.onPause(); }

    void drop() {
        attempt++;
        ready = false;
        Hands.forget(hands);
        if (web == null) return;
        removeView(web);
        web.stopLoading();
        web.destroy();
        web = null;
    }

    boolean back() {
        if (web == null || !web.canGoBack() || message != null) return false;
        web.goBack();
        return true;
    }

    /** Works out the right address in the background, signing in to Cloudflare first where that's set up. */
    private void find(final Found then) {
        checked = SystemClock.elapsedRealtime();
        final String home = address(true), away = address(false), agent = WebSettings.getDefaultUserAgent(act);
        final int mine = attempt;
        new Thread() {
            @Override public void run() {
                final String use = away.isEmpty() || home.equals(away) || MainActivity.reachable(home) ? home : away;
                final String problem = PageInfo.CHAT.equals(info.type) ? MainActivity.cloudflare(prefs, use, agent) : null;
                main.post(new Runnable() { @Override public void run() { if (mine == attempt && web != null) then.address(use, problem); } });
            }
        }.start();
    }

    private interface Found { void address(String url, String problem); }

    private void load() {
        drop();
        make();
        loginTried = loginDone = false;
        say("Loading " + info.name, false);
        find(new Found() {
            @Override public void address(String url, String problem) {
                if (problem != null) { fail(problem); return; }
                base = Prefs.origin(Uri.parse(url));
                web.loadUrl(url);
            }
        });
    }

    private void recheck() {
        find(new Found() { @Override public void address(String url, String problem) { if (problem == null && !Prefs.origin(Uri.parse(url)).equals(base)) load(); } });
    }

    private void make() {
        web = new Page();
        web.setBackgroundColor(Theme.c(Ui.BG));
        web.setOverScrollMode(OVER_SCROLL_NEVER);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setAllowFileAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage m) { if ("jd:hold".equals(m.message())) act.swipeHeld(); else if (PageInfo.CHAT.equals(info.type) && web != null && web.getUrl() != null && mine(Uri.parse(web.getUrl()))) Hands.heard(String.valueOf(m.message()), hands); return true; }
            @Override public void onPermissionRequest(PermissionRequest r) {
                for (String want : r.getResources())
                    if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(want) && mine(r.getOrigin()) && act.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == 0) { r.grant(new String[] { want }); return; }
                r.deny();
            }
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> back, FileChooserParams p) { return act.files(back, p.createIntent().putExtra(Intent.EXTRA_ALLOW_MULTIPLE, p.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE)); }
        });
        web.setWebViewClient(new Client());
        addView(web, 0, new LayoutParams(-1, -1));
    }

    private final class Client extends WebViewClient {
        private boolean broken;

        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            if (!r.isForMainFrame()) return false;
            if (PageInfo.CHAT.equals(info.type) && mine(u) && String.valueOf(u.getPath()).contains("/voice-duplex")) { act.talk(false); return true; }
            if (mine(u)) return false;
            if ("https".equals(u.getScheme()) && (r.isRedirect() || String.valueOf(u.getHost()).endsWith(".cloudflareaccess.com"))) return false;
            try { act.startActivity(new Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (RuntimeException ignored) { }
            return true;
        }

        @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap icon) { broken = false; ready = false; if (isLogin(url)) logIn(url); }

        @Override public void onPageFinished(WebView v, String url) {
            if (broken || v != web) return;
            if (isLogin(url) && logIn(url)) return;
            if (PageInfo.HA.equals(info.type) && prefs.haClean()) v.evaluateJavascript(act.script(R.raw.ha), null);
            v.evaluateJavascript(act.script(R.raw.touch), null);
            clearMessage();
            ready = true;
            if (PageInfo.CHAT.equals(info.type)) Hands.greet(hands);
            if (question != null) { asks = 0; send(); }
            if (after != null) { asks = 0; follow(); }
            if (!showing) v.onPause();
        }

        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) { if (r.isForMainFrame()) { broken = true; fail("Can't reach " + info.name + ".\n\n" + e.getDescription()); } }

        @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame() && e.getStatusCode() >= 404) { broken = true; fail(info.name + " answered with error " + e.getStatusCode() + "."); }
        }

        @Override public void onReceivedSslError(WebView v, final SslErrorHandler h, SslError e) {
            Uri u = Uri.parse(e.getUrl().replaceFirst("^wss:", "https:"));
            final String origin = Prefs.origin(u), sha = MainActivity.fingerprint(e);
            if (!mine(u) || sha == null) { h.cancel(); return; }
            String known = prefs.trusted(origin);
            if (sha.equals(known)) { h.proceed(); return; }
            if (!showing || act.isFinishing()) { h.cancel(); return; }
            new AlertDialog.Builder(act)
                    .setTitle(known.isEmpty() ? "Is this yours?" : "The certificate has changed")
                    .setMessage("This phone doesn't know the certificate used by " + origin + ". Accept it only on your own network.\n\nFingerprint (SHA-256):\n" + sha)
                    .setCancelable(false)
                    .setPositiveButton("Trust it", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { prefs.trust(origin, sha); h.proceed(); } })
                    .setNegativeButton("Cancel", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { h.cancel(); } })
                    .show();
        }

        @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            if (v == web) { removeView(v); web = null; attempt++; ready = false; if (showing) say(info.name + " stopped working.", true); }
            v.destroy();
            return true;
        }
    }

    // ---- Jarvis's own login page ----

    private boolean isLogin(String url) {
        Uri u = Uri.parse(String.valueOf(url));
        return PageInfo.CHAT.equals(info.type) && prefs.isMine(u) && String.valueOf(u.getPath()).endsWith("/login");
    }

    private boolean logIn(final String url) {
        final String user = prefs.user(), password = prefs.password(), pin = prefs.trusted(Prefs.origin(Uri.parse(url)));
        if (user.isEmpty() || password.isEmpty()) return false;
        if (loginTried) return !loginDone;
        loginTried = true;
        final int mine = attempt;
        new Thread() {
            @Override public void run() {
                int r = JarvisLogin.OTHER;
                try {
                    JarvisLogin l = JarvisLogin.signIn(url, user, password, pin);
                    for (String c : l.cookies) CookieManager.getInstance().setCookie(url, c);
                    CookieManager.getInstance().flush();
                    r = l.result;
                } catch (Exception ignored) { }
                final int result = r;
                main.post(new Runnable() {
                    @Override public void run() {
                        if (mine != attempt || web == null) return;
                        loginDone = true;
                        if (result == JarvisLogin.OK) web.loadUrl(url.replaceFirst("/login/?$", "/") + info.path);
                        else fail(result == JarvisLogin.WRONG ? "Jarvis didn't accept the saved username and password. Check them in the app's settings." : "Couldn't log in to Jarvis.");
                    }
                });
            }
        }.start();
        return true;
    }

    // ---- asking from the search bar ----

    /** Types the question into the chat and sends it. */
    void ask(String text) { question = text; asks = 0; reloaded = false; if (ready) send(); }

    private void send() {
        if (question == null || web == null) return;
        final String js = "(function(){var t=document.getElementById('text'),f=document.getElementById('form'),b=document.getElementById('send');"
                + "if(!t||!f||t.disabled||document.readyState!=='complete'||!document.querySelector('#hello,#thread .msg'))return 'wait';"
                + "t.value=" + JSONObject.quote(question) + ";t.dispatchEvent(new Event('input',{bubbles:true}));f.requestSubmit?f.requestSubmit():b.click();return 'sent'})()";
        web.evaluateJavascript(js, new ValueCallback<String>() {
            @Override public void onReceiveValue(String v) {
                if ("\"sent\"".equals(v)) { question = null; return; }
                if (asks == 12 && !reloaded) { reloaded = true; load(); return; }          // it was showing something other than the chat
                if (asks++ < 40) main.postDelayed(new Runnable() { @Override public void run() { if (ready) send(); } }, 250);
                else question = null;
            }
        });
    }

    private void follow() {
        if (after == null || web == null || !ready) return;
        web.evaluateJavascript(after, new ValueCallback<String>() {
            @Override public void onReceiveValue(String v) {
                if ("\"done\"".equals(v) || asks++ > 40) { after = null; return; }
                main.postDelayed(new Runnable() { @Override public void run() { follow(); } }, 250);
            }
        });
    }

    /** Lets the settings screen read something out of the page. */
    void read(String js, ValueCallback<String> back) { if (web != null && ready) web.evaluateJavascript(js, back); else back.onReceiveValue("\"\""); }

    // ---- messages ----

    private void fail(final String why) {
        main.post(new Runnable() { @Override public void run() { drop(); say(why, true); } });
    }

    private void clearMessage() { if (message != null) { removeView(message); message = null; } }

    private void say(String text, boolean again) {
        clearMessage();
        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(Theme.c(Ui.BG));
        int pad = Ui.dp(act, 28);
        box.setPadding(pad, pad, pad, pad);
        TextView t = Ui.text(act, text, 17, Theme.c(Ui.TEXT));
        t.setGravity(Gravity.CENTER);
        box.addView(t);
        if (again) {
            Button b = Ui.button(act, "Try again", true);
            b.setOnClickListener(new OnClickListener() { @Override public void onClick(View v) { load(); } });
            box.addView(b);
        }
        message = box;
        addView(box, new LayoutParams(-1, -1));
    }
}
