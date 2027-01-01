package dk.ultrabarx.widgets;

final class BambuPresentation {
    static float fittedTextSize(float preferredSize, float measuredWidth, float availableWidth) {
        return measuredWidth > availableWidth ? preferredSize * availableWidth / measuredWidth : preferredSize;
    }

    static int pageStep(float dx, float dy, float slop) {
        if (Math.abs(dx) < Math.max(48f, slop*3) || Math.abs(dx) <= Math.abs(dy)*1.5f) return 0;
        return dx < 0 ? 1 : -1;
    }

    // Zero requests a normal tap hit test. Negative means ignore the gesture.
    static int audioAction(float dx,float dy,int slop,boolean moved,int previous,int next) {
        if (!moved) return 0;
        int step = pageStep(dx,dy,slop);
        return step > 0 ? next : step < 0 ? previous : -1;
    }

    static float audioFraction(long played,long total,long elapsedMs) {
        if (total<=0 || played<0 || elapsedMs<0) return 0f;
        return (float)Math.min(1d, (played+48d*elapsedMs)/total);
    }

    static boolean downward(float dx, float dy, float slop) {
        return dy > slop && dy > Math.abs(dx) * 1.4f;
    }
    static boolean dismiss(float distance, float height, float slop) {
        return distance > Math.max(slop * 3, height * .18f);
    }
}
