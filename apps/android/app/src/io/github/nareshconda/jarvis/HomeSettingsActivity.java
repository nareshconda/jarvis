package io.github.nareshconda.jarvis;

import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.webkit.ValueCallback;
import android.widget.Button;
import android.widget.CompoundButton;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

/** Chooses the pages, their order and the look of the Jarvis home screen. Changes are kept as you make them. */
public class HomeSettingsActivity extends HomeHost {
    private Prefs prefs;
    private FrameLayout root;
    private LinearLayout rows;
    private EditText haHome, haAway, warmth;
    private LinearLayout lights;
    /** Home Assistant is open to list its devices, not its dashboards. */
    private boolean devices;
    private WebPage picker;
    private View pickerBox;
    private final Handler main = new Handler(Looper.getMainLooper());
    private boolean asked;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        prefs = new Prefs(this);
        root = new FrameLayout(this);
        root.setFitsSystemWindows(true);
        root.setBackgroundColor(Ui.BG);
        setContentView(root);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(this, 22);
        box.setPadding(pad, pad, pad, pad);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(box);
        root.addView(scroll);

        box.addView(Ui.text(this, "Jarvis home screen", 26, Ui.TEXT));
        button(box, "Open it to have a look", true, new View.OnClickListener() { @Override public void onClick(View v) { if (keep()) { startActivity(new Intent(HomeSettingsActivity.this, HomeActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); finish(); } } });
        button(box, "Use it for the Home button", false, new View.OnClickListener() {
            @Override public void onClick(View v) {
                if (!keep()) return;
                Toast.makeText(HomeSettingsActivity.this, "Choose Jarvis. Pick One UI Home here any time to go back", Toast.LENGTH_LONG).show();
                try { startActivity(new Intent(Settings.ACTION_HOME_SETTINGS)); } catch (RuntimeException e) { startActivity(new Intent(Settings.ACTION_SETTINGS)); }
            }
        });

        heading(box, "Pages after Today, in swipe order");
        rows = new LinearLayout(this);
        rows.setOrientation(LinearLayout.VERTICAL);
        box.addView(rows);
        draw();
        button(box, "Add Home Assistant dashboards", false, new View.OnClickListener() { @Override public void onClick(View v) { if (keep()) pick(false); } });
        button(box, "Add another page", false, new View.OnClickListener() { @Override public void onClick(View v) { other(); } });

        heading(box, "Widgets, wallpaper and more app pages");
        box.addView(Ui.text(this, "On the home screen, hold any empty spot. Hold an app, folder or widget to change it.\n\nFor a web app, use \u201cAdd to home screen\u201d in the app or browser it belongs to. Android keeps your old home screen's shortcuts to itself, so they can't be copied over.", 15, Ui.MUTED));
        button(box, "Show notification counts on icons", false, new View.OnClickListener() { @Override public void onClick(View v) { Badges.ask(HomeSettingsActivity.this); } });

        heading(box, "Home Assistant");
        haHome = field(box, "Address at home", prefs.haHome());
        haAway = field(box, "Address when you're out", prefs.haAway());
        toggle(box, "Hide its header and sidebar", prefs.haClean(), new CompoundButton.OnCheckedChangeListener() { @Override public void onCheckedChanged(CompoundButton c, boolean on) { prefs.put("haClean", on); } });

        heading(box, "Around the clock");
        warmth = field(box, "Temperature from this Home Assistant entity", prefs.warmthFrom());

        heading(box, "Status line");
        box.addView(Ui.text(this, "Green is on, red is off, grey is not known. Tap a name to change it.", 15, Ui.MUTED));
        lights = new LinearLayout(this);
        lights.setOrientation(LinearLayout.VERTICAL);
        box.addView(lights);
        drawLights();
        button(box, "Add from Home Assistant", false, new View.OnClickListener() { @Override public void onClick(View v) { if (keep()) pick(true); } });
        button(box, "Add an address to ping", false, new View.OnClickListener() { @Override public void onClick(View v) { address(); } });

        heading(box, "Look");
        box.addView(Ui.text(this, "Colours, wallpaper and live wallpapers: hold an empty spot on the home screen.", 15, Ui.MUTED));
        button(box, "Voice and login settings", false, new View.OnClickListener() { @Override public void onClick(View v) { startActivity(new Intent(HomeSettingsActivity.this, SettingsActivity.class)); } });
    }

