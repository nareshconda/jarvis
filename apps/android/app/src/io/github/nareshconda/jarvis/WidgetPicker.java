package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.app.Dialog;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.os.UserHandle;
import android.os.UserManager;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.LruCache;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;
import java.text.Collator;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** A list of every widget on the phone, by app, with a picture and its size. */
final class WidgetPicker extends Dialog {
    interface Picked { void widget(AppWidgetProviderInfo info); }

    private static final class One {
        AppWidgetProviderInfo info;
        String app, name, size;
    }

    private final Activity act;
    private final List<One> all = new ArrayList<One>(), shown = new ArrayList<One>();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final LruCache<String, Bitmap> pictures = new LruCache<String, Bitmap>(20 * 1024 * 1024) { @Override protected int sizeOf(String k, Bitmap b) { return b.getByteCount(); } };
    private final TextView empty;
    private final BaseAdapter rows;

    WidgetPicker(final Activity act, final float cellW, final float cellH, final int most, final Picked picked) {
        super(act, R.style.App);
        this.act = act;
        LinearLayout box = new LinearLayout(act);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(Theme.c(Ui.BG));
        box.setFitsSystemWindows(true);
        TextView title = Ui.text(act, "Add a widget", 24, Theme.c(Ui.TEXT));
        title.setPadding(dp(20), dp(18), dp(20), dp(10));
        box.addView(title);
        final EditText search = new EditText(act);
        search.setHint("Search widgets");
        search.setHintTextColor(Theme.c(Ui.MUTED));
        search.setTextColor(Theme.c(Ui.TEXT));
        search.setTextSize(17);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        GradientDrawable g = new GradientDrawable();
        g.setColor(Theme.c(0xFF10222D));
        g.setCornerRadius(dp(26));
        search.setBackground(g);
        search.setPadding(dp(18), 0, dp(18), 0);
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, dp(52));
        p.leftMargin = p.rightMargin = dp(18);
        box.addView(search, p);
        empty = Ui.text(act, "Looking for widgets", 16, Theme.c(Ui.MUTED));
        empty.setPadding(dp(20), dp(24), dp(20), 0);
        box.addView(empty);
        ListView list = new ListView(act);
        list.setDivider(null);
        list.setSelector(android.R.color.transparent);
        list.setPadding(0, dp(6), 0, dp(24));
        list.setClipToPadding(false);
        rows = new BaseAdapter() {
            @Override public int getCount() { return shown.size(); }
            @Override public Object getItem(int n) { return shown.get(n); }
            @Override public long getItemId(int n) { return n; }
            @Override public View getView(int n, View old, ViewGroup parent) {
                final One o = shown.get(n);
                View v = old != null ? old : row();
                TextView head = (TextView) v.findViewById(1), name = (TextView) v.findViewById(2), size = (TextView) v.findViewById(3);
                head.setText(o.app);
                head.setVisibility(n == 0 || !shown.get(n - 1).app.equals(o.app) ? View.VISIBLE : View.GONE);
                name.setText(o.name);
                size.setText(o.size);
                picture((ImageView) v.findViewById(4), o);
                v.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View x) { dismiss(); picked.widget(o.info); } });
                return v;
            }
        };
        list.setAdapter(rows);
        box.addView(list, new LinearLayout.LayoutParams(-1, 0, 1));
        search.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int a, int b, int c) { }
            @Override public void onTextChanged(CharSequence s, int a, int b, int c) { filter(s.toString()); }
            @Override public void afterTextChanged(Editable e) { }
        });
        setContentView(box);
        getWindow().setLayout(-1, -1);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        worker.execute(new Runnable() {
            @Override public void run() {
                final List<One> found = find(cellW, cellH, most);
                main.post(new Runnable() { @Override public void run() { all.addAll(found); filter(search.getText().toString()); } });
            }
        });
    }

    private int dp(int v) { return Ui.dp(act, v); }

    private View row() {
        LinearLayout v = new LinearLayout(act);
        v.setOrientation(LinearLayout.VERTICAL);
        v.setPadding(dp(18), 0, dp(18), dp(10));
        TextView head = Ui.text(act, "", 17, Theme.c(Ui.CYAN));
        head.setId(1);
        head.setPadding(dp(2), dp(16), 0, dp(8));
        v.addView(head);
        LinearLayout card = new LinearLayout(act);
        card.setGravity(Gravity.CENTER_VERTICAL);
        GradientDrawable g = new GradientDrawable();
        g.setColor(Theme.c(Ui.RAISED));
        g.setCornerRadius(dp(18));
        card.setBackground(g);
        card.setPadding(dp(12), dp(12), dp(14), dp(12));
        ImageView i = new ImageView(act);
        i.setId(4);
        i.setScaleType(ImageView.ScaleType.FIT_CENTER);
        card.addView(i, new LinearLayout.LayoutParams(dp(132), dp(92)));
        LinearLayout words = new LinearLayout(act);
        words.setOrientation(LinearLayout.VERTICAL);
        words.setPadding(dp(14), 0, 0, 0);
        TextView name = Ui.text(act, "", 16, Theme.c(Ui.TEXT)), size = Ui.text(act, "", 14, Theme.c(Ui.MUTED));
        name.setId(2);
        size.setId(3);
        size.setPadding(0, dp(4), 0, 0);
        words.addView(name);
        words.addView(size);
        card.addView(words, new LinearLayout.LayoutParams(0, -2, 1));
        v.addView(card);
        return v;
    }

    private List<One> find(float cellW, float cellH, int most) {
        List<One> l = new ArrayList<One>();
        PackageManager pm = act.getPackageManager();
        for (UserHandle u : ((UserManager) act.getSystemService(Activity.USER_SERVICE)).getUserProfiles()) {
            List<AppWidgetProviderInfo> infos;
            try { infos = AppWidgetManager.getInstance(act).getInstalledProvidersForProfile(u); } catch (RuntimeException e) { continue; }
            for (AppWidgetProviderInfo i : infos) {
                if ((i.widgetCategory & AppWidgetProviderInfo.WIDGET_CATEGORY_HOME_SCREEN) == 0 || (Widgets.number(i, "widgetFeatures") & 2) != 0) continue;
                One o = new One();
                o.info = i;
                try { o.app = String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(i.provider.getPackageName(), 0))); } catch (PackageManager.NameNotFoundException e) { o.app = i.provider.getPackageName(); }
                o.name = String.valueOf(i.loadLabel(pm));
                int[] s = Widgets.squares(i, cellW, cellH, most);
                o.size = s[0] + " wide, " + s[1] + " high";
                l.add(o);
            }
        }
        final Collator order = Collator.getInstance();
        Collections.sort(l, new Comparator<One>() { @Override public int compare(One a, One b) { int c = order.compare(a.app, b.app); return c != 0 ? c : order.compare(a.name, b.name); } });
        return l;
    }

    private void filter(String q) {
        String low = q.trim().toLowerCase(Locale.getDefault());
        shown.clear();
        for (One o : all) if (low.isEmpty() || (o.app + " " + o.name).toLowerCase(Locale.getDefault()).contains(low)) shown.add(o);
        empty.setText(all.isEmpty() ? "No widgets found on this phone" : "Nothing matches that");
        empty.setVisibility(shown.isEmpty() ? View.VISIBLE : View.GONE);
        rows.notifyDataSetChanged();
    }

    private void picture(final ImageView v, final One o) {
        final String k = o.info.provider.flattenToShortString();
        v.setTag(k);
        Bitmap b = pictures.get(k);
        v.setImageBitmap(b);
        if (b != null || worker.isShutdown()) return;
        worker.execute(new Runnable() {
            @Override public void run() {
                Bitmap made = null;
                try {
                    Drawable d = o.info.loadPreviewImage(act, 0);
                    if (d == null) d = o.info.loadIcon(act, 0);
                    if (d == null) return;
                    int w = Math.max(1, d.getIntrinsicWidth()), h = Math.max(1, d.getIntrinsicHeight());
                    float s = Math.min(1f, Math.min(dp(132) / (float) w, dp(92) / (float) h));
                    w = Math.max(1, Math.round(w * s));
                    h = Math.max(1, Math.round(h * s));
                    made = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888);
                    d.setBounds(0, 0, w, h);
                    d.draw(new Canvas(made));
                } catch (RuntimeException ignored) { }
                if (made == null) return;
                final Bitmap ready = made;
                main.post(new Runnable() { @Override public void run() { pictures.put(k, ready); if (k.equals(v.getTag())) v.setImageBitmap(ready); } });
            }
        });
    }

    @Override protected void onStop() { super.onStop(); worker.shutdown(); }
}
