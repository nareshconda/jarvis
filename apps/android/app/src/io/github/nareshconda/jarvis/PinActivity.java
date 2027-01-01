package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.app.AlertDialog;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProviderInfo;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.pm.LauncherApps;
import android.content.pm.ShortcutInfo;
import android.graphics.drawable.Drawable;
import android.os.Bundle;
import android.os.UserManager;
import android.widget.Toast;

/** Another app wants to put a shortcut, a web app or a widget on the home screen. Ask, then do it. */
public class PinActivity extends Activity {
    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        final LauncherApps la = (LauncherApps) getSystemService(LAUNCHER_APPS_SERVICE);
        LauncherApps.PinItemRequest r = null;
        try { r = la.getPinItemRequest(getIntent()); } catch (RuntimeException ignored) { }
        if (r == null || !r.isValid()) { finish(); return; }
        final LauncherApps.PinItemRequest ask = r;
        final ShortcutInfo cut = r.getRequestType() == 1 ? r.getShortcutInfo() : null;
        final AppWidgetProviderInfo widget = r.getRequestType() == 2 ? r.getAppWidgetProviderInfo(this) : null;
        if (cut == null && widget == null) { finish(); return; }
        CharSequence label = widget != null ? widget.loadLabel(getPackageManager()) : cut.getShortLabel() != null ? cut.getShortLabel() : cut.getLongLabel();
        Drawable icon = null;
        try { icon = widget != null ? widget.loadIcon(this, 0) : la.getShortcutIconDrawable(cut, getResources().getDisplayMetrics().densityDpi); } catch (RuntimeException ignored) { }
        AlertDialog.Builder d = new AlertDialog.Builder(this).setTitle(label == null ? "Shortcut" : label)
                .setMessage(widget != null ? "Add this widget to your home screen?" : "Add this to your home screen? It will be in All apps too.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Add", new DialogInterface.OnClickListener() { @Override public void onClick(DialogInterface x, int w) { if (cut != null) add(ask, cut); else add(ask, widget); } })
                .setOnDismissListener(new DialogInterface.OnDismissListener() { @Override public void onDismiss(DialogInterface x) { finish(); } });
        if (icon != null) d.setIcon(icon);
        d.show();
    }

    private void add(LauncherApps.PinItemRequest r, ShortcutInfo cut) {
        Prefs p = new Prefs(this);
        String key = Apps.App.key(cut, ((UserManager) getSystemService(USER_SERVICE)).getSerialNumberForUser(cut.getUserHandle()));
        p.setDeleted(key, false);
        p.arrive(key);
        boolean ok = false;
        try { ok = r.isValid() && r.accept(); } catch (RuntimeException ignored) { }
        if (!ok) p.arrived(java.util.Collections.singleton(key));
        tell(ok);
    }

    private void add(LauncherApps.PinItemRequest r, AppWidgetProviderInfo info) {
        int id = Widgets.freshNumber(this);
        Bundle b = new Bundle();
        b.putInt(AppWidgetManager.EXTRA_APPWIDGET_ID, id);
        boolean ok = false;
        try { ok = r.isValid() && r.accept(b); } catch (RuntimeException ignored) { }
        if (ok) startActivity(new Intent(this, HomeActivity.class).setAction(HomeActivity.WIDGET).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
        else tell(false);
    }

    private void tell(boolean ok) { Toast.makeText(this, ok ? "Added to your home screen" : "That app withdrew it. Try again from there", Toast.LENGTH_SHORT).show(); }
}
