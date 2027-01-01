package io.github.nareshconda.jarvis;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

public class SettingsActivity extends Activity {
    static final String CHANGED = "io.github.nareshconda.jarvis.CHANGED";
    static final String ARM = "io.github.nareshconda.jarvis.ARM";
    private LinearLayout box;
    private final Handler main = new Handler(Looper.getMainLooper());
    private TextView score;
    private RadioGroup ease;
    private int left;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        final Prefs p = new Prefs(this);
        box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(this, 22);
        box.setPadding(pad, pad, pad, pad);
        ScrollView scroll = new ScrollView(this);
        scroll.setFitsSystemWindows(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(box);
        setContentView(scroll);

        box.addView(Ui.text(this, "Jarvis", 26, Ui.TEXT));
        final EditText home = field("Address at home", p.home(), "Such as https://jarvis.local:5446/voice-duplex");
        final EditText away = field("Address when you're out (optional)", p.away(), "Used only if the home address can't be reached");
        final EditText user = field("Jarvis username, for home Wi-Fi", p.user(), "The one you type on the login page");
        final EditText pass = field("Jarvis password", "", p.password().isEmpty() ? "Type it here" : "Saved. Leave empty to keep it");
        pass.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        final EditText cfId = field("Cloudflare client ID (optional)", p.cfId(), "Ends in .access");
        final EditText cfSecret = field("Cloudflare client secret", "", p.cfSecret().isEmpty() ? "Paste it here" : "Saved. Leave empty to keep it");
        cfSecret.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        final EditText quiet = field("With the screen off, stop after this many quiet minutes (0 = never)", String.valueOf(p.quietMinutes()), "10");
        quiet.setInputType(InputType.TYPE_CLASS_NUMBER);
        final Switch auto = toggle("Start listening as soon as it opens", p.autoStart());
        final Switch back = toggle("Keep talking with the screen off", p.background());
        final Switch lock = toggle("Show over the lock screen. Anyone holding the phone could then talk to Jarvis", p.overLock());

        final Switch small = toggle("Open as a small box for the side button and \u201cHey Jarvis\u201d", p.smallBox());
        final Switch wake = toggle("Answer to \u201cHey Jarvis\u201d. Keeps the microphone on, so it uses more battery", p.wake());
        box.addView(Ui.text(this, "Listened today: " + times(p.heard(0)) + ".\nYesterday: " + times(p.heard(1)) + ".\nListening while locked costs the most battery.", 14, Ui.MUTED));
        final Switch rest = toggle("Pause it while the phone's Power saving is on", p.restInSaver());
        ease = new RadioGroup(this);
        ease.setOrientation(LinearLayout.HORIZONTAL);
        String[] names = { "Strict", "Normal", "Easy" };
        for (int i = 0; i < 3; i++) {
            RadioButton r = new RadioButton(this);
            r.setId(i + 1);
            r.setText(names[i]);
            r.setTextSize(16);
            r.setTextColor(Ui.TEXT);
            r.setMinHeight(Ui.dp(this, 48));
            r.setPadding(0, 0, Ui.dp(this, 18), 0);
            ease.addView(r);
        }
        ease.check(p.ease() + 1);
        box.addView(ease);
        final Button test = Ui.button(this, "Try \u201cHey Jarvis\u201d", false);
        test.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { tryIt(); } });
        box.addView(test);
        score = Ui.text(this, "", 16, Ui.TEXT);
        score.setPadding(0, Ui.dp(this, 10), 0, 0);
        box.addView(score);
        heading("Glasses or a Bluetooth headset");
        box.addView(Ui.text(this, "Uses their microphone for \u201cHey Jarvis\u201d and for talking. The line works like a phone call, so it uses their battery, and it steps aside while music plays. Jarvis then answers them even when the phone is locked.", 14, Ui.MUTED));
        final Button which = Ui.button(this, "", false);
        earName = p.earName();
        which.setText(earLabel());
        which.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { chooseEars(which); } });
        box.addView(which);
        final RadioGroup when = choices(new String[] { "Never", "When locked", "Always" }, p.ears());

        heading("Sound when it starts and stops listening");
        box.addView(Ui.text(this, "The first plays after \u201cHey Jarvis\u201d, the second when Jarvis stops by itself. Closing it yourself is silent. Tap one to hear both, then Save.", 14, Ui.MUTED));
        final RadioGroup tone = choices(Chime.NAMES, p.tone()), sound = choices(new String[] { "Quiet", "Normal", "Loud" }, p.chime());
        final Runnable bye = new Runnable() { @Override public void run() { Chime.play(SettingsActivity.this, tone.getCheckedRadioButtonId() - 1, sound.getCheckedRadioButtonId() - 1, false, true); } };
        RadioGroup.OnCheckedChangeListener hear = new RadioGroup.OnCheckedChangeListener() {
            @Override public void onCheckedChanged(RadioGroup g, int id) {
                Chime.play(SettingsActivity.this, tone.getCheckedRadioButtonId() - 1, sound.getCheckedRadioButtonId() - 1, false, false);
                main.removeCallbacks(bye);
                main.postDelayed(bye, 1300);
            }
        };
        tone.setOnCheckedChangeListener(hear);
        sound.setOnCheckedChangeListener(hear);

        final EditText wakeQuiet = field("When opened by voice or as a small box, close after this many quiet seconds (0 = never)", String.valueOf(p.wakeQuiet()), "45");
        wakeQuiet.setInputType(InputType.TYPE_CLASS_NUMBER);

        heading("What Jarvis can look at when you ask");
        final Button seeScreen = Ui.button(this, "Let it see my screen", false), seePhotos = Ui.button(this, "Let it open my latest photo", false);
        seeScreen.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { Eyes.askForScreen(SettingsActivity.this); } });
        seePhotos.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { requestPermissions(Eyes.photoPermission(), 2); } });
        box.addView(seeScreen);
        box.addView(seePhotos);
        looks = new Runnable() {
            @Override public void run() {
                seeScreen.setText(Eyes.canSeeScreen() ? "It can see your screen when you ask" : "Let it see my screen");
                seePhotos.setText(Eyes.canSeePhotos(SettingsActivity.this) ? "It can open your latest photo when you ask" : "Let it open my latest photo");
            }
        };

        heading("What Jarvis can do in other apps");
        box.addView(Ui.text(this, "It opens the app, types and taps while you watch, with a Stop button at the top. It asks you before it sends, buys, shares or deletes anything. Banks, payments, passwords, NHS and the phone's own settings are always off limits.", 14, Ui.MUTED));
        final Switch every = toggle("Allow all apps, including new ones", p.handsAll());
        final Button hands = Ui.button(this, "", false), which2 = Ui.button(this, "", false), people = Ui.button(this, "", false);
        hands.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { Hands.ask(SettingsActivity.this); } });
        which2.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { chooseApps(p, every.isChecked()); } });
        people.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { requestPermissions(new String[] { "android.permission.READ_CONTACTS" }, 3); } });
        box.removeView(every);
        box.addView(hands);
        box.addView(every);
        final TextView care = Ui.text(this, "The block on banks and passwords goes by the app's name, and can't know every bank. Check the list below and untick any money or private app it missed.", 14, Ui.MUTED);
        box.addView(care);
        box.addView(which2);
        box.addView(people);
        final Switch aloud = toggle("Let me say yes out loud before a message or email is sent, instead of tapping Yes", p.handsVoice());
        final Runnable eyesToo = looks;
        looks = new Runnable() {
            @Override public void run() {
                eyesToo.run();
                hands.setText(Hands.on() ? "It can control the apps you choose" : "Let it control apps");
                which2.setText(every.isChecked() ? "Leave some apps out" : "Choose the apps");
                care.setVisibility(every.isChecked() ? View.VISIBLE : View.GONE);
                people.setText(checkSelfPermission("android.permission.READ_CONTACTS") == 0 ? "It can look people up in your contacts" : "Let it look people up in my contacts");
            }
        };

        every.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() { @Override public void onCheckedChanged(CompoundButton c, boolean yes) { looks.run(); } });

        Button save = Ui.button(this, "Save", true);
        save.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                String h = Prefs.tidy(home.getText().toString()), a = Prefs.tidy(away.getText().toString());
                if (h == null || h.isEmpty()) { home.setError("Use an https address, because the microphone needs it"); home.requestFocus(); return; }
                if (a == null) { away.setError("Use an https address, or leave it empty"); away.requestFocus(); return; }
                String who = user.getText().toString().trim(), pw = pass.getText().toString();
                if (pw.isEmpty() && who.equals(p.user())) pw = p.password();
                if (who.isEmpty()) pw = "";
                else if (pw.isEmpty()) { pass.setError("Type the password that goes with this username"); pass.requestFocus(); return; }
                String id = CfAccess.clean(cfId.getText().toString()), secret = CfAccess.clean(cfSecret.getText().toString());
                if (secret.isEmpty() && id.equals(p.cfId())) secret = p.cfSecret();
                if (id.isEmpty()) secret = "";
                else if (secret.isEmpty()) { cfSecret.setError("Paste the secret that goes with this ID"); cfSecret.requestFocus(); return; }
                p.saveLogin(who, pw);
                p.saveCloudflare(id, secret);
                int q;
                try { q = Math.min(240, Integer.parseInt(quiet.getText().toString().trim())); } catch (NumberFormatException e) { q = 10; }
                int wq;
                try { wq = Integer.parseInt(wakeQuiet.getText().toString().trim()); } catch (NumberFormatException e) { wq = 45; }
                if (wq > 0) wq = Math.max(15, Math.min(3600, wq));
                p.setSmallBox(small.isChecked());
                p.put("restInSaver", rest.isChecked());
                p.put("handsVoice", aloud.isChecked());
                p.put("handsAll", every.isChecked());
                Hands.refresh();
                p.saveEars(when.getCheckedRadioButtonId() - 1, earName, sound.getCheckedRadioButtonId() - 1, tone.getCheckedRadioButtonId() - 1);
                p.saveWake(wake.isChecked(), ease.getCheckedRadioButtonId() - 1, wq);
                stopTrying();
                if (!wake.isChecked()) WakeService.stop(SettingsActivity.this);
                p.save(h, a, auto.isChecked(), back.isChecked(), lock.isChecked(), q);
                if (wake.isChecked() && !Settings.canDrawOverlays(SettingsActivity.this)) {
                    Toast.makeText(SettingsActivity.this, "Turn on \u201cAppear on top\u201d for Jarvis, then come back and tap Save again", Toast.LENGTH_LONG).show();
                    startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())));
                    return;
                }
                if (MainActivity.isOpen()) startActivity(new Intent(SettingsActivity.this, MainActivity.class).setAction(CHANGED).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                else {
                    if (hasMic() && wake.isChecked()) WakeService.start(SettingsActivity.this);
                    Toast.makeText(SettingsActivity.this, "Saved", Toast.LENGTH_SHORT).show();
                }
                finish();
            }
        });
        box.addView(save);

        Button assistant = Ui.button(this, "Make it the phone's assistant", false);
        assistant.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                Toast.makeText(SettingsActivity.this, "Choose Digital assistant app, then Jarvis", Toast.LENGTH_LONG).show();
                try { startActivity(new Intent(Settings.ACTION_VOICE_INPUT_SETTINGS)); }
                catch (RuntimeException e) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
            }
        });
        box.addView(assistant);

        Button homeScreen = Ui.button(this, "Jarvis home screen", false);
        homeScreen.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { startActivity(new Intent(SettingsActivity.this, HomeSettingsActivity.class)); } });
        box.addView(homeScreen);
    }

    private Runnable looks;

    @Override protected void onStart() {
        super.onStart();
        looks.run();
        Prefs p = new Prefs(this);
        if (!p.wake() || !hasMic()) return;
        WakeService.start(this);
        if (ARM.equals(getIntent().getAction())) { Toast.makeText(this, "\u201cHey Jarvis\u201d is on", Toast.LENGTH_SHORT).show(); finish(); }
    }

    @Override protected void onStop() { super.onStop(); stopTrying(); }

    private boolean hasMic() { return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED; }

    /** Listens for fifteen seconds and shows how well it recognised you. */
    private void tryIt() {
        if (!hasMic()) { requestPermissions(new String[] { Manifest.permission.RECORD_AUDIO }, 1); return; }
        main.removeCallbacks(tick);
        WakeService.best = 0;
        WakeService.earsFailed = false;
        heardBy = "";
        WakeService.trying = true;
        WakeService.start(this);
        left = 50;
        main.post(tick);
    }

    @Override public void onRequestPermissionsResult(int code, String[] p, int[] r) {
        if (code == 1) { if (hasMic()) tryIt(); return; }
        looks.run();
        if (code == 2 && !Eyes.canSeePhotos(this)) Toast.makeText(this, "Choose Allow all, so it can find your newest photo by itself", Toast.LENGTH_LONG).show();
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            String far = WakeService.through;
            double cut = far.isEmpty() ? Prefs.cutoff(ease.getCheckedRadioButtonId() - 1) : new Prefs(SettingsActivity.this).earCutoff();
            int got = (int) Math.floor(WakeService.best * 100), need = (int) Math.round(cut * 100);
            boolean yes = WakeService.best > cut;
            if (!far.isEmpty()) heardBy = " Microphone: " + far + "."; else if (WakeService.earsFailed) heardBy = " Your glasses are connected but didn't open their microphone, so this is the phone's."; else if (left > 0) heardBy = " Microphone: this phone.";
            score.setTextColor(yes ? 0xFF00FF6A : Ui.TEXT);
            score.setText(yes ? "Heard you: " + got + "%. It answers above " + need + "%." + heardBy
                    : left > 0 ? "Say \u201cHey Jarvis\u201d now. Best so far " + got + "%, needs " + need + "%." + heardBy
                    : "Best was " + got + "%, needs " + need + "%. Try again, or choose an easier setting." + heardBy);
            if (left-- > 0) main.postDelayed(this, 300); else stopTrying();
        }
    };

    private void stopTrying() {
        main.removeCallbacks(tick);
        if (!WakeService.trying) return;
        WakeService.trying = false;
        if (!new Prefs(this).wake()) WakeService.stop(this);
    }

    private String earName = "", heardBy = "";

    private String earLabel() {
        String n = Ears.find(this, earName);
        return n != null ? n + " (connected)" : earName.isEmpty() ? "No glasses connected. Tap to choose" : earName + " (not connected)";
    }

    private void chooseEars(final Button b) {
        final java.util.List<String> names = Ears.names(this);
        if (names.isEmpty()) { Toast.makeText(this, "Connect your glasses first. Check that Calls is on for them in the phone's Bluetooth settings", Toast.LENGTH_LONG).show(); return; }
        new android.app.AlertDialog.Builder(this).setTitle("Which one does Jarvis use?").setItems(names.toArray(new String[0]), new android.content.DialogInterface.OnClickListener() {
            @Override public void onClick(android.content.DialogInterface d, int i) { earName = names.get(i); b.setText(earLabel()); }
        }).setNegativeButton("Cancel", null).show();
    }

    /** Everything on the phone that Jarvis could be allowed into. The ones that are off limits aren't offered. */
    private void chooseApps(final Prefs p, final boolean all) {
        final java.util.TreeMap<String, String> found = new java.util.TreeMap<String, String>(String.CASE_INSENSITIVE_ORDER);
        for (android.content.pm.ResolveInfo r : getPackageManager().queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) {
            String n = String.valueOf(r.loadLabel(getPackageManager())), k = r.activityInfo.packageName;
            if (HandRules.never(k, n) || found.containsValue(k)) continue;
            found.put(found.containsKey(n) ? n + " (" + k + ")" : n, k);
        }
        final String[] names = found.keySet().toArray(new String[0]), keys = found.values().toArray(new String[0]);
        final java.util.Set<String> now = all ? p.handsNot() : p.handsApps();              // with every app allowed, only the ones left out are kept
        boolean[] on = new boolean[names.length];
        for (int i = 0; i < on.length; i++) on[i] = now.contains(keys[i]) != all;
        new android.app.AlertDialog.Builder(this).setTitle("Apps Jarvis may control")
                .setMultiChoiceItems(names, on, new android.content.DialogInterface.OnMultiChoiceClickListener() { @Override public void onClick(android.content.DialogInterface d, int i, boolean yes) { if (yes != all) now.add(keys[i]); else now.remove(keys[i]); } })
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Done", new android.content.DialogInterface.OnClickListener() { @Override public void onClick(android.content.DialogInterface d, int w) { if (all) p.saveHandsNot(now); else p.saveHandsApps(now); Hands.refresh(); } }).show();
    }

    private void heading(String s) {
        android.widget.TextView t = Ui.text(this, s, 18, Ui.TEXT);
        t.setPadding(0, Ui.dp(this, 28), 0, Ui.dp(this, 4));
        box.addView(t);
    }

    private RadioGroup choices(String[] names, int on) {
        RadioGroup g = new RadioGroup(this);
        g.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < names.length; i++) {
            RadioButton r = new RadioButton(this);
            r.setId(i + 1);
            r.setText(names[i]);
            r.setTextSize(16);
            r.setTextColor(Ui.TEXT);
            r.setMinHeight(Ui.dp(this, 48));
            r.setPadding(0, 0, Ui.dp(this, 14), 0);
            g.addView(r);
        }
        g.check(on + 1);
        box.addView(g);
        return g;
    }

    private EditText field(String label, String value, String hint) {
        android.widget.TextView t = Ui.text(this, label, 14, Ui.MUTED);
        t.setPadding(0, Ui.dp(this, 22), 0, 0);
        EditText e = new EditText(this);
        e.setId(View.generateViewId());
        t.setLabelFor(e.getId());
        e.setText(value);
        e.setHint(hint);
        e.setTextSize(16);
        e.setTextColor(Ui.TEXT);
        e.setHintTextColor(0xFF6B828E);
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        box.addView(t);
        box.addView(e);
        return e;
    }

    private static String times(long[] t) { return Times.length(t[0]) + " locked, " + Times.length(t[1]) + " unlocked, " + Times.length(t[2]) + " through glasses"; }

    private Switch toggle(String label, boolean on) {
        Switch s = new Switch(this);
        s.setText(label);
        s.setTextSize(16);
        s.setTextColor(Ui.TEXT);
        s.setChecked(on);
        s.setMinHeight(Ui.dp(this, 56));
        s.setPadding(0, Ui.dp(this, 10), 0, 0);
        box.addView(s);
        return s;
    }
}
