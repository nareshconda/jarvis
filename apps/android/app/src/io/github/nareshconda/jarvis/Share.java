package io.github.nareshconda.jarvis;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;

/** Hands one file to one app, such as an attachment for Gmail. Nobody can read anything here unless we gave them that very file. */
public class Share extends ContentProvider {
    private static File folder(Context c) { File f = new File(c.getCacheDir(), "share"); f.mkdirs(); return f; }

    static Uri put(Context c, String name, byte[] data) throws IOException {
        File[] old = folder(c).listFiles();
        if (old != null) for (File f : old) if (System.currentTimeMillis() - f.lastModified() > 24 * 3600000L) f.delete();
        String safe = name.replaceAll("[^\\p{L}\\p{N} ._-]", "_").replaceFirst("^\\.+", "");
        if (safe.length() > 80) safe = safe.substring(safe.length() - 80);
        if (safe.isEmpty()) safe = "file";
        try (FileOutputStream o = new FileOutputStream(new File(folder(c), safe))) { o.write(data); }
        return new Uri.Builder().scheme("content").authority(c.getPackageName() + ".share").appendPath(safe).build();
    }

    private File file(Uri u) throws FileNotFoundException {
        String n = u.getLastPathSegment();
        File f = n == null || n.contains("/") || n.contains("..") || u.getPathSegments().size() != 1 ? null : new File(folder(getContext()), n);
        if (f == null || !f.isFile()) throw new FileNotFoundException(String.valueOf(u));
        return f;
    }

    @Override public boolean onCreate() { return true; }
    @Override public ParcelFileDescriptor openFile(Uri u, String mode) throws FileNotFoundException { if (!"r".equals(mode)) throw new FileNotFoundException("Read only"); return ParcelFileDescriptor.open(file(u), ParcelFileDescriptor.MODE_READ_ONLY); }

    @Override public String getType(Uri u) {
        String n = String.valueOf(u.getLastPathSegment()), t = android.webkit.MimeTypeMap.getSingleton().getMimeTypeFromExtension(n.substring(n.lastIndexOf('.') + 1).toLowerCase(java.util.Locale.ROOT));
        return t == null ? "application/octet-stream" : t;
    }

    @Override public Cursor query(Uri u, String[] want, String a, String[] b, String c) {
        try {
            File f = file(u);
            String[] all = want == null ? new String[] { "_display_name", "_size" } : want;
            Object[] row = new Object[all.length];
            for (int i = 0; i < all.length; i++) row[i] = "_display_name".equals(all[i]) ? f.getName() : "_size".equals(all[i]) ? Long.valueOf(f.length()) : null;
            MatrixCursor m = new MatrixCursor(all, 1);
            m.addRow(row);
            return m;
        } catch (FileNotFoundException e) { return null; }
    }

    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String a, String[] b) { return 0; }
    @Override public int update(Uri u, ContentValues v, String a, String[] b) { return 0; }
}
