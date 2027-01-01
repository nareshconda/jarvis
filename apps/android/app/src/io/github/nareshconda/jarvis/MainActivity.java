package io.github.nareshconda.jarvis;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Outline;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.view.ViewOutlineProvider;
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
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.net.InetSocketAddress;
import java.net.Socket;
import org.json.JSONObject;

/** Shows Jarvis's duplex page, starts the microphone, and keeps both going until you stop. */
public class MainActivity extends Activity {
    static final String WOKEN = "io.github.nareshconda.jarvis.WOKEN", EARS = "ears";
    private static final int ASK = 7;
    private static WeakReference<MainActivity> current = new WeakReference<MainActivity>(null);

    /** Waits until Jarvis is connected, then turns the microphone on. Never turns it off. */
    private static final String LISTEN = "(function(){if(window.__jdWait)return;window.__jdWait=1;var n=0;(function go(){"
            + "var b=document.getElementById('btnMic'),s=document.getElementById('stateBadge');"
            + "if(!b||!s||b.classList.contains('on')||n++>240){window.__jdWait=0;return}"
            + "var w=document.getElementById('wsSummary');"
            + "if((s.dataset.state&&s.dataset.state!=='disconnected')||(n>20&&w&&w.textContent==='Connected')){b.click();setTimeout(function(){window.__jdWait=0},1500);return}"
            + "setTimeout(go,250)})()})()";
    /** A short summary of the conversation, used only to notice when nothing has happened for a while. */
    private static final String PULSE = "(function(){var f=document.getElementById('feed'),s=document.getElementById('stateBadge');"
            + "return (f?f.textContent.length:0)+'|'+(s?s.dataset.state:'')})()";

    private final Handler main = new Handler(Looper.getMainLooper());
    private Prefs prefs;
    private FrameLayout root;
    private Page web;
    private View message;
    private boolean visible, running, failed, loginTried, loginDone, sawLogin, woken, mini;
    /** "Hey Jarvis" came through the glasses, so the phone may well be locked and in a pocket. And: we are talking through them. */
    private boolean pocket, ears;
    private FrameLayout card;
    private ImageButton expand, close, eye;
    private boolean looking;
    /** The microphone really was on, so there is something to say goodbye to. And: it is saying goodbye now. */
    private boolean live, ending;
    private long lookAgain;
    private int beepTries;
    private boolean messageHasButtons;
    /** Extra height for the cards that show a light or a switch. */
    private int extra;
    private String miniCss = "";
    private String target = "";
    private int attempt;
    private String pulse = "";
    private long lastChange;

    /** Android tells a page it is hidden when the screen goes off, which would pause it. This page stays awake while we're talking. */
    private static final class Page extends WebView {
        boolean stayAwake;
        Page(Context c) { super(c); }
        @Override protected void onWindowVisibilityChanged(int v) { super.onWindowVisibilityChanged(stayAwake ? View.VISIBLE : v); }
    }

    /** How Hands talks to this window's page. */
    private final Hands.Page hands = new Hands.Page() {
        @Override public void js(String code) { if (web != null && running && isVoicePage(web.getUrl())) { lastChange = System.currentTimeMillis(); web.evaluateJavascript(code, null); } }
        @Override public android.app.Activity activity() { return MainActivity.this; }
        @Override public String base() { return web == null || web.getUrl() == null ? "" : "https://" + Uri.parse(web.getUrl()).getEncodedAuthority(); }
    };

    static boolean isOpen() { return current.get() != null; }

