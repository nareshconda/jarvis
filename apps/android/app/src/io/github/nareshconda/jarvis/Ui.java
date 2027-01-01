package io.github.nareshconda.jarvis;

import android.content.Context;
import android.content.res.ColorStateList;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The few shared looks, matched to Jarvis's own pages. */
final class Ui {
    static final int BG = 0xFF071219, CARD = 0xFF0C1B24, RAISED = 0xFF12222C, TEXT = 0xFFE6F1F5, MUTED = 0xFF8FA6B2, CYAN = 0xFF00D2FF;

    static int dp(Context c, int v) { return Math.round(v * c.getResources().getDisplayMetrics().density); }

    static TextView text(Context c, String s, int size, int colour) {
        TextView t = new TextView(c);
        t.setText(s);
        t.setTextSize(size);
        t.setTextColor(colour);
        return t;
    }

    static Button button(Context c, String s, boolean main) {
        Button b = new Button(c);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextSize(16);
        b.setTextColor(main ? 0xFF00202A : TEXT);
        b.setBackgroundTintList(ColorStateList.valueOf(main ? CYAN : RAISED));
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(-1, dp(c, 56));
        p.topMargin = dp(c, 14);
        b.setLayoutParams(p);
        return b;
    }

    private Ui() { }
}
