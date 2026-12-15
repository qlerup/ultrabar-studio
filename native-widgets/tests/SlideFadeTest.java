package dk.ultrabarx.widgets;

public class SlideFadeTest {
    public static void main(String[] args) {
        if (SlideFade.alpha(0) != 0 || SlideFade.alpha(400) != 128 ||
                SlideFade.alpha(800) != 255 || SlideFade.alpha(6000) != 255)
            throw new AssertionError("Unexpected fade endpoints or midpoint");
        for (int i = 1; i <= 800; i++)
            if (SlideFade.alpha(i) < SlideFade.alpha(i - 1))
                throw new AssertionError("Opacity decreased at " + i);
    }
}