    static void endFromOutside() { MainActivity a = current.get(); if (a != null) a.end(); }

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        current = new WeakReference<MainActivity>(this);
        prefs = new Prefs(this);
        miniCss = read(R.raw.mini);
        root = new FrameLayout(this);
        root.setFitsSystemWindows(true);
        card = new FrameLayout(this);
        card.setClickable(true);                                 // so a tap on the box isn't a tap outside it
        card.setOutlineProvider(new ViewOutlineProvider() {
            @Override public void getOutline(View v, Outline o) { o.setRoundRect(0, 0, v.getWidth(), v.getHeight(), mini ? Ui.dp(v.getContext(), 24) : 0); }
        });
        root.addView(card);
        expand = corner(R.drawable.ic_expand, "Open the full page", 52);
        expand.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { woken = false; lastChange = System.currentTimeMillis(); setMini(false); } });
        close = corner(R.drawable.ic_close, "Close", 6);
        close.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { end(); } });
        eye = corner(R.drawable.ic_eye, "What's on my screen?", 98);
        eye.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { askScreen(); } });
        root.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { if (mini && !pocket) end(); } });
        setContentView(root);
        setMini(forAssistant(getIntent()) && b == null);
        woken = WOKEN.equals(getIntent().getAction()) && b == null;
        pocket = woken && getIntent().getBooleanExtra(EARS, false);
        overLock();
        if (!prefs.ready()) startActivity(new Intent(this, SettingsActivity.class));
    }

    @Override protected void onStart() {
        super.onStart();
        visible = true;
        overLock();
        if (prefs.wake() && allowed(Manifest.permission.RECORD_AUDIO) && !WakeService.alive) WakeService.start(this);
        if (!prefs.ready()) say("Tell the app where your Jarvis is.", null, true);
        else if (!running && !failed) begin();
        else Hands.greet(hands);
    }

    /** The side button, a headset button or "Hey Jarvis", rather than the app's own icon. */
    private boolean forAssistant(Intent i) {
        String a = i.getAction();
        return prefs.ready() && prefs.smallBox() && (WOKEN.equals(a) || Intent.ACTION_ASSIST.equals(a) || Intent.ACTION_VOICE_COMMAND.equals(a));
    }

    private ImageButton corner(int icon, String label, int fromRight) {
        ImageButton b = new ImageButton(this);
        b.setImageResource(icon);
        b.setBackgroundColor(0);
        b.setContentDescription(label);
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(Ui.dp(this, 46), Ui.dp(this, 46), Gravity.TOP | Gravity.RIGHT);
        p.topMargin = Ui.dp(this, 5);
        p.rightMargin = Ui.dp(this, fromRight);
        card.addView(b, p);
        return b;
    }

    /** Same page, same conversation, either as a small box at the bottom or filling the screen. */
    private void setMini(boolean on) {
        boolean appear = on && !mini;
        mini = on;
        root.setBackgroundColor(on ? 0x66000000 : Ui.BG);
        getWindow().setStatusBarColor(on ? 0x66000000 : Ui.BG);
        getWindow().setNavigationBarColor(on ? 0x66000000 : Ui.BG);
        card.setBackgroundColor(on ? Ui.CARD : Ui.BG);
        card.setClipToOutline(on);
        expand.setVisibility(on ? View.VISIBLE : View.GONE);
        close.setVisibility(on ? View.VISIBLE : View.GONE);
        eye.setVisibility(on ? View.VISIBLE : View.GONE);
        size();
        if (web != null) { web.setBackgroundColor(on ? Ui.CARD : Ui.BG); web.evaluateJavascript(look(), null); }
        if (message != null) message.setBackgroundColor(on ? Ui.CARD : Ui.BG);
        if (appear) { card.setTranslationY(Ui.dp(this, 80)); card.animate().translationY(0).setDuration(180).start(); }
        else { card.animate().cancel(); card.setTranslationY(0); }
    }

    private void size() {
        FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(-1, -1);
        if (mini) {
            int gap = Ui.dp(this, 10), room = Ui.dp(this, getResources().getConfiguration().screenWidthDp) - 2 * gap;
            p = new FrameLayout.LayoutParams(Math.min(room, Ui.dp(this, 460)), Ui.dp(this, messageHasButtons ? 330 : 196 + extra), Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
            p.bottomMargin = gap;
        }
        card.setLayoutParams(p);
        card.invalidateOutline();
    }

    @Override public void onConfigurationChanged(Configuration c) { super.onConfigurationChanged(c); size(); }

    /** Adds the small box's style to the page once, then switches it on or off. */
    private String look() {
        return "(function(){var h=document.documentElement;if(!h||!document.head)return;if(!document.getElementById('jd-style')){var s=document.createElement('style');s.id='jd-style';s.textContent="
                + JSONObject.quote(miniCss) + ";document.head.appendChild(s)}h.classList.toggle('jd-mini'," + mini + ");"
                // the box grows when the last answer has cards in it
                + "var f=document.getElementById('feed');if(f&&!window.__jdFit){var was=0;window.__jdFit=function(){var l=f.lastElementChild,c=l&&(l.matches('.jd-cards')?l:l.querySelector('.jd-cards')),n=c&&h.classList.contains('jd-mini')?Math.max(0,Math.min(240,Math.ceil(l.getBoundingClientRect().height)-84)):0;if(n!==was){was=n;console.log('jd:size '+n)}};"
                + "new MutationObserver(window.__jdFit).observe(f,{childList:true,subtree:true})}if(window.__jdFit)window.__jdFit()})()";
    }

    private String read(int id) {
        try (InputStream in = getResources().openRawResource(id)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[4096];
            for (int n; (n = in.read(b)) > 0;) o.write(b, 0, n);
            return o.toString("UTF-8");
        } catch (Exception e) { return ""; }
    }

    private void overLock() {
        setShowWhenLocked(prefs.overLock() || pocket);
        setTurnScreenOn((prefs.overLock() || pocket) && woken);
    }

    @Override public void onUserInteraction() { stay(); }

    /** The assistant button, a headset button or the notification, while the app is already open. */
    @Override protected void onNewIntent(Intent i) {
        super.onNewIntent(i);
        if (Hands.BACK.equals(i.getAction())) return;
        setIntent(i);
        if (!prefs.ready()) return;
        boolean assistant = forAssistant(i);
        if (!running || !assistant) woken = WOKEN.equals(i.getAction());
        pocket = WOKEN.equals(i.getAction()) && i.getBooleanExtra(EARS, false) || pocket && running;
        if (!assistant) setMini(false);
        else if (!visible || mini || !running) setMini(true);     // already looking at the full page: leave it full
        overLock();
        if (SettingsActivity.CHANGED.equals(i.getAction())) { halt(); begin(); }
        else if (running) { stay(); listen(); }
        else { failed = false; begin(); }
    }

    @Override protected void onStop() {
        super.onStop();
        visible = false;
        if (running && !prefs.background() && !Hands.busy(hands)) halt();
    }

    @Override protected void onDestroy() {
        halt();
        if (current.get() == this) current.clear();
        super.onDestroy();
    }

    @Override public void onBackPressed() {
        if (web != null && running && web.canGoBack() && !isVoicePage(web.getUrl())) web.goBack(); else end();
    }

    // ---- starting and stopping ----

    private boolean allowed(String p) { return checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED; }

    private void begin() {
        if (!allowed(Manifest.permission.RECORD_AUDIO)) {
            String[] ask = Build.VERSION.SDK_INT >= 33
                    ? new String[] { Manifest.permission.RECORD_AUDIO, "android.permission.POST_NOTIFICATIONS" }
                    : new String[] { Manifest.permission.RECORD_AUDIO };
            failed = true;                                      // so onStart doesn't ask again and again
            requestPermissions(ask, ASK);
            return;
        }
        live = false;
        failed = false;
        running = true;
        loginTried = loginDone = sawLogin = false;
        lastChange = System.currentTimeMillis();
        WakeService.talking = true;                             // hand the microphone over
        ears = Ears.talk(this, prefs.earName(), prefs.ears() > 0);
        main.postDelayed(earCheck, 1500);
        if (prefs.background()) TalkService.start(this);
        makePage();
        say("Looking for Jarvis", null, false);
        final int mine = ++attempt;
        final String home = prefs.home(), away = prefs.away(), agent = web.getSettings().getUserAgentString();
        new Thread() {
            @Override public void run() {
                final String use = away.isEmpty() || reachable(home) ? home : away;
                final String problem = cloudflare(prefs, use, agent);
                main.post(new Runnable() {
                    @Override public void run() {
                        if (!running || web == null || mine != attempt) return;
                        if (problem != null) {
                            halt();
                            failed = true;
                            say(problem, "Try again", true);
                        } else { target = use; web.loadUrl(use); }
                    }
                });
            }
        }.start();
        main.removeCallbacks(quietCheck);
        main.postDelayed(quietCheck, 5000);
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] r) {
        if (code != ASK) return;
        if (allowed(Manifest.permission.RECORD_AUDIO)) { begin(); return; }
        say("Jarvis can't hear you yet.\n\nAllow the microphone for this app, then try again.", "Open app permissions", true);
    }

    /** Turns the microphone off and lets go of everything. */
    private void halt() {
        Hands.forget(hands);
        running = live = ending = false;
        main.removeCallbacks(faded);
        attempt++;
        main.removeCallbacks(quietCheck);
        main.removeCallbacks(beepWhenReady);
        main.removeCallbacks(earCheck);
        Ears.drop(Ears.TALK);
        ears = false;
        WakeService.talking = false;
        if (web != null) {
            card.removeView(web);
            web.stayAwake = false;
            web.stopLoading();
            web.destroy();                                      // this is what releases the microphone
            web = null;
        }
        TalkService.stop(this);
    }

    // ---- showing Jarvis the screen or a photo ----

    /** The eye button. */
    private void askScreen() {
        if (!Eyes.canSeeScreen()) { Eyes.askForScreen(this); return; }
        if (web == null) return;
        web.evaluateJavascript("typeof window.jdLook==='function'", new ValueCallback<String>() {
            @Override public void onReceiveValue(String can) {
                if ("true".equals(can)) look("screen", 0);
                else Toast.makeText(MainActivity.this, "Jarvis's voice page can't take pictures yet. It needs its update first", Toast.LENGTH_LONG).show();
            }
        });
    }

    /** The page asks with a console line, "jd:look screen 12", because it has no other way into the app. Only Jarvis's own voice page is listened to. */
    private void heard(String line) {
        if (web == null || !isVoicePage(web.getUrl()) || Hands.heard(line, hands)) return;
        if (line.matches("jd:size \\d{1,3}")) { extra = Math.min(240, Integer.parseInt(line.substring(8))); size(); return; }
        java.util.regex.Matcher m = java.util.regex.Pattern.compile("jd:look (screen|photo|glasses) (\\d{1,9})").matcher(line);
        if (m.matches() && web != null && isVoicePage(web.getUrl())) look(m.group(1), Integer.parseInt(m.group(2)));
    }

    private void look(final String what, final int id) {
        final Eyes.Seen back = new Eyes.Seen() { @Override public void seen(JSONObject o) { looking = false; give(o, what, id); } };
        boolean locked = ((android.app.KeyguardManager) getSystemService(KEYGUARD_SERVICE)).isKeyguardLocked();
        if (looking || android.os.SystemClock.elapsedRealtime() < lookAgain) { give(Eyes.problem("That was too soon after the last one. Try again in a moment."), what, id); return; }
        lookAgain = android.os.SystemClock.elapsedRealtime() + 1500;
        if (locked && (what.equals("screen") || !pocket)) { give(Eyes.problem("The phone is locked. Unlock it first."), what, id); return; }
        looking = true;
        if (!what.equals("screen")) {
            new Thread("photo") { @Override public void run() { final JSONObject o = Eyes.photo(MainActivity.this, what.equals("glasses")); main.post(new Runnable() { @Override public void run() { back.seen(o); } }); } }.start();
            return;
        }
        final int bars = getWindow().getStatusBarColor();
        root.setAlpha(0);                                       // step aside, so the picture shows what's behind the box
        getWindow().setStatusBarColor(0);
        getWindow().setNavigationBarColor(0);
        main.postDelayed(new Runnable() {
            @Override public void run() {
                Eyes.screen(new Eyes.Seen() {
                    @Override public void seen(JSONObject o) {
                        root.setAlpha(1);
                        getWindow().setStatusBarColor(bars);
                        getWindow().setNavigationBarColor(bars);
                        back.seen(o);
                    }
                });
            }
        }, 220);
    }

    private void give(JSONObject o, String what, int id) {
        if (web == null || !running || !isVoicePage(web.getUrl())) return;
        try { o.put("id", id).put("what", what); } catch (org.json.JSONException ignored) { }
        lastChange = System.currentTimeMillis();
        if (o.optBoolean("ok")) Toast.makeText(this, what.equals("screen") ? "Jarvis is looking at your screen" : "Jarvis is looking at your latest photo", Toast.LENGTH_SHORT).show();
        else if (id == 0) Toast.makeText(this, o.optString("error"), Toast.LENGTH_LONG).show();
        web.evaluateJavascript("window.jdLook&&window.jdLook(" + o.toString().replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + ")", null);
    }

    private final Runnable earCheck = new Runnable() {
        @Override public void run() { if (!running) return; ears = Ears.keep(MainActivity.this); main.postDelayed(this, 2500); }
    };

    /** It went quiet, so Jarvis stops by itself. Two falling notes say so. When you close it yourself there is nothing to tell you, so that is silent.
     *  The page goes only after the notes: when it lets go of the microphone it also closes the line to the glasses, and Android would move the sound to the phone halfway. */
    private void fadeOut() {
        if (ending) return;
        if (!live) { end(); return; }
        ending = true;
        ears = Ears.keep(this);
        Chime.play(this, prefs.tone(), prefs.chime(), ears, true);
        main.postDelayed(faded, Chime.OVER);
    }

    private final Runnable faded = new Runnable() { @Override public void run() { if (ending) end(); } };

    /** You touched it or asked for it again during those notes. */
    private void stay() {
        lastChange = System.currentTimeMillis();
        if (!ending) return;
        ending = false;
        main.removeCallbacks(faded);
    }

    private void end() {
        halt();
        pocket = false;
        finishAndRemoveTask();
    }

    /** Signs in to Cloudflare first when that's set up. Returns what to tell the owner, or null if all is well. */
    static String cloudflare(Prefs prefs, String url, String agent) {
        String id = prefs.cfId(), secret = prefs.cfSecret();
        if (id.isEmpty() || secret.isEmpty() || !CfAccess.isPublicName(Uri.parse(url).getHost())) return null;
        try {
            CfAccess r = CfAccess.signIn(url, id, secret, agent);
            if (r.refused) return "Cloudflare didn't accept the client ID and secret.\n\nCheck them in Settings, and that this address has a Service Auth policy for them.";
            if (r.strict) return "Cloudflare gave no sign-in cookie.\n\nEither this address isn't behind Cloudflare Access, so clear the client ID in Settings, or strict service token authentication is on in Cloudflare, which this app can't use.";
            CookieManager jar = CookieManager.getInstance();
            for (String c : r.cookies) jar.setCookie(url, c);
            jar.flush();
        } catch (Exception ignored) { }                        // no connection: loading the page will say so
        return null;
    }

    private boolean isLoginPage(String url) {
        Uri u = Uri.parse(String.valueOf(url));
        return prefs.isMine(u) && u.getPath() != null && u.getPath().endsWith("/login");
    }

    /** The server wants a login. Use the saved one, once. Returns false if the owner has to type it. */
    private boolean logIn(final String url) {
        final String user = prefs.user(), password = prefs.password(), pin = prefs.trusted(Prefs.origin(Uri.parse(url)));
        if (user.isEmpty() || password.isEmpty()) return false;
        if (loginTried) return !loginDone;                      // already in, yet asked again: show the page rather than go round in circles
        loginTried = true;
        say("Logging in", null, false);
        final int mine = attempt;
        new Thread() {
            @Override public void run() {
                int r = JarvisLogin.OTHER;
                try {
                    JarvisLogin l = JarvisLogin.signIn(url, user, password, pin);
                    CookieManager jar = CookieManager.getInstance();
                    for (String c : l.cookies) jar.setCookie(url, c);
                    jar.flush();
                    r = l.result;
                } catch (Exception ignored) { }
                final int result = r;
                main.post(new Runnable() {
                    @Override public void run() {
                        if (!running || web == null || mine != attempt) return;
                        if (result == JarvisLogin.OK) { loginDone = true; sawLogin = false; web.loadUrl(target); return; }
                        halt();
                        failed = true;
                        say(result == JarvisLogin.WRONG ? "Jarvis didn't accept the saved username and password.\n\nCheck them in Settings."
                                : result == JarvisLogin.WAIT ? "Too many wrong logins. Wait a minute, then try again."
                                : "Couldn't log in to Jarvis.", "Try again", true);
                    }
                });
            }
        }.start();
        return true;
    }

    static boolean reachable(String url) {
        Uri u = Uri.parse(url);
        Socket s = new Socket();
        try { s.connect(new InetSocketAddress(u.getHost(), Prefs.port(u)), 1500); return true; }
        catch (Exception e) { return false; }
        finally { try { s.close(); } catch (Exception ignored) { } }
    }

    private void listen() { if (web != null && isVoicePage(web.getUrl())) web.evaluateJavascript(LISTEN, null); }

    /** After "Hey Jarvis" you may not be looking at the phone, so a short beep says Jarvis is ready. */
    private final Runnable beepWhenReady = new Runnable() {
        @Override public void run() {
            if (!running || web == null || beepTries++ > 100) return;
            web.evaluateJavascript("(function(){var b=document.getElementById('btnMic');return !!b&&b.classList.contains('on')})()", new ValueCallback<String>() {
                @Override public void onReceiveValue(String on) {
                    if (!running) return;
                    if (!"true".equals(on)) { main.postDelayed(beepWhenReady, 250); return; }
                    ears = Ears.keep(MainActivity.this);
                    live = true;
                    if (woken) Chime.play(MainActivity.this, prefs.tone(), prefs.chime(), ears, false);
                }
            });
        }
    };

    private boolean isVoicePage(String url) {
        if (url == null) return false;
        Uri u = Uri.parse(url);
        return prefs.isMine(u) && u.getPath() != null && u.getPath().contains("voice");
    }

    /** With the screen off, or after "Hey Jarvis", stop once nothing has been said for the chosen time. */
    private final Runnable quietCheck = new Runnable() {
        @Override public void run() {
            if (!running || web == null) return;
            if (!ending) web.evaluateJavascript(PULSE, new ValueCallback<String>() {
                @Override public void onReceiveValue(String now) {
                    long t = System.currentTimeMillis();
                    if (visible && !brief() || busy(now) || Hands.busy(hands) || !String.valueOf(now).equals(pulse)) { pulse = String.valueOf(now); lastChange = t; }
                    long limit = brief() ? prefs.wakeQuiet() * 1000L : prefs.quietMinutes() * 60000L;
                    if (running && limit > 0 && t - lastChange > limit) fadeOut();
                }
            });
            main.postDelayed(this, brief() ? 5000 : 30000);
        }
        /** Jarvis is hearing you, thinking or speaking. */
        private boolean busy(String now) { return now != null && (now.contains("|user_speaking") || now.contains("|thinking") || now.contains("|speaking")); }
    };

    /** A quick question rather than a long sit-down: close again soon after it goes quiet. */
    private boolean brief() { return woken || mini; }

    // ---- the page ----

    @SuppressWarnings("SetJavaScriptEnabled")
    private void makePage() {
        if (web != null) { card.removeView(web); web.destroy(); }
        web = new Page(this);
        extra = 0;
        web.stayAwake = prefs.background() || Hands.on();
        web.setBackgroundColor(mini ? Ui.CARD : Ui.BG);
        web.setRendererPriorityPolicy(2, false);                // 2 = important, also while hidden
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setMediaPlaybackRequiresUserGesture(false);           // let Jarvis speak without a tap first
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(android.webkit.ConsoleMessage m) { heard(String.valueOf(m.message())); return super.onConsoleMessage(m); }
            @Override public void onPermissionRequest(PermissionRequest r) {
                for (String want : r.getResources())
                    if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(want) && prefs.isMine(r.getOrigin()) && allowed(Manifest.permission.RECORD_AUDIO)) {
                        r.grant(new String[] { want });
                        return;
                    }
                r.deny();
            }
        });
        web.setWebViewClient(new Client());
        card.addView(web, 0, new FrameLayout.LayoutParams(-1, -1));
    }

    private final class Client extends WebViewClient {
        private boolean broken;

        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            if (prefs.isMine(r.getUrl())) return false;
            if (!r.isForMainFrame()) return false;
            String host = r.getUrl().getHost();                 // a sign-in page in front of Jarvis stays inside the app
            if ("https".equals(r.getUrl().getScheme()) && (r.isRedirect() || host != null && host.endsWith(".cloudflareaccess.com"))) return false;
            try { startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl())); } catch (RuntimeException ignored) { }
            return true;
        }

        @Override public void onPageStarted(WebView v, String url, Bitmap icon) {
            broken = false;
            if (v != web || !running) return;
            if (isLoginPage(url)) { sawLogin = true; logIn(url); }
            else if (sawLogin && prefs.isMine(Uri.parse(url))) {             // after a login the server opens the chat page
                sawLogin = false;
                if (!isVoicePage(url)) main.post(new Runnable() { @Override public void run() { if (running && web != null) web.loadUrl(target); } });
            }
        }

        @Override public void onPageFinished(WebView v, String url) {
            if (broken || !running || v != web) return;
            if (isLoginPage(url) && logIn(url)) return;
            if (mini && !isVoicePage(url)) setMini(false);         // a login page needs the room
            v.evaluateJavascript(look(), new ValueCallback<String>() { @Override public void onReceiveValue(String x) { if (running) clearMessage(); } });
            if (prefs.autoStart() || woken) listen();
            if (isVoicePage(url)) Hands.greet(hands);
            if (isVoicePage(url)) v.evaluateJavascript("window.jdEyes=['screen','photo','glasses'];window.dispatchEvent(new Event('jdeyes'))", null);
            if (isVoicePage(url)) { beepTries = 0; main.removeCallbacks(beepWhenReady); main.post(beepWhenReady); }
        }

        @Override public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) fail("Can't reach Jarvis at\n" + Prefs.origin(r.getUrl()) + "\n\n" + e.getDescription());
        }

        @Override public void onReceivedHttpError(WebView v, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame() && e.getStatusCode() != 401 && e.getStatusCode() != 403)
                fail("Jarvis answered with error " + e.getStatusCode() + "." + (e.getStatusCode() == 404 ? "\n\nCheck the address ends in /voice-duplex." : ""));
        }

        /** Only for the saved addresses, only for a certificate the owner has accepted, and again if it ever changes. */
        @Override public void onReceivedSslError(WebView v, final SslErrorHandler h, SslError e) {
            Uri u = Uri.parse(e.getUrl().replaceFirst("^wss:", "https:"));
            final String origin = Prefs.origin(u), sha = fingerprint(e);
            if (!prefs.isMine(u) || sha == null) { h.cancel(); return; }
            String known = prefs.trusted(origin);
            if (sha.equals(known)) { h.proceed(); return; }
            if (!visible || isFinishing()) { h.cancel(); return; }
            new AlertDialog.Builder(MainActivity.this)
                    .setTitle(known.isEmpty() ? "Is this your Jarvis?" : "Jarvis's certificate has changed")
                    .setMessage((known.isEmpty() ? "This phone doesn't know the certificate used by " + origin + ". Accept it only on your own network."
                            : "If you didn't change it yourself, choose Cancel.") + "\n\nFingerprint (SHA-256):\n" + sha)
                    .setCancelable(false)
                    .setPositiveButton("Trust it", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { prefs.trust(origin, sha); h.proceed(); } })
                    .setNegativeButton("Cancel", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface d, int w) { h.cancel(); fail("The certificate wasn't accepted, so nothing was sent."); } })
                    .show();
        }

        @Override public boolean onRenderProcessGone(WebView v, RenderProcessGoneDetail d) {
            if (v == web) { card.removeView(v); v.destroy(); web = null; if (running) fail("The page stopped working."); }
            return true;
        }

        /** Runs just after the callback, because a page can't be thrown away from inside its own callback. */
        private void fail(final String why) {
            broken = true;
            main.post(new Runnable() { @Override public void run() { if (!running) return; halt(); failed = true; say(why, "Try again", true); } });
        }
    }

    static String fingerprint(SslError e) {
        try {
            return JarvisLogin.sha256(e.getCertificate().getX509Certificate());
        } catch (Exception x) { return null; }
    }

    // ---- messages shown instead of the page ----

    private void clearMessage() {
        if (message == null) return;
        card.removeView(message);
        message = null;
        if (messageHasButtons) { messageHasButtons = false; size(); }
    }

    private void say(String text, final String action, boolean settings) {
        clearMessage();
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setGravity(Gravity.CENTER);
        box.setBackgroundColor(mini ? Ui.CARD : Ui.BG);
        int pad = Ui.dp(this, 28);
        box.setPadding(pad, pad, pad, pad);
        TextView t = Ui.text(this, text, mini ? 16 : 18, Ui.TEXT);
        t.setGravity(Gravity.CENTER);
        box.addView(t);
        if (action != null) {
            Button b = Ui.button(this, action, true);
            b.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    if (allowed(Manifest.permission.RECORD_AUDIO)) { begin(); return; }
                    startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                    failed = false;
                }
            });
            box.addView(b);
        }
        if (settings) {
            Button b = Ui.button(this, "Settings", false);
            b.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { startActivity(new Intent(MainActivity.this, SettingsActivity.class)); } });
            box.addView(b);
        }
        message = box;
        card.addView(box, web == null ? 0 : 1, new FrameLayout.LayoutParams(-1, -1));      // under the corner buttons
        messageHasButtons = action != null || settings;
        size();
    }
}
