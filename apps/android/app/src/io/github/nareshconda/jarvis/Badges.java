package io.github.nareshconda.jarvis;

import android.app.Notification;
import android.app.NotificationManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.UserHandle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.view.View;
import android.widget.Toast;
import java.util.HashMap;
import java.util.Map;

/** Counts each app's notifications for the numbers on the icons. It looks at which app they belong to, never at what they say. */
public class Badges extends NotificationListenerService {
    private static volatile Map<String, Integer> counts = new HashMap<String, Integer>();
    /** Told on the main thread when a number has changed. */
    static Runnable changed;
    private final Handler main = new Handler(Looper.getMainLooper());

    private static String key(String pkg, UserHandle u) { return pkg + "#" + u.hashCode(); }

    static int of(Apps.App a) {
        if (a.info == null) return 0;                                     // a shortcut would show its whole browser's number
        Integer n = counts.get(key(a.pkg(), a.user()));
        return n == null ? 0 : n;
    }

    static boolean allowed(Context c) { return ((NotificationManager) c.getSystemService(NOTIFICATION_SERVICE)).isNotificationListenerAccessGranted(new ComponentName(c, Badges.class)); }

    static void ask(Context c) {
        Toast.makeText(c, "Turn on Jarvis here, so it can count notifications", Toast.LENGTH_LONG).show();
        Intent one = new Intent("android.settings.NOTIFICATION_LISTENER_DETAIL_SETTINGS").putExtra("android.provider.extra.NOTIFICATION_LISTENER_COMPONENT_NAME", new ComponentName(c, Badges.class).flattenToString());
        try { if (Build.VERSION.SDK_INT >= 30) { c.startActivity(one.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); return; } } catch (RuntimeException ignored) { }
        try { c.startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)); } catch (RuntimeException ignored) { }
    }

    @Override public void onListenerConnected() { soon(); }
    @Override public void onNotificationPosted(StatusBarNotification n) { soon(); }
    @Override public void onNotificationRemoved(StatusBarNotification n) { soon(); }
    @Override public void onNotificationRankingUpdate(RankingMap r) { soon(); }
    @Override public void onDestroy() { main.removeCallbacks(count); tell(new HashMap<String, Integer>()); super.onDestroy(); }

    private void soon() { main.removeCallbacks(count); main.postDelayed(count, 250); }

    private final Runnable count = new Runnable() {
        @Override public void run() {
            Map<String, Integer> now = new HashMap<String, Integer>(), groups = new HashMap<String, Integer>();
            try {
                RankingMap order = getCurrentRanking();
                Ranking r = new Ranking();
                StatusBarNotification[] all = getActiveNotifications();
                if (all == null) return;
                for (StatusBarNotification n : all) {
                    int f = n.getNotification().flags;
                    if (n.isOngoing() || (f & Notification.FLAG_FOREGROUND_SERVICE) != 0) continue;             // music, downloads and the like
                    if (order != null && order.getRanking(n.getKey(), r) && !r.canShowBadge()) continue;          // you turned badges off for these in Android
                    String k = key(n.getPackageName(), n.getUser());
                    Map<String, Integer> to = (f & Notification.FLAG_GROUP_SUMMARY) != 0 ? groups : now;
                    to.put(k, (to.containsKey(k) ? to.get(k) : 0) + 1);
                }
            } catch (RuntimeException e) { return; }                       // access was just turned off
            for (String k : groups.keySet()) if (!now.containsKey(k)) now.put(k, groups.get(k));                  // only the heading of a group is left
            tell(now);
        }
    };

    private static void tell(Map<String, Integer> now) {
        if (now.equals(counts)) return;
        counts = now;
        if (changed != null) changed.run();
    }

    // ---- the number on an icon ----

    static void put(View icon, int n) {
        Mark m = (Mark) icon.getTag(R.id.badge);
        if ((m == null ? 0 : m.n) == n) return;
        if (m != null) icon.getOverlay().remove(m);
        m = n == 0 ? null : new Mark(n, icon.getResources().getDisplayMetrics().density);
        icon.setTag(R.id.badge, m);
        if (m == null) return;
        int size = Ui.dp(icon.getContext(), 54);
        m.setBounds(0, 0, size, size);
        icon.getOverlay().add(m);
    }

    private static final class Mark extends Drawable {
        final int n;
        private final float d;
        private final Paint back = new Paint(Paint.ANTI_ALIAS_FLAG), edge = new Paint(Paint.ANTI_ALIAS_FLAG), ink = new Paint(Paint.ANTI_ALIAS_FLAG);

        Mark(int n, float density) {
            this.n = n;
            d = density;
            back.setColor(0xFFFF4D5E);
            edge.setColor(Theme.c(Ui.BG));
            ink.setColor(0xFFFFFFFF);
            ink.setTextSize(11.5f * d);
            ink.setTypeface(Typeface.DEFAULT_BOLD);
            ink.setTextAlign(Paint.Align.CENTER);
        }

        @Override public void draw(Canvas c) {
            String s = n > 99 ? "99+" : String.valueOf(n);
            float h = 19 * d, w = Math.max(h, ink.measureText(s) + 10 * d), right = getBounds().right - d, top = getBounds().top + d;
            RectF r = new RectF(right - w, top, right, top + h);
            c.drawRoundRect(new RectF(r.left - 1.5f * d, r.top - 1.5f * d, r.right + 1.5f * d, r.bottom + 1.5f * d), h, h, edge);
            c.drawRoundRect(r, h / 2, h / 2, back);
            c.drawText(s, r.centerX(), r.centerY() - (ink.ascent() + ink.descent()) / 2, ink);
        }

        @Override public void setAlpha(int a) { }
        @Override public void setColorFilter(ColorFilter f) { }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }
}
