package io.github.nareshconda.jarvis;

import android.accessibilityservice.AccessibilityService;
import android.content.ComponentName;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.hardware.HardwareBuffer;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.util.Base64;
import android.util.Log;
import android.view.accessibility.AccessibilityEvent;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.util.concurrent.Executor;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Lets Jarvis see the screen or the latest photo, only at the moment you ask.
 * As an accessibility service it is allowed one thing: taking a picture of the screen. It gets no taps, no typing and no screen text.
 */
public class Eyes extends AccessibilityService {
    interface Seen { void seen(JSONObject picture); }

    private static final int BIG = 1536;
    private static volatile Eyes open;

    @Override protected void onServiceConnected() { open = this; }
    @Override public boolean onUnbind(Intent i) { open = null; return super.onUnbind(i); }
    @Override public void onDestroy() { open = null; super.onDestroy(); }
    @Override public void onAccessibilityEvent(AccessibilityEvent e) { }
    @Override public void onInterrupt() { }

    static boolean canSeeScreen() { return Build.VERSION.SDK_INT >= 30 && open != null; }

    static void askForScreen(Context c) {
        Toast.makeText(c, "Choose Installed apps, then Jarvis screen look, and turn it on", Toast.LENGTH_LONG).show();
        Intent i = new Intent("android.settings.ACCESSIBILITY_SETTINGS").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        try { c.startActivity(i); } catch (RuntimeException ignored) { }
    }

    /** What a photo needs. Android 13 made it its own permission. */
    static String[] photoPermission() {
        return Build.VERSION.SDK_INT >= 34 ? new String[] { "android.permission.READ_MEDIA_IMAGES", "android.permission.READ_MEDIA_VISUAL_USER_SELECTED" }
                : new String[] { Build.VERSION.SDK_INT >= 33 ? "android.permission.READ_MEDIA_IMAGES" : "android.permission.READ_EXTERNAL_STORAGE" };
    }
    static boolean canSeePhotos(Context c) { return c.checkSelfPermission(photoPermission()[0]) == 0; }

    static JSONObject problem(String why) { try { return new JSONObject().put("ok", false).put("error", why); } catch (JSONException e) { return new JSONObject(); } }

    // ---- the screen ----

    /** Answers on the main thread, whatever happens. */
    static void screen(final Seen to) {
        if (!canSeeScreen()) { to.seen(problem("The app isn't allowed to see the screen yet. Turn that on in the app's settings.")); return; }
        shoot(open, to);
    }

    static void shoot(AccessibilityService e, final Seen to) {
        final Handler main = new Handler(Looper.getMainLooper());
        if (Build.VERSION.SDK_INT < 30) { to.seen(problem("This Android is too old for that.")); return; }
        try {
            e.takeScreenshot(0, new Executor() { @Override public void execute(Runnable r) { new Thread(r, "eyes").start(); } }, new AccessibilityService.TakeScreenshotCallback() {
                @Override public void onSuccess(AccessibilityService.ScreenshotResult r) {
                    JSONObject o;
                    HardwareBuffer b = null;
                    try {
                        b = r.getHardwareBuffer();
                        Bitmap hard = Bitmap.wrapHardwareBuffer(b, r.getColorSpace());
                        o = pack(hard.copy(Bitmap.Config.ARGB_8888, false), 0).put("where", "screen").put("taken", System.currentTimeMillis());
                    } catch (Exception x) { Log.w("JarvisDuplex", "The screenshot couldn't be read", x); o = problem("The screenshot couldn't be read."); }
                    finally { if (b != null) b.close(); }
                    answer(o);
                }
                @Override public void onFailure(int code) { answer(problem(code == 6 ? "That app doesn't allow screenshots." : code == 3 ? "That was too soon after the last one. Try again in a moment." : "Android wouldn't take a screenshot just now.")); }
                private void answer(final JSONObject o) { main.post(new Runnable() { @Override public void run() { to.seen(o); } }); }
            });
        } catch (RuntimeException x) { to.seen(problem("Android wouldn't take a screenshot just now.")); }
    }

    // ---- the latest photo ----

