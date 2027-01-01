package io.github.nareshconda.jarvis;

import android.os.Bundle;
import android.widget.FrameLayout;
import org.json.JSONObject;

/** Jarvis's Notes page on its own, opened from the Today page. */
public class NotesActivity extends HomeHost {
    private WebPage page;

    @Override protected void onCreate(Bundle b) {
        super.onCreate(b);
        FrameLayout root = new FrameLayout(this);
        root.setFitsSystemWindows(true);
        root.setBackgroundColor(Ui.BG);
        setContentView(root);
        page = new WebPage(this, new PageInfo(PageInfo.CHAT, "Notes", "notes"));
        page.after = script(String.valueOf(getIntent().getStringExtra("tab")), getIntent().getStringExtra("note"));
        root.addView(page, new FrameLayout.LayoutParams(-1, -1));
    }

    /** Presses the tab, then the note, once the page has drawn them. */
    static String script(String tab, String note) {
        return "(function(){var t=[].find.call(document.querySelectorAll('#tabs button'),function(b){return b.textContent.trim()===" + JSONObject.quote(tab) + "});if(!t)return 'wait';"
                + "if(t.getAttribute('aria-pressed')!=='true')t.click();"
                + (note == null ? "return 'done'" : "var n=[].find.call(document.querySelectorAll('#notes button.open'),function(b){return b.textContent.trim()===" + JSONObject.quote(note.trim()) + "});if(!n)return 'wait';n.click();return 'done'") + "})()";
    }

    @Override protected void onStart() { super.onStart(); page.show(); }
    @Override protected void onStop() { super.onStop(); page.hide(); }
    @Override protected void onDestroy() { page.drop(); super.onDestroy(); }
    @Override public void onBackPressed() { if (!page.back()) finish(); }
}
