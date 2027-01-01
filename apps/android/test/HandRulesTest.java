package io.github.nareshconda.jarvis;

/** What the app must never touch, and what it must ask for. Plain Java: run.sh in this folder starts it. */
public class HandRulesTest {
    static int bad;
    static void is(boolean ok, String what) { if (!ok) { bad++; System.out.println("WRONG: " + what); } }
    public static void main(String[] a) {
        for (String[] n : new String[][] { { "com.barclays.android", "Barclays" }, { "com.paypal.android.p2pmobile", "PayPal" }, { "com.android.settings", "Settings" }, { "com.google.android.apps.authenticator2", "Authenticator" },
                { "com.x8bit.bitwarden", "Bitwarden" }, { "com.android.vending", "Play Store" }, { "com.nhs.online.nhsonline", "NHS App" }, { "io.github.nareshconda.jarvis", "Jarvis" } }) is(HandRules.never(n[0], n[1]), n[1] + " is off limits");
        for (String[] n : new String[][] { { "com.whatsapp", "WhatsApp" }, { "com.google.android.youtube", "YouTube" }, { "com.spotify.music", "Spotify" }, { "com.google.android.gm", "Gmail" } }) is(!HandRules.never(n[0], n[1]), n[1] + " may be allowed");
        for (String s : new String[] { "Send", "Pay now", "Delete chat", "Share", "Call", "Place order", "Accept", "Uninstall" }) is(HandRules.asks(s, null), s + " is asked first");
        is(HandRules.asks("", "com.whatsapp:id/send_btn"), "a send button that is only a picture");
        for (String s : new String[] { "Back", "Search", "Next song", "Open" }) is(!HandRules.asks(s, null), s + " needs no question");
        System.out.println(bad == 0 ? "phone rules: all right" : bad + " wrong");
        System.exit(bad == 0 ? 0 : 1);
    }
}
