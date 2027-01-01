package io.github.nareshconda.jarvis;

import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/** What Jarvis may do on the phone by itself, what it has to ask for, and what it never touches. Kept in the app, so no page and no model can talk its way past. */
final class HandRules {
    /** Money, passwords, health and the phone's own safety. These can't be switched on, not even by the owner. */
    private static final Pattern NEVER = Pattern.compile("bank|\\bpay\\b|gpay|spay|samsungpay|payment|wallet|paypal|revolut|monzo|starling|barclay|amex|american ?express|americanexpress|hsbc|lloyds|natwest|santander|halifax|nationwide|\\btsb\\b|klarna|crypto|coinbase|binance|trading|invest|authenticat|securid|\\brsa\\b|password|passkey|bitwarden|lastpass|keepass|dashlane|protonpass|samsungpass|samsung pass|\\bnhs\\b|nhsapp|knox|company ?portal|packageinstaller|permissioncontroller|com\\.android\\.settings|com\\.android\\.vending|devicepolicy|io\\.github\\.nareshconda\\.jarvis"
            // more of the same, which matters most when every app is allowed
            + "|\\bchase\\b|\\bwise\\b|transferwise|first ?direct|virgin ?money|\\bcurve\\b|zopa|tideplatform|clearpay|laybuy|zilch|capital ?one|vanquis|clearscore|experian|\\bcredit\\b|\\bloans?\\b|mortgage|pension|savings|finance"
            + "|moneybox|nutmeg|vanguard|etoro|robinhood|freetrade|hargreaves|kraken|metamask|western ?union|remitly|moneygram|worldremit|cash ?app|squareup\\.cash|venmo|zelle"
            + "|phonepe|paytm|\\bbhim\\b|\\bupi\\b|razorpay|hdfc|icici|\\bsbi\\b|kotak|zerodha|groww|hmrc|patient ?access|\\bmygp\\b"
            + "|authy|\\b2fa\\b|\\botp\\b|duo ?mobile|duosecurity|\\bokta\\b|onepassword|nordpass|enpass|yubico|\\baegis\\b|secure ?folder|samsungapps|galaxy store|samsung\\.accessibility|android\\.lool");
    /** Buttons that send, spend, share, delete or agree to something. */
    private static final Pattern ASK = Pattern.compile("\\b(send|sent|submit|post|publish|share|reply|forward|pay|buy|purchase|order|checkout|check out|subscribe|donate|transfer|withdraw|book|reserve|confirm|accept|agree|allow|grant|approve|sign|join|follow|delete|remove|erase|clear|discard|unsend|block|report|leave|archive|uninstall|install|update|reset|log ?out|sign ?out|deactivate|call|dial|video call|voice call|record|upload|save changes|unlink|link a device|backup|export)\\b");
    private static final Pattern SEND = Pattern.compile("\\bsend\\b");
    private static final Pattern FIND = Pattern.compile("search|find|url|address bar|look up");
    /** Android's own file and photo pickers, which an allowed app may open. */
    private static final Pattern PICKER = Pattern.compile("(com\\.google)?(\\.)?(com\\.)?android\\.(documentsui|providers\\.media\\.module|providers\\.media|photopicker|intentresolver)|com\\.google\\.android\\.(documentsui|providers\\.media\\.module|photopicker)|android");

    private static String low(String... s) { StringBuilder b = new StringBuilder(); for (String x : s) if (x != null) b.append(x.toLowerCase(Locale.ROOT)).append(" | "); return b.toString(); }

    static boolean never(String pkg, String label) { return NEVER.matcher(low(pkg, label)).find(); }
    static boolean picker(String pkg) { return pkg != null && PICKER.matcher(pkg).matches(); }

    /** The name inside the app, such as com.whatsapp:id/send_btn, counts too, because many send buttons are only a picture. */
    private static String inside(String id) { return id == null ? "" : id.substring(id.indexOf('/') + 1).replace('_', ' ').replaceAll("([a-z])([A-Z])", "$1 $2"); }

    static boolean asks(String text, String id) { return ASK.matcher(low(text, inside(id))).find(); }
    static boolean sends(String text, String id) { String s = low(text, inside(id)); return SEND.matcher(s).find() && !ASK.matcher(s.replaceAll("\\bsend\\b", " ")).find(); }
    /** Enter in a search box is harmless. Anywhere else it may send. */
    static boolean finds(String hint, String id) { return FIND.matcher(low(hint, inside(id))).find(); }

    /** The app that was meant, or -1. */
    static int match(List<String> names, String wanted) {
        String w = wanted.trim().toLowerCase(Locale.ROOT);
        if (w.isEmpty()) return -1;
        for (int go = 0; go < 4; go++) for (int i = 0; i < names.size(); i++) {
            String n = names.get(i).toLowerCase(Locale.ROOT);
            if (go == 0 ? n.equals(w) : go == 1 ? n.replaceAll("[^a-z0-9]", "").equals(w.replaceAll("[^a-z0-9]", "")) && !w.replaceAll("[^a-z0-9]", "").isEmpty() : go == 2 ? n.startsWith(w) : w.length() > 2 && Pattern.compile("\\b" + Pattern.quote(w)).matcher(n).find()) return i;
        }
        return -1;
    }

    private HandRules() { }
}
