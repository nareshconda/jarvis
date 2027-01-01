package io.github.nareshconda.jarvis;

import android.app.Activity;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.media.MediaMetadataRetriever;
import android.graphics.Movie;
import android.net.Uri;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;

/** Choosing and setting a live wallpaper. */
final class Live {
    static final int PICK = 51;
    private static final long MOST = 150L * 1024 * 1024;

    static File file(Context c) { return new File(c.getFilesDir(), "live"); }

    static void pick(Activity a) {
        try { a.startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*").putExtra(Intent.EXTRA_MIME_TYPES, new String[] { "video/*", "image/gif" }), PICK); }
        catch (RuntimeException e) { Toast.makeText(a, "No app on this phone can pick a file", Toast.LENGTH_LONG).show(); }
    }

    /** Copies what you chose into the app, checks that it plays, then lets Android show it to you. */
    static void picked(final Activity a, final Uri from) {
        Toast.makeText(a, "Getting it ready", Toast.LENGTH_SHORT).show();
        new Thread("live") {
            @Override public void run() {
                File part = new File(a.getFilesDir(), "live.part");
                String wrong = null;
                boolean gif = "image/gif".equals(a.getContentResolver().getType(from));
                try (InputStream in = a.getContentResolver().openInputStream(from); FileOutputStream out = new FileOutputStream(part)) {
                    byte[] b = new byte[65536];
                    long all = 0;
                    for (int n; (n = in.read(b)) > 0;) { out.write(b, 0, n); if ((all += n) > MOST) { wrong = "That's over 150 MB. Choose a shorter one"; break; } }
                } catch (Exception e) { wrong = "That file couldn't be read"; }
                if (wrong == null && !plays(part, gif)) wrong = gif ? "That GIF can't be shown" : "This phone can't play that video";
                if (wrong == null && !part.renameTo(file(a))) wrong = "There's no room to save it";
                if (wrong != null) part.delete();
                final String problem = wrong;
                final boolean moving = gif;
                a.runOnUiThread(new Runnable() {
                    @Override public void run() {
                        if (problem != null) { Toast.makeText(a, problem, Toast.LENGTH_LONG).show(); return; }
                        new Prefs(a).setLive(moving ? Prefs.GIF : Prefs.VIDEO);
                        set(a, moving ? LiveWallpaper.class : VideoWallpaper.class);
                    }
                });
            }
        }.start();
    }

    private static boolean plays(File f, boolean gif) {
        try {
            if (gif) { Movie m = Movie.decodeFile(f.getPath()); return m != null && m.width() > 0 && m.width() * (long) m.height() < 9000000; }
            MediaMetadataRetriever r = new MediaMetadataRetriever();
            try { r.setDataSource(f.getPath()); return r.getFrameAtTime(0) != null; } finally { r.release(); }
        } catch (Exception | OutOfMemoryError e) { return false; }
    }

    static void jarvis(Activity a) { new Prefs(a).setLive(Prefs.HUD); set(a, LiveWallpaper.class); }

    /** Android shows it first, with a button to set it. */
    private static void set(Activity a, Class<?> which) {
        try { a.startActivity(new Intent("android.service.wallpaper.CHANGE_LIVE_WALLPAPER").putExtra("android.service.wallpaper.extra.LIVE_WALLPAPER_COMPONENT", new ComponentName(a, which))); return; } catch (RuntimeException ignored) { }
        try { a.startActivity(new Intent("android.service.wallpaper.LIVE_WALLPAPER_CHOOSER")); Toast.makeText(a, "Choose the Jarvis one here", Toast.LENGTH_LONG).show(); }
        catch (RuntimeException e) { Toast.makeText(a, "This phone won't let apps set a live wallpaper", Toast.LENGTH_LONG).show(); }
    }

    private Live() { }
}