    /** The newest picture taken with the phone or the glasses. With "glasses", only theirs. Run this off the main thread. */
    static JSONObject photo(Context c, boolean glasses) {
        if (!canSeePhotos(c)) return problem("The app isn't allowed to see your photos yet. Turn that on in the app's settings.");
        Found f = find(c, glasses);
        if (f == null) return problem(glasses ? "There are no photos from the glasses on the phone yet. They first have to be imported in the Meta AI app." : "I couldn't find a photo on the phone.");
        ContentResolver r = c.getContentResolver();
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            read(r, f.at, o);
            o.inJustDecodeBounds = false;
            for (o.inSampleSize = 1; Math.max(o.outWidth, o.outHeight) / (o.inSampleSize * 2) >= BIG; ) o.inSampleSize *= 2;
            Bitmap b = read(r, f.at, o);
            return b == null ? problem("That photo couldn't be opened.") : pack(b, f.turn).put("where", f.folder).put("taken", f.taken);
        } catch (Exception | OutOfMemoryError e) { return problem("That photo couldn't be opened."); }
    }

    private static final class Found { Uri at; long taken; int turn; String folder; }

    /** Where that photo is, for attaching it to something. */
    static Uri newest(Context c, boolean glasses) { Found f = canSeePhotos(c) ? find(c, glasses) : null; return f == null ? null : f.at; }

    private static Found find(Context c, boolean glasses) {
        Uri all = MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
        long id = -1, best = 0;
        int turn = 0, rank = 0;                                           // a photo you took comes before one that was only saved
        String folder = "";
        Cursor q = null;
        try {
            q = c.getContentResolver().query(all, new String[] { "_id", "datetaken", "date_added", "orientation", "relative_path" }, null, null, "date_added DESC");
            for (int n = 0; q != null && q.moveToNext() && n < 400; n++) {
                String path = q.getString(4) == null ? "" : q.getString(4);
                int kind = kind(path);
                long when = q.getLong(1) > 0 ? q.getLong(1) : q.getLong(2) * 1000;
                int tier = Math.min(2, kind);
                if (kind == 0 || glasses && kind != 3 || tier < rank || tier == rank && when <= best) continue;
                id = q.getLong(0);
                best = when;
                turn = q.getInt(3);
                rank = tier;
                folder = kind == 3 ? "glasses" : kind == 2 ? "phone camera" : path;
            }
        } catch (RuntimeException e) { Log.w("JarvisDuplex", "Photos couldn't be read", e); }
        finally { if (q != null) q.close(); }
        if (id < 0) return null;
        Found f = new Found();
        f.at = Uri.withAppendedPath(all, String.valueOf(id));
        f.taken = best;
        f.turn = turn;
        f.folder = folder;
        return f;
    }

    /** 3 from the glasses, 2 from the phone's camera, 1 some other picture, 0 a screenshot. */
    static int kind(String path) {
        String p = "/" + path.toLowerCase(java.util.Locale.ROOT);
        return p.contains("screenshot") ? 0 : p.contains("/meta ai") || p.contains("/meta view") || p.contains("/ray-ban") ? 3 : p.contains("/dcim/camera") ? 2 : 1;
    }

    private static Bitmap read(ContentResolver r, Uri u, BitmapFactory.Options o) throws Exception {
        try (InputStream in = r.openInputStream(u)) { return BitmapFactory.decodeStream(in, null, o); }
    }

    /** Small enough to send quickly, sharp enough to read text in. */
    private static JSONObject pack(Bitmap b, int turn) throws JSONException {
        float s = Math.min(1f, BIG / (float) Math.max(b.getWidth(), b.getHeight()));
        Matrix m = new Matrix();
        m.postScale(s, s);
        m.postRotate(turn);
        Bitmap small = Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        small.compress(Bitmap.CompressFormat.JPEG, 84, o);
        return new JSONObject().put("ok", true).put("image", "data:image/jpeg;base64," + Base64.encodeToString(o.toByteArray(), Base64.NO_WRAP)).put("width", small.getWidth()).put("height", small.getHeight());
    }
}
