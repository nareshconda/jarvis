package io.github.nareshconda.jarvis;

/**
 * Saves battery: while it's quiet the "Hey Jarvis" check rests and only the loudness is looked at.
 * The last two seconds are kept in memory, so when something is heard the check starts from just before it and misses nothing.
 */
final class Gate {
    /** A tenth of a second. */
    static final int BLOCK = 1600;
    private static final int KEEP = 20, STAY = 20;
    private final HeyJarvis model;
    private final short[][] past = new short[KEEP][BLOCK];
    private final short[] step = new short[HeyJarvis.STEP];
    private int at, kept, awake;
    private double floor;
    /** How many tenths of a second were heard, and how many needed the full check. */
    long heard, checked;

    Gate(HeyJarvis model) { this.model = model; reset(); }

    void reset() { at = kept = 0; awake = STAY; floor = 0; model.reset(); }

    /** Give it one block. Returns the surest it was that "Hey Jarvis" was said. */
    double hear(short[] sound) {
        heard++;
        double sum = 0;
        for (int i = 1; i < BLOCK; i++) { double d = sound[i] - 0.95 * sound[i - 1]; sum += d * d; }       // leaves out rumble
        double level = Math.sqrt(sum / BLOCK) + 1;
        if (floor == 0) floor = level;
        boolean loud = level > floor * 1.13 + 1;
        floor = level < floor ? floor * 0.8 + level * 0.2 : Math.min(level, floor * 1.012);
        double best = 0;
        if (awake == 0 && loud) {
            model.reset();
            for (int i = 0; i < kept; i++) best = Math.max(best, check(past[(at + KEEP - kept + i) % KEEP]));
            kept = 0;
        }
        if (loud) awake = STAY;
        if (awake > 0) { awake--; return Math.max(best, check(sound)); }
        System.arraycopy(sound, 0, past[at], 0, BLOCK);
        at = (at + 1) % KEEP;
        if (kept < KEEP) kept++;
        return 0;
    }

    private double check(short[] sound) {
        checked++;
        double best = 0;
        for (int i = 0; i < BLOCK; i += HeyJarvis.STEP) { System.arraycopy(sound, i, step, 0, HeyJarvis.STEP); best = Math.max(best, model.hear(step)); }
        return best;
    }
}
