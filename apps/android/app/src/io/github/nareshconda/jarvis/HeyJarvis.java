package io.github.nareshconda.jarvis;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;

/**
 * Listens for "Hey Jarvis" in 16 kHz sound, entirely on the phone.
 *
 * The model is hey_jarvis v2 by Kevin Ahrendt, from esphome/micro-wake-word-models (Apache License 2.0), the one Home Assistant uses.
 * Turning sound into the model's input follows the TensorFlow Lite Micro audio frontend (Apache License 2.0).
 */
final class HeyJarvis {
    static final int STEP = 160;                                  // 10 ms
    private static final int SIZE = 480, FFT = 512, CH = 40, AVERAGE = 5;

    // ---- sound to features ----
    private final short[] ring = new short[SIZE];
    private int filled;
    private final int[] window = new int[SIZE];
    private final double[] re = new double[FFT], im = new double[FFT], cos = new double[FFT / 2], sin = new double[FFT / 2];
    private final int[] band = new int[FFT / 2 + 1];              // which channel's upper edge each frequency falls under
    private final int[] weight = new int[FFT / 2 + 1];
    private int first, last;
    private final long[] noise = new long[CH], sums = new long[CH + 1];
    private final short[] gain = new short[4 * 32 + 3];           // same layout as the original table, moved along by 6
    private final int[] logs = new int[129];
    private final int[] feature = new int[CH];

    // ---- the model ----
    private static final class Layer {
        int kind, times, channels, outputs, zeroIn, zeroOut;
        int[] bias;
        double[] scale;
        byte[] w;
        int[] memory;                                             // the last few inputs, oldest first
    }
    private final Layer[] layers;
    private final double logitScale;
    private final int[] step = new int[3 * CH];
    private int steps;
    private final double[] recent = new double[AVERAGE];
    private int at, settle;

    HeyJarvis(InputStream model) throws IOException {
        DataInputStream d = new DataInputStream(model);
        layers = new Layer[d.readInt()];
        for (int i = 0; i < layers.length; i++) {
            Layer l = layers[i] = new Layer();
            l.kind = d.readInt(); l.times = d.readInt(); l.channels = d.readInt(); l.outputs = d.readInt(); l.zeroIn = d.readInt(); l.zeroOut = d.readInt();
            l.bias = new int[l.outputs];
            for (int k = 0; k < l.outputs; k++) l.bias[k] = d.readInt();
            l.scale = new double[l.outputs];
            for (int k = 0; k < l.outputs; k++) l.scale[k] = d.readDouble();
            l.w = new byte[l.kind == 1 ? l.times * l.channels : l.outputs * l.times * l.channels];
            d.readFully(l.w);
            l.memory = new int[l.times * l.channels];
        }
        logitScale = d.readDouble();
        d.close();
        tables();
        reset();
    }

    /** Forget everything heard so far. */
    void reset() {
        filled = 0;
        steps = 0;
        at = 0;
        settle = 25;                                              // ignore the first moments, as the original does
        java.util.Arrays.fill(noise, 0);
        java.util.Arrays.fill(recent, 0);
        for (Layer l : layers) java.util.Arrays.fill(l.memory, -128);
    }

    private static double mel(double f) { return 1127.0 * Math.log1p(f / 700.0); }

    private void tables() {
        for (int i = 0; i < SIZE; i++) window[i] = (int) Math.floor((0.5 - 0.5 * Math.cos(2 * Math.PI / SIZE * (i + 0.5))) * 4096 + 0.5);
        for (int i = 0; i < FFT / 2; i++) { cos[i] = Math.cos(2 * Math.PI * i / FFT); sin[i] = -Math.sin(2 * Math.PI * i / FFT); }
        double low = mel(125), gap = (mel(7500) - low) / (CH + 1), hz = 16000.0 / FFT;
        first = (int) (1.5 + 125 / hz);
        int f = first;
        for (int c = 0; c <= CH; c++) {
            double edge = low + gap * (c + 1);
            for (; mel(f * hz) <= edge; f++) { band[f] = c; weight[f] = (int) Math.floor((edge - mel(f * hz)) / gap * 4096 + 0.5); }
        }
        last = f;
        gain[6 - 6] = gainAt(0);
        gain[7 - 6] = gainAt(1);
        for (int i = 2; i <= 32; i++) {
            long x0 = 1L << (i - 1), x1 = x0 + (x0 >> 1), x2 = i == 32 ? x0 + (x0 - 1) : 2 * x0;
            int y0 = gainAt(x0), d1 = gainAt(x1) - y0, d2 = gainAt(x2) - y0, a1 = 4 * d1 - d2;
            gain[4 * i - 6] = (short) y0;
            gain[4 * i - 5] = (short) a1;
            gain[4 * i - 4] = (short) (d2 - a1);
        }
        for (int i = 0; i <= 128; i++) logs[i] = (int) Math.round(65536 * (Math.log(1 + i / 128.0) / Math.log(2) - i / 128.0));
    }

    private static short gainAt(long x) {
        double g = (1 << 21) * Math.pow(x / 128.0 + 80, -0.95);
        return g > 32767 ? 32767 : (short) (g + 0.5);
    }