    @Override protected void onStop() { super.onStop(); keep(); if (picker != null) picker.hide(); }
    @Override protected void onStart() { super.onStart(); if (picker != null) picker.show(); }
    @Override protected void onDestroy() { closePicker(); super.onDestroy(); }
    @Override public void onBackPressed() { if (picker != null) { if (!picker.back()) closePicker(); } else super.onBackPressed(); }

    /** Saves the two addresses. Returns false if one of them can't be used. */
    private boolean keep() {
        String h = Prefs.site(haHome.getText().toString()), a = Prefs.site(haAway.getText().toString());
        if (h == null) { haHome.setError("Use an https address, such as https://homeassistant.local:8123, or leave it empty"); return false; }
        if (a == null) { haAway.setError("Use an https address, or leave it empty"); return false; }
        prefs.saveHa(h, a);
        String w = warmth.getText().toString().trim().toLowerCase(java.util.Locale.ROOT);
        if (!w.isEmpty() && !Device.entity(w)) { warmth.setError("Such as weather.forecast_home or sensor.bedroom_temperature"); return false; }
        prefs.saveWarmth(w.isEmpty() ? "weather.forecast_home" : w);
        return true;
    }

    // ---- small building blocks ----

    private void heading(LinearLayout box, String s) {
        TextView t = Ui.text(this, s, 18, Ui.TEXT);
        t.setPadding(0, Ui.dp(this, 32), 0, Ui.dp(this, 4));
        box.addView(t);
    }

    private void button(LinearLayout box, String s, boolean first, View.OnClickListener l) { Button b = Ui.button(this, s, first); b.setOnClickListener(l); box.addView(b); }

    private EditText field(LinearLayout box, String label, String value) {
        TextView t = Ui.text(this, label, 14, Ui.MUTED);
        t.setPadding(0, Ui.dp(this, 12), 0, 0);
        EditText e = new EditText(this);
        e.setId(View.generateViewId());
        t.setLabelFor(e.getId());
        e.setSingleLine(true);
        e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        e.setText(value);
        e.setTextSize(16);
        e.setTextColor(Ui.TEXT);
        box.addView(t);
        box.addView(e);
        return e;
    }

    private void toggle(LinearLayout box, String label, boolean on, CompoundButton.OnCheckedChangeListener l) {
        Switch s = new Switch(this);
        s.setText(label);
        s.setTextSize(16);
        s.setTextColor(Ui.TEXT);
        s.setMinHeight(Ui.dp(this, 56));
        s.setChecked(on);
        s.setOnCheckedChangeListener(l);
        box.addView(s);
    }

    // ---- the list of pages ----

    private void draw() {
        rows.removeAllViews();
        final List<PageInfo> pages = prefs.pages();
        for (int i = 0; i < pages.size(); i++) {
            final int n = i;
            final PageInfo p = pages.get(i);
            LinearLayout r = new LinearLayout(this);
            r.setGravity(Gravity.CENTER_VERTICAL);
            LinearLayout names = new LinearLayout(this);
            names.setOrientation(LinearLayout.VERTICAL);
            names.addView(Ui.text(this, p.name, 16, Ui.TEXT));
            names.addView(Ui.text(this, PageInfo.CHAT.equals(p.type) ? "Jarvis" : PageInfo.HA.equals(p.type) ? "Home Assistant " + p.path : p.path, 13, Ui.MUTED));
            r.addView(names, new LinearLayout.LayoutParams(0, -2, 1));
            small(r, "\u2191", "Move " + p.name + " earlier", n > 0, new View.OnClickListener() { @Override public void onClick(View v) { pages.add(n - 1, pages.remove(n)); save(pages); } });
            small(r, "\u2193", "Move " + p.name + " later", n < pages.size() - 1, new View.OnClickListener() { @Override public void onClick(View v) { pages.add(n + 1, pages.remove(n)); save(pages); } });
            small(r, "\u2715", "Remove " + p.name, true, new View.OnClickListener() { @Override public void onClick(View v) { pages.remove(n); save(pages); } });
            r.setMinimumHeight(Ui.dp(this, 60));
            rows.addView(r);
        }
        if (pages.isEmpty()) rows.addView(Ui.text(this, "None yet. Add some below.", 15, Ui.MUTED));
    }

