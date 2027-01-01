package io.github.nareshconda.jarvis;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Movie;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.Handler;
import android.os.PowerManager;
import android.os.SystemClock;
import android.service.wallpaper.WallpaperService;
import android.view.Surface;
import android.view.SurfaceHolder;

/** The moving Jarvis background, or your own GIF. It only moves while you can see it, and stands still in Power saving. */
public class LiveWallpaper extends WallpaperService {
    @Override public Engine onCreateEngine() { return new Moving(); }

    private final class Moving extends Engine {
        private final Handler main = new Handler();
        private final Paint line = new Paint(Paint.ANTI_ALIAS_FLAG), fill = new Paint(Paint.ANTI_ALIAS_FLAG), smooth = new Paint(Paint.FILTER_BITMAP_FLAG);
        private final RectF box = new RectF();
        private final Hud hud = new Hud();
        private boolean seen, saving;
        private Movie gif;
        private Bitmap frame;
        private String loaded = "";
        private int accent;

        @Override public void onVisibilityChanged(boolean visible) {
            seen = visible;
            main.removeCallbacks(next);
            if (!visible) return;
            Prefs p = new Prefs(LiveWallpaper.this);
            Theme.set(p.hue(), p.strength());
            accent = Theme.c(Ui.CYAN);
            saving = ((PowerManager) getSystemService(POWER_SERVICE)).isPowerSaveMode();
            String want = p.live() == Prefs.GIF ? p.liveMark() : "";
            if (!want.equals(loaded)) {
                loaded = want;
                gif = want.isEmpty() ? null : Movie.decodeFile(Live.file(LiveWallpaper.this).getPath());
                if (gif != null && (gif.width() < 1 || gif.height() < 1)) gif = null;
                frame = gif == null ? null : Bitmap.createBitmap(gif.width(), gif.height(), Bitmap.Config.ARGB_8888);
            }
            main.post(next);
        }

        @Override public void onSurfaceChanged(SurfaceHolder h, int format, int w, int t) { super.onSurfaceChanged(h, format, w, t); main.removeCallbacks(next); main.post(next); }
        @Override public void onSurfaceDestroyed(SurfaceHolder h) { seen = false; main.removeCallbacks(next); super.onSurfaceDestroyed(h); }
        @Override public void onDestroy() { main.removeCallbacks(next); super.onDestroy(); }

        private final Runnable next = new Runnable() {
            @Override public void run() {
                main.removeCallbacks(this);
                if (!seen) return;
                long began = SystemClock.uptimeMillis();
                draw(began);
                if (!saving) main.postDelayed(this, Math.max(10, (gif != null ? 50 : 55) - (SystemClock.uptimeMillis() - began)));     // about 18 pictures a second
            }
        };

        private void draw(long now) {
            Surface s = getSurfaceHolder().getSurface();
            if (s == null || !s.isValid()) return;
            Canvas c = null;
            try {
                c = s.lockHardwareCanvas();
                if (gif != null) film(c, now); else jarvis(c, now);
            } catch (RuntimeException ignored) { }
            finally { if (c != null) try { s.unlockCanvasAndPost(c); } catch (RuntimeException ignored) { } }
        }

        private void film(Canvas c, long now) {
            int long1 = gif.duration() > 0 ? gif.duration() : 1000;
            gif.setTime((int) (now % long1));
            frame.eraseColor(0);
            gif.draw(new Canvas(frame), 0, 0);
            float k = Math.max(c.getWidth() / (float) frame.getWidth(), c.getHeight() / (float) frame.getHeight()), w = frame.getWidth() * k, h = frame.getHeight() * k;
            box.set((c.getWidth() - w) / 2, (c.getHeight() - h) / 2, (c.getWidth() + w) / 2, (c.getHeight() + h) / 2);
            c.drawColor(0xFF000000);
            c.drawBitmap(frame, null, box, smooth);
        }

        private void jarvis(final Canvas c, long now) {
            c.drawColor(Theme.c(0xFF050D13));
            line.setStyle(Paint.Style.STROKE);
            line.setStrokeCap(Paint.Cap.ROUND);
            hud.draw(c.getWidth(), c.getHeight(), now / 1000.0, new Hud.Pen() {
                private int shade(float a) { return Color.argb(Math.round(255 * Math.max(0, Math.min(1, a))), Color.red(accent), Color.green(accent), Color.blue(accent)); }
                @Override public void line(float x1, float y1, float x2, float y2, float wide, float alpha) { line.setStrokeWidth(wide); line.setColor(shade(alpha)); c.drawLine(x1, y1, x2, y2, line); }
                @Override public void arc(float x, float y, float r, float from, float sweep, float wide, float alpha) { line.setStrokeWidth(wide); line.setColor(shade(alpha)); box.set(x - r, y - r, x + r, y + r); c.drawArc(box, from % 360, sweep, false, line); }
                @Override public void dot(float x, float y, float r, float alpha) { fill.setColor(shade(alpha)); c.drawCircle(x, y, r, fill); }
            });
        }
    }
}
