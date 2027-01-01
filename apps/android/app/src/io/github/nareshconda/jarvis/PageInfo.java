package io.github.nareshconda.jarvis;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** One swipeable page: Jarvis's chat, a Home Assistant dashboard, or any other web page. */
final class PageInfo {
    static final String CHAT = "chat", HA = "ha", WEB = "web";
    final String type, name, path;

    PageInfo(String type, String name, String path) { this.type = type; this.name = name; this.path = path; }

    static List<PageInfo> read(String json) {
        List<PageInfo> out = new ArrayList<PageInfo>();
        try {
            JSONArray a = new JSONArray(json);
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.getJSONObject(i);
                out.add(new PageInfo(o.getString("t"), o.getString("n"), o.optString("p")));
            }
        } catch (JSONException ignored) { }
        return out;
    }

    static String write(List<PageInfo> pages) {
        JSONArray a = new JSONArray();
        try { for (PageInfo p : pages) a.put(new JSONObject().put("t", p.type).put("n", p.name).put("p", p.path)); }
        catch (JSONException ignored) { }
        return a.toString();
    }
}
