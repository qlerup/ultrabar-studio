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
    private float expansion, initialExpansion;

    GuideMap(Context context, Drawable atlas, float x, float y) {
        super(context);
        this.atlas=atlas; this.x=x; this.y=y;
        zoom.setDuration(6400);
        zoom.addUpdateListener(animation -> {
            progress=(float)animation.getAnimatedValue();
            float next=initialExpansion+(1-initialExpansion)*Math.min(1,animation.getCurrentPlayTime()/650f);
            if(next!=expansion){expansion=next;requestLayout();}
            invalidate();
        });
        setFocusable(true);
        setOnClickListener(v -> { zoom.cancel(); initialExpansion=expansion; zoom.start(); });
    }

    @Override protected void onMeasure(int widthSpec,int heightSpec) {
        int height=MeasureSpec.getSize(heightSpec);
        int available=MeasureSpec.getSize(widthSpec);
        setMeasuredDimension(Math.min(Math.round(height*(1+expansion)), available*2/3),height);
    }

    @Override protected void onDraw(Canvas canvas) {
        float width=getWidth(), height=getHeight();
        float extent=Math.max(width,height*(1+3*progress));
        float left=Math.max(width-extent,Math.min(0,(1-progress)*(width-extent)/2+progress*(width/2-x*extent)));
        float top=Math.max(height-extent,Math.min(0,(1-progress)*(height-extent)/2+progress*(height/2-y*extent)));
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
