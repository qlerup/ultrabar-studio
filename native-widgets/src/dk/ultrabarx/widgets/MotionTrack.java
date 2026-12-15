package dk.ultrabarx.widgets;

/** Normalized time, opacity, scale, horizontal and vertical translation. */
final class MotionTrack {
    private final float[][] keys;
    private final boolean smooth;
    float alpha = 1, scale = 1, x, y;

    MotionTrack(float[][] keys, boolean smooth) {
        this.keys = keys;
        this.smooth = smooth;
    }

    void sample(float time) {
        int i = 1;
        while (i < keys.length - 1 && time > keys[i][0]) i++;
        float[] a = keys[i - 1], b = keys[i];
        float t = Math.max(0, Math.min(1, (time - a[0]) / (b[0] - a[0])));
        if (smooth) t = t * t * (3 - 2 * t);
        alpha = a[1] + t * (b[1] - a[1]);
        scale = a[2] + t * (b[2] - a[2]);
        x = a[3] + t * (b[3] - a[3]);
        y = a[4] + t * (b[4] - a[4]);
    }
}
