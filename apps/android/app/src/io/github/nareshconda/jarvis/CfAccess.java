package io.github.nareshconda.jarvis;

import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Signs in to Cloudflare Access with a service token (client ID and secret).
 * The secret goes only in this one request, to the owner's own address over https. Redirects are not followed,
 * so it can't be passed on to another site. The page itself only ever gets the short-lived cookie that comes back.
 */
final class CfAccess {
    final int status;
    final boolean refused;
    final List<String> cookies = new ArrayList<String>();

    private CfAccess(int status, boolean refused) { this.status = status; this.refused = refused; }

    /** Cloudflare let us in but gave no cookie. With its "strict service token" setting on, the page could never connect. */
    boolean strict;

    static CfAccess signIn(String url, String id, String secret, String agent) throws Exception {
        URL u = new URL(url);
        if (!"https".equals(u.getProtocol())) throw new IllegalArgumentException("https only");
        HttpURLConnection c = (HttpURLConnection) u.openConnection();
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(8000);
            c.setReadTimeout(8000);
            c.setUseCaches(false);
            c.setRequestProperty("User-Agent", agent);
            c.setRequestProperty("CF-Access-Client-Id", id);
            c.setRequestProperty("CF-Access-Client-Secret", secret);
            int s = c.getResponseCode();
            String to = String.valueOf(c.getHeaderField("Location"));
            CfAccess r = new CfAccess(s, s == 401 || s == 403 || s / 100 == 3 && to.contains(".cloudflareaccess.com"));
            if (!r.refused)
                for (Map.Entry<String, List<String>> h : c.getHeaderFields().entrySet())
                    if (h.getKey() != null && h.getKey().toLowerCase(Locale.ROOT).equals("set-cookie")) r.cookies.addAll(h.getValue());
            boolean got = false;
            for (String k : r.cookies) got |= k.startsWith("CF_Authorization=");
            r.strict = !r.refused && !got;
            return r;
        } finally { c.disconnect(); }
    }

    /** A name such as jarvis.example.com. Never an address on the home network. */
    static boolean isPublicName(String host) {
        return host != null && host.contains(".") && !host.contains(":") && !host.matches("[0-9.]+") && !host.endsWith(".local") && !host.endsWith(".lan");
    }

    /** People often copy the whole header line, or add spaces. */
    static String clean(String s) { return s.trim().replaceFirst("(?i)^\"?CF-Access-Client-(Id|Secret)\"?\\s*[:=]\\s*", "").replace("\"", "").trim(); }
}
