package io.github.nareshconda.jarvis;

import android.app.Dialog;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Everything in Home Assistant that can be on or off. Tap as many as you like. */
final class EntityPicker extends Dialog {
    interface Picked { void entity(String id, String name); }

    private final List<String[]> all = new ArrayList<String[]>(), shown = new ArrayList<String[]>();

    EntityPicker(final Context c, JSONArray list, final Set<String> have, final Picked picked) throws JSONException {
        super(c, R.style.App);
        for (int i = 0; i < list.length(); i++) { JSONObject o = list.getJSONObject(i); if (Device.entity(o.getString("id"))) all.add(new String[] { o.getString("id"), o.getString("name"), o.getString("state") }); }
        shown.addAll(all);
        final int d = Ui.dp(c, 1);
        LinearLayout box = new LinearLayout(c);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(Ui.BG);
        box.setFitsSystemWindows(true);
        TextView title = Ui.text(c, "Add from Home Assistant", 24, Ui.TEXT);
        title.setPadding(20 * d, 18 * d, 20 * d, 10 * d);
        box.addView(title);
        EditText search = new EditText(c);
        search.setHint("Search");
        search.setHintTextColor(Ui.MUTED);
        search.setTextColor(Ui.TEXT);
        search.setTextSize(17);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        GradientDrawable g = new GradientDrawable();
        g.setColor(0xFF10222D);
        g.setCornerRadius(26 * d);
        search.setBackground(g);
        search.setPadding(18 * d, 0, 18 * d, 0);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, 52 * d);
        p.leftMargin = p.rightMargin = 18 * d;
        box.addView(search, p);
        ListView l = new ListView(c);
        l.setDivider(null);
        l.setPadding(0, 8 * d, 0, 24 * d);
        l.setClipToPadding(false);
        final BaseAdapter rows = new BaseAdapter() {
            @Override public int getCount() { return shown.size(); }
            @Override public Object getItem(int n) { return shown.get(n); }
            @Override public long getItemId(int n) { return n; }
            @Override public View getView(int n, View old, ViewGroup parent) {
                LinearLayout r = (LinearLayout) old;
                if (r == null) {
                    r = new LinearLayout(c);
                    r.setGravity(16);
                    r.setMinimumHeight(64 * d);
                    r.setPadding(20 * d, 6 * d, 20 * d, 6 * d);
                    LinearLayout two = new LinearLayout(c);
                    two.setOrientation(LinearLayout.VERTICAL);
                    two.addView(Ui.text(c, "", 16, Ui.TEXT));
                    two.addView(Ui.text(c, "", 13, Ui.MUTED));
                    r.addView(two, new LinearLayout.LayoutParams(0, -2, 1));
                    r.addView(Ui.text(c, "", 14, Ui.MUTED));
                }
                final String[] e = shown.get(n);
                ViewGroup two = (ViewGroup) r.getChildAt(0);
                ((TextView) two.getChildAt(0)).setText(e[1]);
                ((TextView) two.getChildAt(1)).setText(e[0]);
                TextView end = (TextView) r.getChildAt(1);
                final boolean in = have.contains(e[0]);
                end.setText(in ? "Added" : e[2]);
                end.setTextColor(in ? Ui.CYAN : Ui.MUTED);
                r.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { if (have.add(e[0])) { picked.entity(e[0], e[1]); notifyDataSetChanged(); } } });
                return r;
            }
        };
        l.setAdapter(rows);
        box.addView(l, new LinearLayout.LayoutParams(-1, 0, 1));
        android.widget.Button done = Ui.button(c, "Done", true);
        done.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { dismiss(); } });
        p = new LinearLayout.LayoutParams(-1, 56 * d);
        p.setMargins(18 * d, 4 * d, 18 * d, 14 * d);
        box.addView(done, p);
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int e) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int e) {
                String q = s.toString().trim().toLowerCase(Locale.getDefault());
                shown.clear();
                for (String[] x : all) if (q.isEmpty() || (x[0] + " " + x[1]).toLowerCase(Locale.getDefault()).contains(q)) shown.add(x);
                rows.notifyDataSetChanged();
            }
            @Override public void afterTextChanged(Editable e) { }
        });
        setContentView(box);
        getWindow().setLayout(-1, -1);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
    }
}
