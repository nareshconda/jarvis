package io.github.nareshconda.jarvis;

import android.media.MediaPlayer;
import android.service.wallpaper.WallpaperService;
import android.util.Log;
import android.view.SurfaceHolder;

/** Your own video as the wallpaper: silent, on repeat, and paused whenever you can't see it. It is a wallpaper of its own because Android can't switch one picture surface between drawing and video. */
public class VideoWallpaper extends WallpaperService {
    @Override public Engine onCreateEngine() { return new Playing(); }

    private final class Playing extends Engine {
        private MediaPlayer film;
        private boolean seen, ready;
        private String loaded = "";

        @Override public void onSurfaceCreated(SurfaceHolder h) { super.onSurfaceCreated(h); load(); }
        @Override public void onSurfaceDestroyed(SurfaceHolder h) { end(); super.onSurfaceDestroyed(h); }
        @Override public void onDestroy() { end(); super.onDestroy(); }

        @Override public void onVisibilityChanged(boolean visible) {
            seen = visible;
            if (visible && !new Prefs(VideoWallpaper.this).liveMark().equals(loaded)) { load(); return; }       // you chose another one
            if (film == null || !ready) return;
            try { if (visible) film.start(); else film.pause(); } catch (IllegalStateException e) { load(); }
        }

        private void load() {
            end();
            loaded = new Prefs(VideoWallpaper.this).liveMark();
            try {
                film = new MediaPlayer();
                film.setDataSource(Live.file(VideoWallpaper.this).getPath());
                film.setSurface(getSurfaceHolder().getSurface());
                film.setLooping(true);
                film.setVolume(0, 0);
                film.setOnPreparedListener(new MediaPlayer.OnPreparedListener() {
                    @Override public void onPrepared(MediaPlayer m) {
                        ready = true;
                        try { m.setVideoScalingMode(MediaPlayer.VIDEO_SCALING_MODE_SCALE_TO_FIT_WITH_CROPPING); } catch (RuntimeException ignored) { }
                        m.start();
                        if (!seen) m.pause();                              // at least the first picture shows
                    }
                });
                film.setOnErrorListener(new MediaPlayer.OnErrorListener() { @Override public boolean onError(MediaPlayer m, int what, int extra) { ready = false; return true; } });
                film.prepareAsync();
            } catch (Exception e) { Log.w("JarvisDuplex", "The video can't play", e); end(); }
        }

        private void end() { ready = false; if (film != null) film.release(); film = null; }
    }
}
