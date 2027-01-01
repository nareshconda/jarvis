package io.github.nareshconda.jarvis;

import java.io.OutputStream;
import java.net.URL;
import java.net.URLEncoder;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/** Fills in Jarvis's own login form, once, when the server asks for it. Redirects are not followed. */
final class JarvisLogin {
    static final int OK = 0, WRONG = 1, WAIT = 2, OTHER = 3;
    int result = OTHER;
    final List<String> cookies = new ArrayList<String>();

    /** pin is the fingerprint of a certificate the owner accepted for this address, or empty. */
    static JarvisLogin signIn(String loginUrl, String user, String password, final String pin) throws Exception {
        HttpsURLConnection c = open(loginUrl, pin);
        try {
            c.setInstanceFollowRedirects(false);
            c.setConnectTimeout(6000);
            c.setReadTimeout(10000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
            byte[] body = ("username=" + URLEncoder.encode(user, "UTF-8") + "&password=" + URLEncoder.encode(password, "UTF-8")).getBytes("UTF-8");
            c.setFixedLengthStreamingMode(body.length);
            OutputStream o = c.getOutputStream();
            o.write(body);
            o.close();
            int code = c.getResponseCode();
            JarvisLogin r = new JarvisLogin();
            for (Map.Entry<String, List<String>> h : c.getHeaderFields().entrySet())
                if (h.getKey() != null && h.getKey().toLowerCase(Locale.ROOT).equals("set-cookie")) r.cookies.addAll(h.getValue());
            if (code == 429) r.result = WAIT;
            else if (code / 100 == 3 && !r.cookies.isEmpty()) r.result = OK;
            else if (code == 200 || code == 401) r.result = WRONG;             // the form came back
            if (r.result != OK) r.cookies.clear();
            return r;
        } finally { c.disconnect(); }
    }

    /** A connection that checks certificates as usual, or accepts the one exact certificate in "pin". */
    static HttpsURLConnection open(String url, final String pin) throws Exception {
        URL u = new URL(url);
        if (!"https".equals(u.getProtocol())) throw new IllegalArgumentException("https only");
        HttpsURLConnection c = (HttpsURLConnection) u.openConnection();
        if (pin.isEmpty()) return c;
        SSLContext s = SSLContext.getInstance("TLS");
        s.init(null, new TrustManager[] { new Pinned(pin) }, null);
        c.setSSLSocketFactory(s.getSocketFactory());
        final HostnameVerifier normal = HttpsURLConnection.getDefaultHostnameVerifier();
        c.setHostnameVerifier(new HostnameVerifier() {
            @Override public boolean verify(String host, SSLSession x) {
                try { if (pin.equals(sha256(x.getPeerCertificates()[0]))) return true; } catch (Exception e) { return false; }
                return normal.verify(host, x);
            }
        });
        return c;
    }

    static String sha256(Certificate c) throws Exception {
        StringBuilder s = new StringBuilder();
        for (byte b : MessageDigest.getInstance("SHA-256").digest(c.getEncoded())) s.append(s.length() == 0 ? "" : ":").append(String.format("%02X", b));
        return s.toString();
    }

    /** The phone's normal checks, or the one exact certificate the owner accepted. Nothing else. */
    private static final class Pinned implements X509TrustManager {
        private final String pin;
        private final X509TrustManager normal;
        Pinned(String pin) throws Exception {
            this.pin = pin;
            TrustManagerFactory f = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
            f.init((KeyStore) null);
            X509TrustManager found = null;
            for (TrustManager t : f.getTrustManagers()) if (t instanceof X509TrustManager) found = (X509TrustManager) t;
            normal = found;
        }
        @Override public void checkServerTrusted(X509Certificate[] chain, String type) throws CertificateException {
            try { if (chain.length > 0 && pin.equals(sha256(chain[0]))) return; }
            catch (Exception e) { throw new CertificateException(e); }
            normal.checkServerTrusted(chain, type);
        }
        @Override public void checkClientTrusted(X509Certificate[] chain, String type) throws CertificateException { throw new CertificateException("not used"); }
        @Override public X509Certificate[] getAcceptedIssuers() { return normal.getAcceptedIssuers(); }
    }
}
