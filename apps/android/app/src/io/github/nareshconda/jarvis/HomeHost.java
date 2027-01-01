package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;

/** What a web page needs from the screen it sits in. Shared by the launcher and its settings. */
abstract class HomeHost extends Activity {
    private ValueCallback<Uri[]> chosen;

    void swipeHeld() { }

    /** Opens Jarvis's duplex page, small or full. */
    void talk(boolean small) {
        startActivity(new Intent(this, MainActivity.class).setAction(small ? Intent.ACTION_ASSIST : Intent.ACTION_MAIN).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
    }

    boolean files(ValueCallback<Uri[]> back, Intent chooser) {
        if (chosen != null) chosen.onReceiveValue(null);
        chosen = back;
        try { startActivityForResult(chooser, 21); return true; }
        catch (ActivityNotFoundException e) { chosen = null; return false; }
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code != 21 || chosen == null) return;
        Uri[] picked = WebChromeClient.FileChooserParams.parseResult(result, data);
        if (result == RESULT_OK && data != null && data.getClipData() != null) {
            picked = new Uri[data.getClipData().getItemCount()];
            for (int i = 0; i < picked.length; i++) picked[i] = data.getClipData().getItemAt(i).getUri();
        }
        chosen.onReceiveValue(picked);
        chosen = null;
    }

    String script(int id) {
        try (InputStream in = getResources().openRawResource(id)) {
            ByteArrayOutputStream o = new ByteArrayOutputStream();
            byte[] b = new byte[4096];
            for (int n; (n = in.read(b)) > 0;) o.write(b, 0, n);
            return o.toString("UTF-8");
        } catch (Exception e) { return ""; }
    }
}