    private void small(LinearLayout r, String s, String label, boolean on, View.OnClickListener l) {
        TextView t = Ui.text(this, s, 19, on ? Ui.TEXT : 0xFF33495A);
        t.setGravity(Gravity.CENTER);
        t.setContentDescription(label);
        t.setEnabled(on);
        if (on) t.setOnClickListener(l);
        r.addView(t, new LinearLayout.LayoutParams(Ui.dp(this, 46), Ui.dp(this, 48)));
    }

    private void save(List<PageInfo> pages) { prefs.savePages(pages); draw(); }

    private void other() {
        final List<PageInfo> pages = prefs.pages();
        boolean chat = false;
        for (PageInfo p : pages) chat |= PageInfo.CHAT.equals(p.type);
        if (!chat) { pages.add(0, new PageInfo(PageInfo.CHAT, "Jarvis chat", "")); save(pages); Toast.makeText(this, "Jarvis chat added", Toast.LENGTH_SHORT).show(); return; }
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(this, 20);
        box.setPadding(pad, 0, pad, 0);
        final EditText name = field(box, "Name", ""), url = field(box, "Address, or a Home Assistant path such as /lovelace/lights", "");
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        new AlertDialog.Builder(this).setTitle("Add a page").setView(box).setNegativeButton("Cancel", null).setPositiveButton("Add", new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface d, int w) {
                String n = name.getText().toString().trim(), u = url.getText().toString().trim();
                boolean ha = u.startsWith("/");
                if (!ha) { if (!u.contains("://")) u = "https://" + u; if (Prefs.origin(android.net.Uri.parse(u)).isEmpty()) { Toast.makeText(HomeSettingsActivity.this, "That address needs to start with https", Toast.LENGTH_LONG).show(); return; } }
                pages.add(new PageInfo(ha ? PageInfo.HA : PageInfo.WEB, n.isEmpty() ? u : n, u));
                save(pages);
            }
        }).show();
    }

    // ---- the status line ----

    private void drawLights() {
        lights.removeAllViews();
        final List<Device> l = prefs.devices();
        for (int i = 0; i < l.size(); i++) {
            final int n = i;
            final Device d = l.get(i);
            LinearLayout r = new LinearLayout(this);
            r.setGravity(Gravity.CENTER_VERTICAL);
            LinearLayout names = new LinearLayout(this);
            names.setOrientation(LinearLayout.VERTICAL);
            names.addView(Ui.text(this, d.name, 16, Ui.TEXT));
            names.addView(Ui.text(this, d.source(), 13, Ui.MUTED));
            names.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { rename(l, d); } });
            r.addView(names, new LinearLayout.LayoutParams(0, -2, 1));
            small(r, "\u2191", "Move " + d.name + " earlier", n > 0, new View.OnClickListener() { @Override public void onClick(View v) { l.add(n - 1, l.remove(n)); saveLights(l); } });
            small(r, "\u2193", "Move " + d.name + " later", n < l.size() - 1, new View.OnClickListener() { @Override public void onClick(View v) { l.add(n + 1, l.remove(n)); saveLights(l); } });
            small(r, "\u2715", "Remove " + d.name, true, new View.OnClickListener() { @Override public void onClick(View v) { l.remove(n); saveLights(l); } });
            r.setMinimumHeight(Ui.dp(this, 60));
            lights.addView(r);
        }
        if (l.isEmpty()) lights.addView(Ui.text(this, "Nothing yet. Add something below.", 15, Ui.MUTED));
    }

    private void saveLights(List<Device> l) { prefs.saveDevices(l); drawLights(); }

    private void rename(final List<Device> l, final Device d) {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(Ui.dp(this, 20), 0, Ui.dp(this, 20), 0);
        final EditText name = field(box, "Short names fit best", d.name);
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        new AlertDialog.Builder(this).setTitle("Name").setView(box).setNegativeButton("Cancel", null).setPositiveButton("Save", new DialogInterface.OnClickListener() {
            @Override public void onClick(DialogInterface x, int w) { String s = name.getText().toString().trim(); if (!s.isEmpty()) { d.name = s; saveLights(l); } }
        }).show();
    }

    private void address() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(Ui.dp(this, 20), 0, Ui.dp(this, 20), 0);
        final EditText name = field(box, "Name", ""), at = field(box, "Address, such as 192.168.1.20", "");
        name.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        final AlertDialog d = new AlertDialog.Builder(this).setTitle("Add an address to ping").setView(box).setNegativeButton("Cancel", null).setPositiveButton("Add", null).create();
        d.show();
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                String a = at.getText().toString().trim(), n = name.getText().toString().trim();
                if (!Device.address(a)) { at.setError("Use an address inside your own network, such as 192.168.1.20"); return; }
                List<Device> l = prefs.devices();
                l.add(new Device(n.isEmpty() ? a : n, Device.ADDRESS, a, ""));
                saveLights(l);
                d.dismiss();
            }
        });
    }

    private void chooseDevices(JSONArray list) throws Exception {
        closePicker();
        java.util.Set<String> have = new java.util.HashSet<String>();
        for (Device d : prefs.devices()) have.add(d.at);
        new EntityPicker(this, list, have, new EntityPicker.Picked() {
            @Override public void entity(String id, String name) {
                List<Device> l = prefs.devices();
                l.add(new Device(name, Device.ENTITY, id, ""));
                saveLights(l);
                Toast.makeText(HomeSettingsActivity.this, name + " added. Tap its name in the list to shorten it", Toast.LENGTH_SHORT).show();
            }
        }).show();
    }

    // ---- picking dashboards from Home Assistant itself ----

    private void pick(boolean forDevices) {
        if (prefs.haHome().isEmpty() && prefs.haAway().isEmpty()) { Toast.makeText(this, "Type your Home Assistant address below first", Toast.LENGTH_LONG).show(); return; }
        closePicker();
        devices = forDevices;
        asked = false;
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(Ui.BG);
        box.setClickable(true);
        TextView t = Ui.text(this, "Log in to Home Assistant if it asks. Your " + (devices ? "devices" : "dashboards") + " will then be listed.", 15, Ui.TEXT);
        int pad = Ui.dp(this, 16);
        t.setPadding(pad, pad, pad, pad);
        box.addView(t);
        picker = new WebPage(this, new PageInfo(PageInfo.HA, "Home Assistant", "/"));
        box.addView(picker, new LinearLayout.LayoutParams(-1, 0, 1));
        pickerBox = box;
        root.addView(box, new FrameLayout.LayoutParams(-1, -1));
        picker.show();
        main.postDelayed(look, 1000);
    }

    private void closePicker() {
        main.removeCallbacks(look);
        if (picker != null) picker.drop();
        if (pickerBox != null) root.removeView(pickerBox);
        picker = null;
        pickerBox = null;
    }

    private final Runnable look = new Runnable() {
        @Override public void run() {
            if (picker == null) return;
            picker.read(script(devices ? R.raw.entities : R.raw.pages), new ValueCallback<String>() {
                @Override public void onReceiveValue(String v) {
                    if (picker == null || asked) return;
                    try {
                        Object s = new JSONTokener(String.valueOf(v)).nextValue();
                        if (s instanceof String && !((String) s).isEmpty()) { asked = true; if (devices) chooseDevices(new JSONArray((String) s)); else choose(new JSONArray((String) s)); return; }
                    } catch (Exception ignored) { }
                    main.postDelayed(look, 700);
                }
            });
        }
    };

    private void choose(JSONArray list) throws Exception {
        final List<PageInfo> pages = prefs.pages(), offer = new ArrayList<PageInfo>();
        for (int i = 0; i < list.length(); i++) {
            JSONObject o = list.getJSONObject(i);
            boolean have = false;
            for (PageInfo p : pages) have |= PageInfo.HA.equals(p.type) && p.path.equals(o.getString("path"));
            if (!have) offer.add(new PageInfo(PageInfo.HA, o.getString("name"), o.getString("path")));
        }
        closePicker();
        if (offer.isEmpty()) { Toast.makeText(this, "All your dashboards are already added", Toast.LENGTH_LONG).show(); return; }
        final String[] names = new String[offer.size()];
        final boolean[] on = new boolean[names.length];
        for (int i = 0; i < names.length; i++) names[i] = offer.get(i).name;
        new AlertDialog.Builder(this).setTitle("Which dashboards?")
                .setMultiChoiceItems(names, on, new DialogInterface.OnMultiChoiceClickListener() { @Override public void onClick(DialogInterface d, int i, boolean yes) { on[i] = yes; } })
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Add", new DialogInterface.OnClickListener() {
                    @Override public void onClick(DialogInterface d, int w) { for (int i = 0; i < on.length; i++) if (on[i]) pages.add(offer.get(i)); save(pages); }
                }).show();
    }
}
