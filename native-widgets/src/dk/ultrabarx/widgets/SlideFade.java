package dk.ultrabarx.widgets;

final class SlideFade {
    static int alpha(long elapsedMs) {
        float t = Math.max(0f, Math.min(1f, elapsedMs / 800f));
        return Math.round(255f * t * t * (3f - 2f * t));
    }
}
