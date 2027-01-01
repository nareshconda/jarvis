package io.github.nareshconda.jarvis;

final class Times {
    static String length(long ms) {
        long m = ms / 60000;
        return m < 1 ? "0 min" : m < 60 ? m + " min" : m / 60 + " h" + (m % 60 == 0 ? "" : " " + m % 60 + " min");
    }

    /** Glasses that don't answer are asked again after 1, 2, 5, then every 15 minutes. */
    static long retry(int failures) { return new long[] { 1, 2, 5, 15 }[Math.max(0, Math.min(3, failures - 1))] * 60000L; }

    private Times() { }
}
