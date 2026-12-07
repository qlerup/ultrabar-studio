package dk.ultrabarx.widgets;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.drawable.Drawable;
import android.view.View;

/** Square locator. Artwork and normalized coordinates come from the guide package. */
final class GuideMap extends View {
    private final Drawable atlas;
    private final float x, y;
    private final Paint pin = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final ValueAnimator zoom = ValueAnimator.ofFloat(0f,1f);
    private float progress;

    GuideMap(Context context, Drawable atlas, float x, float y) {
        super(context);
        this.atlas=atlas; this.x=x; this.y=y;
        zoom.setDuration(3200);
        zoom.addUpdateListener(animation -> {
            progress=(float)animation.getAnimatedValue();
            invalidate();
        });
        setFocusable(true);
        setOnClickListener(v -> { zoom.cancel(); zoom.start(); });
    }

    @Override protected void onMeasure(int widthSpec,int heightSpec) {
        int side=Math.min(MeasureSpec.getSize(widthSpec),MeasureSpec.getSize(heightSpec));
        setMeasuredDimension(side,side);
    }

    @Override protected void onDraw(Canvas canvas) {
        float side=Math.min(getWidth(),getHeight()), extent=side*(1+3*progress);
        float left=Math.max(side-extent,Math.min(0,progress*side/2-x*(extent-side+progress*side)));
        float top=Math.max(side-extent,Math.min(0,progress*side/2-y*(extent-side+progress*side)));
        atlas.setBounds(Math.round(left),Math.round(top),Math.round(left+extent),Math.round(top+extent));
        atlas.draw(canvas);
        float px=left+x*extent, py=top+y*extent;
        pin.setColor(0xff19232a); canvas.drawCircle(px,py,7,pin);
        pin.setColor(0xffffd477); canvas.drawCircle(px,py,5,pin);
        pin.setColor(0xff45270e); canvas.drawCircle(px,py,2,pin);
    }
    @Override protected void onDetachedFromWindow() {
        zoom.cancel();
        super.onDetachedFromWindow();
    }
}
