package dk.ultrabarx.widgets;

public final class MotionTrackTest {
    private static void close(float actual, float expected) {
        if (!(Math.abs(actual - expected) < .00001f))
            throw new AssertionError(actual + " != " + expected);
    }
    public static void main(String[] args) {
        MotionTrack fade = new MotionTrack(new float[][]{{0,0,1,0,0},{1,1,1,0,0}}, true);
        float previous = 0;
        for (int i = 0; i <= 800; i++) {
            fade.sample(i / 800f);
            if (fade.alpha < previous) throw new AssertionError("Opacity decreased");
            if (i == 0) close(fade.alpha, 0);
            if (i == 200) close(fade.alpha, .15625f);
            if (i == 400) close(fade.alpha, .5f);
            previous = fade.alpha;
        }
        close(fade.alpha, 1);
        MotionTrack pan = new MotionTrack(new float[][]{
            {0,0,1.5f,1,-1},{.2f,.4f,1.2f,.5f,-.5f},{1,1,1,0,0}}, false);
        pan.sample(.6f);
        close(pan.alpha, .7f); close(pan.scale, 1.1f);
        close(pan.x, .25f); close(pan.y, -.25f);
        pan.sample(2);
        close(pan.scale, 1); close(pan.alpha, 1); close(pan.x, 0);
        System.out.println("PASS: package motion tracks, easing, keyframes and bounds");
    }
}