    private static int bits(long x) { return 64 - Long.numberOfLeadingZeros(x); }

    /** Give it 160 samples. Returns how sure it is that "Hey Jarvis" was just said, 0 to 1. */
    double hear(short[] sound) {
        if (filled < SIZE) System.arraycopy(sound, 0, ring, filled, STEP);
        filled += STEP;
        if (filled < SIZE) return 0;
        features();
        System.arraycopy(ring, STEP, ring, 0, SIZE - STEP);
        filled = SIZE - STEP;
        for (int i = 0; i < CH; i++) step[steps * CH + i] = Math.max(-128, Math.min(127, (feature[i] * 256 + 333) / 666 - 128));
        if (++steps == 3) {
            steps = 0;
            recent[at] = model();
            at = (at + 1) % AVERAGE;
            if (settle > 0) settle--;
        }
        if (settle > 0) return 0;
        double s = 0;
        for (double r : recent) s += r;
        return s / AVERAGE;
    }

    private void features() {
        int max = 0;
        for (int i = 0; i < SIZE; i++) {
            int v = ring[i] * window[i] >> 12;
            re[i] = v;
            max = Math.max(max, Math.abs(v));
        }
        int shift = 15 - bits(max);
        for (int i = 0; i < FFT; i++) { re[i] = i < SIZE ? re[i] * (1 << shift) : 0; im[i] = 0; }
        fft();
        java.util.Arrays.fill(sums, 0);
        for (int f = first; f < last; f++) {
            long a = Math.round(re[f] / FFT), b = Math.round(im[f] / FFT), e = a * a + b * b;
            sums[band[f]] += weight[f] * e;
            if (band[f] < CH) sums[band[f] + 1] += (4096 - weight[f]) * e;
        }
        for (int i = 0; i < CH; i++) {
            long s = Math.round(Math.sqrt((double) sums[i + 1])) >> shift;
            long up = s << 10, smooth = (i & 1) == 0 ? 409 : 983;
            long n = noise[i] = (up * smooth + noise[i] * (16384 - smooth)) >> 14;
            long floor = s * 819 >> 14;
            s = Math.max((up - Math.min(n, up)) >> 10, floor);
            long snr = s * wide(noise[i]) >> 6;
            long v = snr < 8192 ? snr * snr >> 20 : (snr >> 6) - 64;
            feature[i] = log(v << 3);
        }
    }

    private int wide(long x) {
        if (x <= 2) return gain[(int) x];
        int i = bits(x), at = 4 * i - 6, frac = (int) ((i < 11 ? x << (11 - i) : x >> (i - 11)) & 0x3FF);
        int r = gain[at + 2] * frac >> 5;
        r += gain[at + 1] << 5;
        r *= frac;
        return (short) (((r + (1 << 14)) >> 15) + gain[at]);
    }

    private int log(long x) {
        if (x <= 1) return 0;
        int whole = bits(x) - 1;
        long frac = x - (1L << whole);
        frac = whole < 16 ? frac << (16 - whole) : frac >> (whole - 16);
        int seg = (int) (frac >> 9);
        long f = frac + logs[seg] + ((logs[seg + 1] - logs[seg]) * (frac - 512L * seg) >> 16);
        long e = (45426L * (((long) whole << 16) + f) + 32768) >> 16;
        return (int) Math.min(65535, ((e << 6) + 32768) >> 16);
    }

    private void fft() {
        for (int i = 1, j = 0; i < FFT; i++) {
            int b = FFT >> 1;
            for (; (j & b) != 0; b >>= 1) j ^= b;
            j ^= b;
            if (i < j) { double t = re[i]; re[i] = re[j]; re[j] = t; }
        }
        for (int n = 2; n <= FFT; n <<= 1)
            for (int i = 0, k = FFT / n; i < FFT; i += n)
                for (int j = 0; j < n / 2; j++) {
                    int a = i + j, b = a + n / 2;
                    double x = re[b] * cos[j * k] - im[b] * sin[j * k], y = re[b] * sin[j * k] + im[b] * cos[j * k];
                    re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y;
                }
    }

    private double model() {
        int[] in = step;
        for (Layer l : layers) {
            int keep = l.memory.length - in.length;
            System.arraycopy(l.memory, in.length, l.memory, 0, keep);
            System.arraycopy(in, 0, l.memory, keep, in.length);
            int[] out = new int[l.outputs];
            for (int o = 0; o < l.outputs; o++) {
                int sum = l.bias[o];
                if (l.kind == 1) for (int i = o; i < l.memory.length; i += l.channels) sum += (l.memory[i] - l.zeroIn) * l.w[i];
                else for (int i = 0, w = o * l.memory.length; i < l.memory.length; i++, w++) sum += (l.memory[i] - l.zeroIn) * l.w[w];
                out[o] = (int) Math.max(-128, Math.min(127, Math.round(sum * l.scale[o]) + l.zeroOut));
            }
            in = out;
        }
        Layer end = layers[layers.length - 1];
        return 1 / (1 + Math.exp(-(in[0] - end.zeroOut) * logitScale));
    }
}
