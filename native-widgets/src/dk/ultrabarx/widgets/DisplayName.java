package dk.ultrabarx.widgets;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.text.TextPaint;
import android.text.TextUtils;

final class DisplayName {
    private static final TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    static void draw(Canvas canvas, String name, float width, float height, boolean small, int color) {
        if (name == null || name.isEmpty()) return;
        canvas.save();
        float logicalHeight = small ? 120 : 240;
        canvas.scale(height / logicalHeight, height / logicalHeight);
        float logicalWidth = width * logicalHeight / height;
        paint.setTypeface(Typeface.create("sans-serif", Typeface.BOLD));
        paint.setColor(color);
        paint.setTextAlign(Paint.Align.CENTER);
        paint.setTextSize(small ? 13 : 18);
        String label = TextUtils.ellipsize(name, paint, Math.max(1, logicalWidth-(small?12:28)), TextUtils.TruncateAt.END).toString();
        canvas.drawText(label, logicalWidth/2, (small?12:23)-(paint.ascent()+paint.descent())/2, paint);
        canvas.restore();
    }
}
