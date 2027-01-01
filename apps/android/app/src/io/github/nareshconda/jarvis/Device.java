package io.github.nareshconda.jarvis;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** One light in the status line, and where its state comes from. */
final class Device {
    /** Jarvis itself, a machine Jarvis already keeps an eye on, something in Home Assistant, or an address to ping. */
    static final String JARVIS = "jarvis", MACHINE = "machine", ENTITY = "ha", ADDRESS = "ip";
    String name;
    final String kind, at;
    /** Only for a machine: where the phone can ping it when Jarvis is off. */
    String ip;

    Device(String name, String kind, String at, String ip) { this.name = name; this.kind = kind; this.at = at; this.ip = ip; }

    static List<Device> read(String json) {
        List<Device> l = new ArrayList<Device>();
        try {
            JSONArray a = new JSONArray(json);
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.getJSONObject(i);
                String k = o.optString("k"), at = o.optString("at"), n = o.optString("n").trim();
                boolean ok = k.equals(JARVIS) || k.equals(MACHINE) && at.matches("[a-z]{1,12}") || k.equals(ENTITY) && entity(at) || k.equals(ADDRESS) && address(at);
                if (ok) l.add(new Device(n.isEmpty() ? at : n, k, at, address(o.optString("ip")) ? o.optString("ip") : ""));
            }
        } catch (JSONException ignored) { }
        return l;
    }

    static String write(List<Device> l) {
        JSONArray a = new JSONArray();
        try { for (Device d : l) a.put(new JSONObject().put("n", d.name).put("k", d.kind).put("at", d.at).put("ip", d.ip)); } catch (JSONException ignored) { }
        return a.toString();
    }

    static boolean entity(String s) { return s.matches("[a-z_]+\\.[a-z0-9_]+"); }

    /** An address inside a home network or a private tunnel. Never one out on the internet. */
    static boolean address(String s) {
        if (!s.matches("\\d{1,3}(\\.\\d{1,3}){3}")) return false;
        String[] p = s.split("\\.");
        int[] n = new int[4];
        for (int i = 0; i < 4; i++) { n[i] = Integer.parseInt(p[i]); if (n[i] > 255 || !String.valueOf(n[i]).equals(p[i])) return false; }
        return n[0] == 10 || n[0] == 192 && n[1] == 168 || n[0] == 172 && n[1] >= 16 && n[1] < 32 || n[0] == 100 && n[1] >= 64 && n[1] < 128;
    }

    /** For the list in the settings. */
    String source() { return kind.equals(JARVIS) ? "Whether Jarvis answers" : kind.equals(MACHINE) ? "Jarvis's own check" : kind.equals(ENTITY) ? "Home Assistant, " + at : "Ping, " + at; }

    /** On, off, or null when Home Assistant didn't say. Something that can't be reached is off at the plug or fast asleep. */
    static Boolean power(String s) {
        if (s == null || s.isEmpty() || s.equals("unknown")) return null;
        return !(s.equals("off") || s.equals("standby") || s.equals("unavailable") || s.equals("not_home") || s.equals("closed") || s.equals("locked") || s.equals("disconnected"));
    }
}
